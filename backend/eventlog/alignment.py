"""Quante correzioni servono a un caso per seguire il disegno: l'allineamento ottimo.

Una correzione e' un passo fatto e non previsto, o previsto e non fatto. Il numero e' il
minimo possibile (Adriansyah, 2014), non la stima del replay. Cercarlo provando ogni
ordine dei rami paralleli e' esponenziale; qui si usa che il disegno e' fatto di blocchi
uno dentro l'altro e che ogni passo ci compare una volta sola. Allora i rami di un
parallelo non si contendono nessun evento e si contano ognuno per conto suo, e per il
resto basta decidere dove dividere il caso: programmazione dinamica, risultato esatto.

``blocks_of`` riconosce i blocchi in una rete qualsiasi, riducendola. Un disegno che non
si riduce (rami che si incrociano, gateway inclusivi) non ha blocchi: allora le correzioni
sono la stima del replay, e chi legge lo sa (``CaseCorrections.exact``).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from math import inf

from backend.eventlog.conformance import DEFAULT_MAX_VARIANTS, SINK, SOURCE, PetriNet, build_petri_net, replay_variant
from backend.eventlog.discovery import Block, Kind
from backend.eventlog.model import EventLog

Trace = tuple[str, ...]
_NOTHING = Block("nothing", 0)
#: Risultati parziali tenuti fra un caso e l'altro: oltre, si ricomincia da vuoto.
_MAX_KEPT = 1_000_000


# --------------------------------------------------------------------------- #
# Dalla rete ai blocchi
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class _Piece:
    """Una parte gia' riconosciuta: si comporta come una transizione sola."""

    block: Block
    consume: frozenset[str]
    produce: frozenset[str]


def blocks_of(net: PetriNet) -> Block | None:
    """I blocchi della rete, o ``None`` se non e' fatta di blocchi con ogni passo una volta sola."""
    if any(len(same) > 1 for same in net.by_element.values()) or net.initial != Counter({SOURCE: 1}):
        return None
    pieces: list[_Piece] = []
    for transition in net.transitions:
        consume, produce = frozenset(transition.consume), frozenset(transition.produce)
        if len(consume) != len(transition.consume) or len(produce) != len(transition.produce):
            return None
        block = Block("step", 0, transition.element_id) if transition.element_id else _NOTHING
        pieces.append(_Piece(block, consume, produce))
    while len(pieces) > 1:
        if not (_join_choices(pieces) or _join_sequence(pieces) or _join_loop(pieces) or _join_parallel(pieces)):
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


# --------------------------------------------------------------------------- #
# Il minimo di correzioni
# --------------------------------------------------------------------------- #


class Corrections:
    """Le correzioni minime di ogni caso, sullo stesso disegno: i casi si somigliano e i conti si riusano."""

    def __init__(self, block: Block) -> None:
        self._root = _Node(block)

    def of(self, elements: Trace) -> int:
        """Passi in piu' e in meno rispetto alla strada del disegno piu' vicina al caso."""
        if self._root.kept_results() > _MAX_KEPT:
            self._root.forget()
        return self._root.around(elements)


def _once(block: Block) -> Block:
    """Cio' che un ciclo ripete, senza i cicli che ripetono e basta: ripetere due volte e' ripetere."""
    if block.kind == "loop" and block.children[1].kind == "nothing":
        return _once(block.children[0])
    if block.kind == "choice":
        return _made("choice", *map(_once, block.children))
    return block


class _Node:
    __slots__ = ("kind", "steps", "children", "empty", "most", "_known")

    def __init__(self, block: Block) -> None:
        self.kind = block.kind
        self.steps = frozenset(block.steps())
        children = block.children
        if block.kind == "loop" and children[1].kind == "nothing":
            children = (_once(children[0]), children[1])
        self.children = [_Node(child) for child in children]
        self._known: dict[Trace, int] = {}
        #: Le correzioni se qui non e' successo niente.
        self.empty = self._if_empty()
        #: Quanti passi puo' fare al massimo.
        self.most = self._longest()

    def _if_empty(self) -> int:
        if self.kind == "step":
            return 1
        if self.kind == "nothing":
            return 0
        if self.kind == "choice":
            return min(child.empty for child in self.children)
        if self.kind == "loop":
            return self.children[0].empty
        return sum(child.empty for child in self.children)

    def _longest(self) -> float:
        if self.kind == "step":
            return 1
        if self.kind == "loop":
            return inf if self.steps else 0
        longest = [child.most for child in self.children]
        return max(longest) if self.kind == "choice" else sum(longest)

    def kept_results(self) -> int:
        return len(self._known) + sum(child.kept_results() for child in self.children)

    def forget(self) -> None:
        self._known.clear()
        for child in self.children:
            child.forget()

    def around(self, events: Trace) -> int:
        """Le correzioni su ``events``, dove cio' che non e' di questo blocco e' tutto in piu'."""
        mine = tuple(event for event in events if event in self.steps)
        return self.cost(mine) + len(events) - len(mine)

    def cost(self, events: Trace) -> int:
        """Le correzioni su eventi tutti di questo blocco."""
        if not events:
            return self.empty
        found = self._known.get(events)
        if found is None:
            found = self._known[events] = self._least(events)
        return found

    def _least(self, events: Trace) -> int:
        if self.kind == "step":
            return len(events) - 1
        if self.kind == "choice":
            # Un ramo senza nessuno di questi eventi li ha tutti in piu'.
            best = self.empty + len(events)
            present = set(events)
            for child in self.children:
                if not present.isdisjoint(child.steps):
                    best = min(best, child.around(events))
            return best
        if self.kind == "parallel":
            return sum(child.cost(tuple(e for e in events if e in child.steps)) for child in self.children)
        return self._in_order(events) if self.kind == "sequence" else self._repeated(events)

    def _in_order(self, events: Trace) -> int:
        """best[k]: il minimo per i primi k eventi con le parti viste finora."""
        first, *others = self.children
        pieces = _Pieces(first, events)
        best = [pieces.cost(0, end) for end in range(len(events) + 1)]
        for child in others:
            pieces = _Pieces(child, events)
            best = [pieces.cheapest(best, end, best[end] + child.empty) for end in range(len(events) + 1)]
        return best[-1]

    def _repeated(self, events: Trace) -> int:
        """done[k] dopo il lavoro, again[k] dopo cio' che si fa prima di rifarlo."""
        body, redo = (_Pieces(child, events) for child in self.children)
        done: list[int] = []
        again: list[int] = []
        for end in range(len(events) + 1):
            # Il giro che torna indietro puo' essere vuoto, il lavoro anche: si contano dopo.
            back = redo.cheapest(done, end) if end else None
            if back is None:
                done.append(self.children[0].empty)
            else:
                least = body.cheapest(again, end, back + self.children[0].empty)
                # Dall'inizio, senza essere mai tornati indietro.
                done.append(least if body.at_least(0, end) >= least else min(least, body.cost(0, end)))
            stay = done[end] + self.children[1].empty
            again.append(stay if back is None else min(back, stay))
        return done[-1]


