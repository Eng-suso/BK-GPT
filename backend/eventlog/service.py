"""L'import di un event log su un processo, dall'upload ai KPI.

Tiene insieme lettura del file (``readers``), analisi (``analysis``),
persistenza (``storage``) e il BPMN corrente del processo. Le route lo
chiamano e traducono le eccezioni in codici HTTP; qui non c'e' HTTP.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import PurePath
from typing import Any, BinaryIO

from backend.eventlog import limits, linked_tables, questions, storage, workbench, workbook
from backend.eventlog.alignment import CaseCorrections
from backend.eventlog.analysis import Preview
from backend.eventlog.bpmn_match import ModelElement
from backend.eventlog.compact import Content, ContentTooLarge, compacted, whole
from backend.eventlog.conformance import ConformanceModelError, ConformanceResult
from backend.eventlog.drawing import Drawing
from backend.eventlog.export import Exported
from backend.eventlog.habits import Habits
from backend.eventlog.linked_tables import LinkedTables
from backend.eventlog.mapping import ColumnMapping, check_columns
from backend.eventlog.ocel_reading import SUFFIXES as OCEL_SUFFIXES
from backend.eventlog.ocel_writing import OcelFormat
from backend.eventlog.readers import UNSUPPORTED, EventLogFileError, read_uploaded_table, uploaded_sheets
from backend.eventlog.recent import Recent
from backend.eventlog.reference import Reference, one_name, still_as_drawn
from backend.eventlog.relations import Relations, SourceTable, discover
from backend.schemas.eventlog import (
    ActivityMatchReportResponse,
    ApplyEventLogMappingRequest,
    ConformanceCaseResponse,
    ConformanceCasesResponse,
    ConformanceDeviationResponse,
    ConformancePrecisionResponse,
    ConformanceStepImpactResponse,
    ConformanceVariantResponse,
    ConformanceWarningResponse,
    DocumentCaseResponse,
    DocumentCasesResponse,
    EventLogAnalysisResponse,
    EventLogComparisonResponse,
    EventLogConformanceResponse,
    EventLogDiagnosticsResponse,
    EventLogDocumentsResponse,
    EventLogPreviewResponse,
    EventLogResponse,
    EventLogTimingsResponse,
    HiddenStepResponse,
    LifecycleStateResponse,
    MeasuredParameterResponse,
    MeasuredParametersResponse,
    ObjectTypeChoice,
    ObjectTypeResponse,
    QualityReportResponse,
    ReferenceModelResponse,
    LinkedTablesResponse,
    ResourceMatchReportResponse,
    TableColumnsResponse,
    TableKeyResponse,
    TableRelationResponse,
    TableRelationsResponse,
    UnusedPathResponse,
    UploadedEventLogResponse,
)
from backend.simulation.engine import get_engine
from backend.simulation.parameter_proposals import week_windows
from backend.simulation.scenario_builder import describe_scenario_template
from backend.workspace_database import first_bpmn_from, get_bpmn_model, get_process
from backend.workspace_database.storage_quota import ensure_storage_room

_NO_DELIMITER = "Solo un file CSV ha un separatore."
#: Quante righe di una tabella bastano a riconoscerne le colonne.
_SAMPLE_ROWS = 5
_HEAD_BYTES = 64 * 1024
#: Piu' righe di quante ne possa avere un foglio.
_EVERY_ROW = 1 << 24
_TABLE_SUFFIXES = (".csv", ".tsv", ".txt", workbook.SUFFIX)
SUPPORTED_SUFFIXES = (*_TABLE_SUFFIXES, ".xes", *OCEL_SUFFIXES)


class EventLogTooLarge(ValueError):
    pass


class EventLogNotFound(LookupError):
    pass


class TemplateNotFound(LookupError):
    pass


def clean_filename(raw: str | None) -> str:
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(character for character in name if character.isprintable())[:255]
    return name or "event-log.csv"


def upload_event_log(
    process_id: str, filename: str, content: Content | BinaryIO, delimiter: str | None = None, sheet: str | None = None
) -> UploadedEventLogResponse | None:
    """Legge il file, lo conserva sul processo e ne restituisce l'anteprima.

    ``sheet`` e' il foglio scelto di un Excel che ne ha piu' di uno. ``None`` se il processo non esiste nel tenant.

    Raises:
        EventLogTooLarge: oltre il limite dei file caricati.
        EventLogFileError: il file non si legge come event log.
        StorageQuotaExceeded: lo spazio dell'account e' finito.
    """
    if not filename.lower().endswith(SUPPORTED_SUFFIXES):
        raise EventLogFileError(UNSUPPORTED)
    if delimiter is not None and not _has_delimiter(filename):
        raise EventLogFileError(_NO_DELIMITER)
    if sheet is not None and not workbook.is_workbook(filename):
        raise EventLogFileError("Solo un file Excel ha dei fogli.")
    return _store(process_id, filename, content, delimiter, sheet)


def _has_delimiter(filename: str) -> bool:
    return filename.lower().endswith(_TABLE_SUFFIXES) and not workbook.is_workbook(filename)


def _store(
    process_id: str, filename: str, content: Content | BinaryIO, delimiter: str | None = None, sheet: str | None = None
) -> UploadedEventLogResponse | None:
    try:
        payload = compacted(content, limits.current().of(filename))
    except ContentTooLarge as exc:
        raise EventLogTooLarge(limits.too_large(filename)) from exc
    # Due fogli dello stesso Excel sono due log: ognuno ha la sua analisi.
    content_hash = hashlib.sha256(f"{payload.content_hash}\0{sheet}".encode()).hexdigest() if sheet else payload.content_hash
    ensure_storage_room(len(payload.data), content_hash=content_hash, log_of_process=process_id)
    file = workbench.LogFile(
        filename, content_hash, payload.byte_size, delimiter, load=lambda: payload, sheet=sheet, max_rows=limits.current().events,
    )
    first = workbench.run(file, None, questions.preview)
    stored = storage.store_event_log(storage.NewEventLog(
        process_id=process_id,
        name=filename,
        format=first.format,
        delimiter=first.delimiter,
        content_hash=content_hash,
        payload=payload,
        columns=first.columns,
        row_count=first.row_count,
        delimiter_chosen=delimiter is not None,
        sheet=sheet,
    ))
    if stored is None:
        return None
    log, created = stored
    return UploadedEventLogResponse(**log.model_dump(), created=created, preview=_preview_response(first))


def table_columns(files: Sequence[tuple[str, bytes]]) -> list[TableColumnsResponse]:
    """Le colonne e le prime righe di ogni tabella. Di un CSV basta l'inizio; di un Excel servono tutti i fogli.

    Raises:
        EventLogFileError: una tabella non si legge; il messaggio dice quale.
    """
    found = []
    for name, content in files:
        try:
            if workbook.is_workbook(_only_tables(name)):
                found += _sheets_of(name, content)
                continue
            table = read_uploaded_table(name, _head(content))
        except EventLogFileError as exc:
            raise EventLogFileError(f"{name}: {exc}") from exc
        found.append(TableColumnsResponse(
            file=name, columns=list(table.header), sample_rows=[list(row) for row in table.rows[:_SAMPLE_ROWS]]
        ))
    return found


def _sheets_of(name: str, content: bytes) -> list[TableColumnsResponse]:
    """Un Excel e' una tabella per foglio. Con un foglio solo il nome del foglio non serve."""
    heads = uploaded_sheets(content, _SAMPLE_ROWS)
    if not heads:
        raise EventLogFileError(workbook.NO_TABLE)
    return [
        TableColumnsResponse(
            file=name, sheet=head.sheet if len(heads) > 1 else None,
            columns=list(head.header), sample_rows=[list(row) for row in head.rows],
        )
        for head in heads
    ]


