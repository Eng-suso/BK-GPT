"""Le regole di compliance di un processo e il loro esito su un event log."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.eventlog.rules import MAX_RULES, Outcome, ProblemCode, Reason, Rule

MAX_RULE_TEXT = 400
MAX_ENDINGS = 20


class SavedRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    #: Le parole con cui il consulente l'ha scritta; vuoto se l'ha composta con le scelte.
    text: str = Field(default="", max_length=MAX_RULE_TEXT)
    rule: Rule


class SaveComplianceRulesRequest(BaseModel):
    """Tutte le regole del processo. ``revision`` e' quella da cui si e' partiti (0 = nessuna regola salvata)."""

    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=0)
    #: I passi che concludono un caso; ``None`` lascia quelli salvati.
    closed_by: list[str] | None = Field(default=None, max_length=MAX_ENDINGS)
    rules: list[SavedRule] = Field(max_length=MAX_RULES)


class ComplianceRulesResponse(BaseModel):
    revision: int
    closed_by: list[str]
    rules: list[SavedRule]


class RuleProblemResponse(BaseModel):
    code: ProblemCode
    name: str | None


class RuleResultResponse(SavedRule):
    counts: dict[Outcome, int]
    reasons: dict[Reason, int]
    # Perche' la regola non si puo' controllare su questo log; allora non ci sono conteggi.
    problem: RuleProblemResponse | None


class RuleEndingResponse(BaseModel):
    activity: str
    cases: int


class ComplianceResponse(BaseModel):
    revision: int
    cases: int
    concluded: int
    closed_by: list[str]
    other_endings: list[RuleEndingResponse]
    steps: list[str]
    rules: list[RuleResultResponse]


class RuleColumnResponse(BaseModel):
    name: str
    number: bool
    minimum: float | None
    maximum: float | None
    values: list[str]


class RuleWordsResponse(BaseModel):
    """Con che cosa si puo' scrivere una regola su questo log."""

    steps: list[str]
    columns: list[RuleColumnResponse]
    people: bool


class RuleCaseResponse(BaseModel):
    case_id: str
    reason: Reason | None
    rows: list[int]


class RuleCasesResponse(BaseModel):
    total: int
    cases: list[RuleCaseResponse]


class CaseEventResponse(BaseModel):
    activity: str
    start: datetime | None
    end: datetime
    person: str | None
    row: int | None
    details: dict[str, str]


class OpenedCaseResponse(BaseModel):
    case_id: str
    events: list[CaseEventResponse]


class InterpretRuleRequest(BaseModel):
    # Una frase di soli spazi e' vuota: non arriva al modello.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    sentence: str = Field(min_length=1, max_length=MAX_RULE_TEXT)


class InterpretRuleResponse(BaseModel):
    rules: list[Rule]
    # Le parole della frase che non si sono potute tradurre in una regola.
    not_understood: str | None
