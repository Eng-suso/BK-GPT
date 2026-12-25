"""Persistenza degli event log importati e dei template di mapping.

Ogni lettura e scrittura passa dal tenant corrente: un log o un template di un
altro tenant non esiste (``None``), come per il resto del workspace.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy import delete, func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.compact import Compact, Content
from backend.eventlog.workbench import INLINE_BYTES, LogFile
from backend.schemas.eventlog import (
    ActivityMatchReportResponse,
    EventLogAnalysisResponse,
    EventLogJobResponse,
    EventLogOrigin,
    EventLogResponse,
    EventLogTemplateRef,
    EventLogTemplateResponse,
    ObjectTypeResponse,
    QualityReportResponse,
    ResourceMatchReportResponse,
)
from backend.workspace_database import now_iso, tenant_id, tenant_row
from backend.workspace_storage import (
    WorkspaceEventLog,
    WorkspaceEventLogLink,
    WorkspaceEventLogObjectType,
    WorkspaceEventLogPayload,
    WorkspaceEventLogTemplate,
    WorkspaceProcess,
    WorkspaceProject,
    workspace_connection,
)


_RUNNING = "Il log «{name}» è già in analisi: aspetta che finisca."


class JobReplaced(RuntimeError):
    """L'analisi finita non e' piu' quella che il log aspetta: il suo risultato non si scrive."""


class JobRunning(ValueError):
    """Il log ha gia' un'analisi in corso."""


class MappingChanged(ValueError):
    """Chi salva e' partito da un mapping che nel frattempo un collega ha cambiato."""

    def __init__(self) -> None:
        super().__init__("Un collega, o un'altra finestra, ha cambiato le colonne di questo log: ricaricalo prima di salvare.")


#: `WorkspaceEventLogPayload.compression` di un file di `compact.compacted`.
_ZSTD = "zstd"


@dataclass(frozen=True, slots=True)
class Seen:
    """Quando era stato salvato il mapping che il consulente aveva davanti; ``None`` = il log non era ancora mappato."""

    mapped_at: str | None

    def check(self, row: WorkspaceEventLog) -> None:
        if row.mapped_at != self.mapped_at:
            raise MappingChanged


@dataclass(frozen=True, slots=True)
class NewEventLog:
    process_id: str
    name: str
    format: str
    delimiter: str | None
    content_hash: str
    payload: Compact
    columns: tuple[str, ...]
    row_count: int
    # True se il separatore l'ha indicato il consulente, non il riconoscimento.
    delimiter_chosen: bool = False
    sheet: str | None = None
    origin: EventLogOrigin | None = None


@dataclass(frozen=True, slots=True)
class AnalysisRecord:
    delimiter: str | None
    mapping: ColumnMapping
    template_id: int | None
    activity_matches: dict[str, str | None] | None
    resource_matches: dict[str, str | None] | None
    bpmn_version_id: int | None
    quality: QualityReportResponse
    activities: ActivityMatchReportResponse
    resources: ResourceMatchReportResponse
    summary: dict[str, Any] | None
    objects: list[ObjectTypeResponse] = field(default_factory=list)
    #: Assente = chi scrive non parte da una schermata, e non c'e' niente da confrontare.
    seen: Seen | None = None


