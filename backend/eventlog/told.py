"""Lo stesso miner, quando non c'e' un log: il grafo viene da cio' che le fonti raccontano.

I tagli sono quelli dei log (``alternatives``, ``in_order``), e cosi' i blocchi e il disegno. Cambiano quattro cose:

- si divide il grafo e non i casi: un racconto non ha casi da dividere;
- decisioni ed eventi sono punti del percorso come le attivita', e alla fine si tolgono: e' li' che ci si divide e si torna;
- scelta o parallelo lo dicono le prove (``Relation.kind``), non quante volte i due ordini capitano. Senza prova si
  tiene un'ipotesi e la si dichiara in ``open``: diventa una domanda;
- un ritorno raccontato e' un giro; cio' che si fa solo per tornare indietro e' il suo rifacimento.

Le quote (``Block.times``) non dicono niente: chi racconta non conta i casi.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from itertools import chain, combinations, pairwise
from typing import Literal

from backend.agents.plan_coherence import reachable
from backend.behaviour.evidence import Behaviour, Relation
from backend.eventlog.discovery import Block, Follows, alternatives, in_order, tidy

type _Part = frozenset[str]
_NOTHING = Block("nothing", 1)


@dataclass(frozen=True, slots=True)
class Undetermined:
    """Gruppi di attivita' che si dividono, e nessuna fonte dice se se ne fa uno solo o tutti."""

    parts: tuple[_Part, ...]
    drawn_as: Literal["choice", "parallel"]


@dataclass(frozen=True, slots=True)
class Told:
    block: Block
    open: tuple[Undetermined, ...] = ()
    #: Giri e scorciatoie (da, a) che il disegno non riesce a contenere: raccontati, ma non disegnati.
    undrawn: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class _Round:
    """Si torna a ``first`` dopo ``last``, passando da ``redo`` se c'e' qualcosa da fare prima. ``back``: da dove parte il ritorno."""

    first: str
    last: str
    back: str
    redo: _Part = frozenset()


def discover_told(behaviour: Behaviour, *, join: bool = True) -> Told:
    """La struttura del processo raccontato, e dove il racconto non basta a deciderla.

    Args:
        behaviour: Le prove (``backend.behaviour``).
        join: Se unire con i percorsi raccontati cio' che nessuna relazione unisce.
    """
    steps = {one.ref for one in behaviour.activities if one.part_of is None}
    actions = {one.ref for one in behaviour.activities if one.part_of is not None}
    ordered = [
        one for one in behaviour.relations
        if one.kind in ("precedes", "next") and one.standing != "contradicted" and one.source != one.target and not {one.source, one.target} & actions
    ]
    points = steps | {ref for one in ordered for ref in (one.source, one.target)}
    if join:
        ordered += _joined(steps, ordered, behaviour)
    if not points:
        return Told(_NOTHING)
    ordered = _rounds_apart(ordered)
    back = sorted({(one.source, one.target) for one in ordered if one.returns})

    def mined(in_line: set[str]) -> tuple[Told, set[str]]:
        graph, rounds, redos = _without_redos(_graph(points, steps, ordered), back, in_line)
        miner = _ToldMiner(behaviour.relations, rounds, redos)
        block = miner.mine(graph)
        missed = set(back) - {(one.back, one.first) for one in miner.drawn} | miner.missed
        return Told(tidy(_only(steps, block)), tuple(miner.questions(steps)), tuple(sorted(missed))), points - block.steps()

    in_line: set[str] = set()
    told, lost = mined(in_line)
    # Un rifacimento il cui giro non si disegna torna in fila con gli altri: nessuna attivita' si perde.
    while lost - in_line:
        in_line |= lost
        told, lost = mined(in_line)
    return told


def _only(steps: set[str], block: Block) -> Block:
    """Il blocco senza decisioni ed eventi: hanno detto dove ci si divide, il disegno mette i suoi."""
    if block.kind == "step":
        return block if block.name in steps else _NOTHING
    return replace(block, children=tuple(_only(steps, child) for child in block.children))


