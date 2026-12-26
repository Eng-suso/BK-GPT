"""Lo stesso miner, quando non c'e' un log: il grafo viene da cio' che le fonti raccontano.

I tagli sono quelli dei log (``alternatives``, ``in_order``), e cosi' i blocchi e il disegno. Cambiano tre cose:

- si divide il grafo e non i casi: un racconto non ha casi da dividere;
- scelta o parallelo lo dicono le prove (``Relation.kind``), non quante volte i due ordini capitano. Senza prova si
  tiene un'ipotesi e la si dichiara in ``open``: diventa una domanda;
- un ritorno raccontato e' un giro; cio' che si fa solo per tornare indietro e' il suo rifacimento.

Le quote (``Block.times``) non dicono niente: chi racconta non conta i casi.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from itertools import combinations, pairwise

from backend.agents.plan_coherence import reachable
from backend.behaviour.evidence import Behaviour, Relation, Trace
from backend.eventlog.discovery import Block, Follows, Kind, alternatives, in_order, tidy

type _Part = frozenset[str]
_NOTHING = Block("nothing", 1)


@dataclass(frozen=True, slots=True)
class Undetermined:
    """Gruppi di attivita' che si dividono, e nessuna fonte dice se se ne fa uno solo o tutti."""

    parts: tuple[_Part, ...]
    drawn_as: Kind


@dataclass(frozen=True, slots=True)
class Told:
    block: Block
    open: tuple[Undetermined, ...] = ()
    #: Giri (da, a) che il disegno non riesce a contenere: raccontati, ma non disegnati.
    undrawn: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class _Round:
    """Si torna a ``first`` dopo ``last``, passando da ``redo`` se c'e' qualcosa da fare prima."""

    first: str
    last: str
    redo: _Part = frozenset()


def discover_told(behaviour: Behaviour, *, join: bool = True) -> Told:
    """La struttura del processo raccontato, e dove il racconto non basta a deciderla.

    Args:
        behaviour: Le prove (``backend.behaviour``).
        join: Se unire con i percorsi raccontati cio' che nessuna relazione unisce.
    """
    steps = {one.ref for one in behaviour.activities if one.part_of is None}
    ordered = [one for one in behaviour.relations if one.kind in ("precedes", "next") and one.standing != "contradicted"]
    if join:
        ordered += _joined(steps, ordered, behaviour.traces)
    if not steps:
        return Told(_NOTHING)
    ordered = _rounds_apart(ordered)
    onward, back = _direct(steps, ordered), _returns(steps, ordered)

    def mined(in_line: set[str]) -> tuple[Told, set[str]]:
        graph, rounds, redos = _without_redos(_graph(steps, onward), back, in_line)
        miner = _ToldMiner(behaviour.relations, rounds, redos)
        block = tidy(miner.mine(graph))
        missed = {(one.last, one.first) for one in rounds} - {(one.last, one.first) for one in miner.drawn}
        return Told(block, tuple(miner.open), tuple(sorted(missed))), steps - block.steps()

    in_line: set[str] = set()
    told, lost = mined(in_line)
    # Un rifacimento il cui giro non si disegna torna in fila con gli altri: nessuna attivita' si perde.
    while lost - in_line:
        in_line |= lost
        told, lost = mined(in_line)
    return told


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


def _joined(steps: set[str], ordered: list[Relation], traces: Iterable[Trace]) -> list[Relation]:
    """Dove un racconto si interrompe e un percorso continua, si continua: solo fra pezzi che niente unisce."""
    found: list[Relation] = []
    near: defaultdict[str, set[str]] = defaultdict(set)
    for one in ordered:
        near[one.source].add(one.target)
        near[one.target].add(one.source)
    for trace in traces:
        for here, after in pairwise(step for step in trace.steps if step in steps):
            if after not in reachable(near, here):
                near[here].add(after)
                near[after].add(here)
                found.append(Relation(here, after, "precedes", "described", "inferred", trace.condition))
    return found


type _Onward = dict[str, dict[str, bool]]


def _direct(steps: set[str], relations: Iterable[Relation]) -> _Onward:
    """Da ogni elemento, le attivita' che vengono subito dopo; ``""`` e' la fine. Eventi e decisioni si attraversano.

    Il valore dice se ci si va solo a una condizione. Un elemento da cui si puo' solo tornare indietro non e' una fine.
    """
    following: defaultdict[str, list[Relation]] = defaultdict(list)
    for one in relations:
        following[one.source].append(one)
    found: _Onward = {}
    for node in sorted(steps | set(following)):
        met: dict[str, bool] = {}
        waiting, seen = [(node, False)], set()
        while waiting:
            here, conditional = waiting.pop()
            if (here, conditional) in seen:
                continue
            seen.add((here, conditional))
            if not following.get(here):
                met[""] = met.get("", True) and conditional
            for one in following.get(here, ()):
                if one.returns:
                    continue
                when = conditional or bool(one.condition)
                if one.target in steps:
                    met[one.target] = met.get(one.target, True) and when
                else:
                    waiting.append((one.target, when))
        found[node] = met
    return found