def store_event_log(upload: NewEventLog) -> tuple[EventLogResponse, bool] | None:
    """Registra il file sul processo. Lo stesso file gia' caricato ritrova la sua riga.

    Ritorna ``(log, creato)``, o ``None`` se il processo non e' del tenant. Un
    file ricaricato indicando un separatore diverso lo aggiorna, e il mapping
    applicato con il separatore vecchio non vale piu': il log torna ``uploaded``.
    Ricaricato senza indicarlo, resta il separatore gia' in uso.
    """
    try:
        with workspace_connection() as session:
            if tenant_row(session, WorkspaceProcess, upload.process_id) is None:
                return None
            existing = _by_hash(session, upload.process_id, upload.content_hash)
            if existing is not None:
                if upload.delimiter_chosen and existing.delimiter != upload.delimiter:
                    existing.delimiter = upload.delimiter
                    existing.columns_json = json.dumps(list(upload.columns))
                    existing.row_count = upload.row_count
                    _clear_analysis(existing)
                    _forget_objects(session, existing)
                return _log_response(session, existing), False
            row = WorkspaceEventLog(
                id=f"elog_{uuid.uuid4().hex}",
                tenant_id=tenant_id(),
                process_id=upload.process_id,
                name=upload.name,
                format=upload.format,
                delimiter=upload.delimiter,
                content_hash=upload.content_hash,
                sheet=upload.sheet,
                byte_size=upload.payload.byte_size,
                stored_size=len(upload.payload.data),
                row_count=upload.row_count,
                columns_json=json.dumps(list(upload.columns)),
                status="uploaded",
                origin_json=upload.origin.model_dump_json() if upload.origin else None,
                created_at=now_iso(),
            )
            session.add(row)
            session.flush()
            _close_after_use(session, len(upload.payload.data))
            session.add(WorkspaceEventLogPayload(
                event_log_id=row.id, tenant_id=row.tenant_id, payload=upload.payload.data, compression=_ZSTD
            ))
            session.flush()
            return _log_response(session, row), True
    except IntegrityError:
        # Due caricamenti dello stesso file insieme: ha vinto l'altro, e la sua
        # riga e' quella giusta.
        with workspace_connection() as session:
            existing = _by_hash(session, upload.process_id, upload.content_hash)
            if existing is None:
                raise
            return _log_response(session, existing), False


@dataclass(frozen=True, slots=True)
class SharedFile:
    stored_size: int
    content_hash: str


def log_of_same_project(process_id: str, event_log_id: str) -> SharedFile | None:
    with workspace_connection() as session:
        found = _same_project(session, process_id, event_log_id)
        return SharedFile(found.stored_size, found.content_hash) if found is not None else None


def share_event_log(process_id: str, event_log_id: str) -> tuple[EventLogResponse, bool] | None:
    """Lo stesso file su un altro processo del progetto: una riga sua, da mappare con il suo punto di vista.

    Il file si copia dentro Postgres, senza passare da qui: cancellare un log non lo toglie agli altri processi.
    """
    try:
        with workspace_connection() as session:
            source = _same_project(session, process_id, event_log_id)
            if source is None:
                return None
            if (existing := _by_hash(session, process_id, source.content_hash)) is not None:
                return _log_response(session, existing), False
            row = WorkspaceEventLog(
                id=f"elog_{uuid.uuid4().hex}", tenant_id=tenant_id(), process_id=process_id, status="uploaded", created_at=now_iso(),
                **{name: getattr(source, name) for name in ("name", "format", "delimiter", "sheet", "content_hash", "byte_size", "stored_size", "row_count", "columns_json")},
            )
            session.add(row)
            session.flush()
            copied = select(
                literal(row.id), WorkspaceEventLogPayload.tenant_id, WorkspaceEventLogPayload.payload, WorkspaceEventLogPayload.compression
            ).where(
                WorkspaceEventLogPayload.event_log_id == source.id, WorkspaceEventLogPayload.tenant_id == tenant_id())
            added = insert(WorkspaceEventLogPayload).from_select(["event_log_id", "tenant_id", "payload", "compression"], copied)
            if len(session.scalars(added.returning(WorkspaceEventLogPayload.event_log_id)).all()) != 1:
                # Un collega l'ha appena cancellato: un log senza il suo file non si aprirebbe.
                session.rollback()
                return None
            return _log_response(session, row), True
    except IntegrityError:
        # Due colleghi insieme: ha vinto l'altro, e la sua riga e' quella giusta.
        with workspace_connection() as session:
            source = _same_project(session, process_id, event_log_id)
            existing = _by_hash(session, process_id, source.content_hash) if source is not None else None
            if existing is None:
                raise
            return _log_response(session, existing), False


def _same_project(session: Session, process_id: str, event_log_id: str) -> WorkspaceEventLog | None:
    process = tenant_row(session, WorkspaceProcess, process_id)
    log = tenant_row(session, WorkspaceEventLog, event_log_id)
    owner = tenant_row(session, WorkspaceProcess, log.process_id) if log is not None else None
    if process is None or owner is None or owner.project_id != process.project_id:
        return None
    return log


