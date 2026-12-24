"""I macroprocessi di un'azienda: cosa contiene cosa, in che ordine e con quale responsabile."""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Response

from backend import workspace_database as wd
from backend.schemas.macro_processes import (
    CreateMacroProcessRequest,
    MacroProcessResponse,
    UpdateMacroProcessRequest,
)
from backend.security import require_principal

router = APIRouter(prefix="/v1/workspace", tags=["macro-processes"], dependencies=[Depends(require_principal)])


@contextmanager
def _valid_change() -> Iterator[None]:
    try:
        yield
    except wd.MacroProcessNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except wd.MacroProcessConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/clients/{client_id}/macro-processes")
def get_macro_processes(client_id: str) -> list[MacroProcessResponse]:
    """Ogni macroprocesso seguito da quelli che contiene."""
    return [MacroProcessResponse(**macro) for macro in wd.list_macro_processes(client_id)]


@router.post("/clients/{client_id}/macro-processes", status_code=201)
def post_macro_process(client_id: str, request: CreateMacroProcessRequest) -> MacroProcessResponse:
    with _valid_change():
        return MacroProcessResponse(**wd.create_macro_process(client_id, **request.model_dump()))


@router.patch("/macro-processes/{macro_process_id}")
def patch_macro_process(macro_process_id: str, request: UpdateMacroProcessRequest) -> MacroProcessResponse:
    with _valid_change():
        return MacroProcessResponse(**wd.update_macro_process(macro_process_id, **request.model_dump(exclude_unset=True)))


@router.delete("/macro-processes/{macro_process_id}", status_code=204)
def delete_macro_process(macro_process_id: str) -> Response:
    """Toglie il contenitore: i processi restano e i macroprocessi che conteneva salgono di un livello."""
    with _valid_change():
        wd.delete_macro_process(macro_process_id)
    return Response(status_code=204)
