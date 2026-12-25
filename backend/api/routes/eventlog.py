"""Import degli event log reali sui processi (SIM-15) e template di mapping."""

import gzip
import json
import zlib
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, BinaryIO, cast, get_args
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile

from backend.api.route_limits import limited
from backend.eventlog import drawn_processes, jobs, limits, process_links, storage
from backend.eventlog.compact import Compact, ContentTooLarge, compacted, whole
from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.amounts import Tolerance
from backend.eventlog.conformance import DEFAULT_MAX_VARIANTS
from backend.eventlog.documents import MAX_KINDS, DocumentKind, Finding
from backend.eventlog.fidelity import MappedLogNotFound, fidelity_against_runs
from backend.eventlog.linked_tables import MAX_TABLES, LinkedTables
from backend.eventlog.links import Finding as LinkFinding
from backend.eventlog.mapping import MappingError
from backend.eventlog.ocel_writing import OcelFormat
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.readers import EventLogFileError
from backend.eventlog.service import (
    diagnostics,
    timings,
    EventLogNotFound,
    EventLogTooLarge,
    TemplateNotFound,
    clean_filename,
    comparison,
    conformance,
    conformance_cases,
    document_cases,
    documents,
    export_ocel,
    linked_tables_of,
    measured_parameters,
    preview_event_log,
    relink_tables,
    share_event_log,
    table_columns,
    table_relations,
    table_relations_of,
    upload_event_log,
    upload_linked_tables,
)
from backend.rate_limits import FILE_SLOTS, UPLOAD
from backend.eventlog.timings import MAX_PAIRS, Population
from backend.schemas.eventlog import (
    ApplyEventLogMappingRequest,
    ChooseLinkRequest,
    ConformanceCasesResponse,
    EventLogLimitsResponse,
    Delimiter,
    LinkedTablesResponse,
    DocumentCasesResponse,
    MAX_MORE_COLUMNS,
    DrawingDetail,
    DrawnProcessResponse,
    DrawProcessRequest,
    EventLogAnalysisResponse,
    EventLogComparisonResponse,
    EventLogConformanceResponse,
    EventLogDocumentsResponse,
    EventLogPreviewResponse,
    EventLogResponse,
    EventLogLifecyclesResponse,
    EventLogSplitResponse,
    LifecycleDrawingResponse,
    EventLogTemplateResponse,
    EventLogDiagnosticsResponse,
    EventLogTimingsResponse,
    LinkedCasesResponse,
    MeasuredParametersResponse,
    ProcessLinksResponse,
    SaveEventLogTemplateRequest,
    ShareEventLogRequest,
    TableColumnsResponse,
    TableRelationsResponse,
    UploadedEventLogResponse,
)
from backend.security import require_principal

router = APIRouter(
    prefix="/v1/workspace",
    tags=["event-logs"],
    dependencies=[Depends(require_principal)],
)

_LOG_NOT_FOUND = "Event log non trovato."
_PROCESS_NOT_FOUND = "Processo non trovato."
_TEMPLATE_NOT_FOUND = "Template di mapping non trovato."


@dataclass(frozen=True, slots=True)
class _UploadForm:
    file: UploadFile
    delimiter: Delimiter | None
    sheet: str | None
    compressed: bool

    def payload(self, limit: int) -> Compact:
        """Il file com'era sul computer di chi lo carica, gia' compresso per essere conservato.

        Il browser comprime i log grandi: pesano un decimo, e passano dai proxy che
        fermano gli invii oltre 100 MB. Si apre un pezzo alla volta e solo fin dove si
        accetta: un archivio fatto per esplodere si ferma li'.

        Raises:
            ContentTooLarge: il file supera ``limit`` byte.
        """
        if not self.compressed:
            return compacted(self.file.file, limit)
        try:
            with gzip.GzipFile(fileobj=self.file.file, mode="rb") as opened:
                return compacted(cast(BinaryIO, opened), limit)
        except (OSError, EOFError, zlib.error) as exc:
            raise HTTPException(status_code=422, detail="Il file è arrivato incompleto: caricalo di nuovo.") from exc


