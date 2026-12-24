"""L'import di un event log su un processo, dall'upload ai KPI.

Tiene insieme lettura del file (``readers``), analisi (``analysis``),
persistenza (``storage``) e il BPMN corrente del processo. Le route lo
chiamano e traducono le eccezioni in codici HTTP; qui non c'e' HTTP.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any
from datetime import date

from backend.eventlog import questions, storage, workbench
from backend.eventlog.alignment import CaseCorrections
from backend.eventlog.analysis import Preview
from backend.eventlog.bpmn_match import ModelElement
from backend.eventlog.conformance import ConformanceModelError
from backend.eventlog.habits import Habits
from backend.eventlog.mapping import ColumnMapping, check_columns
from backend.eventlog.readers import EventLogFileError
from backend.schemas.eventlog import (
    EventLogDiagnosticsResponse,
    EventLogTimingsResponse,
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
    EventLogDocumentsResponse,
    EventLogPreviewResponse,
    EventLogResponse,
    MeasuredParameterResponse,
    MeasuredParametersResponse,
    QualityReportResponse,
    ResourceMatchReportResponse,
    UnusedPathResponse,
    UploadedEventLogResponse,
)
from backend.simulation.engine import get_engine
from backend.simulation.parameter_proposals import week_windows
from backend.simulation.scenario_builder import describe_scenario_template
from backend.workspace_database import get_bpmn_model, get_process
from backend.workspace_database.storage_quota import ensure_storage_room

_MB = 1024 * 1024
#: Un anno di ordini di una multinazionale (1,6 milioni di righe) sono 120 MB.
MAX_EVENT_LOG_BYTES = 200 * _MB
#: L'XML si legge tutto insieme e in memoria pesa molte volte il file.
MAX_XES_BYTES = 25 * _MB
EVENT_LOG_TOO_LARGE = f"Il file supera il limite di {MAX_EVENT_LOG_BYTES // _MB} MB per i log."
_XES_HAS_NO_DELIMITER = "Un file XES non ha separatore."
SUPPORTED_SUFFIXES = (".csv", ".tsv", ".txt", ".xes")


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
    process_id: str, filename: str, payload: bytes, delimiter: str | None = None
) -> UploadedEventLogResponse | None:
    """Legge il file, lo conserva sul processo e ne restituisce l'anteprima.

    ``None`` se il processo non esiste nel tenant.

    Raises:
        EventLogTooLarge: oltre il limite dei file caricati.
        EventLogFileError: il file non si legge come event log.
        StorageQuotaExceeded: lo spazio dell'account e' finito.
    """
    if len(payload) > MAX_EVENT_LOG_BYTES:
        raise EventLogTooLarge(EVENT_LOG_TOO_LARGE)
    if filename.lower().endswith(".xes") and len(payload) > MAX_XES_BYTES:
        raise EventLogTooLarge(
            f"Un file XES può arrivare a {MAX_XES_BYTES // _MB} MB: esporta lo stesso log in CSV, fino a {MAX_EVENT_LOG_BYTES // _MB} MB."
        )
    if not filename.lower().endswith(SUPPORTED_SUFFIXES):
        raise EventLogFileError("Formato non supportato: servono CSV o XES.")
    if delimiter is not None and filename.lower().endswith(".xes"):
        raise EventLogFileError(_XES_HAS_NO_DELIMITER)
    content_hash = hashlib.sha256(payload).hexdigest()
    ensure_storage_room(len(payload), content_hash=content_hash, log_of_process=process_id)
    file = workbench.LogFile(filename, content_hash, len(payload), delimiter, load=lambda: payload)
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
    ))
    if stored is None:
        return None
    log, created = stored
    return UploadedEventLogResponse(**log.model_dump(), created=created, preview=_preview_response(first))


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
            "not_mapped", f"Il log «{log.name}» non è ancora mappato: completa il mapping nel wizard."
        )
    process = get_process(log.process_id)
    model = get_bpmn_model(process["bpmn_model_id"]) if process else None
    xml = (model or {}).get("xml") or ""
    if not xml.strip():
        raise ConformanceUnavailable("no_model", "Il processo non ha ancora un BPMN da confrontare con il log.")
    log, file, mapping = mapped_log(event_log_id)
    return _Replayable(log, file, mapping, analysis, xml, (model or {}).get("version_id"))


class _Recent[T]:
    """Le ultime risposte costose. La chiave dice tutto cio' da cui dipendono: se cambia, si rifanno."""

    def __init__(self, kept: int) -> None:
        self._kept = kept
        self._found: OrderedDict[tuple[str, ...], T] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple[str, ...], make: Callable[[], T]) -> T:
        with self._lock:
            if key in self._found:
                self._found.move_to_end(key)
                return self._found[key]
        # Fuori dal lucchetto: due richieste insieme rifanno il conto, ma nessuna aspetta quella di un altro.
        made = make()
        with self._lock:
            self._found[key] = made
            while len(self._found) > self._kept:
                self._found.popitem(last=False)
        return made


