"""Se un disegno permette un caso, chiesto a ogni blocco per la sua parte.

Rami senza passi in comune si controllano ognuno per conto suo. I pezzi di caso che arrivano a un blocco sono pochi e
si ripetono, da un caso all'altro e da un disegno all'altro: ogni blocco ricorda le risposte che ha gia' dato.
Le risposte sono quelle di ``Paths.admits``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cached_property
from itertools import chain, pairwise, takewhile
from math import inf

from backend.eventlog.discovery import Block, Trace
from backend.eventlog.paths import LOOP_LINKS, Paths, entered_from


class Verdicts:
    """Le risposte dei blocchi visti finora."""

    def __init__(self) -> None:
        self._known: dict[Block, _Verdict] = {}

    def admitted(self, drawing: Block, cases: Iterable[tuple[Trace, int]], *, at_most: float = inf, refusing: float = inf) -> int:
        """Quanti casi il disegno permette, contando quante volte capita ognuno.

        Smette di contare superati ``at_most`` casi permessi, o ``refusing`` rifiutati.
        """
        admits = self._of(drawing).admits
        found = refused = 0
        for case, times in cases:
            if admits(case):
                found += times
                if found > at_most:
                    break
            else:
                refused += times
                if refused > refusing:
                    break
        return found

    def _of(self, block: Block) -> _Verdict:
        found = self._known.get(block)
        if found is None:
            found = self._known[block] = _Verdict(block, [self._of(child) for child in block.children], self._of)
        return found


class _Verdict:
    """Le risposte di un blocco."""

    def __init__(self, block: Block, children: list[_Verdict], of: Callable[[Block], _Verdict]) -> None:
        self._block, self._children, self._of = block, children, of
        self.steps: frozenset[str] = frozenset({block.name}) if block.kind == "step" else frozenset().union(
            *(child.steps for child in children))
        #: Un passo che sta in due figli non dice in quale dei due e' il caso.
        self._apart = sum(len(child.steps) for child in children) == len(self.steps)
        self._given: dict[Trace, bool] = {}

    def admits(self, trace: Trace) -> bool:
        found = self._given.get(trace)
        if found is None:
            found = self._given[trace] = (
                (not trace or trace[0] in self._first) and self.steps.issuperset(trace) and self._judge(trace)
            )
        return found

    @cached_property
    def _first(self) -> frozenset[str]:
        """I passi con cui puo' cominciare."""
        if self._block.kind in ("sequence", "loop", "flow"):
            return self._onward[None].steps
        return self.steps if self._block.kind == "step" else frozenset().union(*(child._first for child in self._children))

    def _judge(self, trace: Trace) -> bool:
        kind = self._block.kind
        if kind == "nothing":
            return not trace
        if kind == "step":
            return len(trace) == 1
        if kind == "choice":
            return any(child.admits(trace) for child in self._children)
        if kind == "parallel":
            if len(self._branches) == 1:
                return self._paths.admits(trace)
            return all(branch.admits(tuple(filter(branch.steps.__contains__, trace))) for branch in self._branches)
        if kind == "sequence" and self._apart:
            return self._in_order(trace)
        return self._visits(trace)

    @cached_property
    def _branches(self) -> list[_Verdict]:
        """I rami che vanno insieme, uniti quando hanno un passo in comune: ogni gruppo si controlla per conto suo."""
        if self._apart:
            return self._children
        groups: list[list[_Verdict]] = []
        for child in self._children:
            sharing = [group for group in groups if any(child.steps & other.steps for other in group)]
            groups = [group for group in groups if group not in sharing]
            groups.append([*chain.from_iterable(sharing), child])
        if len(groups) == 1:
            return [self]
        return [
            group[0] if len(group) == 1 else self._of(Block("parallel", self._block.times, children=tuple(child._block for child in group)))
            for group in groups
        ]

    @cached_property
    def _paths(self) -> Paths:
        return Paths(self._block)

    def _in_order(self, trace: Trace) -> bool:
        begin = 0
        for child in self._children:
            mine = tuple(takewhile(child.steps.__contains__, trace[begin:]))
            if not child.admits(mine):
                return False
            begin += len(mine)
        return begin == len(trace)

    @cached_property
    def _onward(self) -> dict[int | None, _Onward]:
        """Che cosa viene dopo ogni figlio, e all'inizio (``None``)."""
        size = len(self._children)
        links: tuple[tuple[int | None, int | None, int], ...] = self._block.links
        if self._block.kind == "loop":
            links = LOOP_LINKS
        elif self._block.kind == "sequence":
            links = tuple((begin, end, 1) for begin, end in pairwise([None, *range(size), None]))
        found: dict[int | None, _Onward] = {}
        for at in (None, *range(size)):
            doors, out = entered_from(at, links, lambda child: self._children[child].admits(()))
            found[at] = _Onward(doors, out, frozenset().union(*(self._children[door]._first for door in doors)))
        return found

    def _visits(self, trace: Trace) -> bool:
        """Se il caso si divide in visite ai figli, una dopo l'altra come dicono i collegamenti."""
        if not trace:
            return self._onward[None].out
        size = len(trace)
        # In quali figli si puo' entrare a ogni punto del caso.
        doors: list[set[int]] = [set() for _ in trace]
        doors[0] |= self._onward[None].doors
        for begin, entering in enumerate(doors):
            for at in entering:
                child, onward = self._children[at], self._onward[at]
                if trace[begin] not in child._first:
                    continue
                inside, following, reached = child.steps, onward.steps, onward.doors
                # Un passo solo occupa un posto solo: non serve provare a farlo durare di piu'.
                last = begin + 1 if child._block.kind == "step" else size
                for end in range(begin + 1, last + 1):
                    if trace[end - 1] not in inside:
                        break
                    if end == size:
                        if onward.out and child.admits(trace[begin:]):
                            return True
                    elif trace[end] in following and not doors[end] >= reached and child.admits(trace[begin:end]):
                        doors[end] |= reached
        return False


@dataclass(frozen=True, slots=True)
class _Onward:
    """Dopo un figlio: in quali si puo' entrare, se si puo' uscire, e con quali passi si comincia dove si entra."""

    doors: set[int]
    out: bool
    steps: frozenset[str]
