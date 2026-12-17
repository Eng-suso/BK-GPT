"""B3.3: control flow sound per costruzione, dal log.

Il modello e' una catena di Markov del primo ordine sui passi dei casi, con i blocchi paralleli:

1. due attivita' sono concorrenti se, nei casi dove compaiono entrambe, si sovrappongono nel tempo
   in almeno ``THETA`` di quei casi, oppure, nei casi dove compaiono una volta ciascuna con una durata
   (i cicli e gli eventi istantanei non contano: l'ordine di due istanti non dice nulla sul tempo),
   ognuna viene prima dell'altra in almeno ``ORDER`` di quei casi; in entrambi i modi in almeno
   ``SUPPORT`` di tutti i casi;
2. un blocco e' un gruppo connesso di attivita' concorrenti; i suoi rami sono i gruppi connessi delle
   coppie non concorrenti, ognuno in sequenza nell'ordine osservato. Un gruppo che resta con un solo
   ramo (le relazioni a coppie non bastano a separarlo) non diventa un blocco: le sue attivita'
   restano passi in sequenza;
3. ogni caso, ordinato per (inizio, fine) come la NGD, diventa una sequenza di passi: un'attivita'
   fuori dai blocchi, oppure un blocco con le sue attivita' consecutive (ognuna al massimo una volta);
4. il BPMN ha un task per attivita', una scelta esclusiva dopo ogni passo con le frequenze osservate
   (fine compresa) e, per ogni blocco, un parallelo con un ramo per gruppo: i task del ramo in fila,
   ognuno saltato con la frequenza osservata se non c'e' sempre.

E' sound per costruzione: ogni passo osservato porta alla fine (ogni caso finisce), ogni ciclo ha
un'uscita con probabilita' > 0, ogni parallelo si chiude perche' ogni ramo finisce. VAL-01 lo
verifica comunque.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import combinations

from tests.simulation.benchmark.log_distance import Event, cases

BPMN_NS = "http://www.omg.org/spec/BPMN/20100524/MODEL"
START, END = "__start__", "__end__"

Step = str | frozenset[str]  # un'attivita' o un blocco parallelo
State = Step | tuple[Step, Step]  # memoria 1: il passo; memoria 2: (passo prima, passo)


def ordered(events: Iterable[Event]) -> list[Event]:
    """Gli eventi di un caso nell'ordine della NGD: (inizio, fine), stabile."""
    return sorted(events, key=lambda e: (e.start, e.end))


@dataclass(frozen=True)
class Pair:
    """Quanto due attivita' si comportano da concorrenti nel log."""

    together: int = 0  # casi con entrambe
    overlap: int = 0  # ... dove si sovrappongono nel tempo
    once: int = 0  # casi con una sola esecuzione di ciascuna, entrambe con una durata
    first: int = 0  # ... dove la prima della coppia (in ordine alfabetico) inizia prima

    def concurrent(self, cases: int, theta: float, order: float, support: float) -> bool:
        by_time = self.overlap >= theta * self.together and self.overlap >= support * cases
        late = self.once - self.first
        by_order = self.once > 0 and min(self.first, late) >= order * self.once and min(self.first, late) >= support * cases
        return by_time or by_order


def concurrency(traces: Sequence[Sequence[Event]]) -> dict[tuple[str, str], Pair]:
    """Le coppie di attivita' che compaiono insieme in almeno un caso, con i loro conteggi."""
    counts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for trace in traces:
        runs = Counter(e.activity for e in trace)
        first_start, lasting = {}, set()
        for e in trace:
            first_start.setdefault(e.activity, e.start)
            if e.end > e.start:
                lasting.add(e.activity)
        hit: set[tuple[str, str]] = set()
        for i, a in enumerate(trace):
            for b in trace[i + 1 :]:
                if b.start >= a.end:
                    break
                if a.activity != b.activity and min(a.end, b.end) > max(a.start, b.start):
                    hit.add(tuple(sorted((a.activity, b.activity))))
        for pair in combinations(sorted(runs), 2):
            c = counts[pair]
            c[0] += 1
            c[1] += pair in hit
            if runs[pair[0]] == runs[pair[1]] == 1 and set(pair) <= lasting:
                c[2] += 1
                c[3] += first_start[pair[0]] < first_start[pair[1]]
    return {pair: Pair(*c) for pair, c in counts.items()}