def _graph(steps: set[str], onward: _Onward) -> Follows:
    graph = Follows(sorted(steps))
    entered = {then for step in steps for then in onward[step]}
    opening = {node for node in onward if node not in steps and not any(node in targets for targets in onward.values())}
    first = steps - entered or {then for node in opening for then in onward[node] if then}
    graph.starts.update(dict.fromkeys(sorted(first), 1))
    for step in graph.steps:
        for then in sorted(onward[step]):
            if then:
                graph.after[step][then] = 1
            else:
                graph.ends[step] = 1
    # «Prima di» non e' «subito prima»: senza una condizione, dove si arriva gia' per un'altra strada, non e' una scorciatoia.
    ways = {step: set(graph.after[step]) for step in graph.steps}
    for step in graph.steps:
        for then in sorted(ways[step]):
            if not onward[step][then] and any(then in reachable(ways, other) for other in ways[step] - {then}):
                ways[step].discard(then)
                del graph.after[step][then]
    return graph


def _returns(steps: set[str], relations: Iterable[Relation]) -> list[tuple[str, str]]:
    """Da quale attivita' si torna a quale: il ritorno puo' partire da una decisione e arrivare a un evento."""
    onward: defaultdict[str, set[str]] = defaultdict(set)
    before: defaultdict[str, set[str]] = defaultdict(set)
    back = []
    for one in relations:
        if one.returns:
            back.append(one)
        else:
            onward[one.source].add(one.target)
            before[one.target].add(one.source)

    def nearest(ways: Mapping[str, set[str]], ref: str) -> set[str]:
        if ref in steps:
            return {ref}
        through = {node: targets - steps for node, targets in ways.items()}
        return {near for node in reachable(through, ref) for near in ways.get(node, ()) if near in steps}

    return sorted({(last, first) for one in back for last in nearest(before, one.source) for first in nearest(onward, one.target)})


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
            rounds.append(_Round(first, last))
            continue
        rounds += [_Round(first, entry, redo) for entry in sorted(done) if ways[entry] & redo]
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

    def mine(self, graph: Follows) -> Block:
        inside = [one for one in self.rounds if {one.first, one.last} <= set(graph.steps)]
        if len(graph.steps) == 1:
            return self._again(Block("step", 1, graph.steps[0]), inside)
        if len(parts := alternatives(graph)) > 1:
            return Block(self._branching(graph, parts), 1, children=tuple(self.mine(_inside(graph, part)) for part in parts))
        if len(parts := in_order(graph)) > 1:
            return self._sequence(graph, parts, inside)
        return self._as_told(graph, inside)

    def _branching(self, graph: Follows, parts: list[_Part]) -> Kind:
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
        drawn: Kind = "choice" if any(one.condition and one.target in graph.starts for one in self.relations) else "parallel"
        self.open.append(Undetermined(tuple(parts), drawn))
        return drawn

    def _sequence(self, graph: Follows, parts: list[_Part], rounds: list[_Round]) -> Block:
        """Le parti in fila: i tratti che si possono saltare sono una scelta, quelli che si ripetono un giro."""
        place = {step: at for at, part in enumerate(parts) for step in part}
        last = len(parts)
        skips = {(place[step] + 1, place[then]) for step in graph.steps for then in graph.after[step]}
        skips |= {(0, place[step]) for step in graph.starts} | {(place[step] + 1, last) for step in graph.ends}
        spans: list[tuple[int, int, _Round | None]] = [(begin, end, None) for begin, end in sorted(skips) if begin < end]
        spans += [(place[one.first], place[one.last] + 1, one) for one in rounds if place[one.first] < place[one.last]]
        blocks = [self.mine(_inside(graph, part)) for part in parts]
        return self._row(blocks, 0, last, spans)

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
        return Block("choice", 1, children=(done, _NOTHING)) if any(one is None for _, _, one in whole) else done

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
        at = {step: place for place, step in enumerate(graph.steps)}
        links: list[tuple[int | None, int | None, int]] = [(None, at[step], 1) for step in graph.starts]
        links += [(at[step], at[then], 1) for step in graph.steps for then in graph.after[step]]
        links += [(at[step], None, 1) for step in graph.ends]
        for one in rounds:
            back = len(at) + redos.index(one.redo) if one.redo else at[one.last]
            links += [(at[one.last], back, 1)] if one.redo else []
            links += [(back, at[one.first], 1)]
        children = (*(Block("step", 1, step) for step in graph.steps), *map(self._redo, redos))
        return Block("flow", 1, children=children, links=tuple(dict.fromkeys(links)))
