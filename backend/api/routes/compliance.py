"""Le regole di compliance del consulente, controllate sui casi reali di un event log."""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.concepts.declared import declared_rules
from backend.eventlog import compliance, rule_language
from backend.eventlog.mapping import MappingError
from backend.eventlog.readers import EventLogFileError
from backend.eventlog.rules import Outcome
from backend.eventlog.service import EventLogNotFound
from backend.eventlog.storage import get_event_log
from backend.schemas.compliance import (
    ComplianceResponse,
    ComplianceRulesResponse,
    DeclaredRuleResponse,
    InterpretRuleRequest,
    InterpretRuleResponse,
    OpenedCaseResponse,
    RuleCasesResponse,
    RuleWordsResponse,
    SaveComplianceRulesRequest,
)
from backend.security import require_principal
from backend.api.route_limits import limited
from backend.llm.budget import require_usage_available
from backend.rate_limits import AI_ACTION, AI_ACTION_SLOTS

router = APIRouter(prefix="/v1/workspace", tags=["event-logs"], dependencies=[Depends(require_principal)])


@contextmanager
def _readable_log() -> Iterator[None]:
    """Gli errori comuni a chi legge un log: non c'e', non si legge, non e' ancora mappato."""
    try:
        yield
    except EventLogNotFound as exc:
        raise HTTPException(status_code=404, detail="Event log o caso non trovato.") from exc
    except (EventLogFileError, MappingError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.put("/processes/{process_id}/compliance-rules")
def save_compliance_rules(process_id: str, request: SaveComplianceRulesRequest) -> ComplianceRulesResponse:
    """Salva tutte le regole del processo; 409 se qualcun altro le ha cambiate nel frattempo."""
    try:
        return compliance.save_rules(process_id, request)
    except compliance.ProcessNotFound as exc:
        raise HTTPException(status_code=404, detail="Processo non trovato.") from exc
    except compliance.RulesChanged as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/event-logs/{event_log_id}/compliance")
def get_event_log_compliance(event_log_id: str) -> ComplianceResponse:
    """Per ogni regola: quanti casi la rispettano, la violano, non si puo' sapere, non riguarda."""
    with _readable_log():
        return compliance.check(event_log_id)


@router.get("/event-logs/{event_log_id}/compliance/declared")
def list_event_log_declared_rules(event_log_id: str) -> list[DeclaredRuleResponse]:
    """Le regole dette nelle interviste e nei documenti del progetto, da aggiungere a quelle del processo."""
    with _readable_log():
        return declared_rules(event_log_id)


@router.get("/event-logs/{event_log_id}/compliance/words")
def get_event_log_rule_words(event_log_id: str) -> RuleWordsResponse:
    """I passi e le colonne con cui si puo' scrivere una regola."""
    with _readable_log():
        return compliance.words(event_log_id)


@router.get("/event-logs/{event_log_id}/compliance/cases")
def list_event_log_rule_cases(
    event_log_id: str,
    rule_id: str = Query(max_length=64),
    outcome: Outcome = Query("violated"),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
) -> RuleCasesResponse:
    try:
        with _readable_log():
            return compliance.cases(event_log_id, rule_id, outcome, offset=offset, limit=limit)
    except compliance.RuleNotFound as exc:
        raise HTTPException(status_code=404, detail="La regola non c'è più: ricarica la pagina.") from exc


@router.get("/event-logs/{event_log_id}/case")
def open_event_log_case(
    event_log_id: str,
    case_id: str = Query(min_length=1, max_length=1000),
    object_type: str | None = Query(None, min_length=1, max_length=200),
) -> OpenedCaseResponse:
    """Tutti gli eventi di un caso, o di un oggetto di un altro tipo. L'id sta nella query: puo' contenere qualunque carattere."""
    with _readable_log():
        return compliance.open_case(event_log_id, case_id, object_type)


@router.post("/event-logs/{event_log_id}/compliance/interpret", dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS)), Depends(require_usage_available)])
def interpret_compliance_rule(event_log_id: str, request: InterpretRuleRequest) -> InterpretRuleResponse:
    """Una frase come regole da rileggere e confermare: non salva nulla."""
    log = get_event_log(event_log_id)
    if log is None:
        raise HTTPException(status_code=404, detail="Event log non trovato.")
    with _readable_log():
        words = compliance.words(event_log_id)
    try:
        return rule_language.interpret(log.process_id, request.sentence, words)
    except rule_language.RuleLanguageUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except rule_language.RuleLanguageFailed as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