async def _upload_form(request: Request) -> AsyncIterator[_UploadForm]:
    """Il modulo del caricamento, letto a mano.

    Dichiarato come parametro, FastAPI scriverebbe il file su disco prima di
    verificare chi chiama. Qui ``require_principal`` del router e' gia' passato.
    """
    async with request.form(max_files=1, max_fields=3) as form:
        sheet = form.get("sheet") or None
        file, delimiter = form.get("file"), form.get("delimiter") or None
        if not isinstance(file, StarletteUploadFile):
            raise HTTPException(status_code=422, detail="Scegli il file da caricare.")
        if delimiter is not None and delimiter not in get_args(Delimiter):
            raise HTTPException(status_code=422, detail="Separatore non riconosciuto.")
        yield _UploadForm(
            cast(UploadFile, file), cast(Delimiter | None, delimiter), sheet if isinstance(sheet, str) else None,
            compressed=form.get("compression") == "gzip"
        )


@dataclass(frozen=True, slots=True)
class _TablesForm:
    files: list[tuple[str, bytes]]
    choices: str | None


async def _tables_form(request: Request) -> AsyncIterator[_TablesForm]:
    """Le tabelle da collegare, lette a mano per lo stesso motivo di ``_upload_form``."""
    async with request.form(max_files=MAX_TABLES, max_fields=2) as form:
        compressed = form.get("compression") == "gzip"
        limit = limits.current().linked
        room = limit
        files: list[tuple[str, bytes]] = []
        for file in form.getlist("files"):
            if not isinstance(file, StarletteUploadFile):
                continue
            try:
                content = await run_in_threadpool(_UploadForm(cast(UploadFile, file), None, None, compressed).payload, room)
            except ContentTooLarge as exc:
                raise HTTPException(
                    status_code=413, detail=f"Le tabelle insieme superano il limite di {limit // limits.MB} MB."
                ) from exc
            room -= content.byte_size
            files.append((clean_filename(file.filename), whole(content)))
        if not files:
            raise HTTPException(status_code=422, detail="Scegli le tabelle da caricare.")
        choices = form.get("choices")
        yield _TablesForm(files, choices if isinstance(choices, str) else None)


_UPLOAD_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "compression": {"type": "string", "enum": ["gzip"]},
                        "delimiter": {"type": "string", "enum": list(get_args(Delimiter))},
                        "sheet": {"type": "string", "description": "Il foglio di un Excel che ne ha più di uno"},
                    },
                }
            }
        },
    }
}


@router.get("/event-log-limits")
def read_event_log_limits() -> EventLogLimitsResponse:
    """Quanto puo' essere grande un event log su questa installazione, formato per formato."""
    now = limits.current()
    return EventLogLimitsResponse(
        table=now.table, xlsx=now.workbook, xlsx_rows=now.sheet_rows, xes=now.xes, ocel=now.objects, linked=now.linked,
        events=now.events,
    )


@router.get("/event-logs/{event_log_id}/validation")
def validate_event_log(event_log_id: str, run_ids: list[int] = Query(...)) -> dict:
    """KPI confrontabili e distanze, una osservazione per replica completata."""
    try:
        return fidelity_against_runs(event_log_id, run_ids)
    except MappedLogNotFound as exc:
        raise HTTPException(status_code=404, detail="Event log mappato non trovato.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/processes/{process_id}/event-logs",
    response_model=UploadedEventLogResponse,
    status_code=201,
    dependencies=[Depends(limited(UPLOAD, FILE_SLOTS))],
    openapi_extra=_UPLOAD_BODY,
)
def upload_process_event_log(
    process_id: str,
    response: Response,
    form: _UploadForm = Depends(_upload_form),
) -> UploadedEventLogResponse:
    """Carica un CSV, un Excel, un XES o un OCEL 2.0 (JSON, XML, SQLite): lo conserva e restituisce colonne e prime righe."""
    filename = clean_filename(form.file.filename)
    try:
        payload = form.payload(limits.current().of(filename))
        uploaded = upload_event_log(process_id, filename, payload, form.delimiter, form.sheet)
    except ContentTooLarge as exc:
        raise HTTPException(status_code=413, detail=limits.too_large(filename)) from exc
    except EventLogTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except EventLogFileError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    if uploaded is None:
        raise HTTPException(status_code=404, detail=_PROCESS_NOT_FOUND)
    if not uploaded.created:
        response.status_code = 200
    return uploaded