def _groups(nodes: set[str], linked) -> list[set[str]]:
    """I gruppi connessi di ``nodes`` secondo ``linked(a, b)``."""
    left, out = set(nodes), []
    while left:
        stack, group = [min(left)], set()
        while stack:
            x = stack.pop()
            if x in group:
                continue
            group.add(x)
            stack += [y for y in left - group if linked(x, y)]
        left -= group
        out.append(group)
    return out


@dataclass(frozen=True)
class Block:
    """Un parallelo: rami in sequenza, ognuno una tupla di attivita' nell'ordine osservato."""

    branches: tuple[tuple[str, ...], ...]

    @property
    def activities(self) -> frozenset[str]:
        return frozenset(a for branch in self.branches for a in branch)


def _partitions(items: list[str]):
    """Le partizioni di ``items`` in gruppi, in ordine deterministico."""
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for smaller in _partitions(rest):
        for i in range(len(smaller)):
            yield smaller[:i] + [[first, *smaller[i]]] + smaller[i + 1 :]
        yield [[first], *smaller]


PARTITION_LIMIT = 10  # attivita' di un gruppo oltre le quali non si cercano le partizioni (Bell(10) = 115.975)


def _best_partition(group: set[str], linked) -> list[set[str]]:
    """I rami che piu' concordano con la concorrenza: concorrenti fra rami diversi, non concorrenti nello stesso ramo."""
    items = sorted(group)
    pairs = list(combinations(items, 2))
    best, best_score = [set(items)], -1
    for partition in _partitions(items):
        if len(partition) < 2:
            continue
        where = {a: i for i, part in enumerate(partition) for a in part}
        score = sum(linked(a, b) == (where[a] != where[b]) for a, b in pairs)
        if score > best_score:
            best, best_score = [set(part) for part in partition], score
    return best


def blocks(pairs: dict[tuple[str, str], Pair], cases: int, theta: float, order: float, support: float, *,
           partition: bool = False) -> list[Block]:
    """I blocchi paralleli: gruppi connessi di coppie concorrenti, rami dalle coppie non concorrenti.

    Con ``partition`` (scheda B3.3-2) i rami sono la partizione del gruppo che piu' concorda con la
    concorrenza (fino a ``PARTITION_LIMIT`` attivita'): due rami in fila (A1 -> A2 accanto a B1 -> B2) non si
    fondono in uno solo perche' A1 viene sempre prima di B2.
    """
    conc = {pair for pair, c in pairs.items() if c.concurrent(cases, theta, order, support)}
    linked = lambda a, b: tuple(sorted((a, b))) in conc  # noqa: E731
    found = []
    for group in _groups({a for pair in conc for a in pair}, linked):
        branches = []
        split = (_best_partition(group, linked) if partition and len(group) <= PARTITION_LIMIT
                 else _groups(group, lambda a, b: not linked(a, b)))
        for branch in split:
            # In fila: prima chi precede piu' spesso gli altri del ramo (casi con una esecuzione ciascuna).
            def ahead(a: str, branch=branch) -> int:
                score = 0
                for b in branch - {a}:
                    c = pairs.get(tuple(sorted((a, b))), Pair())
                    score += c.first if a < b else c.once - c.first
                return score
            branches.append(tuple(sorted(branch, key=lambda a: (-ahead(a), a))))
        if len(branches) > 1:
            found.append(Block(tuple(sorted(branches))))
    return found


def steps(trace: Sequence[Event], groups: Sequence[frozenset[str]]) -> list[tuple[Step, tuple[Event, ...]]]:
    """Il caso come passi: (passo, eventi del passo, in ordine); ``groups`` sono le attivita' dei blocchi."""
    owner = {a: g for g in groups for a in g}
    out: list[tuple[Step, tuple[Event, ...]]] = []
    i = 0
    while i < len(trace):
        act = trace[i].activity
        group = owner.get(act)
        if group is None:
            out.append((act, (trace[i],)))
            i += 1
            continue
        seen = [trace[i]]
        i += 1
        while i < len(trace) and trace[i].activity in group and trace[i].activity not in {e.activity for e in seen}:
            seen.append(trace[i])
            i += 1
        out.append((group, tuple(seen)))
    return out


