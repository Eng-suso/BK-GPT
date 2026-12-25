"""Processi casuali che il nostro algoritmo non sa per forza disegnare, con la loro verita'.

``benchmark_generated`` parte da alberi di blocchi, la stessa forma che DeliR sa scoprire: un voto alto li' non dice
niente sugli altri processi. Qui la verita' e' una rete di Petri, costruita in tre modi indipendenti:

- ``automaton``: stati e passaggi a caso, con salti e ritorni che non formano blocchi;
- ``partial_order``: attivita' in ordine parziale, dove un passo aspetta solo alcuni degli altri;
- ``net``: blocchi con rami inclusivi, attese fra rami paralleli e scelte che dipendono da una scelta lontana.

Ogni rete e' controllata esplorandone tutti gli stati: si puo' sempre finire, e quando finisce non resta niente a meta'.
I casi sbagliati vengono dalla stessa rete con un punto cambiato, e si tengono solo se quella vera non li ammette.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

type Trace = tuple[str, ...]
type Marking = frozenset[int]

FAMILIES = ("automaton", "partial_order", "net")
#: Che errori puo' avere un log: quello di ogni caso sbagliato si sorteggia fra questi.
NOISES = ("missing", "duplicated", "inserted", "swapped", "cut")
_START, _END = 0, 1
_TRAINING, _TESTED = 1_000, 100
_LONGEST, _MAX_STATES = 120, 20_000


@dataclass(frozen=True, slots=True)
class Made:
    """Un processo generato. ``tested``: casi di prova, veri se il processo li ammette."""

    training: Counter[Trace]
    tested: tuple[tuple[Trace, bool], ...]
    steps: int


@dataclass(frozen=True, slots=True)
class Move:
    #: ``None``: succede senza lasciare traccia.
    name: str | None
    takes: Marking
    gives: Marking
    weight: float = 1.0


@dataclass
class Net:
    moves: list[Move] = field(default_factory=list)
    places: int = 2

    def place(self) -> int:
        self.places += 1
        return self.places - 1

    def add(self, name: str | None, takes: Sequence[int], gives: Sequence[int], weight: float = 1.0) -> int:
        self.moves.append(Move(name, frozenset(takes), frozenset(gives), weight))
        return len(self.moves) - 1

    def also(self, move: int, *, takes: Sequence[int] = (), gives: Sequence[int] = ()) -> None:
        old = self.moves[move]
        self.moves[move] = replace(old, takes=old.takes | set(takes), gives=old.gives | set(gives))

    def play(self, draw: random.Random) -> Trace | None:
        """Un caso; ``None`` se si blocca o non finisce."""
        marking: Marking = frozenset({_START})
        trace: list[str] = []
        for _ in range(4 * _LONGEST):
            if _END in marking:
                return tuple(trace) if 0 < len(trace) <= _LONGEST else None
            ready = [move for move in self.moves if move.takes <= marking]
            if not ready:
                return None
            move = draw.choices(ready, [one.weight for one in ready])[0]
            marking = (marking - move.takes) | move.gives
            if move.name is not None:
                trace.append(move.name)
        return None

    def admits(self, trace: Trace) -> bool:
        now = self._silently({frozenset({_START})})
        for step in trace:
            after = {(at - move.takes) | move.gives for at in now for move in self.moves if move.name == step and move.takes <= at}
            if not after:
                return False
            now = self._silently(after)
        return frozenset({_END}) in now

    def _silently(self, markings: set[Marking]) -> set[Marking]:
        found, waiting = set(markings), list(markings)
        while waiting:
            at = waiting.pop()
            for move in self.moves:
                if move.name is None and move.takes <= at and (then := (at - move.takes) | move.gives) not in found:
                    found.add(then)
                    waiting.append(then)
        return found

    def sound(self) -> bool:
        """Da ogni stato si puo' finire, alla fine non resta niente a meta' e ogni passo puo' succedere."""
        start = frozenset({_START})
        before: dict[Marking, set[Marking]] = {start: set()}
        waiting, used = [start], set()
        while waiting:
            at = waiting.pop()
            if _END in at and len(at) > 1:
                return False
            for number, move in enumerate(self.moves):
                if not move.takes <= at:
                    continue
                if (at - move.takes) & move.gives:
                    return False  # Lo stesso punto due volte insieme.
                used.add(number)
                then = (at - move.takes) | move.gives
                if then not in before:
                    if len(before) >= _MAX_STATES:
                        return False
                    before[then] = set()
                    waiting.append(then)
                before[then].add(at)
        end = frozenset({_END})
        if end not in before or len(used) < len(self.moves):
            return False
        ending, waiting = {end}, [end]
        while waiting:
            for earlier in before[waiting.pop()] - ending:
                ending.add(earlier)
                waiting.append(earlier)
        return len(ending) == len(before)


