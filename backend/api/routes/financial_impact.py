"""L'impatto economico delle inefficienze di un processo (CORE-M10)."""

from fastapi import APIRouter, Depends, HTTPException

from backend.api.route_limits import limited
from backend.financial import service
from backend.financial.from_sources import SourcesFailed, SourcesUnavailable
from backend.llm.budget import require_usage_available
from backend.rate_limits import AI_ACTION, AI_ACTION_SLOTS
from backend.schemas.financial_impact import (
    FinancialImpactResponse,
    LogInefficienciesResponse,
    SaveFinancialImpactRequest,
    ScenarioEffectsResponse,
    SourcesInefficienciesResponse,
)
from backend.security import require_principal

router = APIRouter(prefix="/v1/workspace", tags=["financial-impact"], dependencies=[Depends(require_principal)])

_NOT_FOUND = "Processo non trovato."


@router.get("/processes/{process_id}/financial-impact")
def get_financial_impact(process_id: str) -> FinancialImpactResponse:
    """Le voci salvate, con costi, capacita' liberata e risparmio di cassa ricalcolati."""
    try:
        return service.impact_of(process_id)
    except service.ProcessNotFound as exc:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from exc


@router.put("/processes/{process_id}/financial-impact")
def save_financial_impact(process_id: str, request: SaveFinancialImpactRequest) -> FinancialImpactResponse:
    """Salva tutte le voci; 409 se qualcun altro le ha cambiate nel frattempo."""
    try:
        return service.save(process_id, request)
    except service.ProcessNotFound as exc:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from exc
    except service.ImpactChanged as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/processes/{process_id}/financial-impact/event-log")
def get_event_log_inefficiencies(process_id: str) -> LogInefficienciesResponse:
    """Le inefficienze che mostra l'ultimo event log analizzato: non salva nulla."""
    try:
        return service.from_event_log(process_id)
    except service.ProcessNotFound as exc:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/processes/{process_id}/financial-impact/sources",
    dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS)), Depends(require_usage_available)],
)
def read_sources_inefficiencies(process_id: str) -> SourcesInefficienciesResponse:
    """Le inefficienze raccontate in interviste e documenti, ognuna con la sua citazione: non salva nulla."""
    try:
        return service.from_project_sources(process_id)
    except service.ProcessNotFound as exc:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from exc
    except SourcesUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SourcesFailed as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/processes/{process_id}/financial-impact/scenarios")
def get_scenario_effects(process_id: str) -> ScenarioEffectsResponse:
    """Quanto cambia in un anno il costo del processo con ogni alternativa simulata."""
    try:
        return service.scenario_effects(process_id)
    except service.ProcessNotFound as exc:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from exc
