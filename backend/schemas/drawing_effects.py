"""Che cosa cambia intorno a uno scenario: regole del processo e processi a valle."""

from typing import Literal

from pydantic import BaseModel

from backend.schemas.compliance import SavedRule
from backend.schemas.eventlog import ComparisonSpreadResponse

RuleStatus = Literal[
    "kept",  # nessun caso la viola
    "broken",  # lo scenario la viola piu' di oggi
    "as_today",  # la viola come oggi, o meno
    "condition",  # la viola piu' di oggi, ma vale solo per certi casi che la simulazione non distingue
    "people",  # il disegno non impedisce che la stessa persona faccia i due passi
    "idle",  # non riguarda piu' nessun caso: il controllo non controlla piu' niente
    "objects",  # riguarda piu' oggetti o uno stato: la simulazione segue un caso solo
    "not_drawn",  # un passo della regola non si ritrova nel disegno di oggi
]


class RuleEffectResponse(SavedRule):
    status: RuleStatus
    # Assenti solo per ``objects`` e ``not_drawn``.
    today_violated: int | None
    today_cases: int | None
    proposed_violated: int | None
    proposed_cases: int | None


class RuleEffectsResponse(BaseModel):
    # Le peggiori prima. Vuoto: il processo non ha regole.
    rules: list[RuleEffectResponse]


class DownstreamProcessResponse(BaseModel):
    process_id: str
    name: str
    from_name: str
    # Quanti passaggi piu' in la'.
    steps: int
    linked: int
    # Quanti di quei casi cominciano a processo finito: solo quelli seguono un anticipo.
    after: int
    wait: ComparisonSpreadResponse | None


class DownstreamResponse(BaseModel):
    processes: list[DownstreamProcessResponse]