_TABLES_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["files"],
                    "properties": {
                        "files": {"type": "array", "items": {"type": "string", "format": "binary"}, "maxItems": MAX_TABLES},
                        "compression": {"type": "string", "enum": ["gzip"]},
                        "choices": {"type": "string", "description": "LinkedTables in JSON"},
                    },
                }
            }
        },
    }
}


@router.post(
    "/event-log-tables/columns", dependencies=[Depends(limited(UPLOAD, FILE_SLOTS))], openapi_extra=_TABLES_BODY
)
def read_table_columns(form: _TablesForm = Depends(_tables_form)) -> list[TableColumnsResponse]:
    """Le colonne di ogni tabella da collegare. Non conserva niente: basta l'inizio di ogni file."""
    try:
        return table_columns(form.files)
    except EventLogFileError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc


@router.post(
    "/event-log-tables/relations", dependencies=[Depends(limited(UPLOAD, FILE_SLOTS))], openapi_extra=_TABLES_BODY
)
def read_table_relations(form: _TablesForm = Depends(_tables_form)) -> list[TableRelationsResponse]:
    """Il codice di ogni tabella e i legami con le altre, trovati nei valori. Non conserva niente."""
    return _related(lambda: table_relations(form.files))


@router.get("/event-logs/{event_log_id}/tables/relations", dependencies=[Depends(limited(UPLOAD, FILE_SLOTS))])
def read_linked_relations(event_log_id: str) -> list[TableRelationsResponse]:
    """Le stesse prove, sulle tabelle di un log gia' caricato."""
    return _related(lambda: table_relations_of(event_log_id))


def _related(find: Callable[[], list[TableRelationsResponse]]) -> list[TableRelationsResponse]:
    try:
        return find()
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND) from exc
    except EventLogFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/processes/{process_id}/event-log-tables",
    response_model=UploadedEventLogResponse,
    status_code=201,
    dependencies=[Depends(limited(UPLOAD, FILE_SLOTS))],
    openapi_extra=_TABLES_BODY,
)
def upload_process_tables(
    process_id: str, response: Response, form: _TablesForm = Depends(_tables_form)
) -> UploadedEventLogResponse:
    """Carica piu' tabelle collegate da un codice e ne fa un solo log a oggetti."""
    return _joined(response, form.choices, lambda choices: upload_linked_tables(process_id, form.files, choices), _PROCESS_NOT_FOUND)


@router.get("/event-logs/{event_log_id}/tables")
def read_linked_tables(event_log_id: str) -> LinkedTablesResponse:
    """Le tabelle di un log e le scelte con cui sono collegate."""
    try:
        return linked_tables_of(event_log_id)
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND) from exc
    except EventLogFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/event-logs/{event_log_id}/tables", status_code=201, dependencies=[Depends(limited(UPLOAD, FILE_SLOTS))]
)
def change_linked_tables(event_log_id: str, request: dict[str, Any], response: Response) -> UploadedEventLogResponse:
    """Gli stessi file con altre scelte: nasce un log nuovo, e quello di prima resta con le sue analisi."""
    return _joined(response, json.dumps(request), lambda choices: relink_tables(event_log_id, choices), _LOG_NOT_FOUND)