def _head(content: bytes) -> bytes:
    """L'inizio del file, fino a una fine riga: un carattere tagliato a meta' farebbe sbagliare la codifica."""
    if len(content) <= _HEAD_BYTES:
        return content
    # In UTF-16 la fine riga occupa due byte: si tiene un numero pari di byte.
    end = -1 if content.startswith((b"\xff\xfe", b"\xfe\xff")) else content.rfind(b"\n", 0, _HEAD_BYTES)
    return content[:end + 1 or _HEAD_BYTES]


def table_relations(files: Sequence[tuple[str, bytes]]) -> list[TableRelationsResponse]:
    """Le chiavi e i legami che i valori dimostrano, e quelli che restano da scegliere. Legge le tabelle per intero.

    Raises:
        EventLogFileError: una tabella non si legge.
        WorkbenchLost: le tabelle non stanno in memoria.
    """
    names = [(one.file, one.sheet) for one in table_columns(files)]
    weight = sum(workbook.opened_size(name, len(content)) for name, content in files)
    found = workbench.aside(weight > workbench.INLINE_BYTES, _relations, names, dict(files))
    return [
        TableRelationsResponse(
            file=name, sheet=sheet,
            key=TableKeyResponse.model_validate(key) if key is not None else None,
            relations=[TableRelationResponse.model_validate(one) for one in found.relations if one.table == number],
        )
        for number, ((name, sheet), key) in enumerate(zip(names, found.keys, strict=True))
    ]


def _relations(names: list[tuple[str, str | None]], files: dict[str, bytes]) -> Relations:
    tables = []
    # Un Excel con cinquanta fogli si apre una volta, non cinquanta.
    opened = {
        (name, one.sheet): one for name, content in files.items()
        if sum(file == name for file, _ in names) > 1 and workbook.opened_size(name, len(content)) <= workbench.INLINE_BYTES
        for one in uploaded_sheets(content, _EVERY_ROW)
    }
    for name, sheet in names:
        try:
            read = opened.get((name, sheet or "")) or read_uploaded_table(name, files[name], sheet=sheet)
        except EventLogFileError:
            if sheet is None:
                raise
            # Un foglio con due titoli uguali si rifiuta quando si sceglie: qui non deve fermare gli altri.
            tables.append(SourceTable(sheet, (), ()))
            continue
        tables.append(SourceTable(sheet or PurePath(name).stem, read.header, read.rows))
    return discover(tables)