def make(seed: int, family: str, *, noise: float = 0.0, repeated: bool = False, cases: int = _TRAINING, steps: int | None = None) -> Made:
    """Un processo della famiglia con il suo log e i suoi casi di prova: lo stesso seme da' sempre lo stesso.

    ``noise``: quota dei casi del log con un errore. ``repeated``: qualche attivita' sta in due punti.
    """
    draw = random.Random(f"{family} {seed}")  # noqa: S311 - un campione ripetibile, non un segreto
    count = steps or draw.randint(8, 25)
    while True:
        names = [f"P{number:03}" for number in range(count)]
        if repeated:
            for _ in range(draw.randint(1, 3)):
                one, other = draw.sample(range(count), 2)
                names[one] = names[other]
        net = Net()
        _DRAWN[family](net, names, draw)
        if net.sound() and (tested := _tested(net, draw)):
            break
    training = [_case(net, draw) for _ in range(cases)]
    for at in draw.sample(range(cases), round(cases * noise)):
        training[at] = _mistaken(training[at], names, draw)
    return Made(Counter(training), tested, count)


def _case(net: Net, draw: random.Random) -> Trace:
    while True:
        if (trace := net.play(draw)) is not None:
            return trace


def _tested(net: Net, draw: random.Random) -> tuple[tuple[Trace, bool], ...] | None:
    """Meta' casi veri e meta' sbagliati; ``None`` se non si trova come sbagliare."""
    wrong: list[Trace] = []
    for _ in range(100 * _TESTED):
        trace = _changed(net, draw).play(draw)
        if trace is not None and not net.admits(trace):
            wrong.append(trace)
            if len(wrong) == _TESTED:
                return (*((_case(net, draw), True) for _ in range(_TESTED)), *((trace, False) for trace in wrong))
    return None


def _changed(net: Net, draw: random.Random) -> Net:
    """La stessa rete con un punto cambiato: un'attesa in meno, un passo saltato o rifatto, due passi scambiati."""
    moves = list(net.moves)
    waiting = [at for at, move in enumerate(moves) if len(move.takes) > 1]
    named = [at for at, move in enumerate(moves) if move.name is not None]
    at = draw.choice(named)
    kind = draw.choice(("wait", "skip", "again", "swap") if waiting else ("skip", "again", "swap"))
    if kind == "wait":
        at = draw.choice(waiting)
        moves[at] = replace(moves[at], takes=moves[at].takes - {draw.choice(sorted(moves[at].takes))})
    elif kind == "skip":
        moves[at] = replace(moves[at], name=None)
    elif kind == "again":
        moves.append(replace(moves[at], takes=moves[at].gives, gives=moves[at].gives))
    else:
        other = draw.choice(named)
        moves[at], moves[other] = replace(moves[at], name=moves[other].name), replace(moves[other], name=moves[at].name)
    return Net(moves, net.places)


def _mistaken(case: Trace, names: Sequence[str], draw: random.Random) -> Trace:
    steps, at, kind = list(case), draw.randrange(len(case)), draw.choice(NOISES)
    if kind == "missing" and len(steps) > 1:
        del steps[at]
    elif kind == "duplicated":
        steps.insert(at, steps[at])
    elif kind == "inserted":
        steps.insert(at, draw.choice(names))
    elif kind == "swapped" and at:
        steps[at - 1], steps[at] = steps[at], steps[at - 1]
    elif kind == "cut":
        steps = steps[:at + 1]
    return tuple(steps)


# --------------------------------------------------------------------------- #
# Le tre famiglie
# --------------------------------------------------------------------------- #


def _weight(draw: random.Random) -> float:
    """Una strada su sei e' rara ma vera."""
    return 0.05 if draw.random() < 1 / 6 else draw.uniform(0.5, 1.5)


