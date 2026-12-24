"""Se un disegno permette un caso, chiesto a ogni blocco per la sua parte.

Rami senza passi in comune si controllano ognuno per conto suo. I pezzi di caso che arrivano a un blocco sono pochi e
si ripetono, da un caso all'altro e da un disegno all'altro: ogni blocco ricorda le risposte che ha gia' dato.
Le risposte sono quelle di ``Paths.admits``.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import takewhile
from math import inf

from backend.eventlog.discovery import Block, Trace
from backend.eventlog.paths import Paths


class Verdicts:
    """Le risposte dei blocchi visti finora."""

    def __init__(self) -> None:
        self._known: dict[Block, _Verdict] = {}

    def admitted(self, drawing: Block, cases: Iterable[tuple[Trace, int]], *, at_most: float = inf) -> int:
        """Quanti casi il disegno permette, contando quante volte capita ognuno. Superato ``at_most`` smette di contare."""
        admits = self._of(drawing).admits
        found = 0
        for case, times in cases:
            if admits(case):
                found += times
                if found > at_most:
                    break
        return found

    def _of(self, block: Block) -> _Verdict:
        found = self._known.get(block)
        if found is None:
            found = self._known[block] = _Verdict(block, [self._of(child) for child in block.children])
        return found


class _Verdict:
    """Le risposte di un blocco."""

    def __init__(self, block: Block, children: list[_Verdict]) -> None:
        self._block, self._children = block, children
        self.steps: frozenset[str] = frozenset({block.name}) if block.kind == "step" else frozenset().union(
            *(child.steps for child in children))
        # Un passo che sta in due rami non dice in quale ramo e' il caso: allora si seguono tutte le strade insieme.
        apart = sum(len(child.steps) for child in children) == len(self.steps)
        self._kind = block.kind if block.kind == "choice" or (block.kind in ("sequence", "parallel") and apart) else None
        self._paths: Paths | None = None
        self._given: dict[Trace, bool] = {}

    def admits(self, trace: Trace) -> bool:
        found = self._given.get(trace)
        if found is None:
            found = self._given[trace] = self.steps.issuperset(trace) and self._judge(trace)
        return found

    def _judge(self, trace: Trace) -> bool:
        if self._kind == "choice":
            return any(child.admits(trace) for child in self._children)
        if self._kind == "parallel":
            return all(child.admits(tuple(filter(child.steps.__contains__, trace))) for child in self._children)
        if self._kind == "sequence":
            begin = 0
            for child in self._children:
                mine = tuple(takewhile(child.steps.__contains__, trace[begin:]))
                if not child.admits(mine):
                    return False
                begin += len(mine)
            return begin == len(trace)
        if self._paths is None:
            self._paths = Paths(self._block)
        return self._paths.admits(trace)