def list_event_logs(process_id: str) -> list[EventLogResponse] | None:
    with workspace_connection() as session:
        if tenant_row(session, WorkspaceProcess, process_id) is None:
            return None
        rows = session.execute(
            select(WorkspaceEventLog)
            .where(WorkspaceEventLog.tenant_id == tenant_id())
            .where(WorkspaceEventLog.process_id == process_id)
            .order_by(WorkspaceEventLog.created_at.desc(), WorkspaceEventLog.id)
        ).scalars().all()
        return [_log_response(session, row) for row in rows]


def list_project_event_logs(project_id: str) -> list[EventLogResponse] | None:
    """I log di tutti i processi attivi di un progetto, i piu' recenti prima; ``None`` se il progetto non esiste nel tenant."""
    with workspace_connection() as session:
        if tenant_row(session, WorkspaceProject, project_id) is None:
            return None
        rows = session.execute(
            select(WorkspaceEventLog)
            .join(WorkspaceProcess, WorkspaceProcess.id == WorkspaceEventLog.process_id)
            .where(WorkspaceEventLog.tenant_id == tenant_id())
            .where(WorkspaceProcess.tenant_id == tenant_id())
            .where(WorkspaceProcess.project_id == project_id)
            .where(WorkspaceProcess.archived_at.is_(None))
            .order_by(WorkspaceEventLog.created_at.desc(), WorkspaceEventLog.id)
        ).scalars().all()
        return [_log_response(session, row) for row in rows]


def logs_in_use(process_ids: Sequence[str]) -> dict[str, tuple[EventLogResponse, LogFile]]:
    """Il log con cui ogni processo sta nella mappa: l'ultimo mappato, o l'ultimo caricato se nessuno lo e'."""
    with workspace_connection() as session:
        rows = session.execute(
            select(WorkspaceEventLog)
            .where(WorkspaceEventLog.tenant_id == tenant_id())
            .where(WorkspaceEventLog.process_id.in_(process_ids))
            .order_by(WorkspaceEventLog.mapped_at.desc().nulls_last(), WorkspaceEventLog.created_at.desc(), WorkspaceEventLog.id)
        ).scalars()
        found: dict[str, tuple[EventLogResponse, LogFile]] = {}
        for row in rows:
            if row.process_id not in found:
                found[row.process_id] = _log_response(session, row), _log_file(row)
        return found


def processes_drawn_from(event_log_id: str) -> dict[EventLogOrigin, list[tuple[str, str]]]:
    """I processi (id, nome) creati dalle parti di un log, i piu' vecchi prima."""
    with workspace_connection() as session:
        rows = session.execute(
            select(WorkspaceEventLog.origin_json, WorkspaceProcess.id, WorkspaceProcess.name)
            .join(WorkspaceProcess, WorkspaceProcess.id == WorkspaceEventLog.process_id)
            .where(WorkspaceEventLog.tenant_id == tenant_id())
            .where(WorkspaceProcess.tenant_id == tenant_id())
            .where(WorkspaceProcess.archived_at.is_(None))
            .where(WorkspaceEventLog.origin_json.is_not(None))
            .order_by(WorkspaceEventLog.created_at, WorkspaceProcess.id)
        ).all()
    drawn: dict[EventLogOrigin, list[tuple[str, str]]] = {}
    for raw, process_id, name in rows:
        origin = EventLogOrigin.model_validate_json(raw)
        if origin.event_log_id == event_log_id:
            drawn.setdefault(origin, []).append((process_id, name))
    return drawn


def get_event_log(event_log_id: str) -> EventLogResponse | None:
    with workspace_connection() as session:
        row = tenant_row(session, WorkspaceEventLog, event_log_id)
        return _log_response(session, row) if row is not None else None


def event_log_file(event_log_id: str) -> tuple[EventLogResponse, LogFile] | None:
    """Il log e il suo file. I byte si leggono solo se servono (``LogFile.load``)."""
    with workspace_connection() as session:
        row = tenant_row(session, WorkspaceEventLog, event_log_id)
        if row is None:
            return None
        return _log_response(session, row), _log_file(row)


