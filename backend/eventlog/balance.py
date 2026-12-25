"""Il disegno «bilanciato»: spiega i casi senza aprire strade che nessuno prende.

Lo stesso log ammette molti disegni. Uno che permette tutto spiega ogni caso e non dice niente; uno
con la sola strada piu' frequente dice molto e spiega pochi casi. Si provano piu' quote di passi e di
percorsi rari, con i due metodi di ricavare i blocchi, e si tiene il disegno con la media armonica
piu' alta fra copertura e precision. La copertura e' la media di due quote:

- **trace fitness**: 1 - correzioni / (passi del caso + strada piu' corta del disegno), media sui casi.
  Conta tutti i passi: uno lasciato fuori dal disegno e' una correzione;
- **casi seguiti per intero**: senza, un giro che fa meta' dei casi si potrebbe togliere, perche' a ogni
  caso costa poche correzioni; per chi legge, meta' dei casi normali sarebbero deviazioni.

La precision dice quanto di cio' che il disegno permette succede davvero (``Paths.precision``). Un disegno che non
comincia come cominciano piu' spesso i casi non si sceglie.

Il migliore si ritocca poi un pezzo alla volta (``touch_up``), finche' la misura sale. Alla fine i rami paralleli
che quasi sempre si fanno nello stesso ordine tornano in fila (``ordered``).
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Collection

from backend.eventlog.adaptive import adaptive_with
from backend.eventlog.alignment import Corrections
from backend.eventlog.discovery import Block, Variants, discover, tidy
from backend.eventlog.ordered import in_usual_order
from backend.eventlog.paths import Paths
from backend.eventlog.skipped import skipped_together
from backend.eventlog.touch_up import recounted, touch_ups

#: Un passo entra se compare almeno in questa quota di casi.
_STEP_SHARES = (0.03, 0.05, 0.10, 0.20)
#: Sotto questa quota un passaggio non decide la forma.
_RARE = (0.02, 0.05, 0.12, 0.20, 0.30)
#: Un primo confronto su pochi casi scarta i disegni lontani dal migliore; i finalisti si misurano su piu' casi.
_FIRST_CASES, _FINAL_CASES, _FINALISTS = 300, 2_000, 5
#: Con casi lunghi il primo confronto ne legge meno, a parita' di passi; mai meno di 100.
_FIRST_EVENTS = 5_000
#: Un ritocco si tiene se migliora la misura almeno di tanto, e quanti se ne provano in tutto.
_WORTH, _TOUCH_UPS = 0.001, 1_500
#: Ogni ritocco rilegge i casi di prova: con casi da migliaia di passi se ne provano meno, o non finirebbe mai.
_TOUCH_UP_EVENTS = 2_500_000
#: Situazioni guardate per ogni caso di prova, e quante se ne seguono dopo.
_PATIENCE, _THEN_ONLY = 300, 10


def discover_balanced(variants: Variants) -> Block:
    """Il disegno che bilancia meglio casi spiegati e strade davvero usate. Stesso log, stesso disegno."""
    log = Counter(dict(sorted((trace, times) for trace, times in variants.items() if times)))
    having: Counter[str] = Counter()
    for trace, times in log.items():
        for step in set(trace):
            having[step] += times
    ordered = [step for step, _ in sorted(having.items(), key=lambda item: (-item[1], item[0]))]
    sample = _sample(log, _FINAL_CASES)
    length = sum(len(trace) * times for trace, times in log.items()) / log.total()
    first = _sample(log, max(100, min(_FIRST_CASES, int(_FIRST_EVENTS / max(length, 1)))))
    tried: dict[Block, tuple[frozenset[str], int, float, bool]] = {}
    for kept in dict.fromkeys(
        frozenset(step for step in ordered if having[step] >= share * log.total()) or frozenset(ordered[:1])
        for share in _STEP_SHARES
    ):
        visible = only(sample, kept)
        for method, mine in enumerate(_METHODS):
            for rare in _RARE:
                found = mine(visible, rare)
                tried.setdefault(found, (kept, method, rare, False))
                tried.setdefault(skipped_together(found, visible), (kept, method, rare, True))
    scores: dict[Block, float] = {}
    for block in tried:
        leaders = sorted(scores.values(), reverse=True)[:_FINALISTS]
        scores[block] = _trial(block, first, at_least=leaders[-1] if len(leaders) == _FINALISTS else 0.0)
    best = sorted(tried, key=lambda block: -scores[block])[:_FINALISTS]
    # I finalisti si ricavano di nuovo da tutti i casi: e' il disegno che il consulente vedra'.
    whole = dict.fromkeys(_again(only(log, kept), method, rare, together) for kept, method, rare, together in (tried[block] for block in best))
    drawing = max(whole, key=lambda block: _trial(block, sample))
    touched = _touched_up(drawing, first)
    if _trial(touched, sample) <= _trial(drawing, sample):
        return in_usual_order(drawing, log)
    return in_usual_order(recounted(touched, log), log)


def _again(log: Counter[tuple[str, ...]], method: int, rare: float, together: bool) -> Block:
    found = _METHODS[method](log, rare)
    return skipped_together(found, log) if together else found


def _touched_up(block: Block, log: Counter[tuple[str, ...]]) -> Block:
    """Il disegno dopo i ritocchi che, uno dopo l'altro, migliorano la misura."""
    score = _trial(block, log)
    seen = {block}
    enough = min(_TOUCH_UPS, _TOUCH_UP_EVENTS // max(sum(len(trace) * times for trace, times in log.items()), 1))
    better = True
    while better:
        better = False
        for candidate in map(tidy, touch_ups(block)):
            if candidate in seen or not candidate.steps():
                continue
            if len(seen) > enough:
                return block
            seen.add(candidate)
            found = _trial(candidate, log, at_least=score + _WORTH)
            if found >= score + _WORTH:
                block, score, better = candidate, found, True
                break
    return block


_METHODS = (adaptive_with, lambda log, rare: discover(log, rare=rare))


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
