"""La tabella ordinata di un foglio: prepararla, leggerla, correggerla, scaricarla (ONB-8)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import PurePath
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend import workspace_database as wd
from backend.api.route_limits import limited
from backend.llm.budget import require_usage_available
from backend.rate_limits import AI_ACTION, AI_ACTION_SLOTS
from backend.schemas.claim_decisions import RowId
from backend.schemas.source_tidy import (
    ConfirmTidyRequest,
    RenameTidyColumnsRequest,
    RequestTidyRequest,
    TidyRemovedRequest,
    TidyResponse,
    TidyRowsResponse,
    TidyUnplacedResponse,
    TidyValuesRequest,
)
from backend.security import require_principal

router = APIRouter(prefix="/v1/workspace/sources/{source_id}/tidy", tags=["workspace"], dependencies=[Depends(require_principal)])

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
Offset = Annotated[int, Query(ge=0, le=wd.MAX_TIDY_ROWS)]


@contextmanager
def _known() -> Iterator[None]:
    try:
        yield
    except wd.TidyNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except wd.TidyRefused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("")
def get_source_tidy(source_id: str) -> TidyResponse:
    """Se il file si puo' riordinare, a che punto e' la tabella, e quanto resta da verificare."""
    with _known():
        return TidyResponse(**wd.source_tidy(source_id))


@router.post("", status_code=202, dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS)), Depends(require_usage_available)])
def request_source_tidy(source_id: str, request: RequestTidyRequest) -> TidyResponse:
    """Prepara la tabella in background; ripeterlo la rifa' da capo, correzioni comprese."""
    with _known():
        wd.request_source_tidy(source_id, request.titles)
        return TidyResponse(**wd.source_tidy(source_id))


@router.get("/rows")
def get_source_tidy_rows(
    source_id: str,
    offset: Offset = 0,
    limit: int = Query(25, ge=1, le=100),
    only: Literal["kept", "to_check", "removed"] = "kept",
) -> TidyRowsResponse:
    with _known():
        return TidyRowsResponse(**wd.tidy_rows(source_id, offset=offset, limit=limit, only=only))


@router.get("/unplaced")
def get_source_tidy_unplaced(
    source_id: str, offset: int = Query(0, ge=0, le=200_000), limit: int = Query(25, ge=1, le=100)
) -> TidyUnplacedResponse:
    """Le celle con un testo che nessuna riga riporta."""
    with _known():
        return TidyUnplacedResponse(**wd.tidy_unplaced(source_id, offset=offset, limit=limit))


@router.put("/columns", status_code=204)
def rename_source_tidy_columns(source_id: str, request: RenameTidyColumnsRequest) -> Response:
    with _known():
        wd.rename_tidy_columns(source_id, {column.key: column.title for column in request.columns})
    return Response(status_code=204)


@router.post("/rows", status_code=204)
def add_source_tidy_row(source_id: str, request: TidyValuesRequest) -> Response:
    with _known():
        wd.add_tidy_row(source_id, request.values)
    return Response(status_code=204)


@router.put("/rows/{row_id}", status_code=204)
def change_source_tidy_row(source_id: str, row_id: RowId, request: TidyValuesRequest) -> Response:
    with _known():
        wd.change_tidy_row(source_id, row_id, request.values)
    return Response(status_code=204)


@router.put("/rows/{row_id}/removed", status_code=204)
def remove_source_tidy_row(source_id: str, row_id: RowId, request: TidyRemovedRequest) -> Response:
    """Toglie una riga dalla tabella, o ce la rimette."""
    with _known():
        wd.remove_tidy_row(source_id, row_id, removed=request.removed)
    return Response(status_code=204)


@router.post("/confirm", status_code=204)
def confirm_source_tidy_doubts(source_id: str, request: ConfirmTidyRequest) -> Response:
    with _known():
        wd.confirm_tidy_doubts(source_id, request.doubt)
    return Response(status_code=204)


@router.get("/export", response_class=Response)
def export_source_tidy(source_id: str, language: Literal["it", "en"] = "it") -> Response:
    """La tabella come file Excel, con le correzioni fatte fin qui."""
    from backend.workspace_services.evidence.tidy_export import tidy_workbook

    source = wd.get_project_source_record(source_id)
    with _known():
        columns = wd.source_tidy(source_id).get("columns") or []
        rows = wd.tidy_rows(source_id, offset=0, limit=wd.MAX_TIDY_ROWS)["rows"]
        unplaced = wd.tidy_unplaced(source_id, offset=0, limit=200_000)["cells"]
    if source is None or not columns:
        raise HTTPException(status_code=404, detail="Il file non è ancora stato riordinato.")
    name = f"{PurePath(source.name).stem}-{'riordinato' if language == 'it' else 'tidied'}.xlsx"
    return Response(
        tidy_workbook(columns, rows, unplaced, language), media_type=_XLSX,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "X-Content-Type-Options": "nosniff"},
    )