def table_relations_of(event_log_id: str) -> list[TableRelationsResponse]:
    """Come ``table_relations``, sulle tabelle di un log gia' caricato."""
    return table_relations(_tables_of(event_log_id)[2])


def upload_linked_tables(
    process_id: str, files: Sequence[tuple[str, bytes]], choices: LinkedTables
) -> UploadedEventLogResponse | None:
    """Piu' tabelle conservate come un solo log a oggetti, insieme alle scelte che le collegano.

    Raises:
        Le stesse di ``upload_event_log``.
        ValueError: i file non sono quelli delle scelte.
    """
    if [name for name, _ in files] != choices.files():
        raise ValueError("I file caricati non sono quelli delle tabelle indicate.")
    for name, _ in files:
        _only_tables(name)
    payload = linked_tables.packed(files, choices)
    others = len(choices.tables) - 1
    stem = PurePath(files[0][0]).stem[:200]
    name = stem if not others else f"{stem} e un'altra tabella" if others == 1 else f"{stem} e altre {others} tabelle"
    return _store(process_id, f"{name}{linked_tables.SUFFIX}", payload)


def linked_tables_of(event_log_id: str) -> LinkedTablesResponse:
    """Le tabelle e le scelte di un log gia' caricato, per rivederle senza ricaricare i file.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        EventLogFileError: il log non viene da tabelle collegate.
    """
    _, choices, files = _tables_of(event_log_id)
    return LinkedTablesResponse(tables=table_columns(files), choices=choices)


def relink_tables(event_log_id: str, choices: LinkedTables) -> UploadedEventLogResponse | None:
    """Gli stessi file con altre scelte: un log nuovo, perche' quello di prima ha gia' le sue analisi."""
    log, _, files = _tables_of(event_log_id)
    # Una tabella esclusa puo' lasciare fuori il suo file.
    wanted = choices.files()
    return upload_linked_tables(log.process_id, [one for one in files if one[0] in wanted], choices)


def _tables_of(event_log_id: str) -> tuple[EventLogResponse, LinkedTables, list[tuple[str, bytes]]]:
    log, file = _file(event_log_id, None)
    if log.format != linked_tables.FORMAT:
        raise EventLogFileError("Questo log non viene da tabelle collegate.")
    choices, files = linked_tables.unpacked(whole(file.load()))
    return log, choices, files


def _only_tables(name: str) -> str:
    if not name.lower().endswith(_TABLE_SUFFIXES):
        raise EventLogFileError(f"{name}: le tabelle collegate si caricano in CSV o Excel (.xlsx).")
    return name


def share_event_log(process_id: str, event_log_id: str) -> tuple[EventLogResponse, bool] | None:
    """Un log del progetto usato anche da un altro processo, che ne sceglie il suo punto di vista.

    ``None`` se il processo o il log non sono dello stesso progetto del tenant.

    Raises:
        StorageQuotaExceeded: lo spazio dell'account e' finito.
    """
    log = storage.log_of_same_project(process_id, event_log_id)
    if log is None:
        return None
    ensure_storage_room(log.stored_size, content_hash=log.content_hash, log_of_process=process_id)
    return storage.share_event_log(process_id, event_log_id)


def preview_event_log(event_log_id: str, delimiter: str | None = None, *, offset: int = 0, limit: int = 20) -> EventLogPreviewResponse:
    """L'anteprima del file con un altro separatore, senza cambiare nulla."""
    _log, file = _file(event_log_id, delimiter)
    return _preview_response(workbench.run(file, None, questions.preview, rows=limit, offset=offset))


