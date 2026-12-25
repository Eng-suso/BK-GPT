"""I gruppi e i cicli di vita di un log che diventano processi: il disegno, il file con le sole righe del gruppo, l'abbinamento.

Il processo creato e' un processo come gli altri: il consulente corregge il disegno nel
canvas, e aderenza, regole, confronti e simulazione funzionano sul suo log.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import PurePath

from backend.eventlog import jobs, lifecycles, limits, linked_tables, questions, storage, workbench
from backend.eventlog.comparisons import GROUP_JOINER
from backend.eventlog.drawing import draw
from backend.eventlog.ocel_reading import SUFFIXES
from backend.eventlog.service import EventLogNotFound, clean_filename, mapped_log
from backend.eventlog.split import Detail, Part
from backend.eventlog.mapping import ColumnMapping
from backend.schemas.eventlog import (
    ApplyEventLogMappingRequest,
    ComparisonEndingResponse,
    DrawnProcessRef,
    DrawnProcessResponse,
    DrawProcessRequest,
    EventLogLifecyclesResponse,
    EventLogOrigin,
    EventLogResponse,
    EventLogSplitResponse,
    LifecycleActivityResponse,
    LifecycleDrawingResponse,
    LifecycleResponse,
    LifecycleStepResponse,
    SplitColumnResponse,
    SplitGroupResponse,
)
from backend.services.thread_lock import get_thread_lock
from backend.workspace_database import create_process, delete_process, get_process, tenant_id, update_bpmn_model
from backend.workspace_database.storage_quota import ensure_storage_room

logger = logging.getLogger(__name__)

#: Origine della versione BPMN: il disegno non l'ha fatto ne' una persona ne' un agente.
BPMN_SOURCE = "event_log"
#: Quanto si aspetta chi chiede lo stesso processo mentre un altro lo sta creando.
TURN_SECONDS = 120.0


def groups(event_log_id: str, *, column: str | None, also: Sequence[str] = (), detail: Detail) -> EventLogSplitResponse:
    """I gruppi di casi del log, con i passi che starebbero nel disegno di ognuno.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        UnknownChoice: la colonna non divide i casi in gruppi.
        ValueError: il log non e' mappato o non ha eventi validi.
    """
    log, file, mapping = mapped_log(event_log_id)
    found = workbench.run(file, mapping, questions.split_groups, column=column, also=tuple(also), detail=detail)
    drawn = storage.processes_drawn_from(event_log_id)
    return EventLogSplitResponse(
        columns=[SplitColumnResponse(name=name, groups=count) for name, count in found.columns],
        column=_label(column, also),
        detail=detail,
        groups=[
            SplitGroupResponse(
                value=group.value,
                cases=group.cases,
                events=group.events,
                steps=list(group.sketch.steps),
                left_out=[ComparisonEndingResponse(**asdict(step)) for step in group.sketch.left_out],
                processes=[
                    DrawnProcessRef(id=process_id, name=name)
                    for process_id, name in drawn.get(_origin(log, mapping, _label(column, also), group.value), [])
                ],
            )
            for group in found.groups
        ],
        other_groups=found.other_groups,
        ungrouped_cases=found.ungrouped_cases,
    )


def object_lifecycles(event_log_id: str) -> EventLogLifecyclesResponse:
    """Il ciclo di vita di ogni tipo di oggetto del log, e le attivita' che ne riguardano piu' d'uno.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        ValueError: il log non e' mappato.
    """
    log, file, mapping = mapped_log(event_log_id)
    found = workbench.run(file, mapping, lifecycles.lifecycles)
    drawn = storage.processes_drawn_from(event_log_id)
    return EventLogLifecyclesResponse(
        types=[
            LifecycleResponse(**asdict(one), processes=[
                DrawnProcessRef(id=process_id, name=name)
                for process_id, name in drawn.get(_lifecycle_origin(log, mapping, one.name), [])
            ])
            for one in found.types
        ],
        activities=[LifecycleActivityResponse.model_validate(one) for one in found.activities],
    )


def lifecycle_drawing(event_log_id: str, *, object_type: str, detail: Detail) -> LifecycleDrawingResponse:
    """Il disegno del ciclo di vita di un tipo di oggetto, senza creare niente.

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        UnknownObjectType: il log non ha oggetti di quel tipo.
        ValueError: il log non e' mappato, o nessun evento riguarda quegli oggetti.
    """
    _log, file, mapping = mapped_log(event_log_id)
    found = workbench.run(file, mapping, lifecycles.draw_lifecycle, object_type=object_type, detail=detail)
    return LifecycleDrawingResponse(
        object_type=object_type,
        detail=detail,
        objects=found.objects,
        bpmn_xml=found.drawing.xml,
        steps=[
            LifecycleStepResponse(activity=step.activity, element_id=found.drawing.elements.get(step.activity), objects=step.cases)
            for step in (*found.steps, *found.left_out)
        ],
    )


@contextmanager
def _one_at_a_time(origin: EventLogOrigin) -> Iterator[None]:
    """Un turno per gruppo di casi, fra tutti i server: chi arriva secondo trova il processo gia' fatto."""
    turn = get_thread_lock(f"event-log-process:{tenant_id()}:{origin.model_dump_json()}")
    if not turn.acquire(TURN_SECONDS):
        raise storage.JobRunning("Il processo di questo gruppo è già in creazione: aspetta che finisca.")
    try:
        yield
    finally:
        turn.release()


