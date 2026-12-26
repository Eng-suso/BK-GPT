"""I tempi di ogni tipo di oggetto di un event log."""

from fastapi import APIRouter, Depends, Query

from backend.api.routes.eventlog import choices_on_log
from backend.eventlog import performance_report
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