def apply_mapping(
    event_log_id: str, request: ApplyEventLogMappingRequest, *, follow: int | None = None, token: str | None = None
) -> EventLogAnalysisResponse:
    """Applica il mapping (o il template) al file e salva qualita', abbinamento e KPI.

    ``follow`` e ``token`` sono dell'analisi in sottofondo (``jobs``): il numero con cui seguirla e il suo segno sul log.

    Raises:
        EventLogNotFound, TemplateNotFound: non esistono nel tenant.
        MappingError: il mapping cita colonne che il file non ha.
        ValueError: l'abbinamento cita elementi o risorse che il modello non ha.
        storage.MappingChanged: un collega ha salvato un altro mapping nel frattempo.
    """
    log, file = _file(event_log_id, request.delimiter)
    template_id = request.template_id
    mapping = _requested_mapping(request)

    model = _model_targets(log.process_id)
    bpmn_version_id = model.bpmn_version_id
    result = workbench.run(
        file,
        mapping,
        questions.analyze,
        follow=follow,
        elements=model.activities,
        resources=model.resources,
        confirmed_matches=request.activity_matches,
        confirmed_resource_matches=request.resource_matches,
    )
    quality = result.quality
    saved = storage.save_analysis(event_log_id, storage.AnalysisRecord(
        delimiter=file.delimiter,
        mapping=mapping,
        template_id=template_id,
        activity_matches=request.activity_matches,
        resource_matches=request.resource_matches,
        bpmn_version_id=bpmn_version_id,
        quality=QualityReportResponse(
            rows_read=quality.rows_read,
            rows_excluded=quality.rows_excluded,
            events=quality.events,
            cases=quality.cases,
            activities=quality.activities,
            resources=quality.resources,
            period_start=quality.period_start,
            period_end=quality.period_end,
            events_without_start=quality.events_without_start,
            issues=[
                {
                    "code": issue.code,
                    "message": issue.message,
                    "count": issue.count,
                    "rows": issue.rows,
                    "excludes_rows": issue.excludes_rows,
                }
                for issue in quality.issues
            ],
            usual_start=quality.usual_start,
            usual_end=quality.usual_end,
            lifecycle=[LifecycleStateResponse(value=one.value, rows=one.rows, phase=one.phase) for one in quality.lifecycle],
        ),
        activities=ActivityMatchReportResponse(
            bpmn_version_id=bpmn_version_id,
            confirmed=request.activity_matches is not None,
            matches=[
                {"activity": m.activity, "events": m.events, "element_id": m.element_id, "reason": m.reason}
                for m in result.matches.matches
            ],
            unmatched_activities=list(result.matches.unmatched_activities),
            unobserved_elements=[
                {"element_id": e.element_id, "name": e.name} for e in result.matches.unobserved_elements
            ],
        ),
        resources=ResourceMatchReportResponse(
            confirmed=request.resource_matches is not None,
            matches=[
                {"resource": m.activity, "events": m.events, "model_resource_id": m.element_id, "reason": m.reason}
                for m in result.resource_matches.matches
            ],
            unmatched_resources=list(result.resource_matches.unmatched_activities),
            unobserved_model_resources=[
                {"resource_id": r.element_id, "name": r.name} for r in result.resource_matches.unobserved_elements
            ],
            events_without_resource=result.events_without_resource,
        ),
        summary=result.summary,
        objects=[
            ObjectTypeResponse(
                name=one.name, is_case=one.is_case, columns=list(one.columns), objects=one.objects, events=one.events,
                left_out=one.loss.left_out, copied=one.loss.copied, copies=one.loss.copies, mixed_cases=one.loss.mixed_cases,
            )
            for one in quality.objects
        ],
        seen=seen_mapping(request),
    ), token=token)
    if saved is None:
        # Cancellato fra la lettura e la scrittura.
        raise EventLogNotFound(event_log_id)
    return saved


@dataclass(frozen=True, slots=True)
class PeriodSummary:
    """SIM-28: i KPI dei casi di un log iniziati in un periodo."""

    event_log: EventLogResponse
    cases: int
    summary: dict | None


def period_summary(event_log_id: str, *, since: date | None = None, before: date | None = None) -> PeriodSummary:
    """I KPI dei soli casi iniziati in [``since``, ``before``), con il mapping salvato del log.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        ValueError: il log non e' ancora mappato.
    """
    log, file, mapping = mapped_log(event_log_id)
    cases, summary = workbench.run(file, mapping, questions.period, since=since, before=before)
    return PeriodSummary(event_log=log, cases=cases, summary=summary)


def comparison(
    event_log_id: str,
    *,
    closed_by: Sequence[str] = (),
    group_by: Sequence[str] = (),
    first: str | None = None,
    then: str | None = None,
    step: str | None = None,
) -> EventLogComparisonResponse:
    """I confronti fra gruppi di casi del log, con il mapping salvato.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        UnknownChoice: una scelta cita un passo o una colonna che il log non ha.
        ValueError: il log non e' mappato o non ha eventi validi.
    """
    _log, file, mapping = mapped_log(event_log_id)
    result = workbench.run(
        file, mapping, questions.compare, closed_by=tuple(closed_by), group_by=tuple(group_by), first=first, then=then, step=step
    )
    return EventLogComparisonResponse.model_validate(asdict(result))


def diagnostics(event_log_id: str, **choices: Any) -> EventLogDiagnosticsResponse:
    """Lotti, ricorrenze e scostamenti (``diagnostics.diagnose``). Raises: come ``timings``."""
    _log, file, mapping = mapped_log(event_log_id)
    return EventLogDiagnosticsResponse.model_validate(asdict(workbench.run(file, mapping, questions.diagnose, **choices)))


