"""La suddivisione di un processo grande: la proposta, la scelta e la vista d'insieme."""

from fastapi import APIRouter, Depends, HTTPException

from backend.schemas.process_split import ProcessSplitResponse, SplitDecisionRequest
from backend.security import require_principal
from backend.workspace_database import SplitConflict
from backend.workspace_services.process_split import ProcessNotFound, decide_split, read_split

router = APIRouter(prefix="/v1/workspace", tags=["process-split"], dependencies=[Depends(require_principal)])


@router.get("/processes/{process_id}/split")
def get_process_split(process_id: str) -> ProcessSplitResponse:
    """Uno o piu' processi: cosa propone DeliR e cosa ha scelto il consulente."""
    try:
        return read_split(process_id)
    except ProcessNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/processes/{process_id}/split")
def put_process_split(process_id: str, request: SplitDecisionRequest) -> ProcessSplitResponse:
    """La scelta del consulente. Ripeterla non crea altri processi; cambiarla archivia quelli non piu' previsti."""
    try:
        return decide_split(process_id, request)
    except ProcessNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SplitConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
