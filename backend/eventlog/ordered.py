"""Due rami in parallelo che quasi sempre si fanno nello stesso ordine sono in fila.

A chi ricava i blocchi basta vedere i due ordini una volta per dire che due passi sono indipendenti: poche fatture
pagate prima dell'approvazione su migliaia, e il disegno le permetterebbe tutte. Quelle poche sono deviazioni, e
l'aderenza le deve trovare.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from itertools import combinations

from backend.eventlog.discovery import Block, Groups, Trace, project, tidy

#: Fra i casi che hanno tutti e due i rami, la parte che puo' fare l'ordine contrario o mescolarli.
_SELDOM = 0.05


def in_usual_order(block: Block, log: Counter[Trace]) -> Block:
    """Il disegno con in fila i rami paralleli che hanno un ordine."""
    return tidy(_settled(block, log))


def _settled(block: Block, log: Counter[Trace]) -> Block:
    if not block.children:
        return block
    children = tuple(_settled(child, log) for child in block.children)
    if block.kind != "parallel":
        return replace(block, children=children)
    first = _first(children, log)
    groups = Groups(range(len(children)))
    for one, other in combinations(range(len(children)), 2):
        if (one, other) not in first and (other, one) not in first:
            groups.join(one, other)
    # Chi viene dopo piu' gruppi sta piu' avanti; se i conti non tornano fra tutti, l'ordine non c'e'.
    parts = sorted(groups.parts(), key=lambda part: sum((other, min(part)) in first for other in range(len(children)) if other not in part))
    if len(parts) == 1 or any((a, b) not in first for one, then in combinations(parts, 2) for a in one for b in then):
        return replace(block, children=children)
    return replace(block, kind="sequence", children=tuple(
        children[min(part)] if len(part) == 1 else replace(block, children=tuple(children[at] for at in sorted(part))) for part in parts
    ))


def _first(children: tuple[Block, ...], log: Counter[Trace]) -> set[tuple[int, int]]:
    """Le coppie di rami in cui il primo finisce quasi sempre prima che cominci il secondo."""
    steps = [child.steps() for child in children]
    found: set[tuple[int, int]] = set()
    for one, other in combinations(range(len(children)), 2):
        both = forth = back = 0
        for trace, times in project(log, steps[one] | steps[other]).items():
            mine = [at for at, step in enumerate(trace) if step in steps[one]]
            theirs = [at for at, step in enumerate(trace) if step in steps[other]]
            if mine and theirs:
                both += times
                forth += times * (mine[-1] < theirs[0])
                back += times * (theirs[-1] < mine[0])
        if both and max(forth, back) >= (1 - _SELDOM) * both:
            found.add((one, other) if forth > back else (other, one))
    return found
