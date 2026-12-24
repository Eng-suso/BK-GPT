"""Il disegno «bilanciato»: spiega i casi senza aprire strade che nessuno prende.

Lo stesso log ammette molti disegni. Uno che permette tutto spiega ogni caso e non dice niente; uno
con la sola strada piu' frequente dice molto e spiega pochi casi. Si provano piu' quote di passi e di
percorsi rari, con i due metodi di ricavare i blocchi, e si tiene il disegno con la media armonica
piu' alta fra due misure note:

- **trace fitness**: 1 - correzioni / (passi del caso + strada piu' corta del disegno), media sui casi.
  Conta tutti i passi: uno lasciato fuori dal disegno e' una correzione;
- **precision**: quanto di cio' che il disegno permette succede davvero (``Paths.precision``).

Il migliore si ritocca poi un pezzo alla volta (``touch_up``), finche' la misura sale.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Collection

from backend.eventlog.adaptive import adaptive_with
from backend.eventlog.alignment import Corrections
from backend.eventlog.discovery import Block, Variants, discover, tidy
from backend.eventlog.paths import Paths
from backend.eventlog.touch_up import recounted, touch_ups

#: Un passo entra se compare almeno in questa quota di casi.
_STEP_SHARES = (0.03, 0.05, 0.10, 0.20)
#: Sotto questa quota un passaggio non decide la forma.
_RARE = (0.02, 0.05, 0.12, 0.20, 0.30)
#: Un primo confronto su pochi casi scarta i disegni lontani dal migliore; i finalisti si misurano su piu' casi.
_FIRST_CASES, _FINAL_CASES, _FINALISTS = 300, 2_000, 5
#: Un ritocco si tiene se migliora la misura almeno di tanto, e quanti se ne provano in tutto.
_WORTH, _TOUCH_UPS = 0.001, 1_500


def discover_balanced(variants: Variants) -> Block:
    """Il disegno che bilancia meglio casi spiegati e strade davvero usate. Stesso log, stesso disegno."""
    log = Counter(dict(sorted((trace, times) for trace, times in variants.items() if times)))
    having: Counter[str] = Counter()
    for trace, times in log.items():
        for step in set(trace):
            having[step] += times
    ordered = [step for step, _ in sorted(having.items(), key=lambda item: (-item[1], item[0]))]
    sample = _sample(log, _FINAL_CASES)
    first = _sample(log, _FIRST_CASES)
    tried: dict[Block, tuple[frozenset[str], int, float]] = {}
    for kept in dict.fromkeys(
        frozenset(step for step in ordered if having[step] >= share * log.total()) or frozenset(ordered[:1])
        for share in _STEP_SHARES
    ):
        visible = only(sample, kept)
        for method, mine in enumerate(_METHODS):
            for rare in _RARE:
                tried.setdefault(mine(visible, rare), (kept, method, rare))
    scores = {block: balance(block, first) for block in tried}
    best = sorted(tried, key=lambda block: -scores[block])[:_FINALISTS]
    # I finalisti si ricavano di nuovo da tutti i casi: e' il disegno che il consulente vedra'.
    whole = dict.fromkeys(_METHODS[method](only(log, kept), rare) for kept, method, rare in (tried[block] for block in best))
    drawing = max(whole, key=lambda block: balance(block, sample))
    touched = _touched_up(drawing, first)
    if balance(touched, sample) <= balance(drawing, sample):
        return drawing
    return recounted(touched, log)


def _touched_up(block: Block, log: Counter[tuple[str, ...]]) -> Block:
    """Il disegno dopo i ritocchi che, uno dopo l'altro, migliorano la misura."""
    score = balance(block, log)
    seen = {block}
    better = True
    while better:
        better = False
        for candidate in map(tidy, touch_ups(block)):
            if candidate in seen or not candidate.steps():
                continue
            if len(seen) > _TOUCH_UPS:
                return block
            seen.add(candidate)
            found = balance(candidate, log, at_least=score + _WORTH)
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


def balance(block: Block, log: Counter[tuple[str, ...]], *, at_least: float = 0.0) -> float:
    """La media armonica fra trace fitness e precision; 0 se non puo' arrivare a ``at_least``."""
    precision = Paths(block).precision(log)
    # Neanche spiegando ogni caso ci arriverebbe: la trace fitness, piu' lenta, non serve.
    if not precision or 2 * precision / (1 + precision) < at_least:
        return 0.0
    fitness = trace_fitness(block, log)
    return 2 * fitness * precision / (fitness + precision)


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