def create(event_log_id: str, request: DrawProcessRequest) -> DrawnProcessResponse:
    """Il processo di un gruppo di casi. Ripetere la richiesta, anche nello stesso momento, ritrova lo stesso.

    Raises:
        Le stesse di ``_create``.
        JobRunning: un'altra richiesta lo sta ancora creando.
    """
    log, _file, mapping = mapped_log(event_log_id)
    if request.object_type is not None:
        origin = _lifecycle_origin(log, mapping, request.object_type)
    else:
        origin = _origin(log, mapping, _label(request.column, request.also), request.value)
    with _one_at_a_time(origin):
        return _already_drawn(event_log_id, origin) or _create(event_log_id, request, origin)


def _create(event_log_id: str, request: DrawProcessRequest, origin: EventLogOrigin) -> DrawnProcessResponse:
    """Crea nello stesso progetto il processo di un gruppo, con il disegno ricavato dai suoi casi.

    Se il file del gruppo e' grande la sua analisi continua in sottofondo (``EventLogResponse.job``).

    Raises:
        EventLogNotFound: il log non esiste nel tenant.
        UnknownChoice, UnknownObjectType: la colonna, il valore o il tipo di oggetto non ci sono.
        ValueError: il log non e' mappato, o il processo non si puo' creare.
        StorageQuotaExceeded: lo spazio dell'account e' finito.
    """
    log, file, mapping = mapped_log(event_log_id)
    source = get_process(log.process_id)
    if source is None:
        raise EventLogNotFound(event_log_id)
    part, mapping = _cut(file, mapping, request)
    new_name = _file_name(log, request.object_type or request.value, part.format)
    if part.payload.byte_size > limits.current().of(new_name):
        # In OCEL gli stessi dati pesano molto piu' che in tabella: oltre il limite il log non si aprirebbe.
        raise ValueError("I dati di questo gruppo superano il limite per i log: dividere il log per una colonna con gruppi più piccoli.")
    drawing = draw(part.sketch.block, name=request.name)
    # Sulla mappa sta dove sta il processo da cui viene.
    process = create_process(
        source["project_id"], request.name,
        process_area=source["process_area"], macro_processes=source["macro_processes"],
    )
    try:
        update_bpmn_model(process["bpmn_model_id"], drawing.xml, "Disegno ricavato dai dati", BPMN_SOURCE)
        content_hash = part.payload.content_hash
        ensure_storage_room(len(part.payload.data), content_hash=content_hash, log_of_process=process["id"])
        stored = storage.store_event_log(storage.NewEventLog(
            process_id=process["id"],
            name=new_name,
            format=part.format,
            delimiter=part.delimiter,
            content_hash=content_hash,
            payload=part.payload,
            columns=tuple(log.columns),
            row_count=part.rows,
            origin=origin,
        ))
        if stored is None:
            raise EventLogNotFound(event_log_id)
        new_log, _ = stored
        workbench.written(workbench.LogFile(new_log.name, content_hash, part.payload.byte_size, part.delimiter, load=lambda: part.payload))
        # Periodo e casi tagliati sono gia' stati scelti: rifarli sul gruppo ne toglierebbe altri.
        applied = jobs.apply_mapping(new_log.id, ApplyEventLogMappingRequest(
            mapping=mapping.model_copy(update={"period": None, "drop_cut_cases": False}),
            activity_matches={
                **dict.fromkeys((step.activity for step in part.sketch.left_out), None), **drawing.elements,
            },
        ))
    except BaseException:
        # Un processo a meta' resterebbe nel progetto senza che nessuno lo abbia voluto.
        _undo(process["id"])
        raise
    return DrawnProcessResponse(
        process=DrawnProcessRef(id=process["id"], name=process["name"]),
        event_log=applied if isinstance(applied, EventLogResponse) else applied.event_log,
    )


