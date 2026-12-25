"""Il modello a oggetti di un progetto: dalle fonti, corretto dal consulente, confrontato con gli event log."""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Response

from backend.api.route_limits import limited
from backend.concepts import reading, service
from backend.llm.budget import require_usage_available
from backend.memory.knowledge_graph.concepts import AlreadyThere, DecisionChanged
from backend.rate_limits import AI_ACTION, AI_ACTION_SLOTS
from backend.schemas.concepts import DecideConceptRequest, ObjectComparisonResponse, ObjectModelResponse, ReadSourcesResponse
from backend.security import require_principal

router = APIRouter(prefix="/v1/workspace/projects/{project_id}/object-model", tags=["object-model"], dependencies=[Depends(require_principal)])


@contextmanager
def _project() -> Iterator[None]:
    try:
        yield
    except service.ProjectNotFound as exc:
        raise HTTPException(status_code=404, detail="Progetto non trovato.") from exc
    except service.KnowledgeOff as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("")
def get_object_model(project_id: str) -> ObjectModelResponse:
    """Oggetti, relazioni e regole dichiarati, ognuno con le frasi che li dicono."""
    with _project():
        return service.object_model(project_id)


@router.post("/read", dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS)), Depends(require_usage_available)])
def read_object_model(project_id: str) -> ReadSourcesResponse:
    """Legge il prossimo gruppo di affermazioni delle fonti. Quelle gia' lette non si rileggono."""
    try:
        with _project():
            return service.read_sources(project_id)
    except reading.ConceptsUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except reading.ConceptsFailed as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/decisions", status_code=204)
def decide_concept(project_id: str, request: DecideConceptRequest) -> Response:
    """Conferma, corregge, aggiunge o toglie un punto del modello; 409 se un collega ha deciso nel frattempo."""
    try:
        with _project():
            service.decide(project_id, request)
    except DecisionChanged as exc:
        raise HTTPException(status_code=409, detail="Un collega ha già modificato questo punto: la pagina è stata aggiornata.") from exc
    except AlreadyThere as exc:
        raise HTTPException(status_code=409, detail="Elemento già presente nel modello: si modifica dalla sua scheda.") from exc
    return Response(status_code=204)


@router.delete("/decisions/{decision_id}", status_code=204)
def forget_concept_decision(project_id: str, decision_id: str) -> Response:
    """Annulla una scelta: torna a valere cio' che dicono le fonti."""
    with _project():
        if not service.forget(project_id, decision_id):
            raise HTTPException(status_code=404, detail="Scelta non trovata.")
    return Response(status_code=204)


@router.get("/comparison")
def compare_object_model(project_id: str) -> ObjectComparisonResponse:
    """Le dichiarazioni davanti ai dati: quanti oggetti le rispettano e quali no."""
    with _project():
        return service.compare_with_data(project_id)