def timings(event_log_id: str, **choices: Any) -> EventLogTimingsResponse:
    """I tempi fra le attivita' scelte (``timings.measure_times``), con il mapping salvato.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        UnknownChoice: una scelta cita un'attivita' o una colonna che il log non ha.
        ValueError: il log non e' mappato o non ha eventi validi.
    """
    _log, file, mapping = mapped_log(event_log_id)
    return EventLogTimingsResponse.model_validate(asdict(workbench.run(file, mapping, questions.measure_times, **choices)))


def documents(event_log_id: str, **choices: Any) -> EventLogDocumentsResponse:
    """I documenti del log associati fra loro (``documents.match_documents``), con il mapping salvato.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        UnknownChoice, ValueError: una scelta non vale, o il log non e' mappato.
    """
    _log, file, mapping = mapped_log(event_log_id)
    report = workbench.run(file, mapping, questions.match_documents, **choices)
    return EventLogDocumentsResponse.model_validate(asdict(report))


def document_cases(event_log_id: str, **choices: Any) -> DocumentCasesResponse:
    """I casi con quell'esito, una pagina alla volta. Raises: come ``documents``."""
    _log, file, mapping = mapped_log(event_log_id)
    total, page = workbench.run(file, mapping, questions.document_cases, **choices)
    return DocumentCasesResponse(total=total, cases=[DocumentCaseResponse(case_id=c.case_id, rows=list(c.rows)) for c in page])


class ConformanceUnavailable(ValueError):
    """Mancano il mapping o il modello: la conformance non si puo' calcolare.

    ``code`` e' stabile (``not_mapped``, ``no_model``, ``model_not_replayable``):
    il client lo traduce, il messaggio resta per i log e per le API.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


#: Le varianti restituite nella risposta: le piu' frequenti. Il calcolo le usa tutte.
CONFORMANCE_VARIANTS_IN_RESPONSE = 50
CONFORMANCE_UNUSED_PATHS_IN_RESPONSE = 10


@dataclass(frozen=True, slots=True)
class _Replayable:
    """Un log mappato e il BPMN corrente del suo processo, pronti per il replay."""

    log: EventLogResponse
    file: workbench.LogFile
    mapping: ColumnMapping
    analysis: EventLogAnalysisResponse
    bpmn_xml: str
    bpmn_version_id: int | None


def _replayable(event_log_id: str) -> _Replayable:
    # I controlli economici prima di leggere e analizzare il file.
    log = storage.get_event_log(event_log_id)
    if log is None:
        raise EventLogNotFound(event_log_id)
    analysis = storage.get_analysis(event_log_id)
    if log.mapping is None or analysis is None:
        raise ConformanceUnavailable(
            "not_mapped", f"Il log «{log.titled()}» non è ancora mappato: completa il mapping nel wizard."
        )
    process = get_process(log.process_id)
    model = get_bpmn_model(process["bpmn_model_id"]) if process else None
    xml = (model or {}).get("xml") or ""
    if not xml.strip():
        raise ConformanceUnavailable("no_model", "Il processo non ha ancora un BPMN da confrontare con il log.")
    log, file, mapping = mapped_log(event_log_id)
    return _Replayable(log, file, mapping, analysis, xml, (model or {}).get("version_id"))


def _depends_on(log: EventLogResponse, analysis: EventLogAnalysisResponse, bpmn_xml: str) -> tuple[str, ...]:
    """Il log, i suoi abbinamenti e il disegno: cio' da cui dipende un confronto."""
    return (
        log.id, log.mapped_at or "", log.mapping.model_dump_json() if log.mapping else "",
        analysis.activities.model_dump_json(), hashlib.sha256(bpmn_xml.encode()).hexdigest(),
    )


#: Origine della versione BPMN: il disegno non l'ha fatto ne' una persona ne' un agente.
BPMN_SOURCE = "event_log"
#: Ricavare il modello dura secondi, minuti con i log piu' grandi: dallo stesso log viene sempre lo stesso.
_models: Recent[Drawing] = Recent(32)
#: I confronti gia' fatti, con il disegno e con il modello di cui e' una vista.
_replayed: Recent[ConformanceResult] = Recent(32)
#: Impararle rilegge un secondo file.
_learned: Recent[Habits] = Recent(8)
#: Le correzioni di tutti i casi: l'elenco si legge una pagina alla volta.
_corrected: Recent[CaseCorrections] = Recent(8)


def _source_of_drawing(process_id: str) -> tuple[EventLogResponse, EventLogAnalysisResponse] | None:
    """Il log da cui e' stato ricavato il disegno del processo, se viene da un log."""
    source = next((log for log in storage.list_event_logs(process_id) or [] if log.origin and log.mapped_at), None)
    analysis = storage.get_analysis(source.id) if source else None
    return (source, analysis) if source and analysis else None


def _matches(analysis: EventLogAnalysisResponse) -> dict[str, str | None]:
    return {match.activity: match.element_id for match in analysis.activities.matches}


