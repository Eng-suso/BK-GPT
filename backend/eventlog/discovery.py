"""Il disegno di un processo ricavato dai casi reali di un log.

E' l'Inductive Miner di Leemans, Fahland e van der Aalst (2013), nella versione che
sopporta i percorsi rari (IMf, 2014), scritto dagli articoli. Guarda quale passo segue
quale, cerca il taglio che divide i passi in due o piu' parti - una dopo l'altra, in
alternativa, in parallelo, da ripetere - e ricomincia dentro ogni parte.

Si usa questo e non un altro perche' il risultato e' fatto di blocchi uno dentro l'altro:
ogni strada aperta si richiude, quindi il disegno non puo' bloccarsi a meta'. Tutto il
resto lo decide il consulente: ``detail`` dice quanto un percorso deve essere raro per
restare fuori, e cio' che resta fuori si dichiara.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Literal

Trace = tuple[str, ...]
#: Le sequenze di passi del log, ognuna con i casi che la seguono.
Variants = Mapping[Trace, int]
Kind = Literal["step", "nothing", "sequence", "choice", "parallel", "loop", "flow"]

_START, _END = "\x00start", "\x00end"


@dataclass(frozen=True, slots=True)
class Block:
    """Un pezzo di processo. ``times`` conta quante volte il log ci passa.

    ``loop`` ha due figli: cio' che si fa, e cio' che si fa prima di rifarlo.
    ``flow`` e' un percorso: i figli si seguono come dicono ``links``, con salti e ritorni liberi.
    """

    kind: Kind
    times: int
    name: str = ""
    children: tuple[Block, ...] = ()
    #: Solo per ``flow``: da quale figlio a quale altro, e quante volte. ``None`` e' il bordo del blocco.
    links: tuple[tuple[int | None, int | None, int], ...] = ()

    def steps(self) -> set[str]:
        if self.kind == "step":
            return {self.name}
        return {step for child in self.children for step in child.steps()}


def discover(variants: Variants, *, rare: float = 0.0, seldom: float = 0.0) -> Block:
    """I blocchi del processo che spiega le sequenze del log.

    Con ``rare`` a zero il disegno sa rifare ogni caso. Fra 0 e 1: dove nessun taglio
    spiega tutto, si ignorano i passaggi piu' rari di questa quota rispetto al piu'
    frequente che parte dallo stesso passo. ``seldom`` e' la stessa quota per le inversioni: sotto,
    un passaggio e' un'eccezione all'ordine fra due passi e non basta a dirli indipendenti.
    """
    return tidy(_Miner(rare, seldom).mine(Counter(variants)))


@dataclass(slots=True)
class Follows:
    """Quale passo segue quale, e con quali comincia e finisce."""

    steps: list[str]
    after: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    starts: Counter[str] = field(default_factory=Counter)
    ends: Counter[str] = field(default_factory=Counter)

    @classmethod
    def of(cls, log: Variants) -> Follows:
        seen: dict[str, None] = {}
        for trace in log:
            seen.update(dict.fromkeys(trace))
        found = cls(sorted(seen))
        for trace, cases in log.items():
            if not trace:
                continue
            found.starts[trace[0]] += cases
            found.ends[trace[-1]] += cases
            for before, then in zip(trace, trace[1:], strict=False):
                found.after[before][then] += cases
        return found

    def without_rare(self, rare: float) -> Follows:
        kept = Follows(self.steps)
        for step in self.steps:
            strongest = max([*self.after[step].values(), self.ends[step]], default=0)
            for then, times in self.after[step].items():
                if times >= strongest * rare:
                    kept.after[step][then] = times
        for mine, theirs in ((self.starts, kept.starts), (self.ends, kept.ends)):
            strongest = max(mine.values(), default=0)
            theirs.update({step: times for step, times in mine.items() if times >= strongest * rare})
        return kept


@dataclass(frozen=True, slots=True)
class _Miner:
    rare: float
    seldom: float = 0.0

    def mine(self, log: Counter[Trace]) -> Block:
        cases = log.total()
        empty = log.get((), 0)
        if empty:
            rest = Counter({trace: times for trace, times in log.items() if trace})
            if not rest:
                return Block("nothing", cases)
            if empty <= cases * self.rare:
                return self.mine(rest)
            return Block("choice", cases, children=(Block("nothing", empty), self.mine(rest)))
        follows = Follows.of(log)
        if len(follows.steps) == 1:
            return self._single(follows.steps[0], log, cases)
        graphs = [follows, follows.without_rare(self.rare)] if self.rare else [follows]
        if self.seldom and len(alternatives(follows)) == len(in_order(follows)) == 1:
            usual = follows.without_rare(self.seldom)
            if len(in_order(usual)) > 1:
                graphs = [usual]
        for graph in graphs:
            block = self._cut(graph, log, cases)
            if block is not None:
                return block
        return self._fall_through(follows, log, cases)

    def _single(self, step: str, log: Counter[Trace], cases: int) -> Block:
        """Un passo solo: una volta, o piu' volte se succede abbastanza spesso."""
        times = sum(len(trace) * count for trace, count in log.items())
        repeated = sum(count for trace, count in log.items() if len(trace) > 1)
        if repeated <= cases * self.rare:
            return Block("step", cases, step)
        return Block("loop", cases, children=(Block("step", times, step), Block("nothing", times - cases)))

    def _cut(self, graph: Follows, log: Counter[Trace], cases: int) -> Block | None:
        if len(parts := alternatives(graph)) > 1:
            return Block("choice", cases, children=tuple(self.mine(part) for part in split_choice(log, parts) if part))
        if len(parts := in_order(graph)) > 1:
            return Block("sequence", cases, children=tuple(map(self.mine, split_order(log, parts))))
        if len(parts := _together(graph)) > 1:
            return Block("parallel", cases, children=tuple(map(self.mine, split_together(log, parts))))
        if len(parts := _repeating(graph)) > 1:
            body, *redos = _split_loop(log, parts)
            again = [self.mine(redo) for redo in redos if redo]
            if not again:
                return None
            times = sum(block.times for block in again)
            redo = again[0] if len(again) == 1 else Block("choice", times, children=tuple(again))
            return Block("loop", cases, children=(self.mine(body), redo))
        return None

    def _fall_through(self, follows: Follows, log: Counter[Trace], cases: int) -> Block:
        """Nessun taglio spiega i passi rimasti: si toglie il minimo e si riprova."""
        having = {step: sum(times for trace, times in log.items() if step in trace) for step in follows.steps}
        once = {step for step in follows.steps if all(trace.count(step) == 1 for trace in log)}
        # Un passo che, tolto, lascia un resto spiegabile: sta in parallelo al resto.
        for step in sorted(follows.steps, key=lambda name: (name not in once, having[name])):
            rest = project(log, set(follows.steps) - {step})
            graph = Follows.of(Counter({trace: times for trace, times in rest.items() if trace}))
            if any(len(cut(graph)) > 1 for cut in (alternatives, in_order, _together, _repeating)):
                return Block("parallel", cases, children=(self.mine(project(log, {step})), self.mine(rest)))
        # Un passo fatto una volta sola in ogni caso, ovunque capiti.
        if once:
            step = min(once)
            rest = project(log, set(follows.steps) - {step})
            return Block("parallel", cases, children=(Block("step", cases, step), self.mine(rest)))
        # Il lavoro ricomincia da capo dentro lo stesso caso.
        rounds: Counter[Trace] = Counter()
        for trace, times in log.items():
            begin = 0
            for position in range(1, len(trace)):
                if trace[position] in follows.starts and trace[position - 1] in follows.ends:
                    rounds[trace[begin:position]] += times
                    begin = position
            rounds[trace[begin:]] += times
        if rounds.total() > cases and len(rounds) != len(log):
            return Block("loop", cases, children=(self.mine(rounds), Block("nothing", rounds.total() - cases)))
        # Qualunque ordine, quante volte si vuole.
        done: Counter[str] = Counter()
        for trace, times in log.items():
            for step in trace:
                done[step] += times
        any_step = tuple(Block("step", done[step], step) for step in follows.steps)
        return Block("loop", cases, children=(
            Block("choice", done.total(), children=any_step), Block("nothing", done.total() - cases)
        ))