Shape = tuple[tuple[str, ...], ...]  # le ondate di un blocco: attivita' sovrapposte nel tempo, un'ondata dopo l'altra


def waves(events: Sequence[Event]) -> Shape:
    """Le ondate di eventi in ordine (inizio, fine): un'ondata finisce quando un evento inizia dopo la fine di tutti i suoi."""
    out: list[list[str]] = []
    until = None
    for e in events:
        if until is None or e.start >= until:
            out.append([])
            until = e.end
        out[-1].append(e.activity)
        until = max(until, e.end)
    return tuple(tuple(w) for w in out)


@dataclass
class Model:
    """Il control flow scoperto: frequenze delle transizioni fra passi e presenza dei rami nei blocchi."""

    transitions: dict[Step, Counter] = field(default_factory=lambda: defaultdict(Counter))
    visits: Counter = field(default_factory=Counter)  # passi blocco -> visite
    present: dict[frozenset[str], Counter] = field(default_factory=lambda: defaultdict(Counter))
    branches: dict[frozenset[str], tuple[tuple[str, ...], ...]] = field(default_factory=dict)
    orders: dict[frozenset[str], Counter] = field(default_factory=lambda: defaultdict(Counter))  # blocco -> ordini osservati
    memory: int = 1  # passi da cui dipende il prossimo (scheda B3.3-3: 2)
    shapes: dict[frozenset[str], Counter] = field(default_factory=lambda: defaultdict(Counter))  # blocco -> ondate osservate

    def successors(self, state: State) -> dict[Step, float]:
        counts = self.transitions[state]
        total = sum(counts.values())
        return {nxt: n / total for nxt, n in sorted(counts.items(), key=lambda kv: _key(kv[0]))}

    def presence(self, group: frozenset[str], activity: str) -> float:
        return self.present[group][activity] / self.visits[group]

    def target(self, state: State, step: Step) -> State:
        """Lo stato dopo ``step``: il passo stesso, o (ultimo passo di ``state``, passo) con memoria 2."""
        if self.memory == 1 or step == END:
            return step
        return (state if state == START else state[-1], step)

    @staticmethod
    def step(state: State) -> Step:
        return state[-1] if isinstance(state, tuple) else state

    @property
    def states(self) -> list[State]:
        reached = {self.target(k, n) for k, c in self.transitions.items() for n in c}
        return sorted(({s for s in self.transitions if s != START} | reached) - {END}, key=_key)

    @property
    def steps(self) -> list[Step]:
        return sorted({self.step(s) for s in self.states}, key=_key)


def _key(state: State) -> tuple:
    if isinstance(state, tuple):
        return (2, *(_key(s) for s in state))
    return (1, "|".join(sorted(state))) if isinstance(state, frozenset) else (0, state)


THETA, ORDER, SUPPORT = 0.3, 0.1, 0.01  # fissati prima della misura (scheda di B3.3 in LOG.md)
DRIFT_P, DRIFT_MIN = 1e-6, 0.1  # cambio di regime: p massimo e quota minima di casi per parte (scheda B3.3-3)


def _choices(cases_steps: Sequence[list[tuple[Step, tuple[Event, ...]]]]) -> Counter:
    """Le scelte dei casi: (passo prima, passo dopo) e (("ordine", blocco), ordine delle sue attivita'): l'ordine
    dentro un blocco e il passo dopo il blocco sono due scelte distinte del G-test."""
    out: Counter = Counter()
    for case in cases_steps:
        previous: Step = START
        for step, done in case:
            out[previous, step] += 1
            if isinstance(step, frozenset):
                out[("ordine", step), tuple(e.activity for e in done)] += 1
            previous = step
        out[previous, END] += 1
    return out


