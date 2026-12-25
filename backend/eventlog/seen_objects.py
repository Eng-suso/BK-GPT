"""Quanti oggetti di ogni tipo sono legati fra loro nei dati: si conta, non si deduce la regola.

Un legame conta se il file lo scrive, o se le due colonne stanno nella stessa riga con un codice ciascuna. Un
evento che elenca piu' ordini e piu' righe non dice quali righe sono di quale ordine: li' non si conta niente.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from backend.eventlog.workbench import Prepared

#: Codici mostrati per far vedere dove guardare.
EXAMPLES = 3
_Pairs = dict[tuple[str, str], set[tuple[str, str]]]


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
    log, mapping, _ = prepared.mapped()
    if prepared.table.linked is not None:
        source = prepared.table.linked.source
        types = {one.id: one.type for one in source.objects}
        codes: dict[str, set[str]] = {name: set() for name in source.object_types}
        for one in source.objects:
            codes[one.type].add(one.id)
        written: _Pairs = defaultdict(set)
        for one in source.objects:
            for link in one.links:
                if link.target in types:
                    _add(written, (one.type, one.id), (types[link.target], link.target))
        together = _together([(types[link.target], link.target) for link in event.links if link.target in types] for event in source.events)
        return _count(codes, {**together, **written})
    columns = [(item.name, prepared.table.header.index(item.column)) for item in mapping.objects]
    # Un log ripete la stessa riga di codici a ogni evento: se ne tiene una.
    rows = {
        ((mapping.case_type(), event.case_id), *((name, code) for name, at in columns if (code := prepared.table.cell(event, at))))
        for event in log.events
    }
    codes = {name: set() for name in (mapping.case_type(), *(name for name, _ in columns))}
    for row in rows:
        for name, code in row:
            codes[name].add(code)
    return _count(codes, _together(rows))


def _add(pairs: _Pairs, one: tuple[str, str], other: tuple[str, str]) -> None:
    if one[0] == other[0]:
        return
    first, second = sorted((one, other))
    pairs[first[0], second[0]].add((first[1], second[1]))


def _together(rows: Iterable[Sequence[tuple[str, str]]]) -> _Pairs:
    """Le coppie della stessa riga, solo per i tipi che non ne hanno mai due insieme."""
    pairs: _Pairs = defaultdict(set)
    several: set[str] = set()
    for row in {tuple(dict.fromkeys(row)) for row in rows}:
        kinds = [kind for kind, _ in row]
        several.update(kind for kind in kinds if kinds.count(kind) > 1)
        for position, one in enumerate(row):
            for other in row[position + 1:]:
                _add(pairs, one, other)
    return {pair: found for pair, found in pairs.items() if several.isdisjoint(pair)}


def _count(codes: dict[str, set[str]], pairs: _Pairs) -> SeenObjects:
    sides = []
    for (one, other), found in sorted(pairs.items()):
        for name, there, matched in ((one, other, found), (other, one, {(b, a) for a, b in found})):
            linked: dict[str, int] = defaultdict(int)
            for code, _ in matched:
                linked[code] += 1
            without = codes[name] - linked.keys()
            several = [code for code, count in linked.items() if count > 1]
            sides.append(SeenSide(
                object=name, other=there, objects=len(codes[name]), without=len(without), several=len(several),
                most=max(linked.values()), without_examples=tuple(sorted(without)[:EXAMPLES]),
                several_examples=tuple(sorted(several, key=lambda code: (-linked[code], code))[:EXAMPLES]),
            ))
    return SeenObjects(tuple([SeenType(name, len(found)) for name, found in codes.items()]), tuple(sides))
