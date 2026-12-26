"""Le regole di compliance di un processo e il loro esito su un event log."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.eventlog.performers import Performer
from backend.eventlog.rules import MAX_RULES, Outcome, ProblemCode, Reason, Rule

MAX_RULE_TEXT = 400
MAX_ENDINGS = 20
MAX_OBJECT_TYPES = 50


class RuleSource(BaseModel):
    """La frase di un'intervista o di un documento da cui viene la regola, com'era quando la si e' aggiunta."""

    model_config = ConfigDict(extra="forbid")

    quote: str = Field(max_length=2000)
    source: str = Field(max_length=500)
    said_by: str = Field(default="", max_length=300)


class SavedRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    #: Le parole con cui il consulente l'ha scritta; vuoto se l'ha composta con le scelte.
    text: str = Field(default="", max_length=MAX_RULE_TEXT)
    rule: Rule
    sources: list[RuleSource] = Field(default_factory=list, max_length=20)


class WorkingHours(BaseModel):
    """L'orario di lavoro dichiarato, uguale nei giorni scelti."""

    model_config = ConfigDict(extra="forbid")

    #: Da lunedi' (0) a domenica (6). Vuoto: nessun orario dichiarato.
    days: list[Annotated[int, Field(ge=0, le=6)]] = Field(max_length=7)
    #: Minuti dalla mezzanotte.
    opens: int = Field(ge=0, lt=1440)
    closes: int = Field(gt=0, le=1440)

    @model_validator(mode="after")
    def _opens_before_closing(self) -> Self:
        if self.closes <= self.opens:
            raise ValueError("l'orario di fine deve seguire quello di inizio")
        return self

    def windows(self) -> tuple[tuple[float, float], ...]:
        """In secondi dal lunedi' a mezzanotte."""
        return tuple((day * 86_400.0 + self.opens * 60, day * 86_400.0 + self.closes * 60) for day in sorted(set(self.days)))


class SavedPerformers(BaseModel):
    """Di che tipo e' chi esegue: la colonna che lo dice (vuota: la risorsa) e il tipo di ogni suo valore."""

    model_config = ConfigDict(extra="forbid")

    column: str | None = Field(default=None, max_length=500)
    kinds: dict[Annotated[str, Field(min_length=1, max_length=500)], Performer] = Field(default_factory=dict, max_length=2000)


class SaveComplianceRulesRequest(BaseModel):
    """Tutte le regole del processo. ``revision`` e' quella da cui si e' partiti (0 = nessuna regola salvata)."""

    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=0)
    #: I passi che concludono un caso; ``None`` lascia quelli salvati.
    closed_by: list[str] | None = Field(default=None, max_length=MAX_ENDINGS)
    #: Per gli altri tipi di oggetto, i passi che li concludono; ``None`` lascia quelli salvati.
    endings: dict[Annotated[str, Field(min_length=1, max_length=200)], Annotated[list[str], Field(max_length=MAX_ENDINGS)]] | None = Field(
        default=None, max_length=MAX_OBJECT_TYPES,
    )
    #: Con cui si misura l'utilizzo delle persone; ``None`` lascia quello salvato.
    hours: WorkingHours | None = None
    #: ``None`` lascia quelli salvati.
    performers: SavedPerformers | None = None
    rules: list[SavedRule] = Field(max_length=MAX_RULES)


class ComplianceRulesResponse(BaseModel):
    revision: int
    closed_by: list[str]
    endings: dict[str, list[str]] = Field(default_factory=dict)
    hours: WorkingHours | None = None
    performers: SavedPerformers = Field(default_factory=SavedPerformers)
    rules: list[SavedRule]


class RuleProblemResponse(BaseModel):
    code: ProblemCode
    name: str | None
    # Il tipo di oggetto in cui l'attività manca.
    object: str | None = None


class RuleResultResponse(SavedRule):
    counts: dict[Outcome, int]
    reasons: dict[Reason, int]
    # Perche' la regola non si puo' controllare su questo log; allora non ci sono conteggi.
    problem: RuleProblemResponse | None


class RuleEndingResponse(BaseModel):
    activity: str
    cases: int


class RuleObjectResponse(BaseModel):
    """Un tipo di oggetto diverso dal caso di cui parlano le regole."""

    name: str
    objects: int
    concluded: int
    closed_by: list[str]
    other_endings: list[RuleEndingResponse]
    steps: list[str]


class ComplianceResponse(BaseModel):
    revision: int
    cases: int
    concluded: int
    closed_by: list[str]
    other_endings: list[RuleEndingResponse]
    steps: list[str]
    objects: list[RuleObjectResponse]
    endings: dict[str, list[str]]
    rules: list[RuleResultResponse]


class RuleColumnResponse(BaseModel):
    name: str
    number: bool
    minimum: float | None
    maximum: float | None
    values: list[str]


class ObjectWordsResponse(BaseModel):
    name: str
    is_case: bool
    steps: list[str]
    columns: list[RuleColumnResponse]


class RuleWordsResponse(BaseModel):
    """Con che cosa si puo' scrivere una regola su questo log."""

    steps: list[str]
    columns: list[RuleColumnResponse]
    people: bool
    # I tipi di oggetto, il caso per primo; vuoto se il log ne ha uno solo.
    objects: list[ObjectWordsResponse] = Field(default_factory=list)


class RuleCaseResponse(BaseModel):
    case_id: str
    reason: Reason | None
    rows: list[int]
    # Gli oggetti collegati che lo provano.
    linked: list[str]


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


class DeclaredRuleResponse(BaseModel):
    """Una regola detta in un'intervista o scritta in un documento: già configurata, o come frase da interpretare."""

    rule: Rule | None
    sentence: str | None
    sources: list[RuleSource]
