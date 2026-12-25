"""Quali oggetti di un tipo sono legati a quali di un altro, quando i dati lo dicono.

Un legame vale se il file lo scrive. Altrimenti lo dimostra un evento che tocca un solo oggetto di uno dei due tipi:
«crea pacco» con un pacco e tre articoli li lega. Un evento con due ordini e quattro articoli non dice quali sono di
quale: se altri eventi non lo spiegano, quegli oggetti restano senza risposta (``Pair.unclear``).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from backend.eventlog.workbench import Prepared

_Row = Sequence[tuple[str, str]]


@dataclass(slots=True)
class Pair:
    """Gli oggetti di un tipo con quelli dell'altro, in un verso."""

    of: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    #: Oggetti che stanno in eventi dove non si capisce a chi sono legati.
    unclear: set[str] = field(default_factory=set)

    @property
    def known(self) -> bool:
        """Se i dati dicono qualcosa di questi due tipi insieme."""
        return bool(self.of or self.unclear)


@dataclass(frozen=True, slots=True)
class LinkedObjects:
    #: Per ogni tipo i codici dei suoi oggetti, anche senza eventi.
    codes: dict[str, set[str]]
    #: Nei due versi.
    pairs: dict[tuple[str, str], Pair]

    def pair(self, one: str, other: str) -> Pair:
        return self.pairs.get((one, other)) or Pair()


def linked_objects(prepared: Prepared) -> LinkedObjects:
    known = prepared.answers.get(("linked_objects",))
    if known is None:
        known = prepared.answers["linked_objects",] = _read(prepared)
    return known


def _read(prepared: Prepared) -> LinkedObjects:
    log, mapping, _ = prepared.mapped()
    if prepared.table.linked is not None:
        source = prepared.table.linked.source
        types = {one.id: one.type for one in source.objects}
        codes: dict[str, set[str]] = {name: set() for name in source.object_types}
        for one in source.objects:
            codes[one.type].add(one.id)
        written: dict[tuple[str, str], Pair] = {}
        for one in source.objects:
            for link in one.links:
                if link.target in types:
                    _join(written, (one.type, one.id), (types[link.target], link.target))
        together = _together([(types[link.target], link.target) for link in event.links if link.target in types] for event in source.events)
        # Dove il file scrive i legami fra due tipi, valgono quelli.
        return LinkedObjects(codes, {**together, **written})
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
    return LinkedObjects(codes, _together(rows))


def _join(pairs: dict[tuple[str, str], Pair], one: tuple[str, str], other: tuple[str, str]) -> None:
    if one[0] == other[0]:
        return
    for (kind, code), (there, linked) in ((one, other), (other, one)):
        pairs.setdefault((kind, there), Pair()).of[code].add(linked)


def _together(rows: Iterable[_Row]) -> dict[tuple[str, str], Pair]:
    pairs: dict[tuple[str, str], Pair] = {}
    crowded: list[tuple[str, list[str], str, list[str]]] = []
    for row in {tuple(dict.fromkeys(row)) for row in rows}:
        by_type: dict[str, list[str]] = {}
        for kind, code in row:
            by_type.setdefault(kind, []).append(code)
        kinds = list(by_type.items())
        for position, (one, ones) in enumerate(kinds):
            for other, others in kinds[position + 1:]:
                if len(ones) > 1 and len(others) > 1:
                    crowded.append((one, ones, other, others))
                    continue
                for code in ones:
                    for linked in others:
                        _join(pairs, (one, code), (other, linked))
    unclear: list[tuple[tuple[str, str], str]] = []
    for one, ones, other, others in crowded:
        for kind, codes, there, around in ((one, ones, other, others), (other, others, one, ones)):
            known = pairs.get((kind, there))
            alone = [code for code in codes if known is None or known.of.get(code, set()).isdisjoint(around)]
            if alone:
                # Un articolo senza ordine puo' essere di uno qualunque degli ordini dell'evento, anche di chi ne ha gia'.
                unclear += [((kind, there), code) for code in alone] + [((there, kind), code) for code in around]
    for key, code in unclear:
        pairs.setdefault(key, Pair()).unclear.add(code)
    return pairs