def _depends_on(log: EventLogResponse, analysis: EventLogAnalysisResponse, bpmn_xml: str) -> tuple[str, ...]:
    """Il log, i suoi abbinamenti e il disegno: cio' da cui dipende un confronto."""
    return (
        log.id, log.mapped_at or "", log.mapping.model_dump_json() if log.mapping else "",
        analysis.activities.model_dump_json(), hashlib.sha256(bpmn_xml.encode()).hexdigest(),
    )


#: Impararle rilegge un secondo file.
_learned: _Recent[Habits] = _Recent(8)
#: Le correzioni di tutti i casi: l'elenco si legge una pagina alla volta.
_corrected: _Recent[CaseCorrections] = _Recent(8)


def _source_of_drawing(process_id: str) -> tuple[EventLogResponse, EventLogAnalysisResponse] | None:
    """Il log da cui e' stato ricavato il disegno del processo, se viene da un log."""
    source = next((log for log in storage.list_event_logs(process_id) or [] if log.origin and log.mapped_at), None)
    analysis = storage.get_analysis(source.id) if source else None
    return (source, analysis) if source and analysis else None


def _habits(source: EventLogResponse, analysis: EventLogAnalysisResponse, bpmn_xml: str) -> Habits:
    """Le abitudini del log da cui e' stato ricavato il disegno."""
    def learn() -> Habits:
        _, file, mapping = mapped_log(source.id)
        return workbench.run(
            file, mapping, questions.learn_habits,
            bpmn_xml=get_engine().prepare_bpmn(bpmn_xml), matches={m.activity: m.element_id for m in analysis.activities.matches},
        )

    return _learned.get(_depends_on(source, analysis, bpmn_xml), learn)