def _cut(file: workbench.LogFile, mapping: ColumnMapping, request: DrawProcessRequest) -> tuple[Part, ColumnMapping]:
    """Le righe chieste e il mapping con cui si leggono: un ciclo di vita ha come caso il suo tipo di oggetto."""
    if request.object_type is not None:
        return workbench.run(file, mapping, lifecycles.cut_lifecycle, object_type=request.object_type, detail=request.detail)
    return workbench.run(
        file, mapping, questions.cut_out, column=request.column, also=tuple(request.also), value=request.value, detail=request.detail
    ), mapping


def _already_drawn(event_log_id: str, origin: EventLogOrigin) -> DrawnProcessResponse | None:
    for process_id, name in storage.processes_drawn_from(event_log_id).get(origin, []):
        for log in storage.list_event_logs(process_id) or []:
            if log.origin == origin:
                return DrawnProcessResponse(process=DrawnProcessRef(id=process_id, name=name), event_log=log)
    return None


def _undo(process_id: str) -> None:
    try:
        delete_process(process_id)
    except Exception:  # noqa: BLE001 - conta l'errore di prima, che sta gia' salendo
        logger.warning("processo %s creato a meta' e non tolto", process_id, exc_info=True)


def _label(column: str | None, also: Sequence[str]) -> str | None:
    """Le colonne scelte come le legge il consulente, unite come i loro valori."""
    return None if column is None else GROUP_JOINER.join(dict.fromkeys((column, *also)))


def _origin(log: EventLogResponse, mapping: ColumnMapping, column: str | None, value: str | None) -> EventLogOrigin:
    if column is None:
        return _lifecycle_origin(log, mapping, mapping.case_type())
    return EventLogOrigin(event_log_id=log.id, column=column, value=value)


def _lifecycle_origin(log: EventLogResponse, mapping: ColumnMapping, object_type: str) -> EventLogOrigin:
    """Il ciclo di vita del caso e' il disegno di tutti i casi: chi lo chiede in un modo o nell'altro ritrova lo stesso processo.

    Con piu' tipi di oggetto si scrive sempre quale: il caso puo' cambiare, e il processo resterebbe attribuito a quello nuovo.
    """
    several = bool(mapping.objects) or log.format in (*SUFFIXES.values(), linked_tables.FORMAT)
    return EventLogOrigin(event_log_id=log.id, column=None, value=None, object_type=object_type if several else None)


def _file_name(log: EventLogResponse, value: str | None, format: str) -> str:
    stem = PurePath(log.name).stem
    part = value.replace("/", "-").replace("\\", "-") if value else None
    return clean_filename(f"{(f'{stem} - {part}' if part else stem)[:200]}.{'csv' if format == 'csv' else 'json'}")
