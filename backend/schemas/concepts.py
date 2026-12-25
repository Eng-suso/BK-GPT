"""Il modello a oggetti di un progetto e il suo confronto con i dati, dall'API (OC-M4)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from backend.concepts.comparison import Finding
from backend.concepts.facts import Fact, FactKind, Quantity


class StatementResponse(BaseModel):
    """Una frase delle fonti: chi la dice, dove, e le parole della fonte."""

    id: str
    text: str
    quote: str
    quote_verified: bool
    source: str
    said_by: str


class ConceptItemResponse(BaseModel):
    kind: FactKind
    name: str | None
    detail: str | None
    statement_ids: list[str]
    decision_id: str | None


class JoinedNameResponse(BaseModel):
    decision_id: str
    name: str


class ConceptObjectResponse(BaseModel):
    key: str
    name: str
    other_names: list[str]
    statement_ids: list[str]
    decision_id: str | None
    items: list[ConceptItemResponse]
    data_type: str | None
    data_type_decision_id: str | None
    joined: list[JoinedNameResponse]


class StatedQuantityResponse(BaseModel):
    quantity: Quantity | None
    statement_id: str


class LinkSideResponse(BaseModel):
    """Quanti oggetti ``other`` ha ogni ``object``."""

    object: str
    other: str
    quantity: Quantity | None
    #: Le fonti dicono quantita' diverse e il consulente non ha ancora scelto.
    disputed: bool
    stated: list[StatedQuantityResponse]
    decision_id: str | None


class RemovedFactResponse(BaseModel):
    decision_id: str
    sentence: str


class ObjectModelResponse(BaseModel):
    objects: list[ConceptObjectResponse]
    links: list[tuple[LinkSideResponse, LinkSideResponse]]
    statements: list[StatementResponse]
    removed: list[RemovedFactResponse]
    #: Affermazioni delle fonti non ancora lette per il modello.
    unread: int


class ReadSourcesResponse(BaseModel):
    read: int
    unread: int


class DecideConceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact: Fact
    accepted: bool = True
    #: La scelta che la pagina mostrava su questo punto: se nel frattempo e' cambiata, 409.
    replaces: str | None = None


class ObjectMatchResponse(BaseModel):
    key: str
    type: str
    objects: int
    chosen: bool


class QuantityCheckResponse(BaseModel):
    object: str
    other: str
    finding: Finding
    objects: int
    without: int
    several: int
    most: int
    broken: int
    examples: list[str]


class DataTypeResponse(BaseModel):
    type: str
    objects: int


class LogComparisonResponse(BaseModel):
    """Un event log del progetto davanti a cio' che le fonti dichiarano."""

    event_log_id: str
    name: str
    process_id: str
    process_name: str
    #: Perche' il confronto manca: il file non si legge.
    unreadable: str | None
    types: list[DataTypeResponse]
    matches: list[ObjectMatchResponse]
    checks: list[QuantityCheckResponse]
    undeclared: list[DataTypeResponse]


class ObjectComparisonResponse(BaseModel):
    logs: list[LogComparisonResponse]
