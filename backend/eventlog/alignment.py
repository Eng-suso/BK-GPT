"""Quante correzioni servono a un caso per seguire il disegno: l'allineamento ottimo.

Una correzione e' un passo fatto e non previsto, o previsto e non fatto. Il numero e' il
minimo possibile (Adriansyah, 2014), non la stima del replay. Cercarlo provando ogni
ordine dei rami paralleli e' esponenziale; qui si usa che il disegno e' fatto di blocchi
uno dentro l'altro e che i rami di un parallelo non hanno passi in comune. Allora non si
contendono nessun evento e si contano ognuno per conto suo, e per il resto basta decidere
dove dividere il caso: programmazione dinamica, risultato esatto. Se due rami hanno un
passo in comune si seguono insieme; con molti rami lunghi il conto puo' essere per eccesso (``Corrections.exact``).

``blocks_of`` riconosce i blocchi in una rete qualsiasi, riducendola. Un disegno che non
si riduce (rami che si incrociano, gateway inclusivi) non ha blocchi: allora le correzioni
sono la stima del replay, e chi legge lo sa (``CaseCorrections.exact``).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property
from math import inf

import numpy as np
from numpy.typing import NDArray

from backend.eventlog.conformance import DEFAULT_MAX_VARIANTS, SINK, SOURCE, PetriNet, build_petri_net, replay_variant
from backend.eventlog.discovery import Block, Groups, Kind
from backend.eventlog.habits import Habits
from backend.eventlog.model import EventLog
from backend.eventlog.paths import Paths
from backend.eventlog.sharing import ways_to_share

Trace = tuple[str, ...]
_NOTHING = Block("nothing", 0)
#: Risultati parziali tenuti fra un caso e l'altro: oltre, si ricomincia da vuoto.
_MAX_KEPT = 300_000
#: Situazioni guardate per un caso prima di passare al conto completo, che non dipende da quanto il caso e' lontano.
_PATIENCE = 10_000
#: Con un passo in comune fra due rami il conto completo non vale. Si guardano piu' situazioni, ma solo per i primi casi
#: che non finiscono: poi basta la pazienza corta, o un log intero durerebbe ore.
_SHARED_PATIENCE, _LONG_SEARCHES = 30_000, 50
#: Se nemmeno dividere i passi in comune basta: situazioni guardate, e quante se ne seguono dopo (conto per eccesso).
_SHORT_PATIENCE, _FOLLOWED = 3_000, 50
#: I blocchi in cui il conto si divide fra i figli.
_DIVIDED = ("choice", "parallel", "sequence")


# --------------------------------------------------------------------------- #
# Dalla rete ai blocchi
# --------------------------------------------------------------------------- #


@dataclass(slots=True, eq=False)
class _Piece:
    """Una parte gia' riconosciuta: si comporta come una transizione sola."""

    block: Block
    consume: frozenset[str]
    produce: frozenset[str]


def blocks_of(net: PetriNet) -> Block | None:
    """I blocchi della rete, o ``None`` se non e' fatta di blocchi."""
    if net.initial != Counter({SOURCE: 1}):
        return None
    pieces: list[_Piece] = []
    for transition in net.transitions:
        consume, produce = frozenset(transition.consume), frozenset(transition.produce)
        if len(consume) != len(transition.consume) or len(produce) != len(transition.produce):
            return None
        block = Block("step", 0, transition.element_id) if transition.element_id else _NOTHING
        pieces.append(_Piece(block, consume, produce))
    while len(pieces) > 1:
        if not (
            _join_choices(pieces) or _join_sequence(pieces) or _join_loop(pieces) or _join_parallel(pieces)
            or _join_path(pieces)
        ):
            return None
    if len(pieces) == 1 and pieces[0].consume == {SOURCE} and pieces[0].produce == {SINK}:
        return pieces[0].block
    return None


def _made(kind: Kind, *children: Block) -> Block:
    if kind in ("sequence", "parallel"):
        children = tuple(child for child in children if child.kind != "nothing")
        if len(children) < 2:
            return children[0] if children else _NOTHING
    if kind != "loop":
        children = tuple(inner for child in children for inner in (child.children if child.kind == kind else (child,)))
    return Block(kind, 0, children=children)