def _log_file(row: WorkspaceEventLog) -> LogFile:
    event_log_id = row.id
    return LogFile(
        name=row.name,
        content_hash=row.content_hash,
        byte_size=row.byte_size,
        delimiter=row.delimiter,
        sheet=row.sheet,
        load=lambda: _payload(event_log_id),
    )


def _close_after_use(session: Session, byte_size: int) -> None:
    """La connessione che porta un file grande si chiude alla fine, non torna nel gruppo.

    Il client di Postgres tiene per ogni connessione un buffer grande quanto il dato piu'
    grande passato, e non lo restituisce: misurati 240 MB a connessione con un file da 120.
    """
    if byte_size > INLINE_BYTES:
        session.connection().detach()


def _payload(event_log_id: str) -> Content:
    with workspace_connection() as session:
        # Il tenant si controlla anche qui: i byte non escono senza la loro riga.
        row = tenant_row(session, WorkspaceEventLog, event_log_id)
        if row is not None:
            _close_after_use(session, row.stored_size)
        payload = session.get(WorkspaceEventLogPayload, event_log_id) if row is not None else None
        if payload is None:
            raise RuntimeError(f"event log {event_log_id} senza file")
        assert row is not None
        return Compact(payload.payload, row.byte_size) if payload.compression == _ZSTD else payload.payload


def save_analysis(event_log_id: str, record: AnalysisRecord, *, token: str | None = None) -> EventLogAnalysisResponse | None:
    """Salva l'analisi. Con ``token`` solo se il log e' ancora di quell'analisi in sottofondo.

    Raises:
        JobReplaced: nel frattempo un'altra analisi, o un altro separatore, ha preso il suo posto.
        MappingChanged: il mapping salvato non e' piu' quello da cui e' partito chi scrive.
    """
    with workspace_connection() as session:
        row = _locked(session, event_log_id)
        if row is None:
            return None
        job = _job(row.job_json)
        if token is not None and (job is None or job.token != token):
            raise JobReplaced
        if token is None and job is not None and job.alive:
            raise JobRunning(_RUNNING.format(name=row.name))
        if record.seen is not None:
            record.seen.check(row)
        row.delimiter = record.delimiter
        row.status = "mapped"
        row.mapping_json = record.mapping.model_dump_json()
        row.template_id = record.template_id
        row.activity_matches_json = (
            json.dumps(record.activity_matches) if record.activity_matches is not None else None
        )
        row.resource_matches_json = (
            json.dumps(record.resource_matches) if record.resource_matches is not None else None
        )
        row.bpmn_version_id = record.bpmn_version_id
        row.quality_json = record.quality.model_dump_json()
        row.match_json = record.activities.model_dump_json()
        row.resource_match_json = record.resources.model_dump_json()
        row.summary_json = json.dumps(record.summary) if record.summary is not None else None
        row.mapped_at = now_iso()
        row.job_json = None
        _forget_objects(session, row)
        session.add_all(
            WorkspaceEventLogObjectType(
                event_log_id=row.id, name=one.name, tenant_id=row.tenant_id, position=position,
                columns_json=json.dumps(one.columns), objects=one.objects, events=one.events, left_out=one.left_out,
                copied=one.copied, copies=one.copies, mixed_json=json.dumps(one.mixed_cases),
            )
            for position, one in enumerate(record.objects)
        )
        session.flush()
        return _analysis_response(session, row)


# --------------------------------------------------------------------------- #
# L'analisi in sottofondo
# --------------------------------------------------------------------------- #

#: Un'analisi che non da' notizie da cosi' tanto si e' fermata con il suo processo.
JOB_SILENCE_SECONDS = 60.0
JOB_INTERRUPTED = "L'analisi si è interrotta prima di finire. Riprova."


