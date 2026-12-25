"""Che cosa si sa del comportamento di un processo, detto allo stesso modo da un racconto e da un log.

Non e' una seconda conoscenza: si ricalcola ogni volta dal piano (``described``) o dal log (``observed``), e non si
salva. Serve a chi scopre la struttura: le relazioni che ha trovato, chi le regge e che cosa manca.

Cio' che nessuno ha detto non compare fra le relazioni: l'assenza di una prova non e' la prova di un'assenza.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal

from backend.concepts.facts import Quantity
from backend.process_understanding import ProcessFrequency, RelationKind

Origin = Literal["described", "observed"]
#: Dal piu' debole al piu' forte. ``inferred``: la struttura lo dice, nessuna fonte. ``declared``: una fonte lo dice.
#: ``confirmed``: lo dicono due fonti, il consulente o i dati. ``contradicted``: una prova almeno pari, o il consulente, dice il contrario.
#: Cio' che manca non e' una prova debole: sta in ``Gap``.
Standing = Literal["contradicted", "inferred", "declared", "confirmed"]
_STRENGTH: dict[Standing, int] = {"contradicted": 0, "inferred": 1, "declared": 2, "confirmed": 3}
Cardinality = Literal["1:1", "1:N", "N:1", "N:M"]

UNKNOWN = ProcessFrequency()

#: Relazioni che non possono valere insieme fra gli stessi due elementi, qualunque sia il verso.
_INCOMPATIBLE: frozenset[frozenset[RelationKind]] = frozenset(
    frozenset(pair)
    for pair in (
        ("exclusive", "together"),
        ("exclusive", "parallel"),
        ("exclusive", "next"),
        ("exclusive", "response"),
        ("exclusive", "unordered"),
        ("parallel", "next"),
        ("parallel", "precedes"),
    )
)
_ORDERED: frozenset[RelationKind] = frozenset(("precedes", "next"))


@dataclass(frozen=True, slots=True)
class Passage:
    """Un punto preciso di una fonte."""

    source: str
    start: int
    end: int
    quote: str

    def touches(self, other: Passage) -> bool:
        return self.source == other.source and self.start < other.end and other.start < self.end


@dataclass(frozen=True, slots=True)
class Activity:
    ref: str
    label: str
    origin: Origin
    standing: Standing
    #: ``None``: nessuno ha detto se c'e' sempre.
    presence: Literal["mandatory", "optional"] | None = None
    frequency: ProcessFrequency = UNKNOWN
    passages: tuple[Passage, ...] = ()


@dataclass(frozen=True, slots=True)
class Relation:
    source: str
    target: str
    kind: RelationKind
    origin: Origin
    standing: Standing
    condition: str | None = None
    frequency: ProcessFrequency = UNKNOWN
    passages: tuple[Passage, ...] = ()


@dataclass(frozen=True, slots=True)
class Trace:
    """Un percorso raccontato o osservato. Uno parziale non dice che cosa c'e' prima, dopo o in mezzo."""

    steps: tuple[str, ...]
    complete: bool
    origin: Origin
    condition: str | None = None
    frequency: ProcessFrequency = UNKNOWN


@dataclass(frozen=True, slots=True)
class Loop:
    steps: tuple[str, ...]
    #: Quando si ripete, e quando si smette.
    condition: str | None
    exit_condition: str | None


@dataclass(frozen=True, slots=True)
class Exceptional:
    """Cio' che interrompe o affianca un'attivita'. ``handling`` e' vuoto se nessuno ha detto come si gestisce."""

    ref: str
    label: str
    #: L'attivita' su cui scatta, se si sa.
    during: str | None
    handling: str | None


@dataclass(frozen=True, slots=True)
class Touch:
    """Un'attivita' usa o produce un oggetto."""

    activity: str
    object: str
    role: Literal["input", "output"]


@dataclass(frozen=True, slots=True)
class Gap:
    """Cio' che le fonti non dicono, come domanda aperta."""

    question: str
    about: str = ""


@dataclass(frozen=True, slots=True)
class Behaviour:
    activities: tuple[Activity, ...] = ()
    relations: tuple[Relation, ...] = ()
    traces: tuple[Trace, ...] = ()
    loops: tuple[Loop, ...] = ()
    exceptions: tuple[Exceptional, ...] = ()
    touches: tuple[Touch, ...] = ()
    gaps: tuple[Gap, ...] = ()

    @property
    def contradicted(self) -> tuple[Relation, ...]:
        return tuple(one for one in self.relations if one.standing == "contradicted")


def weighed(relations: Iterable[Relation], loops: Iterable[Loop] = ()) -> tuple[Relation, ...]:
    """Le stesse relazioni, con ``contradicted`` su quelle che una prova almeno pari smentisce.

    Una deduzione non smentisce una fonte. Due fonti che si contraddicono restano tutte e due, contraddette: la scelta
    e' del consulente. Due casi diversi non si smentiscono, e in un ciclo si passa in tutti e due i versi.
    """
    relations = tuple(relations)
    repeated = [set(loop.steps) for loop in loops]
    between: defaultdict[frozenset[str], list[Relation]] = defaultdict(list)
    for one in relations:
        between[frozenset((one.source, one.target))].append(one)

    def denied(one: Relation, pair: frozenset[str]) -> bool:
        return any(
            _STRENGTH[other.standing] >= _STRENGTH[one.standing] and _clash(one, other, looped=any(pair <= loop for loop in repeated))
            for other in between[pair]
            if other is not one
        )

    return tuple(
        replace(one, standing="contradicted") if denied(one, frozenset((one.source, one.target))) else one for one in relations
    )


def _clash(one: Relation, other: Relation, *, looped: bool) -> bool:
    if one.condition != other.condition and one.condition and other.condition:
        return False
    if {one.kind, other.kind} <= _ORDERED:
        # Un ritorno sotto condizione e' un ciclo che nessuno ha chiamato cosi'.
        return one.source == other.target and not (looped or one.condition or other.condition)
    return not looped and frozenset((one.kind, other.kind)) in _INCOMPATIBLE


def cardinality(each: Quantity | None, back: Quantity | None) -> Cardinality | None:
    """Il rapporto fra due oggetti: quanti ``altri`` ha ognuno, e viceversa. ``None`` se un verso non si sa."""
    if each is None or back is None:
        return None
    several, back_several = each in ("many", "at_least_one"), back in ("many", "at_least_one")
    if several and back_several:
        return "N:M"
    return "1:N" if several else "N:1" if back_several else "1:1"