def _around(pieces: list[_Piece]) -> tuple[dict[str, list[_Piece]], dict[str, list[_Piece]]]:
    """Per ogni posto, chi ci porta un token e chi lo prende."""
    into: dict[str, list[_Piece]] = {}
    out: dict[str, list[_Piece]] = {}
    for piece in pieces:
        for place in piece.produce:
            into.setdefault(place, []).append(piece)
        for place in piece.consume:
            out.setdefault(place, []).append(piece)
    return into, out


def _replace(pieces: list[_Piece], old: list[_Piece], new: _Piece) -> bool:
    pieces[:] = [piece for piece in pieces if not any(piece is gone for gone in old)]
    pieces.append(new)
    return True


def _join_choices(pieces: list[_Piece]) -> bool:
    same: dict[tuple[frozenset[str], frozenset[str]], list[_Piece]] = {}
    for piece in pieces:
        same.setdefault((piece.consume, piece.produce), []).append(piece)
    for (consume, produce), group in same.items():
        if len(group) > 1:
            return _replace(pieces, group, _Piece(_made("choice", *(p.block for p in group)), consume, produce))
    return False


def _join_sequence(pieces: list[_Piece]) -> bool:
    into, out = _around(pieces)
    for place in into.keys() & out.keys():
        if len(into[place]) != 1 or len(out[place]) != 1 or place in (SOURCE, SINK):
            continue
        before, after = into[place][0], out[place][0]
        if before is after:
            continue
        # Una dopo l'altra per intero, oppure una silente che solo apre o chiude dei rami.
        whole = before.produce == after.consume == {place}
        opens = after.consume == {place} and after.block.kind == "nothing"
        closes = before.produce == {place} and before.block.kind == "nothing"
        rest = before.produce - {place}
        if (whole or opens or closes) and not rest & after.produce and not (after.consume - {place}) & before.consume:
            return _replace(pieces, [before, after], _Piece(
                _made("sequence", before.block, after.block),
                before.consume | (after.consume - {place}), rest | after.produce,
            ))
    return False


def _join_loop(pieces: list[_Piece]) -> bool:
    into, out = _around(pieces)
    for body in pieces:
        if len(body.consume) != 1 or len(body.produce) != 1:
            continue
        (begin,), (end,) = body.consume, body.produce
        if begin == end:
            # Si puo' ripetere restando fermi dove si e': il lavoro da rifare sta tutto qui.
            others = [piece for piece in out[begin] if piece is not body]
            again = _made("loop", _NOTHING, body.block)
            if len(others) == 1 and others[0].consume == {begin} and begin not in others[0].produce:
                after = others[0]
                return _replace(pieces, [body, after], _Piece(
                    _made("sequence", again, after.block), after.consume, after.produce
                ))
            continue
        if len(out[begin]) != 1 or len(into[end]) != 1:
            continue
        for redo in out.get(end, ()):
            if redo.consume == {end} and redo.produce == {begin}:
                return _replace(pieces, [body, redo], _Piece(
                    _made("loop", body.block, redo.block), body.consume, body.produce
                ))
    return False


def _join_parallel(pieces: list[_Piece]) -> bool:
    into, out = _around(pieces)
    branches: dict[tuple[int, int], list[_Piece]] = {}
    for piece in pieces:
        if len(piece.consume) != 1 or len(piece.produce) != 1:
            continue
        (begin,), (end,) = piece.consume, piece.produce
        alone = all(len(side.get(place, ())) == 1 for side in (into, out) for place in (begin, end))
        if alone:
            branches.setdefault((id(into[begin][0]), id(out[end][0])), []).append(piece)
    for group in branches.values():
        if len(group) > 1:
            split, join = into[next(iter(group[0].consume))][0], out[next(iter(group[0].produce))][0]
            kept = _Piece(_made("parallel", *(p.block for p in group)), group[0].consume, group[0].produce)
            # Di tutti i rami resta un ingresso e un'uscita sola.
            split.produce -= frozenset().union(*(p.consume for p in group[1:]))
            join.consume -= frozenset().union(*(p.produce for p in group[1:]))
            return _replace(pieces, group, kept)
    return False


