"""Quale processo passa il lavoro a quale altro: i collegamenti salvati e la decisione del consulente."""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Response

from backend import workspace_database as wd
from backend.eventlog import process_links
from backend.schemas.process_handoffs import (
    DecideHandoffRequest,
    HandoffContent,
    HandoffContentResponse,
    ProcessHandoffResponse,
)
from backend.security import require_principal

router = APIRouter(prefix="/v1/workspace", tags=["process-handoffs"], dependencies=[Depends(require_principal)])


@contextmanager
def _two_processes() -> Iterator[None]:
    try:
        yield
    except (wd.HandoffNotFound, wd.MacroProcessNotFound) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/clients/{client_id}/process-handoffs")
def get_process_handoffs(client_id: str) -> list[ProcessHandoffResponse]:
    """I collegamenti nati da una suddivisione e quelli confermati o rifiutati."""
    return [ProcessHandoffResponse(**item) for item in wd.list_process_handoffs(client_id)]


@router.put("/clients/{client_id}/process-handoffs/{process_id}/{other_id}", status_code=204)
def decide_process_handoff(client_id: str, process_id: str, other_id: str, request: DecideHandoffRequest) -> Response:
    """Conferma o rifiuta che il primo processo passi il lavoro al secondo."""
    with _two_processes():
        wd.decide_process_handoff(client_id, process_id, other_id, request.state)
    if request.state == "confirmed":
        # Vale l'ultima parola: «non sono collegati», detto sui due file, non puo' restare accanto alla conferma.
        process_links.rejoin(client_id, process_id, other_id)
    return Response(status_code=204)


@router.delete("/clients/{client_id}/process-handoffs/{process_id}/{other_id}", status_code=204)
def forget_process_handoff(client_id: str, process_id: str, other_id: str) -> Response:
    """Toglie la decisione: il collegamento torna da verificare."""
    with _two_processes():
        wd.forget_handoff_decision(client_id, process_id, other_id)
    return Response(status_code=204)


@router.get("/clients/{client_id}/handoff-contents")
def get_handoff_contents(client_id: str) -> list[HandoffContentResponse]:
    """Che cosa passa fra un processo e l'altro, dove il consulente l'ha scritto."""
    return [HandoffContentResponse(**item) for item in wd.list_handoff_contents(client_id)]


@router.put("/clients/{client_id}/handoff-contents/{process_id}/{other_id}")
def put_handoff_content(
    client_id: str, process_id: str, other_id: str, request: HandoffContent
) -> HandoffContentResponse:
    """Scrive che cosa passa dal primo processo al secondo: contenuto, mezzo, attesa, quanto torna incompleto."""
    with _two_processes():
        return HandoffContentResponse(**wd.describe_handoff(client_id, process_id, other_id, **request.model_dump()))


@router.delete("/clients/{client_id}/handoff-contents/{process_id}/{other_id}", status_code=204)
def delete_handoff_content(client_id: str, process_id: str, other_id: str) -> Response:
    with _two_processes():
        wd.clear_handoff_content(client_id, process_id, other_id)
    return Response(status_code=204)