# --------------------------------------------------------------------------- #
# I tagli
# --------------------------------------------------------------------------- #


class Groups[T: (str, int)]:
    """Passi, o altre cose, che stanno insieme (union-find)."""

    def __init__(self, members: Iterable[T]) -> None:
        self._leader: dict[T, T] = {one: one for one in members}

    def find(self, one: T) -> T:
        while self._leader[one] != one:
            self._leader[one] = self._leader[self._leader[one]]
            one = self._leader[one]
        return one

    def join(self, one: T, other: T) -> None:
        self._leader[self.find(one)] = self.find(other)

    def parts(self) -> list[frozenset[T]]:
        members: dict[T, set[T]] = defaultdict(set)
        for one in self._leader:
            members[self.find(one)].add(one)
        return sorted(map(frozenset, members.values()), key=min)


def alternatives(graph: Follows) -> list[frozenset[str]]:
    """Parti mai collegate fra loro: o l'una o l'altra."""
    groups = Groups(graph.steps)
    for before, following in graph.after.items():
        for then in following:
            groups.join(before, then)
    return groups.parts()


def in_order(graph: Follows) -> list[frozenset[str]]:
    """Parti da cui si va avanti e non si torna: una dopo l'altra."""
    reach = _reachable(graph)
    groups = Groups(graph.steps)
    for position, one in enumerate(graph.steps):
        for other in graph.steps[position + 1:]:
            if (other in reach[one]) == (one in reach[other]):
                groups.join(one, other)
    parts = groups.parts()
    # Fondere due parti puo' renderne inseparabili altre due.
    while True:
        merged = _merge_unordered(parts, reach)
        if len(merged) == len(parts):
            break
        parts = merged
    return sorted(parts, key=lambda part: -sum(any(step in reach[mine] for mine in part) for step in graph.steps if step not in part))