def _join_path(pieces: list[_Piece]) -> bool:
    """Un tratto con un'entrata e un'uscita sole dove si salta e si torna: nessun altro taglio lo riduce."""
    into, out = _around(pieces)
    single = [piece for piece in pieces if len(piece.consume) == 1 and len(piece.produce) == 1]
    groups = Groups({place for piece in single for place in piece.consume | piece.produce})
    for piece in single:
        groups.join(next(iter(piece.consume)), next(iter(piece.produce)))
    for places in groups.parts():
        path = [piece for piece in single if piece.consume <= places]
        # Il token entra ed esce dal tratto solo da qui: l'inizio del processo e la fine contano come bordo.
        begins = [place for place in places if place == SOURCE or any(piece not in path for piece in into.get(place, ()))]
        ends = [place for place in places if place == SINK or any(piece not in path for piece in out.get(place, ()))]
        if len(path) < 2 or len(begins) != 1 or len(ends) != 1 or begins == ends:
            continue
        links: list[tuple[int | None, int | None, int]] = [
            (None, at, 1) for at, piece in enumerate(path) if piece.consume == {begins[0]}
        ]
        links += [(at, None, 1) for at, piece in enumerate(path) if piece.produce == {ends[0]}]
        links += [
            (one, other, 1) for one, before in enumerate(path) for other, after in enumerate(path)
            if before.produce == after.consume
        ]
        whole = Block("flow", 0, children=tuple(piece.block for piece in path), links=tuple(links))
        return _replace(pieces, path, _Piece(whole, frozenset(begins), frozenset(ends)))
    return False


# --------------------------------------------------------------------------- #
# Il minimo di correzioni
# --------------------------------------------------------------------------- #


class Corrections:
    """Le correzioni minime di ogni caso, sullo stesso disegno: i casi si somigliano e i conti si riusano.

    Una correzione toglie o aggiunge un passo solo. Fra rami senza passi in comune il minimo e' quindi la somma dei
    minimi, ognuno sulla sua parte del caso, e lo stesso vale fra blocchi in fila se il caso li fa in ordine.
    """

    def __init__(self, block: Block) -> None:
        self._block = block
        self._children = [Corrections(child) for child in block.children] if block.kind in _DIVIDED else []
        self._steps = frozenset(block.steps())
        self._place = {step: at for at, child in enumerate(self._children) for step in child._steps}
        self._apart = sum(len(child._steps) for child in self._children) == len(self._steps)
        #: Il minimo di ogni caso; se il secondo e' falso, il minimo non e' piu' piccolo di cosi'.
        self._known: dict[Trace, tuple[int, bool]] = {}
        self._estimated = False
        #: Quanti casi non sono bastati alla ricerca lunga.
        self._long_searches = 0

    @property
    def exact(self) -> bool:
        """Falso dopo il primo caso contato per eccesso."""
        return not self._estimated and all(child.exact for child in self._children)

    @cached_property
    def _paths(self) -> Paths:
        return Paths(self._block)

    @cached_property
    def _contended(self) -> bool:
        return _contended(self._block)

    @cached_property
    def _root(self) -> _Node:
        return _node(self._block)

    def of(self, elements: Trace, *, below: float = inf) -> int:
        """Passi in piu' e in meno rispetto alla strada del disegno piu' vicina al caso.

        Con ``below`` interessa solo un numero piu' piccolo: se il minimo non lo e', ne torna uno non piu' piccolo di
        ``below`` e si ferma prima.
        """
        mine = tuple(step for step in elements if step in self._steps)
        others = len(elements) - len(mine)
        found, sure = self._known.get(mine, (0, False))
        if not sure and found < below - others:
            found = self._divided(mine, below - others)
            if len(self._known) >= _MAX_KEPT:
                self._known.clear()
            self._known[mine] = found, found < below - others
        return found + others

    def _divided(self, trace: Trace, below: float) -> int:
        if self._block.kind == "choice":
            found = self._children[0].of(trace, below=below)
            for child in self._children[1:]:
                found = min(found, child.of(trace, below=min(below, found)))
            return found
        if self._children and self._apart:
            places = [self._place[step] for step in trace]
            if self._block.kind == "parallel" or places == sorted(places):
                return self._summed([
                    tuple(step for step, at in zip(trace, places, strict=True) if at == place)
                    for place in range(len(self._children))
                ], below)
        return self._whole(trace, below)

    def _summed(self, parts: list[Trace], below: float) -> int:
        found = 0
        for child, mine in zip(self._children, parts, strict=True):
            if found >= below:
                break
            found += child.of(mine, below=below - found)
        return found

    def _shared(self, ways: list[list[Trace]], below: float) -> int:
        """Il minimo fra tutti i modi di dividersi i passi in comune. Prima si guarda se ne basta uno con poche correzioni:
        gli altri costano tanto, e di solito non servono."""
        enough = 1.0
        while True:
            limit = found = min(enough, below)
            for way in ways:
                found = min(found, self._summed(way, found))
            if found < limit or limit == below:
                return int(found)
            enough *= 2

    def _whole(self, elements: Trace, below: float) -> int:
        if self._paths.kept_results() > _MAX_KEPT:
            self._paths = Paths(self._block)
        # Quasi tutti i casi stanno vicino al disegno e si contano in un attimo; per gli altri, tutti i costi.
        patience = _PATIENCE if not self._contended else _SHARED_PATIENCE if self._long_searches < _LONG_SEARCHES else _SHORT_PATIENCE
        near = self._paths.corrections(elements, patience=patience, below=below)
        if near is not None:
            return near
        if self._contended:
            self._long_searches += 1
            if self._block.kind == "parallel" and (ways := ways_to_share(elements, [child._steps for child in self._children])):
                return self._shared(list(ways), below)
            self._estimated = True
            counted = self._paths.corrections(elements, patience=_SHORT_PATIENCE, then_only=_FOLLOWED)
            # Se le strade seguite non arrivano in fondo resta quella di sempre: togliere tutto e fare la piu' corta.
            return len(elements) + int(self._root.costs(())[-1]) if counted is None else counted
        if self._root.kept_results() > _MAX_KEPT:
            self._root.forget()
        return int(self._root.costs(elements)[-1])


