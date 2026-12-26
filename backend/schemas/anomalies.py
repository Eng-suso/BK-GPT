"""Gli oggetti insoliti di un log, e che cosa si accompagna a un esito."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from backend.eventlog.anomalies import ReasonKind
from backend.eventlog.associations import FactorKind, OutcomeKind, Role


class _Read(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ReasonResponse(_Read):
    """``seen`` su ``among`` fanno cosi': oggetti, attese (``wait``) o eventi della persona (``performer``)."""

    kind: ReasonKind
    name: str
    other: str
    seen: int
    among: int
    # Secondi (``wait``) o oggetti collegati (``linked``), e quelli soliti.
    value: float | None
    usual: float | None
    row: int | None


class AnomalyResponse(_Read):
    object: str
    reasons: list[ReasonResponse]


class ReasonCount(BaseModel):
    kind: ReasonKind
    objects: int


class EventLogAnomaliesResponse(BaseModel):
    object_type: str
    choices: list[str]
    objects: int
    concluded: int
    closed_by: list[str]
    # Oggetti segnalati in tutto, e quanti hanno ogni motivo: uno puo' averne piu' d'uno.
    flagged: int
    kinds: list[ReasonCount]
    # Quelli del motivo chiesto, e la pagina.
    total: int
    found: list[AnomalyResponse]


class FactorResponse(_Read):
    kind: FactorKind
    name: str
    value: str
    above: float | None


class AssociationResponse(_Read):
    factor: FactorResponse
    having: int
    having_outcome: int
    others: int
    others_outcome: int
    difference: float
    margin: tuple[float, float]
    role: Role
    other: FactorResponse | None
    adjusted: float | None
    same: list[FactorResponse]
    examples: list[str]


class OutcomeResponse(_Read):
    kind: OutcomeKind
    seconds: float | None
    activity: str | None


class EventLogAssociationsResponse(_Read):
    object_type: str
    choices: list[str]
    outcome: OutcomeResponse
    steps: list[str]
    objects: int
    with_outcome: int
    unknown: int
    looked_at: int
    found: list[AssociationResponse]
