"""Quanti oggetti di ogni tipo sono legati fra loro nei dati: si conta, non si deduce la regola.

I legami sono quelli di ``linked_objects``. Fra due tipi con anche un solo oggetto dal legame incerto non si conta niente.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.eventlog.linked_objects import linked_objects
from backend.eventlog.workbench import Prepared

#: Codici mostrati per far vedere dove guardare.
EXAMPLES = 3


@dataclass(frozen=True, slots=True)
class SeenType:
    name: str
    objects: int


@dataclass(frozen=True, slots=True)
class SeenSide:
    """Per gli oggetti ``object``: quanti ne hanno zero, uno o piu' di uno di tipo ``other``."""

    object: str
    other: str
    objects: int
    without: int
    several: int
    most: int
    without_examples: tuple[str, ...]
    several_examples: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SeenObjects:
    types: tuple[SeenType, ...]
    sides: tuple[SeenSide, ...]


def seen_objects(prepared: Prepared) -> SeenObjects:
    known = prepared.answers.get(("seen_objects",))
    if known is None:
        known = prepared.answers["seen_objects",] = _seen(prepared)
    return known


def _seen(prepared: Prepared) -> SeenObjects:
    linked = linked_objects(prepared)
    sides = []
    for one, other in sorted({(min(pair), max(pair)) for pair in linked.pairs}):
        both = ((one, other, linked.pair(one, other)), (other, one, linked.pair(other, one)))
        if any(pair.unclear for _, _, pair in both):
            continue
        for name, there, pair in both:
            without = linked.codes[name] - pair.of.keys()
            several = [code for code, found in pair.of.items() if len(found) > 1]
            sides.append(SeenSide(
                object=name, other=there, objects=len(linked.codes[name]), without=len(without), several=len(several),
                most=max(map(len, pair.of.values())), without_examples=tuple(sorted(without)[:EXAMPLES]),
                several_examples=tuple(sorted(several, key=lambda code: (-len(pair.of[code]), code))[:EXAMPLES]),
            ))
    return SeenObjects(tuple([SeenType(name, len(found)) for name, found in linked.codes.items()]), tuple(sides))