@dataclass(frozen=True, slots=True)
class Job:
    """Lo stato salvato di un'analisi: ``token`` distingue chi la sta facendo, ``beat`` e' l'ultima notizia."""

    token: str
    status: str
    stage: str
    share: float
    beat: float
    error: str | None = None

    @property
    def alive(self) -> bool:
        return self.status == "running" and time.time() - self.beat < JOB_SILENCE_SECONDS


def start_job(event_log_id: str, token: str, seen: Seen | None = None) -> EventLogResponse | None:
    """Prenota il log per un'analisi. ``None`` se non c'e'; ``JobRunning`` se ne ha gia' una, ``MappingChanged`` se e' cambiato."""
    with workspace_connection() as session:
        row = _locked(session, event_log_id)
        if row is None:
            return None
        job = _job(row.job_json)
        if job is not None and job.alive:
            raise JobRunning(_RUNNING.format(name=row.name))
        if seen is not None:
            seen.check(row)
        row.job_json = json.dumps(asdict(Job(token, "running", "waiting", 0.0, time.time())))
        session.flush()
        return _log_response(session, row)


def update_job(event_log_id: str, job: Job) -> bool:
    """Scrive l'avanzamento o l'errore. False se il log non e' piu' di questa analisi."""
    with workspace_connection() as session:
        row = _locked(session, event_log_id)
        current = _job(row.job_json) if row is not None else None
        if row is None or current is None or current.token != job.token:
            return False
        row.job_json = json.dumps(asdict(job))
        return True


def _locked(session: Session, event_log_id: str) -> WorkspaceEventLog | None:
    row = tenant_row(session, WorkspaceEventLog, event_log_id)
    if row is not None:
        session.refresh(row, with_for_update=True)
    return row


def _job(raw: str | None) -> Job | None:
    return Job(**json.loads(raw)) if raw else None


def _job_response(raw: str | None) -> EventLogJobResponse | None:
    job = _job(raw)
    if job is None:
        return None
    if job.status == "running" and not job.alive:
        return EventLogJobResponse(status="failed", stage=job.stage, share=job.share, error=JOB_INTERRUPTED)
    return EventLogJobResponse(status=job.status, stage=job.stage, share=job.share, error=job.error)


def get_analysis(event_log_id: str) -> EventLogAnalysisResponse | None:
    """L'esito dell'ultimo mapping. ``None`` anche per un log mai mappato: il
    chiamante distingue con ``get_event_log``."""
    with workspace_connection() as session:
        row = tenant_row(session, WorkspaceEventLog, event_log_id)
        if row is None or row.status != "mapped":
            return None
        return _analysis_response(session, row)


def delete_event_log(event_log_id: str) -> bool:
    with workspace_connection() as session:
        row = tenant_row(session, WorkspaceEventLog, event_log_id)
        if row is None:
            return False
        # Con un'istruzione: per `session.delete` il file andrebbe prima letto tutto.
        session.execute(delete(WorkspaceEventLogPayload).where(WorkspaceEventLogPayload.event_log_id == event_log_id))
        session.delete(row)
        return True


# --------------------------------------------------------------------------- #
# Il codice comune fra due log
# --------------------------------------------------------------------------- #

#: Le colonne scelte per due log, nell'ordine dei due; ``None`` = non sono collegati.
LinkChoice = tuple[str, str] | None


def link_choices(event_log_ids: Sequence[str]) -> dict[tuple[str, str], LinkChoice]:
    """Le scelte del consulente sulle coppie di questi log, con i due id in ordine."""
    with workspace_connection() as session:
        rows = session.execute(
            select(WorkspaceEventLogLink)
            .where(WorkspaceEventLogLink.tenant_id == tenant_id())
            .where(WorkspaceEventLogLink.first_log_id.in_(event_log_ids))
            .where(WorkspaceEventLogLink.second_log_id.in_(event_log_ids))
        ).scalars()
        return {
            (row.first_log_id, row.second_log_id):
                (row.first_column, row.second_column) if row.first_column and row.second_column else None
            for row in rows
        }