def _automaton(net: Net, names: list[str], draw: random.Random) -> None:
    middle = [net.place() for _ in range(max(2, len(names) // 2))]
    order = [_START, *middle, _END]
    left = iter(names)
    # Prima un percorso intero, poi salti e ritorni finche' ci sono attivita'.
    for one, other in zip(order, order[1:], strict=False):
        net.add(next(left), [one], [other], _weight(draw))
    for name in left:
        at, then = sorted(draw.sample(range(len(order)), 2))
        if then - at > 4:
            then = at + draw.randint(1, 4)
        if at and then < len(order) - 1 and draw.random() < 0.3:
            net.add(name, [order[then]], [order[at]], 0.4)
        else:
            net.add(name, [order[at]], [order[then]], _weight(draw))


def _partial_order(net: Net, names: list[str], draw: random.Random) -> None:
    at = _START
    parts = _parts(names, draw.randint(1, max(1, len(names) // 8)), draw)
    for number, part in enumerate(parts):
        then = _END if number == len(parts) - 1 else net.place()
        _ordered(net, part, at, then, draw)
        at = then


def _ordered(net: Net, names: list[str], enter: int, leave: int, draw: random.Random) -> None:
    """Gruppi di passi, ognuno dopo alcuni degli altri."""
    groups = _parts(names, min(len(names), draw.randint(3, 6)), draw)
    start, end = net.add(None, [enter], []), net.add(None, [], [leave])
    begins: list[int] = []
    finishes: list[int] = []
    for group in groups:
        inside, outside = net.place(), net.place()
        begins.append(net.add(None, [], [inside]))
        finishes.append(net.add(None, [outside], []))
        _small(net, group, inside, outside, draw)
    after = {(one, other) for other in range(len(groups)) for one in range(other) if draw.random() < 0.4}
    for one, other in after:
        _wait(net, finishes[one], begins[other])
    for number in range(len(groups)):
        if not any(other == number for _, other in after):
            _wait(net, start, begins[number])
        if not any(one == number for one, _ in after):
            _wait(net, finishes[number], end)


def _small(net: Net, names: list[str], enter: int, leave: int, draw: random.Random) -> None:
    """Pochi passi in fila, in alternativa, facoltativi o ripetuti."""
    kind = draw.random()
    if len(names) > 1 and kind < 0.5:
        for name in names:
            net.add(name, [enter], [leave], _weight(draw))
        return
    at = enter
    for number, name in enumerate(names):
        then = leave if number == len(names) - 1 else net.place()
        net.add(name, [at], [then])
        if kind > 0.85:
            net.add(None, [at], [then], 0.5)
        at = then


def _wait(net: Net, first: int, then: int) -> None:
    """Il secondo passaggio aspetta il primo."""
    between = net.place()
    net.also(first, gives=[between])
    net.also(then, takes=[between])


def _net(net: Net, names: list[str], draw: random.Random) -> None:
    ways: list[list[int]] = []
    _block(net, names, _START, _END, draw, 0, ways)
    # Due scelte lontane: la seconda prende la strada che la prima ha deciso.
    if len(ways) > 1 and draw.random() < 0.6:
        first, second = ways[0], ways[-1]
        if len(first) == len(second):
            for one, other in zip(first, second, strict=True):
                _wait(net, one, other)


def _block(net: Net, names: list[str], enter: int, leave: int, draw: random.Random, depth: int, ways: list[list[int]]) -> list[int]:
    """Disegna i passi fra due punti; torna quelli che in ogni caso succedono una volta."""
    if len(names) == 1:
        done = net.add(names[0], [enter], [leave])
        if depth and draw.random() < 0.12:
            net.add(None, [enter], [leave], _weight(draw))
            return []
        return [done]
    kind = "sequence" if not depth else draw.choices(("sequence", "choice", "parallel", "inclusive", "loop"), (40, 22, 20, 10, 8))[0]
    parts = _parts(names, min(len(names), 2 if kind == "loop" else draw.randint(2, 4)), draw)
    if kind == "sequence":
        always, at = [], enter
        for number, part in enumerate(parts):
            then = leave if number == len(parts) - 1 else net.place()
            always += _block(net, part, at, then, draw, depth + 1, ways if depth == 0 else [])
            at = then
        return always
    if kind == "choice":
        chosen = []
        for part in parts:
            inside = net.place()
            chosen.append(net.add(None, [enter], [inside], _weight(draw)))
            _block(net, part, inside, leave, draw, depth + 1, [])
        ways.append(chosen)
        return []
    if kind == "loop":
        again, inside, done = net.place(), net.place(), net.place()
        net.add(None, [enter], [inside])
        _block(net, parts[0], inside, done, draw, depth + 1, [])
        net.add(None, [done], [leave], 0.7)
        net.add(None, [done], [again], 0.3)
        _block(net, parts[1], again, inside, draw, depth + 1, [])
        return []
    begins, ends = [net.place() for _ in parts], [net.place() for _ in parts]
    inside_each = [_block(net, part, one, other, draw, depth + 1, []) for part, one, other in zip(parts, begins, ends, strict=True)]
    net.add(None, ends, [leave])
    if kind == "inclusive":
        for chosen_ones in range(1, 2 ** len(parts)):
            net.add(None, [enter], [begins[n] if chosen_ones >> n & 1 else ends[n] for n in range(len(parts))], _weight(draw))
        return []
    net.add(None, [enter], begins)
    # Un'attesa fra due rami: non e' piu' un parallelo a blocchi.
    if inside_each[0] and inside_each[1] and draw.random() < 0.5:
        _wait(net, draw.choice(inside_each[0]), draw.choice(inside_each[1]))
    return [one for part in inside_each for one in part]


def _parts(names: list[str], count: int, draw: random.Random) -> list[list[str]]:
    cuts = sorted(draw.sample(range(1, len(names)), count - 1))
    return [names[a:b] for a, b in zip([0, *cuts], [*cuts, len(names)], strict=True)]


_DRAWN = {"automaton": _automaton, "partial_order": _partial_order, "net": _net}
