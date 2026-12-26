"""Quanto un disegno bilancia i casi che spiega e le strade che nessuno prende.

Uno che permette tutto spiega ogni caso e non dice niente; uno con la sola strada piu' frequente dice molto e spiega
pochi casi. La misura e' la media armonica fra copertura e precision. La copertura e' la media di due quote:

- **trace fitness**: 1 - correzioni / (passi del caso + strada piu' corta del disegno), media sui casi.
  Conta tutti i passi: uno lasciato fuori dal disegno e' una correzione;
- **casi seguiti per intero**: senza, un giro che fa meta' dei casi si potrebbe togliere, perche' a ogni
  caso costa poche correzioni; per chi legge, meta' dei casi normali non ci starebbero.

La precision dice quanto di cio' che il disegno permette succede davvero (``Paths.precision``). Un disegno che non
comincia come cominciano piu' spesso i casi non si sceglie.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Collection, Iterable

from backend.eventlog.alignment import Corrections
from backend.eventlog.discovery import Block
from backend.eventlog.paths import Paths

#: Un primo confronto su pochi casi scarta i disegni lontani dal migliore; i finalisti si misurano su piu' casi.
_FIRST_CASES, _FINAL_CASES = 300, 2_000
#: Quanto puo' valere in meno un disegno piu' semplice.
_SIMPLER = 0.01
#: Con casi lunghi il primo confronto ne legge meno, a parita' di passi; mai meno di 100.
_FIRST_EVENTS = 5_000
#: Situazioni guardate per ogni caso di prova, e quante se ne seguono dopo.
_PATIENCE, _THEN_ONLY = 300, 10


def best_balanced(drawings: Iterable[Block], log: Counter[tuple[str, ...]]) -> Block:
    """Il disegno piu' semplice fra quelli che valgono quasi quanto il migliore. A parita', il migliore."""
    sample = _sample(log, _FINAL_CASES)
    length = sum(len(trace) * times for trace, times in log.items()) / log.total()
    first = _sample(log, max(100, min(_FIRST_CASES, int(_FIRST_EVENTS / max(length, 1)))))
    finalists = _near_best(dict.fromkeys(drawings), first, 2 * _SIMPLER)
    # Con il minimo di casi il primo confronto sbaglia di qualche centesimo: chi resta si misura di nuovo.
    good = _near_best(finalists, sample, _SIMPLER)
    return min(good, key=lambda block: (_size(block), -good[block]))


def _near_best(drawings: Iterable[Block], log: Counter[tuple[str, ...]], within: float) -> dict[Block, float]:
    """I disegni che stanno al massimo ``within`` sotto il migliore, con la loro misura."""
    scores: dict[Block, float] = {}
    best = 0.0
    for block in drawings:
        scores[block] = _trial(block, log, at_least=best - within)
        best = max(best, scores[block])
    return {block: score for block, score in scores.items() if score >= best - within}


def _size(block: Block) -> int:
    """Quanto c'e' da leggere: riquadri e frecce."""
    ways = {"choice": 2 * len(block.children), "parallel": 2 * len(block.children), "loop": 3, "flow": len(block.links)}
    return ways.get(block.kind, 1) + sum(map(_size, block.children))


def only(log: Counter[tuple[str, ...]], kept: Collection[str]) -> Counter[tuple[str, ...]]:
    """Gli stessi casi con i soli passi ``kept``."""
    visible: Counter[tuple[str, ...]] = Counter()
    for trace, times in log.items():
        visible[tuple(step for step in trace if step in kept)] += times
    return visible


def balance(block: Block, log: Counter[tuple[str, ...]]) -> float:
    """La media armonica fra trace fitness e precision."""
    return _harmonic(trace_fitness(block, log), Paths(block).precision(log))


def _harmonic(one: float, other: float) -> float:
    return 2 * one * other / (one + other) if one + other else 0.0


def _trial(block: Block, log: Counter[tuple[str, ...]], *, at_least: float = 0.0) -> float:
    """La media armonica fra copertura e precision: 0 appena non puo' piu' arrivare a ``at_least``.

    I casi molto lontani dal disegno si contano per eccesso: cercarne il minimo costerebbe minuti.
    """
    paths = Paths(block)
    known = block.steps()
    if not _starts_as_usual(paths, known, log):
        return 0.0
    precision = paths.precision(log)
    shortest = _cost(paths, ())
    covered = 1.0
    if _harmonic(covered, precision) < at_least:
        return 0.0
    for trace, times in log.most_common():
        kept = tuple(step for step in trace if step in known)
        cost = _cost(paths, kept) + len(trace) - len(kept)
        covered -= times / log.total() * (cost / max(len(trace) + shortest, 1) + (cost > 0)) / 2
        if _harmonic(max(covered, 0.0), precision) < at_least:
            return 0.0
    return _harmonic(max(covered, 0.0), precision)


def _starts_as_usual(paths: Paths, known: Collection[str], log: Counter[tuple[str, ...]]) -> bool:
    """Se il disegno ammette l'inizio piu' frequente.

    La precision non guarda piu' un caso da dove esce dal disegno: tagliare via l'inizio di quasi tutti la farebbe salire.
    """
    starts: Counter[str] = Counter()
    for trace, times in log.items():
        if (step := next((step for step in trace if step in known), None)) is not None:
            starts[step] += times
    return not starts or paths.can_start(min(starts, key=lambda step: (-starts[step], step)))


def _cost(paths: Paths, trace: tuple[str, ...]) -> int:
    found = paths.corrections(trace, patience=_PATIENCE, then_only=_THEN_ONLY)
    return len(trace) if found is None else found


def trace_fitness(block: Block, log: Counter[tuple[str, ...]]) -> float:
    corrections, known = Corrections(block), block.steps()
    shortest = corrections.of(())
    total = 0.0
    for trace, times in log.items():
        kept = tuple(step for step in trace if step in known)
        cost = corrections.of(kept) + len(trace) - len(kept)
        total += times * (1 - cost / max(len(trace) + shortest, 1))
    return total / log.total()


def _sample(log: Counter[tuple[str, ...]], size: int) -> Counter[tuple[str, ...]]:
    if log.total() <= size:
        return log
    traces = list(log)
    picked = random.Random(0).sample(traces, size, counts=[log[trace] for trace in traces])  # noqa: S311 - ripetibile
    return Counter(dict(sorted(Counter(picked).items())))