def _reference(process_id: str, source: tuple[EventLogResponse, EventLogAnalysisResponse] | None, bpmn_xml: str) -> Reference | None:
    """Il modello di cui il disegno e' una vista; ``None`` se il disegno non viene da un log o qualcuno ne ha cambiato il percorso."""
    process = get_process(process_id)
    if source is None or process is None:
        return None
    drawn = first_bpmn_from(process["bpmn_model_id"], BPMN_SOURCE)
    if drawn is None or not still_as_drawn(drawn, bpmn_xml):
        return None
    log, analysis = source
    matches = _matches(analysis)

    def model() -> Drawing:
        _, file, mapping = mapped_log(log.id)
        return workbench.run(file, mapping, questions.reference_model, matches=matches)

    return Reference(_models.get(_depends_on(log, analysis, ""), model), one_name(matches), bpmn_xml)


def _habits(source: EventLogResponse, analysis: EventLogAnalysisResponse, bpmn_xml: str, matches: dict[str, str | None]) -> Habits:
    """Le abitudini del log da cui e' stato ricavato il disegno."""
    def learn() -> Habits:
        _, file, mapping = mapped_log(source.id)
        return _compared(file, mapping, bpmn_xml, matches, questions.learn_habits)

    return _learned.get(_depends_on(source, analysis, bpmn_xml), learn)


def _compared[T](
    file: workbench.LogFile, mapping: ColumnMapping, bpmn_xml: str, matches: dict[str, str | None],
    question: Callable[..., T], **choices: Any,
) -> T:
    """Raises: ConformanceUnavailable se il disegno non si puo' riprodurre."""
    try:
        # Gli element_id dell'abbinamento vengono dal BPMN normalizzato per il
        # motore (``_model_targets``): si riproduce lo stesso.
        return workbench.run(
            file, mapping, question,
            bpmn_xml=get_engine().prepare_bpmn(bpmn_xml),
            matches=matches,
            **choices,
        )
    except ConformanceModelError as exc:
        raise ConformanceUnavailable("model_not_replayable", str(exc)) from exc


def conformance_cases(event_log_id: str, *, offset: int, limit: int) -> ConformanceCasesResponse:
    """Quante correzioni servono a ogni caso per seguire il BPMN corrente, una pagina alla volta.

    Raises:
        EventLogNotFound, ConformanceUnavailable: come ``conformance``.
    """
    replay = _replayable(event_log_id)
    source = _source_of_drawing(replay.log.process_id)
    reference = _reference(replay.log.process_id, source, replay.bpmn_xml)
    xml = reference.model.xml if reference else replay.bpmn_xml
    key = _depends_on(replay.log, replay.analysis, xml)
    if source:
        key += _depends_on(*source, replay.bpmn_xml)

    def matches(analysis: EventLogAnalysisResponse) -> dict[str, str | None]:
        return reference.matches(_matches(analysis)) if reference else _matches(analysis)

    found = _corrected.get(key, lambda: _compared(
        replay.file, replay.mapping, xml, matches(replay.analysis), questions.count_corrections,
        usual=_habits(*source, xml, matches(source[1])) if source else None,
    ))
    return ConformanceCasesResponse(
        total=len(found.cases),
        exact=found.exact,
        excluded_cases=found.excluded_cases,
        cases=[
            ConformanceCaseResponse(**asdict(case)) for case in found.cases[offset:offset + limit]
        ],
    )