def _joined(
    response: Response, written: str | None, join: Callable[[LinkedTables], UploadedEventLogResponse | None], not_found: str
) -> UploadedEventLogResponse:
    try:
        uploaded = join(LinkedTables.model_validate_json(written or ""))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=_said(exc)) from exc
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail=not_found) from exc
    except EventLogTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except (EventLogFileError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if uploaded is None:
        raise HTTPException(status_code=404, detail=not_found)
    if not uploaded.created:
        response.status_code = 200
    return uploaded


def _said(exc: ValidationError) -> str:
    """Le nostre frasi, senza la struttura interna di chi controlla i dati."""
    ours = [str(error["ctx"]["error"]) for error in exc.errors() if error["type"] == "value_error"]
    return ". ".join(ours) if ours else "Le scelte sulle tabelle non sono valide."


@router.post("/processes/{process_id}/event-logs/shared", status_code=201)
def use_project_event_log(process_id: str, request: ShareEventLogRequest, response: Response) -> EventLogResponse:
    """Usa in questo processo un log gia' caricato in un altro processo del progetto."""
    shared = share_event_log(process_id, request.event_log_id)
    if shared is None:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND)
    log, created = shared
    if not created:
        response.status_code = 200
    return log


@router.get("/processes/{process_id}/event-logs")
def list_process_event_logs(process_id: str) -> list[EventLogResponse]:
    logs = storage.list_event_logs(process_id)
    if logs is None:
        raise HTTPException(status_code=404, detail=_PROCESS_NOT_FOUND)
    return logs


@router.get("/projects/{project_id}/event-logs")
def list_project_event_logs(project_id: str) -> list[EventLogResponse]:
    """Gli event log di tutti i processi del progetto: la scheda Fonti li elenca insieme ai documenti."""
    logs = storage.list_project_event_logs(project_id)
    if logs is None:
        raise HTTPException(status_code=404, detail="Progetto non trovato.")
    return logs


@router.get("/processes/{process_id}/measured-parameters")
def get_measured_parameters(process_id: str) -> MeasuredParametersResponse:
    """I valori della simulazione misurati sull'ultimo event log analizzato del processo."""
    try:
        found = measured_parameters(process_id)
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND) from exc
    except (EventLogFileError, ValueError) as exc:
        # Il log o il disegno non si leggono: senza misure la simulazione si prepara lo stesso.
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if found is None:
        raise HTTPException(status_code=404, detail=_PROCESS_NOT_FOUND)
    return found


@router.get("/event-logs/{event_log_id}")
def get_event_log(event_log_id: str) -> EventLogResponse:
    log = storage.get_event_log(event_log_id)
    if log is None:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND)
    return log


@router.get("/event-logs/{event_log_id}/preview")
def get_event_log_preview(
    event_log_id: str,
    delimiter: Delimiter | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
) -> EventLogPreviewResponse:
    """Una pagina del file, con il separatore rilevato o quello indicato."""
    try:
        return preview_event_log(event_log_id, delimiter, offset=offset, limit=limit)
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND) from exc
    except EventLogFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/event-logs/{event_log_id}/mapping", responses={202: {"model": EventLogResponse}})
def apply_event_log_mapping(
    event_log_id: str, request: ApplyEventLogMappingRequest, response: Response
) -> EventLogAnalysisResponse | EventLogResponse:
    """Applica il mapping: report di qualita', abbinamento al BPMN e KPI, salvati sul log.

    Un file grande risponde 202 con il log: l'avanzamento sta in ``job``, l'esito in ``/analysis``.
    """
    try:
        applied = jobs.apply_mapping(event_log_id, request)
        if isinstance(applied, EventLogResponse):
            response.status_code = 202
        return applied
    except (storage.JobRunning, storage.MappingChanged) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND) from exc
    except TemplateNotFound as exc:
        raise HTTPException(status_code=404, detail=_TEMPLATE_NOT_FOUND) from exc
    except EventLogFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except MappingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/event-logs/{event_log_id}/analysis")
