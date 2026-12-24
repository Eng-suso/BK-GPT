"""Casi veri tenuti da parte e gli stessi casi alterati: con che cosa un log giudica una scelta fatta su di lui."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import accumulate

Trace = tuple[str, ...]

#: Casi usati, e quanti (casi ed eventi) si tengono da parte per il confronto.
_TRIED_CASES, _HELD_OUT, _HELD_OUT_EVENTS = 5_000, 200, 10_000
#: Versioni alterate di ogni caso tenuto da parte: con una sola il giudizio dipende dalla fortuna.
_ALTERATIONS = 4
#: Un caso vero rifiutato pesa come due casi alterati non visti.
_FALSE_ALARM = 2


@dataclass(frozen=True, slots=True)
class Trial:
    #: I casi da cui si impara.
    used: Counter[Trace]
    real: tuple[Trace, ...]
    altered: tuple[Trace, ...]

    def worth(self, accepts: Callable[[Trace], bool]) -> float:
        """Quanto una scelta distingue i casi veri dagli alterati, fra 0 e 1."""
        return worth(sum(map(accepts, self.real)) / len(self.real), sum(map(accepts, self.altered)) / max(len(self.altered), 1))


def worth(real: float, altered: float) -> float:
    """Il valore di una scelta che accetta queste quote di casi veri e di casi alterati."""
    return real**_FALSE_ALARM * (1 - altered)


def held_out(log: Counter[Trace]) -> Trial | None:
    """Una parte dei casi per imparare e gli altri per giudicare; ``None`` se sono troppo pochi.

    Lo stesso log da' sempre la stessa divisione.
    """
    draw = random.Random(0)  # noqa: S311 - un campione ripetibile, non un segreto
    cases = [trace for trace in sorted(log) if trace for _ in range(log[trace])]
    draw.shuffle(cases)
    cases = cases[:_TRIED_CASES]
    # Casi lunghi si confrontano piu' lentamente: se ne tengono meno, a parita' di eventi.
    events = list(accumulate(map(len, cases[:min(_HELD_OUT, len(cases) // 3)])))
    held = cases[:max(sum(total <= _HELD_OUT_EVENTS for total in events), min(1, len(events)))]
    altered = alterations(held, _ALTERATIONS)
    return Trial(Counter(cases[len(held):]), tuple(held), tuple(altered)) if held and altered else None


def alterations(cases: Sequence[Trace], each: int) -> list[Trace]:
    """Piu' versioni alterate di ogni caso; sempre le stesse."""
    draw = random.Random(1)  # noqa: S311 - un campione ripetibile, non un segreto
    tried = (_altered(case, draw) for case in cases for _ in range(each))
    return [altered for altered in tried if altered is not None]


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