def conformance(event_log_id: str) -> EventLogConformanceResponse:
    """I casi reali del log riprodotti sul BPMN corrente del processo.

    Usa il mapping delle colonne e l'abbinamento attivita'-elementi salvati
    dall'ultimo ``apply_mapping``: e' il consulente che ha deciso quale
    attivita' del log e' quale elemento del modello, e il replay non lo
    ridecide.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        ConformanceUnavailable: log non mappato, processo senza BPMN, o BPMN
            che non si puo' riprodurre.
    """
    replay = _replayable(event_log_id)
    log, analysis = replay.log, replay.analysis
    result = drawn = _replay(replay, replay.bpmn_xml, _matches(analysis))
    reference = _reference(log.process_id, _source_of_drawing(log.process_id), replay.bpmn_xml)
    not_drawn: frozenset[str] = frozenset()
    if reference is not None:
        result, not_drawn = reference.on_drawing(_replay(replay, reference.model.xml, reference.matches(_matches(analysis))))

    # Un BPMN cambiato dopo l'abbinamento si legge dalle due versioni nella risposta.
    names = {m.element_id: m.name for m in analysis.activities.unobserved_elements}
    names.update({d.element_id: d.name for d in drawn.deviations})
    return EventLogConformanceResponse(
        event_log=log,
        bpmn_version_id=replay.bpmn_version_id,
        mapping_bpmn_version_id=analysis.activities.bpmn_version_id,
        reference=_reference_response(replay, reference) if reference else None,
        fitness=result.fitness,
        # Quanto si usa davvero del disegno, e i suoi riquadri senza casi: di cio' che si vede nel canvas.
        precision=ConformancePrecisionResponse(
            value=drawn.precision.value,
            allowed=drawn.precision.allowed,
            unused=drawn.precision.unused,
            unused_paths=[
                UnusedPathResponse(after=path.after, element_id=path.element_id, name=path.name, cases=path.cases)
                for path in drawn.precision.unused_paths[:CONFORMANCE_UNUSED_PATHS_IN_RESPONSE]
            ],
        ) if drawn.precision else None,
        cases=result.cases,
        fitting_cases=result.fitting_cases,
        fitting_share=result.fitting_share,
        only_unmodeled_cases=result.only_unmodeled_cases,
        events=result.events,
        unmodeled_events=result.unmodeled_events,
        deviations=[
            ConformanceDeviationResponse(
                element_id=d.element_id,
                name=d.name,
                executed_out_of_order=d.executed_out_of_order,
                left_waiting=d.left_waiting,
                cases_affected=d.cases_affected,
                on_drawing=d.element_id not in not_drawn,
            )
            for d in result.deviations
        ],
        variants=[
            ConformanceVariantResponse(
                activities=list(v.activities),
                cases=v.cases,
                fitness=v.fitness,
                fits=v.fits,
                out_of_order=list(v.out_of_order),
                waiting=list(v.waiting),
                unmodeled=list(v.unmodeled),
            )
            for v in result.variants[:CONFORMANCE_VARIANTS_IN_RESPONSE]
        ],
        unmodeled_activities=result.unmodeled_activities,
        step_impacts=[
            ConformanceStepImpactResponse(
                activity=i.activity,
                cases_with=i.cases_with,
                cases_without=i.cases_without,
                typical_with=i.typical_with,
                typical_without=i.typical_without,
            )
            for i in result.step_impacts
        ],
        unobserved_elements=[
            {"element_id": element, "name": names.get(element, element)}
            for element in drawn.unobserved_elements
        ],
        excluded_variants=result.excluded_variants,
        excluded_cases=result.excluded_cases,
        warnings=[ConformanceWarningResponse(code=w.code, params=dict(w.params)) for w in result.warnings],
    )


def _replay(replay: _Replayable, bpmn_xml: str, matches: dict[str, str | None]) -> ConformanceResult:
    return _replayed.get(
        _depends_on(replay.log, replay.analysis, bpmn_xml),
        lambda: _compared(replay.file, replay.mapping, bpmn_xml, matches, questions.replay),
    )


def _reference_response(replay: _Replayable, reference: Reference) -> ReferenceModelResponse:
    known, shown = frozenset(reference.model.elements), frozenset(reference.names.values())
    named = reference.named(_matches(replay.analysis))
    hidden = workbench.run(replay.file, replay.mapping, questions.hidden_steps, named=named, known=known, shown=shown)
    return ReferenceModelResponse(
        activities=len(known), shown=len(known & shown), hidden=[HiddenStepResponse(**asdict(step)) for step in hidden]
    )


#: Il replay di un log grande dura secondi e il risultato cambia solo con il log o il disegno.
_measured: Recent[list[MeasuredParameterResponse]] = Recent(64)


def latest_mapped(logs: Sequence[EventLogResponse]) -> EventLogResponse | None:
    """L'ultimo log analizzato. Un file ancora in analisi non ha un esito: vale il precedente."""
    return max((log for log in logs if log.status == "mapped" and log.mapped_at), key=lambda log: log.mapped_at or "", default=None)


def measured_parameters(process_id: str) -> MeasuredParametersResponse | None:
    """I valori della simulazione misurati sull'ultimo log analizzato del processo.

    ``None`` se il processo non esiste nel tenant. Senza log o senza disegno la risposta e' vuota.
    """
    logs = storage.list_event_logs(process_id)
    if logs is None:
        return None
    latest = latest_mapped(logs)
    process = get_process(process_id)
    model = get_bpmn_model(process["bpmn_model_id"]) if process else None
    xml = (model or {}).get("xml") or ""
    if latest is None or not xml.strip():
        return MeasuredParametersResponse()
    log, file, mapping = mapped_log(latest.id)
    analysis = storage.get_analysis(log.id)
    if analysis is None:
        return MeasuredParametersResponse()

    key = (log.id, str(log.mapped_at), hashlib.sha256(xml.encode()).hexdigest())
    parameters = _measured.get(key, lambda: _measure(file, mapping, analysis, xml))
    return MeasuredParametersResponse(event_log=log, parameters=parameters)