def _replay[T](replay: _Replayable, question: Callable[..., T], **choices: Any) -> T:
    try:
        # Gli element_id dell'abbinamento vengono dal BPMN normalizzato per il
        # motore (``_model_targets``): si riproduce lo stesso.
        return workbench.run(
            replay.file, replay.mapping, question,
            bpmn_xml=get_engine().prepare_bpmn(replay.bpmn_xml),
            matches={m.activity: m.element_id for m in replay.analysis.activities.matches},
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
    key = _depends_on(replay.log, replay.analysis, replay.bpmn_xml)
    if source:
        key += _depends_on(*source, replay.bpmn_xml)
    found = _corrected.get(key, lambda: _replay(
        replay, questions.count_corrections, usual=_habits(*source, replay.bpmn_xml) if source else None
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
    result = _replay(replay, questions.replay)
    log, analysis = replay.log, replay.analysis

    # Un BPMN cambiato dopo l'abbinamento si legge dalle due versioni nella risposta.
    names = {m.element_id: m.name for m in analysis.activities.unobserved_elements}
    names.update({d.element_id: d.name for d in result.deviations})
    return EventLogConformanceResponse(
        event_log=log,
        bpmn_version_id=replay.bpmn_version_id,
        mapping_bpmn_version_id=analysis.activities.bpmn_version_id,
        fitness=result.fitness,
        precision=ConformancePrecisionResponse(
            value=result.precision.value,
            allowed=result.precision.allowed,
            unused=result.precision.unused,
            unused_paths=[
                UnusedPathResponse(after=path.after, element_id=path.element_id, name=path.name, cases=path.cases)
                for path in result.precision.unused_paths[:CONFORMANCE_UNUSED_PATHS_IN_RESPONSE]
            ],
        ) if result.precision else None,
        cases=result.cases,
        fitting_cases=result.fitting_cases,
        fitting_share=result.fitting_share,
        deviations=[
            ConformanceDeviationResponse(
                element_id=d.element_id,
                name=d.name,
                executed_out_of_order=d.executed_out_of_order,
                left_waiting=d.left_waiting,
                cases_affected=d.cases_affected,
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
            for element in result.unobserved_elements
        ],
        excluded_variants=result.excluded_variants,
        excluded_cases=result.excluded_cases,
        warnings=[ConformanceWarningResponse(code=w.code, params=dict(w.params)) for w in result.warnings],
    )


#: Il replay di un log grande dura secondi e il risultato cambia solo con il log o il disegno.
_measured: OrderedDict[tuple[str, str, str], list[MeasuredParameterResponse]] = OrderedDict()
_MEASURED_KEPT = 64


def measured_parameters(process_id: str) -> MeasuredParametersResponse | None:
    """I valori della simulazione misurati sull'ultimo log analizzato del processo.

    ``None`` se il processo non esiste nel tenant. Senza log o senza disegno la risposta e' vuota.
    """
    logs = storage.list_event_logs(process_id)
    if logs is None:
        return None
    # Un file ancora in analisi non ha un esito: vale il precedente.
    mapped = [log for log in logs if log.status == "mapped" and log.mapped_at]
    process = get_process(process_id)
    model = get_bpmn_model(process["bpmn_model_id"]) if process else None
    xml = (model or {}).get("xml") or ""
    if not mapped or not xml.strip():
        return MeasuredParametersResponse()
    log, file, mapping = mapped_log(max(mapped, key=lambda item: item.mapped_at or "").id)
    analysis = storage.get_analysis(log.id)
    if analysis is None:
        return MeasuredParametersResponse()

    key = (log.id, str(log.mapped_at), hashlib.sha256(xml.encode()).hexdigest())
    if key in _measured:
        _measured.move_to_end(key)
        return MeasuredParametersResponse(event_log=log, parameters=_measured[key])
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
    parameters = [
        MeasuredParameterResponse(
            kind=item.kind, target_id=item.target_id, parent_id=item.parent_id, value=round(item.value, 2),
            observations=item.observations, reasons=list(item.reasons),
        )
        for item in found
        if item.kind != "branch" or (item.parent_id, item.target_id) in decisions
    ]
    _measured[key] = parameters
    while len(_measured) > _MEASURED_KEPT:
        _measured.popitem(last=False)
    return MeasuredParametersResponse(event_log=log, parameters=parameters)


def check_request(log: EventLogResponse, request: ApplyEventLogMappingRequest) -> None:
    """Gli errori della richiesta che si vedono senza leggere il file.

    Raises:
        TemplateNotFound, MappingError, EventLogFileError: come ``apply_mapping``.
    """
    mapping = _requested_mapping(request)
    if request.delimiter is not None and log.format == "xes":
        raise EventLogFileError(_XES_HAS_NO_DELIMITER)
    # Con un altro separatore le colonne sono altre: lo dira' la lettura.
    if request.delimiter in (None, log.delimiter):
        check_columns(mapping, log.columns)


def _requested_mapping(request: ApplyEventLogMappingRequest) -> ColumnMapping:
    if request.template_id is None:
        assert request.mapping is not None  # garantito dal validatore della richiesta
        return request.mapping
    template = storage.get_template(request.template_id)
    if template is None:
        raise TemplateNotFound(request.template_id)
    return template.mapping


def mapped_log(event_log_id: str) -> tuple[EventLogResponse, workbench.LogFile, ColumnMapping]:
    """Il log con il suo file e il mapping salvato."""
    log, file = _file(event_log_id, None)
    if log.mapping is None:
        raise ValueError(f"Il log «{log.name}» non è ancora mappato: completa il mapping nel wizard.")
    return log, file, log.mapping


def _file(event_log_id: str, delimiter: str | None) -> tuple[EventLogResponse, workbench.LogFile]:
    found = storage.event_log_file(event_log_id)
    if found is None:
        raise EventLogNotFound(event_log_id)
    log, file = found
    if delimiter is None:
        return log, file
    if log.format == "xes":
        raise EventLogFileError(_XES_HAS_NO_DELIMITER)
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
    )
