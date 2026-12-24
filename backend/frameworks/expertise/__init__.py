"""Le schede esperte: per un'area di lavoro, chi fa cosa, perche', con quali rischi e quali domande porre.

Una scheda entra nelle chat solo dopo che una persona l'ha riletta: `reviewed_by`
e' vuoto finche' non succede. Le fonti restano interne (ADR-002, § 9).
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

_FOLDER = Path(__file__).resolve().parent


class Step(BaseModel):
    name: str
    explanation: str
    who: str


class Control(BaseModel):
    control: str
    risk: str
    basis: str


class Indicator(BaseModel):
    name: str
    how: str


class ProcessExpertise(BaseModel):
    name: str
    purpose: str
    starts_with: str
    ends_with: str
    steps: list[Step] = Field(min_length=1)
    exceptions: list[str]
    controls: list[Control]
    indicators: list[Indicator]
    questions: list[str] = Field(min_length=1)


class Observed(BaseModel):
    caveat: str
    facts: list[str]


class ExpertCard(BaseModel):
    id: str
    title: str
    keywords: list[str]
    reviewed_by: str | None
    reviewed_on: str | None
    processes: list[ProcessExpertise]
    observed: Observed
    sources: dict[str, str]

    @model_validator(mode="after")
    def _every_control_says_where_it_comes_from(self) -> "ExpertCard":
        unknown = {control.basis for process in self.processes for control in process.controls} - set(self.sources)
        if unknown:
            raise ValueError(f"fonti non dichiarate: {sorted(unknown)}")
        return self


@lru_cache(maxsize=1)
def all_cards() -> tuple[ExpertCard, ...]:
    return tuple(ExpertCard.model_validate_json(path.read_text(encoding="utf-8")) for path in sorted(_FOLDER.glob("*.json")))


def reviewed_cards() -> tuple[ExpertCard, ...]:
    return tuple(card for card in all_cards() if card.reviewed_by)


def as_text(card: ExpertCard, *, audience: Literal["model", "reviewer"]) -> str:
    """La scheda da leggere. Le fonti le vede solo chi la rivede: il modello non deve citarle."""
    review = audience == "reviewer"
    lines = [f"# {card.title}", ""]
    for process in card.processes:
        lines += [f"## {process.name}", "", process.purpose, "", f"Inizia con: {process.starts_with}. Finisce con: {process.ends_with}.", "", "**Passaggi**", ""]
        lines += [f"{n}. **{step.name}** ({step.who}). {step.explanation}" for n, step in enumerate(process.steps, 1)]
        lines += ["", "**Controlli e rischi**", ""]
        lines += [
            f"- {item.control}. Evita: {item.risk[0].lower()}{item.risk[1:]}." + (f" [{'da confermare' if item.basis == 'DRAFT' else item.basis}]" if review else "")
            for item in process.controls
        ]
        lines += ["", "**Eccezioni frequenti**", "", *(f"- {item}" for item in process.exceptions)]
        lines += ["", "**Indicatori**", "", *(f"- {item.name}: {item.how[0].lower()}{item.how[1:]}" for item in process.indicators)]
        lines += ["", "**Domande da fare**", "", *(f"- {item}" for item in process.questions), ""]
    lines += ["## Osservato in un caso reale", "", card.observed.caveat, "", *(f"- {fact}" for fact in card.observed.facts)]
    if review:
        lines += ["", "## Fonti interne", "", *(f"- **{'da confermare' if key == 'DRAFT' else key}**: {source}" for key, source in card.sources.items())]
    return "\n".join(lines) + "\n"