def _measure(
    file: workbench.LogFile, mapping: ColumnMapping, analysis: EventLogAnalysisResponse, xml: str
) -> list[MeasuredParameterResponse]:
    prepared = get_engine().prepare_bpmn(xml)
    template = describe_scenario_template(prepared, source_bpmn_xml=xml)
    found = workbench.run(
        file,
        mapping,
        questions.measure,
        bpmn_xml=prepared,
        matches={m.activity: m.element_id for m in analysis.activities.matches},
        roles={r.id: (r.name, tuple(r.task_ids)) for r in template.resources},
        windows=week_windows(template.standard_calendar),
    )
    decisions = {(gateway.element_id, branch.flow_id) for gateway in template.gateways for branch in gateway.branches}
    return [
        MeasuredParameterResponse(
            kind=item.kind, target_id=item.target_id, parent_id=item.parent_id, value=round(item.value, 2),
            observations=item.observations, reasons=list(item.reasons),
        )
        for item in found
        if item.kind != "branch" or (item.parent_id, item.target_id) in decisions
    ]


def check_request(log: EventLogResponse, request: ApplyEventLogMappingRequest) -> None:
    """Gli errori della richiesta che si vedono senza leggere il file.

    Raises:
        TemplateNotFound, MappingError, EventLogFileError: come ``apply_mapping``.
    """
    mapping = _requested_mapping(request)
    if request.delimiter is not None and log.format != "csv":
        raise EventLogFileError(_NO_DELIMITER)
    # Con un altro separatore le colonne sono altre: lo dira' la lettura.
    if request.delimiter in (None, log.delimiter):
        check_columns(mapping, log.columns)


def seen_mapping(request: ApplyEventLogMappingRequest) -> storage.Seen | None:
    return storage.Seen(request.seen_mapped_at) if "seen_mapped_at" in request.model_fields_set else None


def _requested_mapping(request: ApplyEventLogMappingRequest) -> ColumnMapping:
    if request.template_id is None:
        assert request.mapping is not None  # garantito dal validatore della richiesta
        return request.mapping
    template = storage.get_template(request.template_id)
    if template is None:
        raise TemplateNotFound(request.template_id)
    return template.mapping


@dataclass(frozen=True, slots=True)
class ExportedLog:
    filename: str
    file: Exported


def export_ocel(event_log_id: str, format: OcelFormat) -> ExportedLog:
    """Il log nello standard OCEL 2.0. Un log a oggetti esce intero, gli altri con il mapping salvato.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        ValueError: un log a tabella non e' ancora mappato.
    """
    log, file = _file(event_log_id, None)
    if log.format not in ("csv", "xlsx", "xes"):
        exported = workbench.run(file, None, questions.export_ocel, format=format)
    else:
        log, file, mapping = mapped_log(event_log_id)
        exported = workbench.run(file, mapping, questions.export_ocel, format=format)
    return ExportedLog(f"{PurePath(log.name).stem}.{exported.extension}", exported)


def mapped_log(event_log_id: str) -> tuple[EventLogResponse, workbench.LogFile, ColumnMapping]:
    """Il log con il suo file e il mapping salvato."""
    log, file = _file(event_log_id, None)
    if log.mapping is None:
        raise ValueError(f"Il log «{log.titled()}» non è ancora mappato: completa il mapping nel wizard.")
    return log, file, log.mapping


def _file(event_log_id: str, delimiter: str | None) -> tuple[EventLogResponse, workbench.LogFile]:
    found = storage.event_log_file(event_log_id)
    if found is None:
        raise EventLogNotFound(event_log_id)
    log, file = found
    if delimiter is None:
        return log, file
    if log.format != "csv":
        raise EventLogFileError(_NO_DELIMITER)
    return log, replace(file, delimiter=delimiter)


@dataclass(frozen=True, slots=True)
class _ModelTargets:
    activities: list[ModelElement]
    resources: list[ModelElement]
    bpmn_version_id: int | None


def _model_targets(process_id: str) -> _ModelTargets:
    """Attivita' e risorse del modello corrente del processo, e la versione da cui vengono.

    Le stesse che vede la configurazione della simulazione
    (``describe_scenario_template`` sul BPMN normalizzato): un'attivita' del log
    si abbina a un elemento che il motore simula davvero.
    """
    process = get_process(process_id)
    model = get_bpmn_model(process["bpmn_model_id"]) if process else None
    if model is None or not (model.get("xml") or "").strip():
        return _ModelTargets([], [], None)
    xml = model["xml"]
    template = describe_scenario_template(get_engine().prepare_bpmn(xml), source_bpmn_xml=xml)
    return _ModelTargets(
        activities=[ModelElement(task.element_id, task.name) for task in template.tasks],
        resources=[ModelElement(resource.id, resource.name) for resource in template.resources],
        bpmn_version_id=model.get("version_id"),
    )


def _preview_response(value: Preview) -> EventLogPreviewResponse:
    return EventLogPreviewResponse(
        format=value.format,
        delimiter=value.delimiter,
        columns=list(value.columns),
        row_count=value.row_count,
        sample_rows=[list(row) for row in value.sample_rows],
        object_types=[
            ObjectTypeChoice(name=name, objects=objects, events=events) for name, (objects, events) in value.object_types.items()
        ],
    )