def _contended(block: Block) -> bool:
    """Se due rami di un parallelo hanno un passo in comune: un evento potrebbe essere dell'uno o dell'altro."""
    if block.kind == "parallel" and max(Counter(step for child in block.children for step in set(child.steps())).values(), default=0) > 1:
        return True
    return any(map(_contended, block.children))


#: ``costs[k]``: il minimo di correzioni con i primi ``k`` eventi gia' contati.
type _Costs = NDArray[np.float64]


def _resting(costs: _Costs) -> _Costs:
    """Fermarsi costa una correzione a evento: ogni evento che passa intanto e' in piu'."""
    positions = np.arange(len(costs))
    return np.asarray(np.minimum.accumulate(costs - positions) + positions)


class _Node:
    """Un blocco che si attraversa: dai costi per arrivarci davanti a quelli per averlo finito.

    Chi arriva davanti puo' sempre essersi fermato prima (``_resting``), e lo stesso vale per chi ha finito.
    """

    def __init__(self, block: Block) -> None:
        self.steps = frozenset(block.steps())
        self.children = [_node(child) for child in block.children]
        self._known: dict[Trace, _Costs] = {}

    def through(self, before: _Costs, events: Trace) -> _Costs:
        raise NotImplementedError

    def costs(self, events: Trace) -> _Costs:
        """I costi del blocco su ogni inizio di ``events``."""
        found = self._known.get(events)
        if found is None:
            found = self._known[events] = self.through(np.arange(len(events) + 1, dtype=float), events)
        return found

    def kept_results(self) -> int:
        return len(self._known) + sum(child.kept_results() for child in self.children)

    def forget(self) -> None:
        self._known.clear()
        for child in self.children:
            child.forget()


class _Nothing(_Node):
    def through(self, before: _Costs, events: Trace) -> _Costs:
        return before