def _merge_unordered(parts: list[frozenset[str]], reach: dict[str, set[str]]) -> list[frozenset[str]]:
    for position, one in enumerate(parts):
        for other in parts[position + 1:]:
            forth = any(step in reach[mine] for mine in one for step in other)
            back = any(step in reach[mine] for mine in other for step in one)
            if forth == back:
                return [part for part in parts if part not in (one, other)] + [one | other]
    return parts


def _reachable(graph: Follows) -> dict[str, set[str]]:
    reach: dict[str, set[str]] = {}
    for step in graph.steps:
        seen: set[str] = set()
        waiting = list(graph.after[step])
        while waiting:
            then = waiting.pop()
            if then not in seen:
                seen.add(then)
                waiting.extend(graph.after[then])
        reach[step] = seen
    return reach


def _together(graph: Follows) -> list[frozenset[str]]:
    """Parti che si alternano in ogni ordine, ognuna capace di aprire e chiudere: in parallelo."""
    groups = Groups(graph.steps)
    for position, one in enumerate(graph.steps):
        for other in graph.steps[position + 1:]:
            if other not in graph.after[one] or one not in graph.after[other]:
                groups.join(one, other)
    whole = [part for part in groups.parts() if not graph.starts.keys().isdisjoint(part) and not graph.ends.keys().isdisjoint(part)]
    partial = set(graph.steps) - {step for part in whole for step in part}
    if partial and whole:
        smallest = min(whole, key=lambda part: (len(part), min(part)))
        whole[whole.index(smallest)] = smallest | partial
    return whole


def _repeating(graph: Follows) -> list[frozenset[str]]:
    """La prima parte e' il lavoro, le altre sono cio' che si fa prima di rifarlo."""
    edges = set(graph.starts) | set(graph.ends)
    inner = [step for step in graph.steps if step not in edges]
    if not inner or not edges:
        return []
    groups = Groups(inner)
    for before, following in graph.after.items():
        for then in following:
            if before not in edges and then not in edges:
                groups.join(before, then)
    body = set(edges)
    redos: list[frozenset[str]] = []
    for part in groups.parts():
        into = {before for before in edges for then in graph.after[before] if then in part}
        out = {then for before in part for then in graph.after[before] if then in edges}
        # Si rifa' solo partendo da dove il lavoro finisce e tornando dove comincia, da ognuno.
        leaves_from_every_end = into <= set(graph.ends) and all(
            _touches(graph, graph.ends, step, forward=False) for step in part if any(step in graph.after[e] for e in edges)
        )
        back_to_every_start = out <= set(graph.starts) and all(
            _touches(graph, graph.starts, step, forward=True) for step in part if any(then in edges for then in graph.after[step])
        )
        if into and out and leaves_from_every_end and back_to_every_start:
            redos.append(part)
        else:
            body |= part
    return [frozenset(body), *redos] if redos else []