class _Pieces:
    """Il costo di un tratto di eventi per un blocco: tratti con gli stessi eventi suoi si contano una volta."""

    __slots__ = ("_node", "_mine", "_before", "_known")

    def __init__(self, node: _Node, events: Trace) -> None:
        self._node = node
        self._mine = tuple(event for event in events if event in node.steps)
        #: Quanti eventi del blocco ci sono prima di ogni posizione.
        self._before = [0]
        for event in events:
            self._before.append(self._before[-1] + (event in node.steps))
        self._known: dict[tuple[int, int], int] = {}

    def cheapest(self, reached: list[int], end: int, best: int | None = None) -> int:
        """Il minimo per arrivare a ``end`` con un ultimo tratto non vuoto, partendo da ``reached``.

        Un tratto si conta solo se il meno che puo' costare migliora il minimo gia' trovato.
        """
        if best is None:
            best = reached[end - 1] + self.cost(end - 1, end)
        for at in range(end - 1, -1, -1):
            if reached[at] < best and reached[at] + self.at_least(at, end) < best:
                best = min(best, reached[at] + self.cost(at, end))
        return best

    def at_least(self, begin: int, end: int) -> float:
        """Meno di cosi' non costa: gli eventi altrui, i passi oltre il massimo, quelli obbligatori che mancano."""
        mine = self._before[end] - self._before[begin]
        return end - begin - mine + max(0, mine - self._node.most, self._node.empty - mine)

    def cost(self, begin: int, end: int) -> int:
        first, last = self._before[begin], self._before[end]
        found = self._known.get((first, last))
        if found is None:
            found = self._known[first, last] = self._node.cost(self._mine[first:last])
        return found + (end - begin) - (last - first)


# --------------------------------------------------------------------------- #
# I casi di un log
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class CaseCorrections:
    #: Falso: il disegno non e' fatto di blocchi e i numeri sono la stima del replay.
    exact: bool
    #: Caso e correzioni, chi ne chiede di piu' prima.
    cases: tuple[tuple[str, int], ...]
    #: I casi delle varianti piu' rare che la stima non riproduce.
    excluded_cases: int


def corrections_by_case(log: EventLog, bpmn_xml: str, mapping: Mapping[str, str | None]) -> CaseCorrections:
    """Quante correzioni servono a ogni caso per seguire il disegno; zero se lo segue gia'.

    ``mapping`` e' quello di ``check_conformance``: un'attivita' fuori dal disegno e' una correzione.

    Raises:
        ConformanceModelError: Se il BPMN non si puo' riprodurre.
    """
    net = build_petri_net(bpmn_xml, relevant_elements=(v for v in mapping.values() if v))
    paths = {case: tuple(event.activity for event in events) for case, events in log.cases().items()}
    block = blocks_of(net)
    needed: dict[Trace, int] = {}
    if block is not None:
        corrections = Corrections(block)
        for path in set(paths.values()):
            # Un'attivita' senza elemento non e' di nessun blocco: conta come passo in piu'.
            needed[path] = corrections.of(tuple(mapping.get(activity) or "" for activity in path))
    else:
        for path, cases in Counter(paths.values()).most_common(DEFAULT_MAX_VARIANTS):
            variant, _, _ = replay_variant(net, mapping, path, cases)
            outside = sum(activity in variant.unmodeled for activity in path)
            needed[path] = variant.missing + variant.remaining + outside
    found = [(case, needed[path]) for case, path in paths.items() if path in needed]
    found.sort(key=lambda item: (-item[1], item[0]))
    return CaseCorrections(block is not None, tuple(found), len(paths) - len(found))