def save_link_choice(event_log_id: str, other_log_id: str, columns: LinkChoice) -> bool:
    """Salva la scelta per due log; ``False`` se uno dei due non e' del tenant."""
    first, second = sorted((event_log_id, other_log_id))
    if columns is not None and first != event_log_id:
        columns = columns[1], columns[0]
    with workspace_connection() as session:
        if any(tenant_row(session, WorkspaceEventLog, one) is None for one in (first, second)):
            return False
        chosen = {
            "first_column": columns[0] if columns else None,
            "second_column": columns[1] if columns else None,
            "updated_at": now_iso(),
        }
        # Un'istruzione sola: due salvataggi insieme non si scontrano sulla chiave.
        session.execute(
            insert(WorkspaceEventLogLink)
            .values(first_log_id=first, second_log_id=second, tenant_id=tenant_id(), **chosen)
            .on_conflict_do_update(index_elements=["first_log_id", "second_log_id"], set_=chosen)
        )
        return True


def forget_link_choice(event_log_id: str, other_log_id: str) -> None:
    first, second = sorted((event_log_id, other_log_id))
    with workspace_connection() as session:
        session.execute(
            delete(WorkspaceEventLogLink)
            .where(WorkspaceEventLogLink.tenant_id == tenant_id())
            .where(WorkspaceEventLogLink.first_log_id == first)
            .where(WorkspaceEventLogLink.second_log_id == second)
        )


# --------------------------------------------------------------------------- #
# Template di mapping
# --------------------------------------------------------------------------- #


def save_template(
    *, name: str, mapping: ColumnMapping, columns: list[str], template_key: str | None
) -> EventLogTemplateResponse | None:
    """Una versione nuova del template; ``None`` se ``template_key`` non esiste nel tenant."""
    with workspace_connection() as session:
        if template_key is None:
            key, version = f"tmpl_{uuid.uuid4().hex}", 1
        else:
            latest = session.execute(
                select(func.max(WorkspaceEventLogTemplate.version))
                .where(WorkspaceEventLogTemplate.tenant_id == tenant_id())
                .where(WorkspaceEventLogTemplate.template_key == template_key)
            ).scalar_one()
            if latest is None:
                return None
            key, version = template_key, latest + 1
        row = WorkspaceEventLogTemplate(
            tenant_id=tenant_id(),
            template_key=key,
            version=version,
            name=name,
            mapping_json=mapping.model_dump_json(),
            columns_json=json.dumps(columns),
            created_at=now_iso(),
        )
        session.add(row)
        session.flush()
        return _template_response(row)


def list_templates() -> list[EventLogTemplateResponse]:
    """L'ultima versione di ogni template del tenant, per nome."""
    with workspace_connection() as session:
        latest = (
            select(
                WorkspaceEventLogTemplate.template_key,
                func.max(WorkspaceEventLogTemplate.version).label("version"),
            )
            .where(WorkspaceEventLogTemplate.tenant_id == tenant_id())
            .group_by(WorkspaceEventLogTemplate.template_key)
            .subquery()
        )
        rows = session.execute(
            select(WorkspaceEventLogTemplate)
            .join(
                latest,
                (WorkspaceEventLogTemplate.template_key == latest.c.template_key)
                & (WorkspaceEventLogTemplate.version == latest.c.version),
            )
            .where(WorkspaceEventLogTemplate.tenant_id == tenant_id())
            .order_by(WorkspaceEventLogTemplate.name, WorkspaceEventLogTemplate.template_key)
        ).scalars().all()
        return [_template_response(row) for row in rows]


def template_versions(template_key: str) -> list[EventLogTemplateResponse]:
    with workspace_connection() as session:
        rows = session.execute(
            select(WorkspaceEventLogTemplate)
            .where(WorkspaceEventLogTemplate.tenant_id == tenant_id())
            .where(WorkspaceEventLogTemplate.template_key == template_key)
            .order_by(WorkspaceEventLogTemplate.version.desc())
        ).scalars().all()
        return [_template_response(row) for row in rows]


def get_template(template_id: int) -> EventLogTemplateResponse | None:
    with workspace_connection() as session:
        row = session.get(WorkspaceEventLogTemplate, template_id)
        if row is None or row.tenant_id != tenant_id():
            return None
        return _template_response(row)