def get_event_log_analysis(event_log_id: str) -> EventLogAnalysisResponse:
    analysis = storage.get_analysis(event_log_id)
    if analysis is not None:
        return analysis
    if storage.get_event_log(event_log_id) is None:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND)
    raise HTTPException(status_code=409, detail="Il log non è ancora stato mappato.")


@router.get("/event-logs/{event_log_id}/conformance")
def get_event_log_conformance(event_log_id: str) -> EventLogConformanceResponse:
    """I casi reali riprodotti sul BPMN: quanti lo seguono e dove ne escono.

    ``ConformanceUnavailable`` diventa un 409 con codice stabile nel gestore
    comune (``backend/api/errors.py``).
    """
    try:
        return conformance(event_log_id)
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND) from exc
    except EventLogFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except MappingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/event-logs/{event_log_id}/conformance/cases")
def list_event_log_conformance_cases(
    event_log_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=DEFAULT_MAX_VARIANTS),
) -> ConformanceCasesResponse:
    """Le correzioni che servono a ogni caso per seguire il BPMN, chi ne chiede di piu' prima."""
    try:
        return conformance_cases(event_log_id, offset=offset, limit=limit)
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND) from exc
    except (EventLogFileError, MappingError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@contextmanager
def _choices_on_log() -> Iterator[None]:
    """Gli errori comuni a chi fa una scelta su un log: non c'e', la scelta non esiste, non e' ancora mappato."""
    try:
        yield
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND) from exc
    except (EventLogFileError, MappingError, UnknownChoice, UnknownObjectType) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/event-logs/{event_log_id}/comparison")
def get_event_log_comparison(
    event_log_id: str,
    closed_by: list[str] = Query([]),
    group_by: list[str] = Query([], max_length=3),
    first: str | None = Query(None),
    then: str | None = Query(None),
    step: str | None = Query(None),
) -> EventLogComparisonResponse:
    """Tempi fra due passi, passi ripetuti e gruppi di casi a confronto, anche a parita' di gruppo."""
    with _choices_on_log():
        return comparison(event_log_id, closed_by=closed_by, group_by=group_by, first=first, then=then, step=step)


def _pairs(
    first: list[str] = Query([], max_length=MAX_PAIRS),
    then: list[str] = Query([], max_length=MAX_PAIRS, description="Una per ogni ``first``, nello stesso ordine."),
) -> list[tuple[str, str]]:
    if len(first) != len(then):
        raise HTTPException(status_code=422, detail="Ogni tempo richiede un'attività iniziale e una finale.")
    return list(zip(first, then, strict=True))


@router.get("/event-logs/{event_log_id}/timings")
def get_event_log_timings(
    event_log_id: str,
    pairs: list[tuple[str, str]] = Depends(_pairs),
    population: Population | None = Query(None),
    closed_by: list[str] = Query([]),
    cancelled_by: list[str] = Query([]),
    group_by: list[str] = Query([], max_length=3),
) -> EventLogTimingsResponse:
    """Tempi fra coppie di attivita', per popolazione (conclusi, annullati, aperti) e per segmento."""
    with _choices_on_log():
        return timings(
            event_log_id, pairs=pairs, population=population,
            closed_by=closed_by, cancelled_by=cancelled_by, group_by=group_by,
        )


@router.get("/event-logs/{event_log_id}/diagnostics")
def get_event_log_diagnostics(
    event_log_id: str,
    closed_by: list[str] = Query([]),
    shared_by: str | None = Query(None, max_length=500, description="La colonna del documento che riunisce piu' casi."),
    group_by: list[str] = Query([], max_length=3),
) -> EventLogDiagnosticsResponse:
    """Lotti e ricorrenze di ogni attivita', e gli scostamenti che allungano di piu' i casi."""
    with _choices_on_log():
        return diagnostics(event_log_id, closed_by=closed_by, shared_by=shared_by, group_by=group_by)


