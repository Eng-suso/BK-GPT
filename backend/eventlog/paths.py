"""Che cosa puo' succedere dopo un inizio, letto direttamente dai blocchi di un disegno.

E' la stessa precision di ``conformance.measure_precision`` (ETC, Munoz-Gama e Carmona, 2010) senza passare
dal BPMN e dalla rete: serve a confrontare centinaia di disegni di prova. Dopo ogni passo si tiene cio' che
resta da fare. Cio' che resta si ripete spesso, da un caso all'altro, e si calcola una volta sola.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from functools import cached_property
from itertools import chain
from math import inf

from backend.eventlog.discovery import Block, Trace

LOOP_LINKS = ((None, 0, 1), (0, 1, 1), (1, 0, 1), (0, None, 1))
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
        self._any_step: dict[int, frozenset[int]] = {}
        self._moves: dict[frozenset[int], dict[str, frozenset[int]]] = {}
        self._id(("all", ()))  # _DONE: niente da fare.
        self.start = frozenset({self._of(block)})

    def precision(self, log: Counter[Trace], *, starts: Starts | None = None) -> float:
        """Quanto di cio' che il disegno permette succede davvero, sui passi che il disegno ha. 0 se non permette niente.

        ``starts``: gli inizi di tutti i casi, se ci sono gia': valgono quando il disegno ha tutti i passi.
        """
        if starts is None or not self.steps >= starts.steps:
            starts = Starts.of(log, self.steps)
        allowed = used = 0
        pending = [(starts, self.start)]
        while pending:
            prefix, state = pending.pop()
            if not prefix.then:
                continue
            allowed += prefix.continuing * self._open_steps(state)
            for step, following in prefix.then.items():
                if after := self.step(state, step):
                    used += prefix.continuing
                    pending.append((following, after))
        return used / allowed if allowed else 0.0

    def can_start(self, step: str) -> bool:
        """Se un caso puo' cominciare da questo passo."""
        return bool(self.step(self.start, step))

    def admits(self, trace: Trace) -> bool:
        """Se il disegno permette il caso cosi' com'e'."""
        state = self.start
        for step in trace:
            state = self.step(state, step)
            if not state:
                return False
        return self.may_end(state)

    def may_end(self, state: frozenset[int]) -> bool:
        """Se da qui il caso puo' finire."""
        return any(self._ends[rest] for rest in state)

    def corrections(self, trace: Trace, *, patience: int, then_only: int = 0, below: float = inf) -> int | None:
        """Passi in piu' e in meno rispetto alla strada piu' vicina: il minimo, come ``alignment.Corrections``.

        Si va avanti una correzione alla volta, quindi un caso che segue quasi il disegno costa quasi niente.
        Dopo ``patience`` situazioni diverse si lascia (``None``), oppure si seguono solo le ``then_only``
        piu' avanti nel caso: il conto e' allora per eccesso. Arrivati a ``below`` ci si ferma: il minimo non e' piu' piccolo.
        """
        size = len(trace)
        # A ogni punto del caso basta sapere che cosa puo' restare: da dove si e' arrivati non cambia il conto.
        seen: list[set[int]] = [set() for _ in range(size + 1)]
        # Chi e' appena arrivato saltando un evento sta a parte: aggiungere un passo prima del salto e' lo stesso.
        added: dict[int, set[int]] = {0: set(self.start)}
        skipped: dict[int, set[int]] = {}
        spent = known = 0
        one, ends = self._one, self._ends
        while spent < below:
            reached: dict[int, set[int]] = {}
            begin = min(chain(added, skipped), default=None)
            if begin is None:
                return None
            # I passi giusti non costano: chi avanza si aggiunge a chi e' gia' al punto dopo.
            carried: set[int] = set()
            for at in range(begin, size + 1):
                here = carried
                if at in added:
                    here |= added.pop(at)
                here -= seen[at]
                if at in skipped:
                    here -= skipped[at]
                    everyone = here | skipped[at]
                else:
                    everyone = here
                carried = set()
                if everyone:
                    reached[at] = here
                    seen[at] |= everyone
                    known += len(everyone)
                    if at < size:
                        step = trace[at]
                        for rest in everyone:
                            carried |= one(rest, step)
                elif not added and not skipped:
                    break
            if any(ends[rest] for rest in chain(reached.get(size, ()), skipped.get(size, ()))):
                return spent
            if known > patience:
                if not then_only:
                    return None
                # Chi stava prima del salto puo' essere stato lasciato: da qui i passi si aggiungono anche dopo.
                reached, skipped = _furthest(reached, skipped, then_only, seen), {}
                known = sum(map(len, seen))
            after: dict[int, set[int]] = {}
            for at, here in reached.items():
                both = here | skipped.get(at, set())
                if at < size and (passed := both - seen[at + 1]):
                    after[at + 1] = passed
                if here and (more := set().union(*map(self._beyond, here)) - seen[at]):
                    added[at] = more
            skipped = after
            spent += 1
        return spent

    def _beyond(self, rest: int) -> frozenset[int]:
        """Che cosa puo' restare dopo un passo qualunque."""
        found = self._any_step.get(rest)
        if found is None:
            found = self._any_step[rest] = _NOWHERE.union(*self._after(rest).values())
        return found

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

    def step(self, state: frozenset[int], step: str) -> frozenset[int]:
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
        links = LOOP_LINKS if block.kind == "loop" else block.links
        onward = [self._reached(at, links, children) for at in (*range(len(children)), None)]
        return self._id(("path", (children, tuple(onward)), len(children), _DONE))

    def _reached(self, at: int | None, links: tuple, children: tuple[int, ...]) -> tuple[tuple[int, ...], bool]:
        found, out = entered_from(at, links, lambda node: self._ends[children[node]])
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


def _furthest(reached: dict[int, set[int]], skipped: dict[int, set[int]], most: int, seen: list[set[int]]) -> dict[int, set[int]]:
    """Gli al piu' ``most`` resti piu' avanti nel caso. Chi si lascia puo' servire dopo: non resta fra i visti."""
    kept: dict[int, set[int]] = {}
    for at in sorted(reached, reverse=True):
        here = reached[at] | skipped.get(at, set())
        kept[at] = set(sorted(here)[:most])
        seen[at] -= here - kept[at]
        most -= len(kept[at])
    return kept


def entered_from(at: int | None, links: tuple, may_be_empty: Callable[[int], bool]) -> tuple[set[int], bool]:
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
                if may_be_empty(end):
                    pending.append(end)
    return found, out


class Starts:
    """Un inizio comune a piu' casi: quanti vanno avanti, e con quale passo."""

    __slots__ = ("continuing", "steps", "then")

    def __init__(self) -> None:
        self.continuing = 0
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
        root.steps = frozenset(step for trace in log for step in trace if steps is None or step in steps)
        return root
