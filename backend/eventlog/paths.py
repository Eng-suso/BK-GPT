"""Che cosa puo' succedere dopo un inizio, letto direttamente dai blocchi di un disegno.

E' la stessa precision di ``conformance.measure_precision`` (ETC, Munoz-Gama e Carmona, 2010) senza passare
dal BPMN e dalla rete: serve a confrontare centinaia di disegni di prova. Dopo ogni passo si tiene cio' che
resta da fare. Cio' che resta si ripete spesso, da un caso all'altro, e si calcola una volta sola.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from functools import cached_property

from backend.eventlog.discovery import Block, Trace

_LOOP_LINKS = ((None, 0, 1), (0, 1, 1), (1, 0, 1), (0, None, 1))
_DONE = 0


class Paths:
    """Le strade di un disegno. Un resto e' un numero: resti uguali hanno lo stesso numero."""

    def __init__(self, block: Block) -> None:
        self._ids: dict[tuple, int] = {}
        self._shapes: list[tuple] = []
        self._ends: list[bool] = []
        self._next: dict[int, dict[str, set[int]]] = {}
        self._moves: dict[frozenset[int], dict[str, frozenset[int]]] = {}
        self._id(("all", ()))  # _DONE: niente da fare.
        self._start = frozenset({self._of(block)})

    def precision(self, log: Counter[Trace]) -> float:
        """Quanto di cio' che il disegno permette succede davvero, sui passi che il disegno ha. 0 se non permette niente."""
        starts = _Prefix.of(log, self.steps)
        allowed = used = 0
        pending = [(starts, self._start)]
        while pending:
            prefix, state = pending.pop()
            if not prefix.then:
                continue
            onward = self._onward(state)
            allowed += prefix.continuing * len(onward)
            for step, following in prefix.then.items():
                if step in onward:
                    used += prefix.continuing
                    pending.append((following, onward[step]))
        return used / allowed if allowed else 0.0

    def corrections(self, trace: Trace, *, patience: int, then_only: int = 0) -> int | None:
        """Passi in piu' e in meno rispetto alla strada piu' vicina: il minimo, come ``alignment.Corrections``.

        Si va avanti una correzione alla volta, quindi un caso che segue quasi il disegno costa quasi niente.
        Dopo ``patience`` situazioni diverse si lascia (``None``), oppure si seguono solo le ``then_only``
        piu' avanti nel caso: il conto e' allora per eccesso.
        """
        size = len(trace)
        waiting = [(0, self._start)]
        seen = set(waiting)
        spent = 0
        while waiting:
            later: list[tuple[int, frozenset[int]]] = []
            for at, state in waiting:  # Si allunga mentre si legge: i passi giusti non costano.
                if at == size:
                    if any(self._ends[rest] for rest in state):
                        return spent
                elif (after := self._onward(state).get(trace[at])) is not None and (at + 1, after) not in seen:
                    seen.add((at + 1, after))
                    waiting.append((at + 1, after))
            if len(seen) > patience:
                if not then_only:
                    return None
                waiting = sorted(waiting, key=lambda reached: -reached[0])[:then_only]
            for at, state in waiting:
                if at < size and (at + 1, state) not in seen:
                    seen.add((at + 1, state))
                    later.append((at + 1, state))
                for after in self._onward(state).values():
                    if (at, after) not in seen:
                        seen.add((at, after))
                        later.append((at, after))
            waiting = later
            spent += 1
        return None

    def kept_results(self) -> int:
        return len(self._shapes) + len(self._moves)

    @cached_property
    def steps(self) -> frozenset[str]:
        return frozenset(shape[1] for shape in self._shapes if shape[0] == "step")

    def _onward(self, state: frozenset[int]) -> dict[str, frozenset[int]]:
        found = self._moves.get(state)
        if found is None:
            together: defaultdict[str, set[int]] = defaultdict(set)
            for rest in state:
                for step, rests in self._after(rest).items():
                    together[step] |= rests
            found = self._moves[state] = {step: frozenset(rests) for step, rests in together.items()}
        return found

    # I resti: ("step", nome), ("any", resti), ("row", resti in fila), ("all", resti insieme),
    # ("path", percorso, nodo, resto del nodo). Un percorso e' (figli, dove si va da ognuno).

    def _of(self, block: Block) -> int:
        if block.kind == "step":
            return self._id(("step", block.name))
        children = tuple(self._of(child) for child in block.children)
        if block.kind == "choice":
            return self._id(("any", children))
        if block.kind == "sequence":
            return self._row(children)
        if block.kind == "parallel":
            return self._all(children)
        if block.kind == "nothing":
            return _DONE
        links = _LOOP_LINKS if block.kind == "loop" else block.links
        onward = [self._reached(at, links, children) for at in (*range(len(children)), None)]
        return self._id(("path", (children, tuple(onward)), len(children), _DONE))

    def _reached(self, at: int | None, links: tuple, children: tuple[int, ...]) -> tuple[tuple[int, ...], bool]:
        """I nodi dove si puo' entrare da ``at``, saltando quelli che possono restare vuoti, e se si puo' uscire."""
        found: set[int] = set()
        out = False
        pending = [at]
        while pending:
            node = pending.pop()
            for begin, end, _ in links:
                if begin != node:
                    continue
                if end is None:
                    out = True
                elif end not in found:
                    found.add(end)
                    if self._ends[children[end]]:
                        pending.append(end)
        return tuple(sorted(found)), out

    def _row(self, rests: tuple[int, ...]) -> int:
        rests = tuple(rest for rest in rests if rest != _DONE)
        return rests[0] if len(rests) == 1 else self._id(("row", rests)) if rests else _DONE

    def _all(self, rests: tuple[int, ...]) -> int:
        rests = tuple(sorted(rest for rest in rests if rest != _DONE))
        return rests[0] if len(rests) == 1 else self._id(("all", rests)) if rests else _DONE

    def _id(self, shape: tuple) -> int:
        found = self._ids.get(shape)
        if found is None:
            found = self._ids[shape] = len(self._shapes)
            self._shapes.append(shape)
            self._ends.append(self._may_end(shape))
        return found

    def _may_end(self, shape: tuple) -> bool:
        match shape:
            case ("step", _):
                return False
            case ("any", rests):
                return any(self._ends[rest] for rest in rests)
            case ("path", (_, onward), at, rest):
                return self._ends[rest] and onward[at][1]
            case ("row" | "all", rests):
                return all(self._ends[rest] for rest in rests)
        raise AssertionError(shape)

    def _after(self, rest: int) -> dict[str, set[int]]:
        found = self._next.get(rest)
        if found is not None:
            return found
        found = defaultdict(set)
        match self._shapes[rest]:
            case ("step", name):
                found[name].add(_DONE)
            case ("any", rests):
                for one in rests:
                    for step, following in self._after(one).items():
                        found[step] |= following
            case ("row", rests):
                for at, one in enumerate(rests):
                    for step, following in self._after(one).items():
                        found[step].update(self._row((then, *rests[at + 1:])) for then in following)
                    if not self._ends[one]:
                        break
            case ("all", rests):
                for at, one in enumerate(rests):
                    for step, following in self._after(one).items():
                        found[step].update(self._all((*rests[:at], then, *rests[at + 1:])) for then in following)
            case ("path", (children, onward) as path, at, inside):
                entered = [(at, inside)]
                if self._ends[inside]:
                    entered += [(node, children[node]) for node in onward[at][0]]
                for node, one in entered:
                    for step, following in self._after(one).items():
                        found[step].update(self._id(("path", path, node, then)) for then in following)
        self._next[rest] = found
        return found


class _Prefix:
    """Un inizio comune a piu' casi: quanti vanno avanti, e con quale passo."""

    __slots__ = ("continuing", "then")

    def __init__(self) -> None:
        self.continuing = 0
        self.then: dict[str, _Prefix] = {}

    @classmethod
    def of(cls, log: Counter[Trace], steps: frozenset[str]) -> _Prefix:
        root = cls()
        for trace, times in log.items():
            node = root
            for step in trace:
                if step in steps:
                    node.continuing += times
                    node = node.then.setdefault(step, cls())
        return root
