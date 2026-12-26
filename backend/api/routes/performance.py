"""I tempi di ogni tipo di oggetto di un event log, come cambiano, e chi esegue il lavoro."""

from datetime import date

from fastapi import APIRouter, Depends, Query

from backend.api.routes.eventlog import choices_on_log
from backend.eventlog import changes_report, performance_report
from backend.schemas.changes import EventLogChangesResponse, EventLogPerformersResponse, EventLogPeriodsResponse
from backend.schemas.compliance import MAX_OBJECT_TYPES
from backend.schemas.performance import EventLogDelaysResponse, EventLogPerformanceResponse
from backend.security import require_principal

router = APIRouter(prefix="/v1/workspace", tags=["event-logs"], dependencies=[Depends(require_principal)])


@router.get("/event-logs/{event_log_id}/performance")
def get_event_log_performance(
    event_log_id: str,
    types: list[str] = Query([], max_length=MAX_OBJECT_TYPES, description="I tipi da misurare; senza, quelli che attraversano il processo."),
) -> EventLogPerformanceResponse:
    """Durata, attesa, lavorazione e volumi di ogni tipo di oggetto, attese fra oggetti e utilizzo delle risorse."""
    with choices_on_log():
        return performance_report.performance(event_log_id, types=types)


@router.get("/event-logs/{event_log_id}/delays")
def get_event_log_delays(
    event_log_id: str,
    object_type: str = Query(min_length=1, max_length=200),
    first: str = Query(min_length=1, max_length=500),
    linked_type: str = Query(min_length=1, max_length=200),
    then: str = Query(min_length=1, max_length=500),
) -> EventLogDelaysResponse:
    """Il tempo da un'attivita' di un oggetto a un'attivita' degli oggetti collegati."""
    with choices_on_log():
        return performance_report.delays(event_log_id, object_type=object_type, first=first, linked_type=linked_type, then=then)


@router.get("/event-logs/{event_log_id}/changes")
def get_event_log_changes(
    event_log_id: str, object_type: str | None = Query(None, min_length=1, max_length=200),
) -> EventLogChangesResponse:
    """Quando il processo e' cambiato e che cosa, visto da un tipo di oggetto; senza, dal caso del log."""
    with choices_on_log():
        return changes_report.changes(event_log_id, object_type=object_type)


@router.get("/event-logs/{event_log_id}/periods")
def get_event_log_periods(
    event_log_id: str,
    first_since: date | None = Query(None),
    first_until: date | None = Query(None),
    second_since: date | None = Query(None),
    second_until: date | None = Query(None),
    object_type: str | None = Query(None, min_length=1, max_length=200),
) -> EventLogPeriodsResponse:
    """Gli oggetti iniziati in un periodo contro quelli iniziati in un altro; i giorni sono compresi."""
    with choices_on_log():
        return changes_report.periods(event_log_id, object_type=object_type, first=(first_since, first_until), second=(second_since, second_until))


@router.get("/event-logs/{event_log_id}/performers")
def get_event_log_performers(
    event_log_id: str, column: str | None = Query(None, min_length=1, max_length=500, description="Una colonna diversa da quella salvata."),
) -> EventLogPerformersResponse:
    """Il lavoro di persone, bot e AI: volumi, attivita', tempi, passaggi di mano e andamento."""
    with choices_on_log():
        return changes_report.performers(event_log_id, column=column)
