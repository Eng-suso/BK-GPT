"""Che cosa puo' succedere dopo un inizio, letto direttamente dai blocchi di un disegno.

E' la stessa precision di ``conformance.measure_precision`` (ETC, Munoz-Gama e Carmona, 2010) senza passare
dal BPMN e dalla rete: serve a confrontare centinaia di disegni di prova. Dopo ogni passo si tiene cio' che
resta da fare. Cio' che resta si ripete spesso, da un caso all'altro, e si calcola una volta sola.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from functools import cached_property
from math import inf

from backend.eventlog.discovery import Block, Trace

_LOOP_LINKS = ((None, 0, 1), (0, 1, 1), (1, 0, 1), (0, None, 1))
_DONE = 0
_NOWHERE: frozenset[int] = frozenset()


class Paths:
    """Le strade di un disegno. Un resto e' un numero: resti uguali hanno lo stesso numero."""

    def __init__(self, block: Block) -> None:
        self._ids: dict[tuple, int] = {}
        self._shapes: list[tuple] = []
        self._ends: list[bool] = []
        #: Un bit per ogni passo, e quali passi si possono fare subito da ogni resto: gli altri non si cercano.
        self._bits: dict[str, int] = {}
        self._opens: list[int] = []
        self._steps_on: dict[tuple[int, str], frozenset[int]] = {}
        self._next: dict[int, dict[str, set[int]]] = {}
        self._moves: dict[frozenset[int], dict[str, frozenset[int]]] = {}
        self._id(("all", ()))  # _DONE: niente da fare.
        self._start = frozenset({self._of(block)})

    def precision(self, log: Counter[Trace], *, starts: Starts | None = None) -> float:
        """Quanto di cio' che il disegno permette succede davvero, sui passi che il disegno ha. 0 se non permette niente.

        ``starts``: gli inizi di tutti i casi, se ci sono gia': valgono quando il disegno ha tutti i passi.
        """
        if starts is None or not self.steps >= starts.steps:
            starts = Starts.of(log, self.steps)
        allowed = used = 0
        pending = [(starts, self._start)]
        while pending:
            prefix, state = pending.pop()
            if not prefix.then:
                continue
            allowed += prefix.continuing * self._open_steps(state)
            for step, following in prefix.then.items():
                if after := self._step(state, step):
                    used += prefix.continuing
                    pending.append((following, after))
        return used / allowed if allowed else 0.0

    def admits(self, trace: Trace) -> bool:
        """Se il disegno permette il caso cosi' com'e'."""
        state = self._start
        for step in trace:
            state = self._step(state, step)
            if not state:
                return False
        return any(self._ends[rest] for rest in state)

    def admitted(self, cases: Starts, *, at_most: float = inf) -> int:
        """Quanti casi il disegno permette. Superato ``at_most`` smette di contare."""
        found = 0
        pending = [(cases, self._start)]
        while pending and found <= at_most:
            start, state = pending.pop()
            if start.ending and any(self._ends[rest] for rest in state):
                found += start.ending
            for step, following in start.then.items():
                if after := self._step(state, step):
                    pending.append((following, after))
        return found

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
                elif (after := self._step(state, trace[at])) and (at + 1, after) not in seen:
                    seen.add((at + 1, after))
                    waiting.append((at + 1, after))
            if len(seen) > patience:
                if not then_only:
                    return None
                waiting.sort(key=lambda reached: -reached[0])
                # Chi si lascia puo' servire piu' avanti: se restasse fra i visti si finirebbe in un vicolo cieco.
                seen.difference_update(waiting[then_only:])
                del waiting[then_only:]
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
        return len(self._shapes) + len(self._moves) + len(self._steps_on)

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

    def _step(self, state: frozenset[int], step: str) -> frozenset[int]:
        """Come ``_onward`` per un passo solo: quasi sempre basta, e costa molto meno. Vuoto se non si puo' fare."""
        known = self._moves.get(state)
        if known is not None:
            return known.get(step, _NOWHERE)
        if len(state) == 1:
            return self._one(next(iter(state)), step)
        return _NOWHERE.union(*(self._one(rest, step) for rest in state))

    def _open_steps(self, state: frozenset[int]) -> int:
        """Quanti passi diversi si possono fare da qui."""
        found = 0
        for rest in state:
            found |= self._opens[rest]
        return found.bit_count()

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
            self._opens.append(self._first_of(shape))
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

    def _first_of(self, shape: tuple) -> int:
        match shape:
            case ("step", name):
                return self._bits.setdefault(name, 1 << len(self._bits))
            case ("path", (children, onward), at, inside):
                rests = (inside, *(children[node] for node in onward[at][0])) if self._ends[inside] else (inside,)
            case (_, rests):
                pass
        found = 0
        for rest in rests:
            found |= self._opens[rest]
            if shape[0] == "row" and not self._ends[rest]:
                break
        return found

    def _one(self, rest: int, step: str) -> frozenset[int]:
        """Che cosa resta di ``rest`` dopo ``step``: le stesse regole di ``_after``, per un passo solo."""
        opens, bit = self._opens, self._bits.get(step, 0)
        if not opens[rest] & bit:
            return _NOWHERE
        found = self._steps_on.get((rest, step))
        if found is not None:
            return found
        # Un ramo in cui il passo non si puo' fare subito non si guarda nemmeno: sono quasi tutti.
        reached: set[int] = set()
        match self._shapes[rest]:
            case ("step", _):
                reached.add(_DONE)
            case ("any", rests):
                reached.update(*(self._one(one, step) for one in rests if opens[one] & bit))
            case ("row", rests):
                for at, one in enumerate(rests):
                    if opens[one] & bit:
                        reached.update(self._row((then, *rests[at + 1:])) for then in self._one(one, step))
                    if not self._ends[one]:
                        break
            case ("all", rests):
                for at, one in enumerate(rests):
                    if opens[one] & bit:
                        reached.update(self._all((*rests[:at], then, *rests[at + 1:])) for then in self._one(one, step))
            case ("path", (children, onward) as path, at, inside):
                entered = [(at, inside)]
                if self._ends[inside]:
                    entered += [(node, children[node]) for node in onward[at][0]]
                for node, one in entered:
                    if opens[one] & bit:
                        reached.update(self._id(("path", path, node, then)) for then in self._one(one, step))
        found = self._steps_on[rest, step] = frozenset(reached)
        return found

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


class Starts:
    """Un inizio comune a piu' casi: quanti finiscono li', quanti vanno avanti, e con quale passo."""

    __slots__ = ("continuing", "ending", "steps", "then")

    def __init__(self) -> None:
        self.continuing = self.ending = 0
        self.then: dict[str, Starts] = {}
        #: I passi che ci sono, scritti solo sull'inizio da cui si parte.
        self.steps: frozenset[str] = frozenset()

    @classmethod
    def of(cls, log: Counter[Trace], steps: frozenset[str] | None = None) -> Starts:
        """Gli inizi dei casi; con ``steps``, dei soli passi indicati."""
        root = cls()
        for trace, times in log.items():
            node = root
            for step in trace:
                if steps is None or step in steps:
                    node.continuing += times
                    node = node.then.setdefault(step, cls())
            node.ending += times
        root.steps = frozenset(step for trace in log for step in trace if steps is None or step in steps)
        return root
