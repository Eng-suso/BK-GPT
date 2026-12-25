"""I legami fra oggetti, detti allo stesso modo dalle persone e dai dati.

Il modello a oggetti (``backend.concepts``) e gli oggetti visti in un log (``eventlog.seen_objects``) restano le fonti:
qui si dice solo quanti per quanti, e quanto e' sostenuto.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from backend.behaviour.evidence import STRENGTH, Origin, Standing
from backend.concepts.facts import Quantity
from backend.concepts.model import ConceptModel, Side
from backend.eventlog.seen_objects import SeenObjects, SeenSide

Cardinality = Literal["1:1", "1:N", "N:1", "N:M"]


@dataclass(frozen=True, slots=True)
class ObjectLink:
    object: str
    other: str
    #: ``None`` finche' non si sanno i due versi: non si sceglie il piu' comune.
    cardinality: Cardinality | None
    origin: Origin
    standing: Standing


def described_links(model: ConceptModel) -> tuple[ObjectLink, ...]:
    names = {one.key: one.name for one in model.objects}
    return tuple(
        ObjectLink(names[one.object], names[one.other], cardinality(one.quantity, back.quantity), "described", _standing(one, back))
        for one, back in (link.sides for link in model.links)
    )


def observed_links(log: SeenObjects) -> tuple[ObjectLink, ...]:
    """Un «uno» visto nei dati vale per il periodo dei dati: che non possano essere di piu' lo dice solo chi lavora."""
    waiting: dict[tuple[str, str], SeenSide] = {}
    links: list[ObjectLink] = []
    for back in log.sides:
        one = waiting.pop((back.other, back.object), None)
        if one is None:
            waiting[back.object, back.other] = back
        else:
            links.append(ObjectLink(one.object, one.other, cardinality(_seen(one), _seen(back)), "observed", "confirmed"))
    return tuple(links)


def cardinality(each: Quantity | None, back: Quantity | None) -> Cardinality | None:
    """Quanti per quanti, dato quanti «altri» ha ogni oggetto e viceversa. ``None`` se un verso non si sa."""
    if each is None or back is None:
        return None
    several, back_several = each in ("many", "at_least_one"), back in ("many", "at_least_one")
    if several and back_several:
        return "N:M"
    return "1:N" if several else "N:1" if back_several else "1:1"


def _seen(side: SeenSide) -> Quantity:
    if side.several:
        return "many" if side.without else "at_least_one"
    return "at_most_one" if side.without else "one"


def _standing(*sides: Side) -> Standing:
    """Quanto e' sostenuto il piu' debole dei versi di cui qualcuno parla."""
    if any(side.disputed for side in sides):
        return "contradicted"
    return min((_side_standing(side) for side in sides if side.stated or side.decision), key=STRENGTH.__getitem__, default="inferred")


def _side_standing(side: Side) -> Standing:
    if side.decision:
        return "confirmed"
    # Chi nomina il legame senza dire quanti non sostiene il numero detto da un altro.
    voices = {
        one.statement.source for one in side.stated if one.statement.quote_verified and (one.quantity or side.quantity is None)
    }
    return "confirmed" if len(voices) > 1 else "declared" if voices else "inferred"