# --------------------------------------------------------------------------- #
# Righe -> risposte
# --------------------------------------------------------------------------- #


def _by_hash(session: Session, process_id: str, content_hash: str) -> WorkspaceEventLog | None:
    return session.execute(
        select(WorkspaceEventLog)
        .where(WorkspaceEventLog.tenant_id == tenant_id())
        .where(WorkspaceEventLog.process_id == process_id)
        .where(WorkspaceEventLog.content_hash == content_hash)
    ).scalars().first()


def _clear_analysis(row: WorkspaceEventLog) -> None:
    row.status = "uploaded"
    row.mapping_json = None
    row.template_id = None
    row.activity_matches_json = None
    row.resource_matches_json = None
    row.bpmn_version_id = None
    row.quality_json = None
    row.summary_json = None
    row.match_json = None
    row.resource_match_json = None
    row.mapped_at = None
    row.job_json = None


def _forget_objects(session: Session, row: WorkspaceEventLog) -> None:
    session.execute(delete(WorkspaceEventLogObjectType).where(WorkspaceEventLogObjectType.event_log_id == row.id))


def _objects_of(session: Session, row: WorkspaceEventLog) -> list[ObjectTypeResponse]:
    saved = session.scalars(
        select(WorkspaceEventLogObjectType)
        .where(WorkspaceEventLogObjectType.tenant_id == tenant_id())
        .where(WorkspaceEventLogObjectType.event_log_id == row.id)
        .order_by(WorkspaceEventLogObjectType.position)
    )
    return [
        ObjectTypeResponse(
            name=one.name, is_case=one.position == 0, columns=json.loads(one.columns_json), objects=one.objects,
            events=one.events, left_out=one.left_out, copied=one.copied, copies=one.copies, mixed_cases=json.loads(one.mixed_json),
        )
        for one in saved
    ]


def _mapping(written: str) -> ColumnMapping:
    """Il mapping con cui il log e' stato analizzato: prima di ``nobody`` ogni valore contava come una persona."""
    return ColumnMapping.model_validate({"nobody": (), **json.loads(written)})


def _log_response(session: Session, row: WorkspaceEventLog) -> EventLogResponse:
    template = session.get(WorkspaceEventLogTemplate, row.template_id) if row.template_id else None
    return EventLogResponse(
        id=row.id,
        process_id=row.process_id,
        name=row.name,
        format=row.format,
        delimiter=row.delimiter,
        content_hash=row.content_hash,
        byte_size=row.byte_size,
        stored_size=row.stored_size,
        sheet=row.sheet,
        row_count=row.row_count,
        columns=json.loads(row.columns_json),
        status=row.status,
        mapping=_mapping(row.mapping_json) if row.mapping_json else None,
        template=EventLogTemplateRef(
            id=template.id, template_key=template.template_key, version=template.version, name=template.name
        ) if template is not None else None,
        created_at=row.created_at,
        mapped_at=row.mapped_at,
        job=_job_response(row.job_json),
        origin=EventLogOrigin.model_validate_json(row.origin_json) if row.origin_json else None,
    )


def _analysis_response(session: Session, row: WorkspaceEventLog) -> EventLogAnalysisResponse:
    if row.quality_json is None or row.match_json is None or row.resource_match_json is None:
        raise RuntimeError(f"event log {row.id} mappato senza esito")
    return EventLogAnalysisResponse(
        event_log=_log_response(session, row),
        quality=QualityReportResponse.model_validate_json(row.quality_json),
        activities=ActivityMatchReportResponse.model_validate_json(row.match_json),
        resources=ResourceMatchReportResponse.model_validate_json(row.resource_match_json),
        summary=json.loads(row.summary_json) if row.summary_json else None,
        objects=_objects_of(session, row),
    )


def _template_response(row: WorkspaceEventLogTemplate) -> EventLogTemplateResponse:
    return EventLogTemplateResponse(
        id=row.id,
        template_key=row.template_key,
        version=row.version,
        name=row.name,
        mapping=ColumnMapping.model_validate_json(row.mapping_json),
        columns=json.loads(row.columns_json),
        created_at=row.created_at,
    )
