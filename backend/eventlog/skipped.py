"""Pezzi vicini e facoltativi che si saltano sempre insieme sono un pezzo facoltativo solo.

Chi ricava i blocchi divide prima la fila e poi guarda ogni pezzo da se': chi parte gia' con la richiesta approvata
salta la creazione e l'approvazione, e il disegno direbbe che si puo' saltare anche una sola delle due.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from itertools import groupby

from backend.eventlog.discovery import Block, Trace

#: Fra i casi che hanno uno dei due pezzi, quanti possono non avere l'altro.
_SELDOM = 0.05


def skipped_together(block: Block, log: Counter[Trace]) -> Block:
    """Il disegno con i pezzi che si saltano insieme sotto una scelta sola."""
    if not block.children:
        return block
    children = [skipped_together(child, log) for child in block.children]
    if block.kind != "sequence":
        return replace(block, children=tuple(children))
    # Lo stesso numero a chi si salta con quello prima.
    runs = [0]
    for one, other in zip(children, children[1:], strict=False):
        runs.append(runs[-1] + (not (_optional(one) and _optional(other) and _agree(one, other, log))))
    parts = [[child for _, child in run] for _, run in groupby(zip(runs, children, strict=True), key=lambda item: item[0])]
    joined = [run[0] if len(run) == 1 else _one_choice(run) for run in parts]
    return joined[0] if len(joined) == 1 else replace(block, children=tuple(joined))


def _optional(block: Block) -> bool:
    return block.kind == "choice" and any(child.kind == "nothing" for child in block.children)


def _agree(one: Block, other: Block, log: Counter[Trace]) -> bool:
    mine, theirs = one.steps(), other.steps()
    either = both = 0
    for trace, times in log.items():
        steps = set(trace)
        first, second = bool(steps & mine), bool(steps & theirs)
        either += times * (first or second)
        both += times * (first and second)
    return both >= (1 - _SELDOM) * either


def _one_choice(run: list[Block]) -> Block:
    inside = []
    for block in run:
        done = tuple(child for child in block.children if child.kind != "nothing")
        inside.append(done[0] if len(done) == 1 else replace(block, times=sum(child.times for child in done), children=done))
    times = max(block.times for block in run)
    taken = max(block.times for block in inside)
    return Block("choice", times, children=(Block("sequence", taken, children=tuple(inside)), Block("nothing", max(times - taken, 0))))