def _rounds_apart(relations: Iterable[Relation]) -> list[Relation]:
    """Torna indietro solo chi chiude un cerchio. Lo si decide partendo da cio' che e' piu' sostenuto."""
    found: list[Relation] = []
    onward: defaultdict[str, set[str]] = defaultdict(set)
    for one in sorted(relations, key=lambda one: (one.returns, one.standing == "inferred")):
        returns = one.source in reachable(onward, one.target)
        if not returns:
            onward[one.source].add(one.target)
        found.append(replace(one, returns=returns))
    return found


def _joined(steps: set[str], ordered: list[Relation], behaviour: Behaviour) -> list[Relation]:
    """Dove un racconto si interrompe e un percorso continua, si continua: solo fra pezzi che niente unisce, e mai contro una relazione."""
    found: list[Relation] = []
    near: defaultdict[str, set[str]] = defaultdict(set)
    for one in ordered:
        near[one.source].add(one.target)
        near[one.target].add(one.source)
    judged = {frozenset((one.source, one.target)) for one in behaviour.relations if one.kind in ("exclusive", "parallel") or one.standing == "contradicted"}
    for trace in behaviour.traces:
        for here, after in pairwise(step for step in trace.steps if step in steps):
            if {here, after} not in judged and after not in reachable(near, here):
                near[here].add(after)
                near[after].add(here)
                found.append(Relation(here, after, "precedes", "described", "inferred", trace.condition))
    return found


def _graph(points: set[str], steps: set[str], ordered: Iterable[Relation]) -> Follows:
    graph = Follows(sorted(points))
    onward = [one for one in ordered if not one.returns]
    conditional = {(one.source, one.target) for one in onward} - {(one.source, one.target) for one in onward if not one.condition}
    ways: dict[str, set[str]] = {point: set() for point in graph.steps}
    for one in onward:
        ways[one.source].add(one.target)
    for point in graph.steps:
        for then in sorted(ways[point]):
            # «Prima di» non e' «subito prima»: fra due attivita', senza una condizione, dove si arriva gia' per un'altra strada, non e' una scorciatoia.
            if point in steps and (point, then) not in conditional and any(then in reachable(ways, other) for other in ways[point] - {then}):
                ways[point].discard(then)
            else:
                graph.after[point][then] = 1
    entered = set().union(*ways.values())
    returning = {one.source for one in ordered if one.returns}
    graph.starts.update({point: 1 for point in graph.steps if point not in entered})
    # Chi puo' solo tornare indietro non e' una fine.
    graph.ends.update({point: 1 for point in graph.steps if not ways[point] and point not in returning})
    return graph


def _without_redos(
    graph: Follows, back: list[tuple[str, str]], in_line: set[str]
) -> tuple[Follows, list[_Round], dict[_Part, Follows]]:
    """Il grafo senza cio' che si fa solo per tornare indietro, i giri, e i pezzi tolti. ``in_line``: chi non si toglie."""
    ways = {step: set(graph.after[step]) for step in graph.steps}

    def finishing() -> set[str]:
        return {step for step in graph.steps if any(graph.ends[one] for one in reachable(ways, step))}

    for last, _ in back:
        # Dove si arriva senza passare da chi puo' finire, o si finisce li' o non si finisce mai.
        if last not in (done := finishing()) and (last in in_line or not any(last in reachable(ways, one) for one in done)):
            graph.ends[last] = 1
    done = finishing()
    beside: defaultdict[str, set[str]] = defaultdict(set)
    for step in graph.steps:
        for then in ways[step]:
            if not {step, then} & done:
                beside[step].add(then)
                beside[then].add(step)
    rounds: list[_Round] = []
    pieces: dict[_Part, Follows] = {}
    for last, first in back:
        redo = frozenset() if last in done or first not in done else frozenset(reachable(beside, last))
        if not redo:
            rounds.append(_Round(first, last, last))
            continue
        rounds += [_Round(first, entry, last, redo) for entry in sorted(done) if ways[entry] & redo]
        pieces.setdefault(redo, _inside(graph, redo)).ends[last] = 1
    # Andare a rifare non e' finire: chi ci entra non ha un'uscita in piu'.
    kept = Follows([step for step in graph.steps if step in done])
    for step in kept.steps:
        kept.starts.update({step: 1} if graph.starts[step] else {})
        kept.ends.update({step: 1} if graph.ends[step] else {})
        kept.after[step].update({then: 1 for then in graph.after[step] if then in done})
    return kept, rounds, pieces