def _document_kinds(
    step: list[str] = Query([], max_length=MAX_KINDS),
    cancelled_by: list[str] = Query([], max_length=MAX_KINDS, description="Uno per passo, vuoto se non si annulla."),
) -> list[DocumentKind]:
    if cancelled_by and len(cancelled_by) != len(step):
        raise HTTPException(status_code=422, detail="Indica un annullamento per ogni documento, anche vuoto.")
    return [DocumentKind(name, cancel or None) for name, cancel in zip(step, cancelled_by or [""] * len(step), strict=True)]


def _document_choices(
    kinds: list[DocumentKind] = Depends(_document_kinds),
    reference: str | None = Query(None, max_length=500),
    amount: str | None = Query(None, max_length=500, description="La colonna con importo o quantita' del documento."),
    tolerance_percent: float = Query(0, ge=0, le=100, allow_inf_nan=False),
    tolerance_value: float = Query(0, ge=0, allow_inf_nan=False),
    once: bool = Query(False, description="Nei totali, stesso numero e stesso importo contano una volta."),
) -> dict[str, Any]:
    tolerance = Tolerance(share=tolerance_percent / 100, absolute=tolerance_value)
    return {"kinds": tuple(kinds), "reference": reference, "amount": amount, "tolerance": tolerance, "once": once}


@router.get("/event-logs/{event_log_id}/documents")
def get_event_log_documents(
    event_log_id: str,
    choices: dict[str, Any] = Depends(_document_choices),
) -> EventLogDocumentsResponse:
    """Consegne, fatture e pagamenti associati fra loro. Senza passi scelti, quelli riconosciuti dal nome."""
    with _choices_on_log():
        return documents(event_log_id, **choices)


@router.get("/event-logs/{event_log_id}/documents/cases")
def list_event_log_document_cases(
    event_log_id: str,
    finding: Finding,
    pair: int = Query(ge=0, lt=MAX_KINDS - 1),
    choices: dict[str, Any] = Depends(_document_choices),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
) -> DocumentCasesResponse:
    """I casi in cui fra due documenti succede ``finding``, con le righe che lo provano."""
    with _choices_on_log():
        return document_cases(event_log_id, **choices, pair=pair, finding=finding, offset=offset, limit=limit)


@router.get("/event-logs/{event_log_id}/ocel")
def export_event_log_ocel(event_log_id: str, format: OcelFormat = Query("json")) -> Response:
    """Il log nello standard OCEL 2.0, per aprirlo in un altro strumento."""
    with _choices_on_log():
        export = export_ocel(event_log_id, format)
    return Response(content=export.file.content, media_type=export.file.media_type, headers={
        # Il nome del file del cliente puo' avere accenti: nell'intestazione entrano solo codificati.
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(export.filename)}",
        "X-Content-SHA256": export.file.sha256,
    })


@router.get("/event-logs/{event_log_id}/groups")
def get_event_log_groups(
    event_log_id: str,
    column: str | None = Query(None, max_length=500),
    also: list[str] = Query(default_factory=list, max_length=MAX_MORE_COLUMNS),
    detail: DrawingDetail = Query("balanced"),
) -> EventLogSplitResponse:
    """I gruppi di casi che una colonna, o piu' colonne insieme, distinguono, con i passi del disegno che ognuno avrebbe."""
    with _choices_on_log():
        return drawn_processes.groups(event_log_id, column=column, also=also if column else (), detail=detail)


@router.get("/event-logs/{event_log_id}/lifecycles")
def get_event_log_lifecycles(event_log_id: str) -> EventLogLifecyclesResponse:
    """Il ciclo di vita di ogni tipo di oggetto, e le attivita' in cui piu' tipi si incontrano."""
    with _choices_on_log():
        return drawn_processes.object_lifecycles(event_log_id)