def _chi2_tail(g: float, df: int) -> float:
    """P(chi2_df >= g), approssimazione di Wilson-Hilferty."""
    if df <= 0:
        return 1.0
    z = ((g / df) ** (1 / 3) - (1 - 2 / (9 * df))) / math.sqrt(2 / (9 * df))
    return 0.5 * math.erfc(z / math.sqrt(2))


def _g_test(before: Counter, after: Counter) -> float:
    """Il p del G-test che le scelte dopo ogni punto (passo o blocco) abbiano le stesse frequenze nei due periodi."""
    g, df = 0.0, 0
    for point in {k[0] for k in before} | {k[0] for k in after}:
        nexts = sorted({k[1] for k in before if k[0] == point} | {k[1] for k in after if k[0] == point}, key=repr)
        rows = [[side[point, n] for n in nexts] for side in (before, after)]
        totals = [sum(r) for r in rows]
        if len(nexts) < 2 or 0 in totals:
            continue
        cols = [a + b for a, b in zip(*rows, strict=True)]
        n = sum(totals)
        for r, row in enumerate(rows):
            for c, observed in enumerate(row):
                if observed:
                    g += 2 * observed * math.log(observed * n / (totals[r] * cols[c]))
        df += len(nexts) - 1
    return _chi2_tail(g, df)