class _Step(_Node):
    def __init__(self, block: Block) -> None:
        super().__init__(block)
        self.name = block.name

    def through(self, before: _Costs, events: Trace) -> _Costs:
        done = before + 1
        for at, event in enumerate(events):
            if event == self.name:
                done[at + 1] = min(done[at + 1], before[at])
        return _resting(done)


class _Sequence(_Node):
    def through(self, before: _Costs, events: Trace) -> _Costs:
        for child in self.children:
            before = child.through(before, events)
        return before


class _Choice(_Node):
    def through(self, before: _Costs, events: Trace) -> _Costs:
        return np.asarray(np.min([child.through(before, events) for child in self.children], axis=0))


class _Parallel(_Node):
    """I rami non si contendono nessun evento: sullo stesso tratto ognuno conta i suoi e si sommano."""

    def through(self, before: _Costs, events: Trace) -> _Costs:
        done = np.full(len(before), inf)
        for begin in range(len(before)):
            # Cominciare un evento dopo, pagandolo in piu', non e' mai meglio che cominciare subito.
            if begin == 0 or before[begin] < before[begin - 1] + 1:
                done[begin:] = np.minimum(done[begin:], before[begin] + self._from(events[begin:]))
        return done

    def _from(self, events: Trace) -> _Costs:
        found = self._known.get(events)
        if found is None:
            others = np.array([0, *(event not in self.steps for event in events)]).cumsum()
            found = others.astype(float)
            for child in self.children:
                mine = np.array([0, *(event in child.steps for event in events)]).cumsum()
                found += child.costs(tuple(event for event in events if event in child.steps))[mine]
            self._known[events] = found
        return found


class _Route(_Node):
    """Un percorso con salti e ritorni liberi: si va avanti un evento alla volta, tenendo il minimo per ogni figlio."""

    def __init__(self, block: Block) -> None:
        super().__init__(block)
        links = block.links
        if block.kind == "loop":
            links = ((None, 0, 1), (0, 1, 1), (1, 0, 1), (0, None, 1))
        size = len(self.children)
        self._named: dict[str, list[int]] = {}
        self._blocks = [at for at, child in enumerate(self.children) if not isinstance(child, _Step)]
        for at, child in enumerate(self.children):
            if isinstance(child, _Step):
                self._named.setdefault(child.name, []).append(at)
        # Il bordo e' l'ultimo nodo: ci si parte e, dall'altro lato, ci si arriva.
        self._into = [np.array([size if a is None else a for a, b, _ in links if b == at]) for at in range(size)]
        skipped = [float(child.costs(())[0]) for child in self.children]
        leaving = np.full((size + 1, size), inf)
        for a, b, _ in links:
            if b is not None:
                leaving[size if a is None else a, b] = skipped[b]
        onward = np.where(np.eye(size, dtype=bool), 0, leaving[:size])
        for middle in range(size):
            onward = np.minimum(onward, onward[:, [middle]] + onward[[middle], :])
        #: Da un figlio appena finito, o dal bordo, a un altro finito, saltando tutto cio' che si incontra.
        self._onward = np.vstack([onward, np.min(leaving[size][:, None] + onward, axis=0)])
        self._last = np.array([a for a, b, _ in links if b is None])

    def through(self, before: _Costs, events: Trace) -> _Costs:
        size = len(self.children)
        #: Un blocco dentro il percorso puo' finire piu' avanti: i minimi gia' trovati aspettano qui.
        waiting = {at: np.full(len(before), inf) for at in self._blocks}
        entered = dict.fromkeys(self._blocks, inf)
        done = np.full(size + 1, inf)
        left = np.empty(len(before))
        for end in range(len(before)):
            reached: _Costs = done + 1  # L'evento e' in piu'.
            if end:
                for at in self._named.get(events[end - 1], ()):
                    reached[at] = min(reached[at], done[self._into[at]].min())
            for at, finished in waiting.items():
                reached[at] = min(reached[at], finished[end])
            reached[size] = min(reached[size], before[end])
            edge = reached[size]
            done[:size] = np.min(reached[:, None] + self._onward, axis=0)
            done[size] = edge
            left[end] = done[self._last].min()
            for at, finished in waiting.items():
                enters = float(done[self._into[at]].min())
                if enters < entered[at] + 1 and end + 1 < len(before):
                    finished[end:] = np.minimum(finished[end:], enters + self.children[at].costs(events[end:]))
                entered[at] = enters
        return left