@router.get("/event-logs/{event_log_id}/lifecycles/drawing")
def get_event_log_lifecycle_drawing(
    event_log_id: str,
    object_type: str = Query(min_length=1, max_length=500),
    detail: DrawingDetail = Query("balanced"),
) -> LifecycleDrawingResponse:
    """Il BPMN del ciclo di vita di un tipo di oggetto."""
    with _choices_on_log():
        return drawn_processes.lifecycle_drawing(event_log_id, object_type=object_type, detail=detail)


@router.post(
    "/event-logs/{event_log_id}/processes", status_code=201, dependencies=[Depends(limited(UPLOAD, FILE_SLOTS))]
)
def create_process_from_event_log(event_log_id: str, request: DrawProcessRequest) -> DrawnProcessResponse:
    """Un gruppo di casi o il ciclo di vita di un tipo di oggetto diventa un processo dello stesso progetto, con disegno e log."""
    with _choices_on_log():
        return drawn_processes.create(event_log_id, request)


_PROCESS_NOT_FOUND = "Processo non trovato in questa azienda, o senza event log."


@contextmanager
def _two_processes() -> Iterator[None]:
    try:
        with _choices_on_log():
            yield
    except process_links.ProcessNotFound as exc:
        raise HTTPException(status_code=404, detail=_PROCESS_NOT_FOUND) from exc


@router.get("/clients/{client_id}/process-links")
def get_process_links(client_id: str) -> ProcessLinksResponse:
    """I passaggi fra i processi dell'azienda che si vedono nei loro event log."""
    return process_links.company_links(client_id)


@router.put("/clients/{client_id}/process-links/{process_id}/{other_id}", status_code=204)
def choose_process_link(client_id: str, process_id: str, other_id: str, request: ChooseLinkRequest) -> Response:
    """Il codice comune indicato dal consulente; senza colonne, i due processi non sono collegati."""
    with _two_processes():
        process_links.choose(client_id, process_id, other_id, request)
    return Response(status_code=204)


@router.delete("/clients/{client_id}/process-links/{process_id}/{other_id}", status_code=204)
def reset_process_link(client_id: str, process_id: str, other_id: str) -> Response:
    """Toglie la scelta: il codice comune torna quello riconosciuto dai valori."""
    with _two_processes():
        process_links.reset(client_id, process_id, other_id)
    return Response(status_code=204)


@router.get("/clients/{client_id}/process-links/{process_id}/{other_id}/cases")
def list_process_link_cases(
    client_id: str,
    process_id: str,
    other_id: str,
    finding: LinkFinding,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
) -> LinkedCasesResponse:
    """I casi che provano un esito del passaggio fra due processi."""
    with _two_processes():
        return process_links.cases(client_id, process_id, other_id, finding=finding, offset=offset, limit=limit)


@router.delete("/event-logs/{event_log_id}", status_code=204)
def delete_event_log(event_log_id: str) -> Response:
    if not storage.delete_event_log(event_log_id):
        raise HTTPException(status_code=404, detail=_LOG_NOT_FOUND)
    return Response(status_code=204)


@router.get("/event-log-templates")
def list_event_log_templates() -> list[EventLogTemplateResponse]:
    """L'ultima versione di ogni template del tenant."""
    return storage.list_templates()


@router.post("/event-log-templates", status_code=201)
def save_event_log_template(request: SaveEventLogTemplateRequest) -> EventLogTemplateResponse:
    """Salva un mapping; con ``template_key`` ne aggiunge una versione."""
    saved = storage.save_template(
        name=request.name,
        mapping=request.mapping,
        columns=request.columns,
        template_key=request.template_key,
    )
    if saved is None:
        raise HTTPException(status_code=404, detail=_TEMPLATE_NOT_FOUND)
    return saved


@router.get("/event-log-templates/{template_key}/versions")
def list_event_log_template_versions(template_key: str) -> list[EventLogTemplateResponse]:
    versions = storage.template_versions(template_key)
    if not versions:
        raise HTTPException(status_code=404, detail=_TEMPLATE_NOT_FOUND)
    return versions