def _inside(graph: Follows, part: _Part) -> Follows:
    """Il pezzo di grafo: si comincia da dove ci si entra e si finisce da dove se ne esce."""
    piece = Follows(sorted(part))
    piece.starts.update({step: 1 for step in piece.steps if graph.starts[step]})
    piece.ends.update({step: 1 for step in piece.steps if graph.ends[step]})
    for step in graph.steps:
        for then in graph.after[step]:
            if step in part and then in part:
                piece.after[step][then] = 1
            elif then in part:
                piece.starts[then] = 1
            elif step in part:
                piece.ends[step] = 1
    return piece


@dataclass(slots=True)
class _ToldMiner:
    relations: tuple[Relation, ...]
    rounds: list[_Round]
    redos: Mapping[_Part, Follows]
    open: list[Undetermined] = field(default_factory=list)
    drawn: set[_Round] = field(default_factory=set)
    #: Le scorciatoie che si incrociano con un'altra e restano fuori dal disegno.
    missed: set[tuple[str, str]] = field(default_factory=set)
    _skipped: set[tuple[int, int]] = field(default_factory=set)

    def questions(self, steps: set[str]) -> Iterable[Undetermined]:
        """Le diramazioni senza prova, dette con le sole attivita'. Un ramo che non ne ha nessuna e' il non fare niente."""
        for one in self.open:
            parts = tuple(part & steps for part in one.parts)
            if any(parts):
                yield replace(one, parts=parts)

    def mine(self, graph: Follows) -> Block:
        inside = [one for one in self.rounds if {one.first, one.last} <= set(graph.steps)]
        if len(graph.steps) == 1:
            return self._again(Block("step", 1, graph.steps[0]), inside)
        if len(parts := alternatives(graph)) > 1:
            return Block(self._branching(graph, parts), 1, children=tuple(self.mine(_inside(graph, part)) for part in parts))
        if len(parts := in_order(graph)) > 1:
            return self._sequence(graph, parts, inside)
        return self._as_told(graph, inside)

    def _branching(self, graph: Follows, parts: list[_Part]) -> Literal["choice", "parallel"]:
        """Lo dice la prova, e la prova deve parlare di ogni coppia di rami: due che si escludono non dicono niente del terzo."""
        branch = {step: at for at, part in enumerate(parts) for step in part}
        said: defaultdict[str, set[tuple[int, ...]]] = defaultdict(set)
        for one in self.relations:
            if one.kind in ("exclusive", "parallel") and one.standing != "contradicted" and {one.source, one.target} <= set(branch):
                said[one.kind].add(tuple(sorted((branch[one.source], branch[one.target]))))
        pairs = set(combinations(range(len(parts)), 2))
        exclusive, parallel = said["exclusive"] & pairs, said["parallel"] & pairs
        if exclusive == pairs and not parallel:
            return "choice"
        if parallel == pairs and not exclusive:
            return "parallel"
        # Una condizione per entrare in un ramo dice che non sempre ci si va. Senza, chi racconta due cose le fa tutte e due.
        drawn: Literal["choice", "parallel"] = "choice" if any(one.condition and one.target in graph.starts for one in self.relations) else "parallel"
        self.open.append(Undetermined(tuple(parts), drawn))
        return drawn

    def _sequence(self, graph: Follows, parts: list[_Part], rounds: list[_Round]) -> Block:
        """Le parti in fila: i tratti che si possono saltare sono una scelta, quelli che si ripetono un giro."""
        place = {step: at for at, part in enumerate(parts) for step in part}
        last = len(parts)
        arrows = [(step, then, place[step] + 1, place[then]) for step in graph.steps for then in graph.after[step]]
        arrows += [("", step, 0, place[step]) for step in graph.starts] + [(step, "", place[step] + 1, last) for step in graph.ends]
        skips = {(begin, end): (step, then) for step, then, begin, end in sorted(arrows) if begin < end}
        spans: list[tuple[int, int, _Round | None]] = [(begin, end, None) for begin, end in sorted(skips)]
        spans += [(place[one.first], place[one.last] + 1, one) for one in rounds if place[one.first] < place[one.last]]
        blocks = [self.mine(_inside(graph, part)) for part in parts]
        row = self._row(blocks, 0, last, spans)
        self.missed |= {arrow for span, arrow in skips.items() if span not in self._skipped}
        self._skipped.clear()
        return row

    def _row(self, blocks: list[Block], begin: int, end: int, spans: list[tuple[int, int, _Round | None]]) -> Block:
        """I blocchi da ``begin`` a ``end``, con i tratti piu' larghi per primi. Due tratti che si incrociano non si annidano: vince il primo."""
        whole = [one for one in spans if (one[0], one[1]) == (begin, end)]
        inner = [one for one in spans if one not in whole and begin <= one[0] and one[1] <= end]
        row: list[Block] = []
        at = begin
        while at < end:
            wide = max((one for one in inner if one[0] == at), key=lambda one: one[1], default=None)
            row.append(self._row(blocks, at, wide[1], inner) if wide else blocks[at])
            at = wide[1] if wide else at + 1
        done = Block("sequence", 1, children=tuple(row))
        done = self._again(done, [one for _, _, one in whole if one])
        if all(one is not None for _, _, one in whole):
            return done
        self._skipped.add((begin, end))
        return Block("choice", 1, children=(done, _NOTHING))

    def _again(self, body: Block, rounds: list[_Round]) -> Block:
        if not rounds:
            return body
        self.drawn.update(rounds)
        redos = {one.redo for one in rounds}
        ways = tuple(self._redo(redo) for redo in sorted(redos, key=sorted))
        return Block("loop", 1, children=(body, ways[0] if len(ways) == 1 else Block("choice", 1, children=ways)))

    def _redo(self, redo: _Part) -> Block:
        if not redo:
            return _NOTHING
        return self.mine(self.redos[redo])

    def _as_told(self, graph: Follows, rounds: list[_Round]) -> Block:
        """Un pezzo che nessun taglio divide si disegna come e' raccontato, passaggio per passaggio, ritorni compresi."""
        self.drawn.update(rounds)
        redos = sorted({one.redo for one in rounds if one.redo}, key=sorted)
        self._ask_about_splits(graph)
        at = {step: place for place, step in enumerate(graph.steps)}
        links: list[tuple[int | None, int | None, int]] = [(None, at[step], 1) for step in graph.starts]
        links += [(at[step], at[then], 1) for step in graph.steps for then in graph.after[step]]
        links += [(at[step], None, 1) for step in graph.ends]
        for one in rounds:
            back = len(at) + redos.index(one.redo) if one.redo else at[one.last]
            links += [(at[one.last], back, 1)] if one.redo else []
            links += [(back, at[one.first], 1)]
        # Chi torna indietro da un giro piu' largo, disegnato intorno a questo pezzo, da qui esce.
        leaving = {begin for begin, _, _ in links}
        links += [(place, None, 1) for place in at.values() if place not in leaving]
        children = (*(Block("step", 1, step) for step in graph.steps), *map(self._redo, redos))
        return Block("flow", 1, children=children, links=tuple(dict.fromkeys(links)))

    def _ask_about_splits(self, graph: Follows) -> None:
        """Passaggio per passaggio si sanno disegnare solo le scelte: dove la prova non dice «scelta», si chiede."""
        ways = {step: set(graph.after[step]) for step in graph.steps}
        for ahead in (set(graph.starts), *ways.values()):
            unproven = [pair for pair in combinations(sorted(ahead), 2) if not self._apart(ways, *pair)]
            if unproven:
                self.open.append(Undetermined(tuple(frozenset({one}) for one in dict.fromkeys(chain(*unproven))), "choice"))

    def _apart(self, ways: Mapping[str, set[str]], one: str, other: str) -> bool:
        """Se fra le due strade non c'e' niente da chiedere: si escludono, o una e' la scorciatoia dell'altra."""
        mine, theirs = reachable(ways, one), reachable(ways, other)
        said = {
            told.kind for told in self.relations if told.standing != "contradicted" and told.kind in ("exclusive", "parallel")
            and any(a in mine - theirs and b in theirs - mine for a, b in ((told.source, told.target), (told.target, told.source)))
        }
        return one in theirs or other in mine or said == {"exclusive"}
