"""I tempi di ogni tipo di oggetto di un event log, e quanto un oggetto fa aspettare gli altri. Le durate sono in secondi."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.schemas.compliance import RuleEndingResponse, WorkingHours
from backend.schemas.eventlog import ComparisonSpreadResponse

#: ``measured``: il file scrive gli istanti che delimitano il tempo. ``derived``: uno si ricava dall'evento precedente.
Basis = Literal["measured", "derived"]


class _Read(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ObjectTimesResponse(_Read):
    name: str
    is_case: bool
    objects: int
    concluded: int
    # Iniziati prima dell'estrazione: della loro durata si vede solo una parte.
    cut_at_start: int
    closed_by: list[str]
    other_endings: list[RuleEndingResponse]
    steps: list[str]
    duration: ComparisonSpreadResponse | None
    duration_basis: Basis
    # ``None``: il file non scrive gli inizi, attesa e lavorazione non si separano.
    waiting: ComparisonSpreadResponse | None
    waiting_basis: Basis
    processing: ComparisonSpreadResponse | None
    # La parte dell'attesa in cui mancava un altro oggetto.
    for_others: ComparisonSpreadResponse | None
    waited_for_others: int


class FlowPeriodResponse(_Read):
    since: date
    started: int
    concluded: int
    # Aperti alla fine del periodo.
    open: int


class ObjectFlowResponse(BaseModel):
    name: str
    periods: list[FlowPeriodResponse]
    # Iniziati fuori dal periodo solito del log: non stanno in nessun periodo.
    outside: int


class ArrivalResponse(_Read):
    object_type: str
    # Fra il primo e l'ultimo oggetto pronto del tipo.
    pooling: ComparisonSpreadResponse | None
    # Eventi in cui il tipo e' arrivato per ultimo, e di quanto.
    last: int
    delay: ComparisonSpreadResponse | None


class MeetingResponse(_Read):
    activity: str
    events: int
    synchronization: ComparisonSpreadResponse
    arrivals: list[ArrivalResponse]


class WorkResponse(_Read):
    """Ogni evento una volta; ``repeated`` e' cio' che un conto per oggetto avrebbe sommato in piu'."""

    events: int
    repeated: int
    timed: int
    seconds: float | None
    repeated_seconds: float | None


class ResourceTimesResponse(_Read):
    name: str
    events: int
    days: int
    busy: float | None
    overlapping: float | None
    utilization: float | None
    outside: float | None


class EventLogPerformanceResponse(BaseModel):
    types: list[ObjectTimesResponse]
    # Oggetti presenti per tutto il periodo, non misurati se non li si sceglie.
    always: list[str]
    choices: list[str]
    step: Literal["day", "week", "month"]
    flow: list[ObjectFlowResponse]
    meetings: list[MeetingResponse]
    work: WorkResponse
    resources: list[ResourceTimesResponse]
    other_resources: int
    nobody: int
    # L'orario salvato sul processo, con cui e' calcolato l'utilizzo.
    hours: WorkingHours | None


class SlowPairResponse(_Read):
    one: str
    other: str
    seconds: float


class EventLogDelaysResponse(_Read):
    """Il tempo da un'attivita' di un oggetto a un'attivita' di quelli collegati."""

    objects: int
    alone: int
    unclear: int
    pairs: ComparisonSpreadResponse | None
    reversed: int
    missing: int
    whole: ComparisonSpreadResponse | None
    slowest: list[SlowPairResponse]