def change_point(cases_steps: Sequence[list[tuple[Step, tuple[Event, ...]]]], p_max: float = DRIFT_P,
                 share: float = DRIFT_MIN) -> int | None:
    """Il caso (in ordine di inizio) da cui le scelte cambiano di piu', se il G-test lo rende significativo.

    Si provano i tagli con almeno ``share`` dei casi (e almeno 30) da ogni parte, su una griglia di 40 punti; vince
    il p piu' piccolo, se sotto ``p_max``.
    """
    n = len(cases_steps)
    least = max(30, math.ceil(share * n))
    if n < 2 * least:
        return None
    best, best_p = None, p_max
    for k in sorted({*range(least, n - least + 1, max(1, n // 40))}):
        p = _g_test(_choices(cases_steps[:k]), _choices(cases_steps[k:]))
        if p < best_p:
            best, best_p = k, p
    return best


def discover(log: Iterable[Event], theta: float = THETA, order: float = ORDER, support: float = SUPPORT, *,
             partition: bool = False, memory: int = 1, recent: float = 1.0, old: float = 1.0,
             drift: bool = False, min_recent: int = 0, backoff: float = 0.0) -> Model:
    """Il control flow del log; ``partition`` sceglie i rami della scheda B3.3-2 (``blocks``), ``memory`` 2 fa
    dipendere il prossimo passo dagli ultimi due (scheda B3.3-3): i cicli ripetuti e i percorsi lunghi seguono il log
    invece della coda geometrica di una catena del primo ordine. Le frequenze pesano ``old`` i casi fuori dalla quota
    ``recent`` piu' recente (per inizio) e 1 gli altri: il periodo dopo assomiglia piu' alla fine del log che
    all'inizio (scheda B3.3-3); i blocchi si cercano su tutti i casi, e nessun percorso osservato sparisce. Con
    ``drift`` la quota recente e' quella dopo il cambio di regime (``change_point``), se c'e' e se dopo restano
    almeno ``min_recent`` casi; altrimenti resta ``recent``. Con memoria 2, uno stato visitato meno di ``backoff`` volte (in casi pesati) prende i
    successori del suo ultimo passo, come con memoria 1 (scheda B3.3-4)."""
    if memory not in (1, 2):
        raise ValueError("memory e' 1 o 2")
    if not 0 < recent <= 1 or not 0 < old <= 1:
        raise ValueError("recent e old sono in (0, 1]")
    traces = [ordered(evs) for _, evs in sorted(cases(log).items())]
    found = blocks(concurrency(traces), len(traces), theta, order, support, partition=partition)
    groups = [b.activities for b in found]
    model = Model(branches={b.activities: b.branches for b in found}, memory=memory)
    by_start = [steps(t, groups) for t in sorted(traces, key=lambda t: (t[0].start, t[0].case_id))]
    first_recent = len(by_start) - max(1, round(recent * len(by_start)))
    if drift and (cut := change_point(by_start)) is not None and len(by_start) - cut >= min_recent:
        first_recent = cut
    for rank, case in enumerate(by_start):
        weight = 1.0 if rank >= first_recent else old
        previous: State = START
        for step, done in case:
            model.transitions[previous][step] += weight
            if isinstance(step, frozenset):
                model.visits[step] += weight
                names = tuple(e.activity for e in done)
                for name in names:
                    model.present[step][name] += weight
                model.orders[step][names] += weight
                model.shapes[step][waves(done)] += weight
            previous = model.target(previous, step)
        model.transitions[previous][END] += weight
    if memory == 2 and backoff > 0:
        _back_off(model, backoff)
    return model


def _back_off(model: Model, visits: float) -> None:
    """Gli stati con meno di ``visits`` visite prendono i successori del loro ultimo passo (memoria 1); anche gli
    stati che diventano raggiungibili cosi', finche' non ce ne sono di nuovi."""
    first: dict[Step, Counter] = defaultdict(Counter)
    for state, counts in model.transitions.items():
        first[START if state == START else model.step(state)].update(counts)
    replaced: set[State] = set()
    while sparse := [s for s in model.states if s not in replaced and sum(model.transitions[s].values()) < visits]:
        for state in sparse:
            model.transitions[state] = Counter(first[model.step(state)])
            replaced.add(state)


class _Writer:
    """Un processo BPMN con gli id deterministici, come lo legge Prosimos."""

    def __init__(self) -> None:
        ET.register_namespace("", BPMN_NS)
        self.root = ET.Element(self.q("definitions"), {"id": "b33", "targetNamespace": "http://delir/b3_3"})
        self.process = ET.SubElement(self.root, self.q("process"), {"id": "b33_process", "isExecutable": "true"})
        self.flows: dict[str, tuple[list[str], list[str]]] = {}
        self.nodes: dict[str, ET.Element] = {}
        self.counter = 0

    @staticmethod
    def q(tag: str) -> str:
        return f"{{{BPMN_NS}}}{tag}"

    def node(self, tag: str, prefix: str, **attrs: str) -> str:
        self.counter += 1
        node_id = f"{prefix}_{self.counter}"
        self.nodes[node_id] = ET.SubElement(self.process, self.q(tag), {"id": node_id, **attrs})
        return node_id

    def flow(self, source: str, target: str) -> str:
        self.counter += 1
        flow_id = f"flow_{self.counter}"
        ET.SubElement(self.process, self.q("sequenceFlow"), {"id": flow_id, "sourceRef": source, "targetRef": target})
        ET.SubElement(self.nodes[source], self.q("outgoing")).text = flow_id
        ET.SubElement(self.nodes[target], self.q("incoming")).text = flow_id
        return flow_id

    def xml(self) -> str:
        # Prosimos e la verifica vogliono incoming prima di outgoing.
        for element in self.nodes.values():
            children = sorted(element, key=lambda c: {"incoming": 0, "outgoing": 1}.get(c.tag.split("}")[1], 2))
            element[:] = children
        return ET.tostring(self.root, encoding="unicode", xml_declaration=True)


def _choice_of_orders(w: _Writer, model: Model, step: frozenset[str], probabilities: list[dict], *,
                      overlap: bool = False) -> tuple[str, str]:
    """Il blocco come scelta esclusiva fra gli ordini osservati: (ingresso, uscita).

    Con ``overlap`` la scelta e' fra le ondate osservate: le attivita' di un'ondata in parallelo, le ondate in fila.
    """
    observed = model.shapes[step] if overlap else Counter({tuple((a,) for a in o): n for o, n in model.orders[step].items()})
    split, join = w.node("exclusiveGateway", "order_split", gatewayDirection="Diverging"), w.node(
        "exclusiveGateway", "order_join", gatewayDirection="Converging")
    paths = []
    for shape, count in sorted(observed.items(), key=lambda kv: (-kv[1], kv[0])):
        first = last = None
        for wave in shape:
            if len(wave) == 1:
                head = tail = w.node("task", "task", name=wave[0])
            else:
                head = w.node("parallelGateway", "and_split", gatewayDirection="Diverging")
                tail = w.node("parallelGateway", "and_join", gatewayDirection="Converging")
                for activity in wave:
                    t = w.node("task", "task", name=activity)
                    w.flow(head, t)
                    w.flow(t, tail)
            if last is None:
                first = head
            else:
                w.flow(last, head)
            last = tail
        paths.append({"path_id": w.flow(split, first), "value": count / model.visits[step]})
        w.flow(last, join)
    probabilities.append({"gateway_id": split, "probabilities": paths})
    return split, join


def to_bpmn(model: Model, *, sequences: bool = False, overlap: bool = False) -> tuple[str, list[dict]]:
    """Il BPMN e le ``gateway_branching_probabilities`` di Prosimos.

    Con ``sequences`` (scheda B3.3-2) un blocco non e' un parallelo ma una scelta fra gli ordini osservati delle
    sue attivita', con le loro frequenze: un task per attivita' e ordine, con lo stesso nome. Gli ordini dentro il
    blocco sono quelli del log invece di quelli che le durate simulate darebbero a un parallelo; le attivita' del
    blocco non si sovrappongono piu'. Con anche ``overlap`` la scelta e' fra le ondate osservate (``waves``): chi si
    sovrapponeva nel log resta in parallelo, e il tempo di ciclo non si allunga.
    """
    w = _Writer()
    probabilities: list[dict] = []
    tasks: dict[tuple[State, str], str] = {}

    def task(state: State, activity: str) -> str:
        # Un task per attivita' e stato: con memoria 1 uno stato per passo, quindi un task per attivita'.
        if (state, activity) not in tasks:
            tasks[state, activity] = w.node("task", "task", name=activity)
        return tasks[state, activity]

    def xor(prefix: str, direction: str) -> str:
        return w.node("exclusiveGateway", prefix, gatewayDirection=direction)

    # Ingresso e uscita di ogni stato; un'attivita' sta in un solo passo (fuori o dentro un blocco).
    entry: dict[State, str] = {}
    exit_: dict[State, str] = {}
    for state in model.states:
        step = model.step(state)
        if isinstance(step, str):
            entry[state] = exit_[state] = task(state, step)
            continue
        if sequences:
            entry[state], exit_[state] = _choice_of_orders(w, model, step, probabilities, overlap=overlap)
            continue
        split = w.node("parallelGateway", "and_split", gatewayDirection="Diverging")
        join = w.node("parallelGateway", "and_join", gatewayDirection="Converging")
        for branch in model.branches[step]:
            last = split
            for activity in branch:
                t = task(state, activity)
                share = model.presence(step, activity)
                if share >= 1.0:
                    w.flow(last, t)
                    last = t
                    continue
                choose, merge = xor("skip_split", "Diverging"), xor("skip_join", "Converging")
                w.flow(last, choose)
                to_task, to_skip = w.flow(choose, t), w.flow(choose, merge)
                w.flow(t, merge)
                last = merge
                probabilities.append({"gateway_id": choose, "probabilities": [
                    {"path_id": to_task, "value": share}, {"path_id": to_skip, "value": 1.0 - share}]})
            w.flow(last, join)
        entry[state], exit_[state] = split, join

    start = w.node("startEvent", "start")
    end = w.node("endEvent", "end")
    entry[END] = end

    # Un punto di unione davanti a ogni stato con piu' ingressi (la fine compresa).
    incoming: Counter = Counter(model.target(k, nxt) for k, counts in model.transitions.items() for nxt in counts)
    target: dict[State, str] = {}
    for state in sorted(incoming, key=_key):
        if incoming[state] > 1:
            merge = xor("merge", "Converging")
            w.flow(merge, entry[state])
            target[state] = merge
        else:
            target[state] = entry[state]

    exit_[START] = start
    for state in [START, *model.states]:
        nexts = model.successors(state)
        if len(nexts) == 1:
            w.flow(exit_[state], target[model.target(state, next(iter(nexts)))])
            continue
        choose = xor("choice", "Diverging")
        w.flow(exit_[state], choose)
        probabilities.append({"gateway_id": choose, "probabilities": [
            {"path_id": w.flow(choose, target[model.target(state, nxt)]), "value": p} for nxt, p in nexts.items()]})
    return w.xml(), probabilities
