"""Casi veri tenuti da parte e gli stessi casi alterati: con che cosa un log giudica una scelta fatta su di lui."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import accumulate
from math import inf

from backend.eventlog.discovery import Block
from backend.eventlog.paths import Paths, Starts
from backend.eventlog.verdicts import Verdicts

Trace = tuple[str, ...]

#: Casi usati, e quanti (casi ed eventi) si tengono da parte per il confronto.
_TRIED_CASES, _HELD_OUT, _HELD_OUT_EVENTS = 5_000, 200, 10_000
#: Versioni alterate di ogni caso tenuto da parte: con una sola il giudizio dipende dalla fortuna.
_ALTERATIONS = 4
#: Per l'esame piu' largo: casi gia' visti e alterazioni di ognuno.
_WIDER_CASES, _WIDER_ALTERATIONS = 1_500, 2
#: Un caso vero rifiutato pesa come due casi alterati non visti.
FALSE_ALARM = 2


@dataclass(frozen=True)
class Trial:
    #: I casi da cui si impara.
    used: Counter[Trace]
    real: tuple[Trace, ...]
    altered: tuple[Trace, ...]

    def worth(self, drawing: Block, *, beat: float = -1.0) -> float:
        """Quanto un disegno distingue i casi veri dagli alterati, fra 0 e 1.

        Se non puo' superare ``beat`` si ferma prima: torna un valore che non lo supera, non il suo.
        """
        verdicts, reals, altered = self._judging
        # Mezzo caso di margine: un arrotondamento non deve decidere fra due disegni pari.
        too_many = len(self.real) * (1 - beat ** (1 / FALSE_ALARM)) + 0.5 if beat > 0 else inf
        real = verdicts.admitted(drawing, reals, refusing=too_many) / len(self.real)
        if (best := worth(real, 0)) <= beat:
            return best
        enough = len(self.altered) * (1 - beat / best) + 0.5 if beat > 0 else inf
        found = worth(real, verdicts.admitted(drawing, altered, at_most=enough) / len(self.altered))
        if found > beat:
            # Il prossimo si confronta con questo: davanti i casi su cui sbaglia, che dicono prima se fa peggio.
            reals.sort(key=lambda case: verdicts.admitted(drawing, [case]) > 0)
            altered.sort(key=lambda case: verdicts.admitted(drawing, [case]) == 0)
        return found

    def precision(self, drawing: Block) -> float:
        """Quanto di cio' che il disegno permette succede nei casi da cui si impara."""
        return Paths(drawing).precision(self.used, starts=self._used)

    @cached_property
    def cases(self) -> Counter[Trace]:
        """I casi veri tenuti da parte, contati."""
        return Counter(self.real)

    def admitted(self, drawing: Block, cases: Mapping[Trace, int]) -> int:
        """Quanti di questi casi il disegno permette."""
        return self._judging[0].admitted(drawing, cases.items())

    @cached_property
    def _judging(self) -> tuple[Verdicts, list[tuple[Trace, int]], list[tuple[Trace, int]]]:
        return Verdicts(), list(self.cases.items()), list(Counter(self.altered).items())

    @cached_property
    def wider(self) -> Trial:
        """Un esame con molti piu' casi: anche quelli da cui si e' imparato, alterati di nuovo."""
        learned = sorted(self.used.elements())
        random.Random(2).shuffle(learned)  # noqa: S311 - un campione ripetibile, non un segreto
        real = tuple(learned[:_WIDER_CASES]) + self.real
        return Trial(self.used, real, tuple(alterations(real, _WIDER_ALTERATIONS)))

    @cached_property
    def _used(self) -> Starts:
        return Starts.of(self.used)


def worth(real: float, altered: float) -> float:
    """Il valore di una scelta che accetta queste quote di casi veri e di casi alterati."""
    return real**FALSE_ALARM * (1 - altered)


def held_out(log: Counter[Trace], *, turn: int = 0) -> Trial | None:
    """Una parte dei casi per imparare e gli altri per giudicare; ``None`` se sono troppo pochi.

    Lo stesso log da' sempre la stessa divisione. ``turn``: un altro gruppo di casi da parte, mai due volte lo stesso caso.
    """
    draw = random.Random(0)  # noqa: S311 - un campione ripetibile, non un segreto
    cases = [trace for trace in sorted(log) if trace for _ in range(log[trace])]
    draw.shuffle(cases)
    cases = cases[:_TRIED_CASES]
    # Il gruppo da tenere da parte va davanti.
    skipped = turn * min(_HELD_OUT, len(cases) // 3)
    cases = cases[skipped:] + cases[:skipped]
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
