"""Come cambia il processo nel tempo, due periodi a confronto, e chi esegue il lavoro."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.eventlog.changes import SignKind
from backend.eventlog.performers import Performer, Who
from backend.schemas.eventlog import ComparisonSpreadResponse


class _Read(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SignResponse(_Read):
    kind: SignKind
    name: str
    then: str


class DifferenceResponse(_Read):
    """Quota di oggetti, mediana in secondi (``wait``, ``duration``) o media di oggetti collegati (``linked``).

    Una durata vuota va oltre il tempo di osservazione.
    """

    sign: SignResponse
    before: float | None
    after: float | None
    margin: tuple[float, float] | None
    # Falso: una differenza cosi' puo' venire dal caso.
    supported: bool
    examples: list[str]


class StretchResponse(_Read):
    since: date
    until: date
    objects: int


class ChangeResponse(_Read):
    at: datetime
    before: StretchResponse
    after: StretchResponse
    differences: list[DifferenceResponse]
    more: int


class EventLogChangesResponse(_Read):
    object_type: str
    choices: list[str]
    objects: int
    cut_at_start: int
    recent: int
    # Secondi per cui si osserva ogni oggetto; vuoto se gli oggetti sono troppo pochi.
    watched: float | None
    changes: list[ChangeResponse]


class EventLogPeriodsResponse(_Read):
    object_type: str
    first: StretchResponse
    second: StretchResponse
    first_rate: float
    second_rate: float
    recent: int
    watched: float
    differences: list[DifferenceResponse]
    more: int


class PerformerValueResponse(_Read):
    name: str
    events: int
    kind: Performer | None
    proposed: Performer | None


class PerformerActivityResponse(BaseModel):
    activity: str
    events: int


class KindWorkResponse(BaseModel):
    who: Who
    events: int
    performers: int
    activities: list[PerformerActivityResponse]
    waiting: ComparisonSpreadResponse | None
    processing: ComparisonSpreadResponse | None


class HandoverResponse(_Read):
    before: Who
    after: Who
    times: int
    waiting: ComparisonSpreadResponse | None


class PerformerPeriodResponse(_Read):
    since: date
    events: dict[Who, int]


class EventLogPerformersResponse(BaseModel):
    column: str | None
    # Se e' la colonna della risorsa: allora la scelta vale per ogni log del processo, comunque la chiami.
    resource: bool
    # I tipi salvati per questa colonna, anche di chi in questo log non compare.
    saved: dict[str, Performer]
    columns: list[str]
    values: list[PerformerValueResponse]
    other_values: int
    events: int
    kinds: list[KindWorkResponse]
    handovers: list[HandoverResponse]
    step: Literal["day", "week", "month"]
    periods: list[PerformerPeriodResponse]
    # Eventi con date lontane dal periodo del log: non stanno nella serie.
    outside: int
