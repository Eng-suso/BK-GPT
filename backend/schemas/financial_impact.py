"""L'impatto economico delle inefficienze di un processo (CORE-M10)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.financial.impact import MAX_ITEMS, Amount, Inefficiency, Input
from backend.simulation.experiment import Outcome

#: Le ore lavorate in un anno da una persona a tempo pieno, finche' il consulente non le cambia.
HOURS_PER_PERSON = 1720.0


class FinancialInputs(BaseModel):
    """Cio' che il consulente decide: le voci e le grandezze comuni."""

    model_config = ConfigDict(extra="forbid")

    items: list[Inefficiency] = Field(default_factory=list, max_length=MAX_ITEMS)
    #: Casi che il processo gestisce in un anno.
    yearly_cases: Amount | None = None
    hours_per_person: float = Field(default=HOURS_PER_PERSON, ge=1, le=8784, allow_inf_nan=False)

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Due voci hanno lo stesso id.")
        return self


class SaveFinancialImpactRequest(FinancialInputs):
    #: La revisione da cui si e' partiti (0 = niente di salvato).
    revision: int = Field(ge=0)


class BandResponse(BaseModel):
    low: float
    value: float
    high: float


class PaybackResponse(BaseModel):
    """In mesi. ``high`` assente: con i valori peggiori non si rientra."""

    low: float
    value: float
    high: float | None


class ItemImpactResponse(BaseModel):
    id: str
    hours: BandResponse | None
    capacity_cost: BandResponse | None
    direct_cost: BandResponse | None
    cost: BandResponse | None
    wait_hours: BandResponse | None
    freed_hours: BandResponse | None
    freed_capacity: BandResponse | None
    potential: BandResponse | None
    cash_saving: BandResponse | None
    payback: PaybackResponse | None
    missing: list[Input]
    assumed: list[Input]
    counted_in: str | None


class TotalsResponse(BaseModel):
    items: int
    hours: BandResponse
    people: BandResponse
    capacity_cost: BandResponse
    direct_cost: BandResponse
    cost: BandResponse
    freed_hours: BandResponse
    freed_capacity: BandResponse
    potential: BandResponse
    cash_saving: BandResponse
    one_off_cost: BandResponse
    yearly_cost: BandResponse
    without_cost: int
    without_reduction: int
    without_intervention: int


class FinancialImpactResponse(FinancialInputs):
    revision: int
    updated_at: str | None
    results: list[ItemImpactResponse]
    totals: TotalsResponse


class LogEvidenceResponse(BaseModel):
    """Che cosa ha visto il log dietro una voce proposta."""

    id: str
    cases: int
    share: float
    observed: int
    timed: int
    extra_seconds: float | None


class LogInefficienciesResponse(BaseModel):
    """Le voci proposte dall'ultimo event log analizzato. Senza log, ``event_log_id`` e' assente."""

    event_log_id: str | None = None
    event_log_name: str | None = None
    cases: int = 0
    since: datetime | None = None
    until: datetime | None = None
    short_period: bool = False
    yearly_cases: Amount | None = None
    items: list[Inefficiency] = Field(default_factory=list)
    evidence: list[LogEvidenceResponse] = Field(default_factory=list)


class SourcesInefficienciesResponse(BaseModel):
    """Le voci lette in interviste e documenti, da rileggere prima di aggiungerle."""

    sources: int
    yearly_cases: Amount | None
    shares_without_cases: int
    items: list[Inefficiency]


class ScenarioEffectResponse(BaseModel):
    """Quanto cambia in un anno il costo del processo con un'alternativa simulata."""

    scenario_id: int
    name: str
    #: Euro per caso, oggi e con l'alternativa; assenti se il confronto non si puo' ancora fare.
    baseline_cost: float | None = None
    alternative_cost: float | None = None
    #: Euro in meno all'anno (negativo: in piu'); assente senza i casi in un anno.
    yearly: BandResponse | None = None
    outcome: Outcome | None = None
    #: Perche' il confronto manca.
    unavailable: str | None = None


class ScenarioEffectsResponse(BaseModel):
    status: Literal["no_scenarios", "ready"]
    effects: list[ScenarioEffectResponse] = Field(default_factory=list)