def _touches(graph: Follows, edges: Iterable[str], step: str, *, forward: bool) -> bool:
    return all((edge in graph.after[step]) if forward else (step in graph.after[edge]) for edge in edges)


# --------------------------------------------------------------------------- #
# Dividere i casi secondo un taglio; cio' che non torna e' un percorso raro e si toglie
# --------------------------------------------------------------------------- #


def project(log: Counter[Trace], steps: set[str] | frozenset[str]) -> Counter[Trace]:
    projected: Counter[Trace] = Counter()
    for trace, times in log.items():
        projected[tuple(step for step in trace if step in steps)] += times
    return projected


def split_choice(log: Counter[Trace], parts: list[frozenset[str]]) -> list[Counter[Trace]]:
    split: list[Counter[Trace]] = [Counter() for _ in parts]
    for trace, times in log.items():
        best = max(range(len(parts)), key=lambda index: sum(step in parts[index] for step in trace))
        split[best][tuple(step for step in trace if step in parts[best])] += times
    return split


def split_together(log: Counter[Trace], parts: list[frozenset[str]]) -> list[Counter[Trace]]:
    return [project(log, part) for part in parts]


def split_order(log: Counter[Trace], parts: list[frozenset[str]]) -> list[Counter[Trace]]:
    """Ogni caso si divide dove si perdono meno passi."""
    part_of = {step: index for index, part in enumerate(parts) for step in part}
    split: list[Counter[Trace]] = [Counter() for _ in parts]
    for trace, times in log.items():
        order = [part_of[step] for step in trace]
        if order == sorted(order):  # Quasi tutti: niente da scegliere.
            begin = 0
            for index in range(len(parts)):
                end = begin + order.count(index)
                split[index][trace[begin:end]] += times
                begin = end
            continue
        # best[k]: passi tenuti finora se si e' arrivati alla parte k; chosen: da quale parte si veniva.
        best = [0] * len(parts)
        chosen: list[list[int]] = []
        for step in trace:
            came: list[int] = []
            leader = 0
            for index in range(len(parts)):
                if best[index] > best[leader]:
                    leader = index
                came.append(leader)
            best = [best[came[index]] + (part_of[step] == index) for index in range(len(parts))]
            chosen.append(came)
        at = max(range(len(parts)), key=lambda index: (best[index], -index))
        assigned = [0] * len(trace)
        for position in range(len(trace) - 1, -1, -1):
            assigned[position] = at
            at = chosen[position][at]
        for index in range(len(parts)):
            split[index][tuple(
                step for step, part in zip(trace, assigned, strict=True) if part == index and part_of[step] == index
            )] += times
    return split


def _split_loop(log: Counter[Trace], parts: list[frozenset[str]]) -> list[Counter[Trace]]:
    part_of = {step: index for index, part in enumerate(parts) for step in part}
    split: list[Counter[Trace]] = [Counter() for _ in parts]
    for trace, times in log.items():
        rounds: list[tuple[int, list[str]]] = [(0, [])]
        for step in trace:
            index = part_of[step]
            if index != rounds[-1][0]:
                if index and rounds[-1][0]:
                    rounds.append((0, []))  # Da un rifacimento all'altro si passa dal lavoro, anche se vuoto.
                rounds.append((index, []))
            rounds[-1][1].append(step)
        if rounds[-1][0]:
            rounds.append((0, []))
        for index, done in rounds:
            split[index][tuple(done)] += times
    return split


# --------------------------------------------------------------------------- #
# Un disegno piu' semplice con lo stesso significato
# --------------------------------------------------------------------------- #


def tidy(block: Block) -> Block:
    children = [tidy(child) for child in block.children]
    if block.kind in ("sequence", "parallel"):
        children = [child for child in children if child.kind != "nothing"]
    if block.kind in ("sequence", "parallel", "choice"):
        flat = [inner for child in children for inner in (child.children if child.kind == block.kind else (child,))]
        if block.kind == "choice":
            skipped = [child for child in flat if child.kind == "nothing"]
            flat = [child for child in flat if child.kind != "nothing"]
            if skipped:
                flat.append(Block("nothing", sum(child.times for child in skipped)))
        if not flat:
            return Block("nothing", block.times)
        if len(flat) == 1:
            return flat[0]
        children = flat
    return Block(block.kind, block.times, block.name, tuple(children), block.links)
