"""L'analisi in sottofondo dei file grandi, con l'avanzamento salvato sul log.

La richiesta torna subito; chi guarda la schermata legge ``EventLogResponse.job``. Lo
stato sta nel database, non in memoria: si vede anche cambiando pagina o server. Se il
server si spegne a meta' le notizie smettono di arrivare, e dopo
``storage.JOB_SILENCE_SECONDS`` il log dice che l'analisi si e' interrotta.
"""

from __future__ import annotations

import contextvars
import logging
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor

from backend.eventlog import service, storage, workbench
from backend.eventlog.readers import EventLogFileError
from backend.schemas.eventlog import ApplyEventLogMappingRequest, EventLogAnalysisResponse, EventLogResponse
from backend.workspace_services.evidence.confined import ReaderInterrupted

logger = logging.getLogger(__name__)

_BEAT_SECONDS = 1.0
_FAILED = "L'analisi non è riuscita per un errore del server. Riprova."
# Il calcolo grande e' uno alla volta (``workbench``): gli altri aspettano il loro turno qui.
_watchers = ThreadPoolExecutor(max_workers=8, thread_name_prefix="event-log-analysis")


def apply_mapping(
    event_log_id: str, request: ApplyEventLogMappingRequest
) -> EventLogAnalysisResponse | EventLogResponse:
    """Il mapping applicato, oppure - se il file e' grande - il log con la sua analisi avviata.

    Raises:
        JobRunning: il log ha gia' un'analisi in corso.
        MappingChanged: un collega ha salvato un altro mapping nel frattempo.
        Le stesse di ``service.apply_mapping``; un errore che si scopre solo leggendo
        un file grande si trova invece in ``EventLogResponse.job``.
    """
    log = storage.get_event_log(event_log_id)
    if log is None:
        raise service.EventLogNotFound(event_log_id)
    if not workbench.is_large(log.name, log.byte_size):
        return service.apply_mapping(event_log_id, request)
    service.check_request(log, request)
    token = uuid.uuid4().hex
    started = storage.start_job(event_log_id, token, service.seen_mapping(request))
    if started is None:
        raise service.EventLogNotFound(event_log_id)
    # Il contesto della richiesta (tenant e consulente) vale anche nel thread.
    _watchers.submit(contextvars.copy_context().run, _follow, event_log_id, request, token)
    return started


def _follow(event_log_id: str, request: ApplyEventLogMappingRequest, token: str) -> None:
    number = workbench.ticket()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="event-log-work") as worker:
        work: Future = worker.submit(
            contextvars.copy_context().run, lambda: service.apply_mapping(event_log_id, request, follow=number, token=token)
        )
        while not work.done():
            at = workbench.progress(number)
            _tell(event_log_id, storage.Job(token, "running", at.stage, at.share, time.time()))
            _wait(work)
    error = _reason(work.exception(), event_log_id)
    if error is not None:
        _tell(event_log_id, storage.Job(token, "failed", "waiting", 0.0, time.time(), error))


def _wait(work: Future) -> None:
    try:
        work.exception(timeout=_BEAT_SECONDS)
    except TimeoutError:
        return


def _tell(event_log_id: str, job: storage.Job) -> None:
    try:
        storage.update_job(event_log_id, job)
    except Exception:  # noqa: BLE001 - una notizia persa non ferma l'analisi: la prossima arriva fra un secondo
        logger.warning("event log %s: avanzamento non scritto", event_log_id, exc_info=True)


def _reason(failure: BaseException | None, event_log_id: str) -> str | None:
    """L'errore detto al consulente; quelli inattesi vanno nei log, non a schermo."""
    if failure is None or isinstance(failure, (service.EventLogNotFound, storage.JobReplaced)):
        return None
    if isinstance(failure, (EventLogFileError, ValueError, workbench.WorkbenchLost, ReaderInterrupted)):
        return str(failure)
    logger.error("event log %s: analisi fallita", event_log_id, exc_info=failure)
    return _FAILED
