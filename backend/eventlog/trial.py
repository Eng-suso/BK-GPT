"""Casi veri tenuti da parte e gli stessi casi alterati: con che cosa un log giudica una scelta fatta su di lui."""

from __future__ import annotations

import random
from collections import Counter
from itertools import accumulate

Trace = tuple[str, ...]

#: Casi usati, e quanti (casi ed eventi) si tengono da parte per il confronto.
_TRIED_CASES, _HELD_OUT, _HELD_OUT_EVENTS = 5_000, 200, 10_000


def held_out(log: Counter[Trace]) -> tuple[Counter[Trace], list[tuple[Trace, Trace]]]:
    """Una parte dei casi per imparare, e per ognuno degli altri il caso vero con la sua versione alterata.

    Lo stesso log da' sempre la stessa divisione.
    """
    draw = random.Random(0)  # noqa: S311 - un campione ripetibile, non un segreto
    cases = [trace for trace in sorted(log) if trace for _ in range(log[trace])]
    draw.shuffle(cases)
    cases = cases[:_TRIED_CASES]
    # Casi lunghi si confrontano piu' lentamente: se ne tengono meno, a parita' di eventi.
    events = list(accumulate(map(len, cases[:min(_HELD_OUT, len(cases) // 3)])))
    held = cases[:max(sum(total <= _HELD_OUT_EVENTS for total in events), min(1, len(events)))]
    pairs = [(case, altered) for case in held if (altered := _altered(case, draw)) is not None]
    return Counter(cases[len(held):]), pairs


def _altered(case: Trace, draw: random.Random) -> Trace | None:
    """Lo stesso caso con un passo tolto, spostato o ripetuto; ``None`` se non cambia mai."""
    for _ in range(10):
        steps = list(case)
        at = draw.randrange(len(steps))
        kind = draw.random()
        step = steps[at]
        if kind < 0.6:
            del steps[at]
        if kind >= 0.4:
            steps.insert(draw.randrange(len(steps) + 1), step)
        if tuple(steps) != case:
            return tuple(steps)
    return None