_NODES: dict[Kind, type[_Node]] = {
    "step": _Step, "nothing": _Nothing, "sequence": _Sequence, "choice": _Choice,
    "parallel": _Parallel, "loop": _Route, "flow": _Route,
}


def _node(block: Block) -> _Node:
    return _NODES[block.kind](block)


# --------------------------------------------------------------------------- #
# I casi di un log
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class CaseCorrection:
    case_id: str
    corrections: int
    #: Rispetto alle abitudini del log da cui viene il disegno; ``None`` se non viene da un log.
    unusual: bool | None = None
    rarity: float | None = None


@dataclass(frozen=True, slots=True)
class CaseCorrections:
    #: Falso: il disegno non e' fatto di blocchi, o due rami paralleli hanno un passo in comune. I numeri sono una stima.
    exact: bool
    #: Chi ne chiede di piu' prima.
    cases: tuple[CaseCorrection, ...]
    #: I casi delle varianti piu' rare, che non si contano.
    excluded_cases: int


def drawn_blocks(bpmn_xml: str, mapping: Mapping[str, str | None]) -> Block | None:
    """I blocchi del disegno, con i nomi di ``on_drawing``; ``None`` se non e' fatto di blocchi."""
    return blocks_of(build_petri_net(bpmn_xml, relevant_elements=(v for v in mapping.values() if v)))


def on_drawing(path: Trace, mapping: Mapping[str, str | None]) -> Trace:
    """Il caso con i nomi degli elementi del disegno: due file possono chiamare lo stesso passo in due modi."""
    return tuple(mapping.get(activity) or activity for activity in path)


def corrections_by_case(
    log: EventLog, bpmn_xml: str, mapping: Mapping[str, str | None], *, habits: Habits | None = None
) -> CaseCorrections:
    """Quante correzioni servono a ogni caso per seguire il disegno; zero se lo segue gia'.

    Un caso con piu' documenti (``EventLog.paths``) lo segue se lo segue ogni sua strada; le correzioni sono
    quelle della strada peggiore.

    ``mapping`` e' quello di ``check_conformance``: un'attivita' fuori dal disegno e' una correzione.
    ``habits`` distingue i casi con le stesse correzioni: prima i piu' rari. Sono imparate sui nomi di ``on_drawing``.

    Raises:
        ConformanceModelError: Se il BPMN non si puo' riprodurre.
    """
    net = build_petri_net(bpmn_xml, relevant_elements=(v for v in mapping.values() if v))
    paths = log.paths()
    variants = Counter(path for ways in paths.values() for path in ways).most_common(DEFAULT_MAX_VARIANTS)
    block = blocks_of(net)
    needed: dict[Trace, int] = {}
    corrections = Corrections(block) if block is not None else None
    if corrections is not None:
        for path, _ in variants:
            # Un'attivita' senza elemento non e' di nessun blocco: conta come passo in piu'.
            needed[path] = corrections.of(tuple(mapping.get(activity) or "" for activity in path))
    else:
        for path, cases in variants:
            variant, _, _ = replay_variant(net, mapping, path, cases)
            outside = sum(activity in variant.unmodeled for activity in path)
            needed[path] = variant.missing + variant.remaining + outside
    usual: dict[Trace, tuple[bool, float]] = {}
    for path in needed if habits else ():
        assert habits is not None
        known = on_drawing(path, mapping)
        usual[path] = habits.unusual(known), habits.rarity(known)
    found = [
        # I passi del caso intero stanno in ogni strada: sommarle li conterebbe piu' volte. Vale la peggiore.
        CaseCorrection(
            case, max(needed[path] for path in ways),
            *((any(usual[path][0] for path in ways), max(usual[path][1] for path in ways)) if habits else ()),
        )
        for case, ways in paths.items() if all(path in needed for path in ways)
    ]
    found.sort(key=lambda case: (-case.corrections, -(case.rarity or 0), case.case_id))
    return CaseCorrections(corrections is not None and corrections.exact, tuple(found), len(paths) - len(found))
