"""Cio' che le persone dichiarano accanto a cio' che i dati mostrano.

Un «piu' di uno» mai visto non smentisce nessuno: i dati possono coprire un periodo breve. Un «al massimo uno»
con oggetti che ne hanno due si', e si dice quanti sono e quali.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from backend.concepts.facts import Quantity, same_name
from backend.concepts.model import ConceptModel, ConceptObject
from backend.eventlog.seen_objects import SeenObjects, SeenSide

#: ``holds``: i dati tornano. ``broken``: ci sono oggetti che non rispettano la dichiarazione. ``never_more``:
#: dichiarato piu' di uno, visto al massimo uno. ``unstated``: i dati lo mostrano, nessuno ha detto quanti.
Finding = Literal["holds", "broken", "never_more", "unstated"]


@dataclass(frozen=True, slots=True)
class LogObjects:
    """Gli oggetti di un event log del progetto."""

    log_id: str
    log_name: str
    process_id: str
    process_name: str
    seen: SeenObjects


@dataclass(frozen=True, slots=True)
class Match:
    """Il tipo dei dati che corrisponde a un oggetto dichiarato."""

    key: str
    log_id: str
    type: str
    objects: int
    chosen: bool


@dataclass(frozen=True, slots=True)
class SideCheck:
    """Una quantita' dichiarata, o nessuna, davanti ai dati di un log."""

    object: str
    other: str
    log_id: str
    finding: Finding
    seen: SeenSide
    #: Quanti oggetti non rispettano la dichiarazione, e quali.
    broken: int
    examples: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Undeclared:
    """Un tipo che i dati hanno e nessuno ha nominato."""

    log_id: str
    type: str
    objects: int


@dataclass(frozen=True, slots=True)
class Comparison:
    matches: tuple[Match, ...]
    sides: tuple[SideCheck, ...]
    undeclared: tuple[Undeclared, ...]


def breaks(quantity: Quantity, seen: SeenSide) -> tuple[int, tuple[str, ...]]:
    """Quanti oggetti smentiscono una quantita', con qualche codice."""
    count = 0
    examples: list[str] = []
    if quantity in ("one", "at_least_one") and seen.without:
        count += seen.without
        examples += seen.without_examples
    if quantity in ("one", "at_most_one") and seen.several:
        count += seen.several
        examples += seen.several_examples
    return count, tuple(examples)


def compare(model: ConceptModel, logs: Sequence[LogObjects]) -> Comparison:
    matches: list[Match] = []
    checks: list[SideCheck] = []
    undeclared: list[Undeclared] = []
    for log in logs:
        found = _matched(model.objects, log)
        matches += found
        key_of = {one.type: one.key for one in found}
        undeclared += [Undeclared(log.log_id, one.name, one.objects) for one in log.seen.types if one.name not in key_of]
        declared = {(side.object, side.other): side.quantity for link in model.links for side in link.sides}
        for seen in log.seen.sides:
            pair = (key_of.get(seen.object), key_of.get(seen.other))
            if pair[0] is None or pair[1] is None:
                continue
            quantity = declared.get((pair[0], pair[1]))
            broken, examples = breaks(quantity, seen) if quantity else (0, ())
            finding: Finding = (
                "unstated" if quantity is None else "broken" if broken
                else "never_more" if quantity in ("many", "at_least_one") and not seen.several else "holds"
            )
            checks.append(SideCheck(pair[0], pair[1], log.log_id, finding, seen, broken, examples))
    return Comparison(tuple(matches), tuple(checks), tuple(undeclared))


def _matched(objects: Sequence[ConceptObject], log: LogObjects) -> list[Match]:
    """Prima le scelte del consulente, poi i nomi uguali. Un tipo dei dati risponde a un oggetto solo."""
    free = {one.name: one.objects for one in log.seen.types}
    found = []
    for one in objects:
        wanted = one.in_data.fact.name if one.in_data else None
        if wanted in free and wanted is not None:
            found.append(Match(one.key, log.log_id, wanted, free.pop(wanted), chosen=True))
    taken = {one.key for one in found}
    for one in objects:
        # La scelta del consulente vale dove il log ha quel tipo: negli altri log resta il nome.
        if one.key in taken:
            continue
        same = next((name for name in free if any(same_name(name, mine) for mine in (one.name, *one.other_names))), None)
        if same is not None:
            found.append(Match(one.key, log.log_id, same, free.pop(same), chosen=False))
    return found
