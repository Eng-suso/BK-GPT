"""GT-01: il generatore di riferimento su SimPy, indipendente dal motore di DeliR.

Simula una ``Company`` e restituisce il log vero: per ogni attivita' eseguita abilitazione,
inizio, fine, risorsa e l'attesa ``start - enable`` divisa nelle 5 cause di Kronos
(``company.WAIT_CAUSES``):

- ``extraneous``: il timer esterno dell'attivita' (un terzo che deve rispondere);
- ``batching``: dal momento in cui il lavoro e' pronto al rilascio del lotto;
- in coda, istante per istante, secondo lo stato delle risorse che possono farla:
  ``unavailability`` se nessuna e' in turno e presente; altrimenti ``prioritization`` se una di
  loro sta lavorando un caso entrato in coda dopo questo; altrimenti ``contention``.

Le risorse le assegna un dispatcher proprio (non ``simpy.Resource``): turni e assenze, competenze
condivise fra gruppi, piu' casi insieme per risorsa, coda per priorita' e poi per ordine
d'ingresso. Il servizio iniziato finisce anche oltre il turno (straordinario); fuori turno non
si comincia nulla.

Semi: ogni flusso casuale ha il suo generatore (arrivi; per caso e attivita' servizio e timer;
per caso e nodo l'instradamento), cosi' As-Is e To-Be con lo stesso seme condividono le stesse
estrazioni (common random numbers) e l'effetto di un intervento non si confonde col rumore.
"""

from __future__ import annotations

import bisect
import hashlib
import heapq
import math
import random
from collections.abc import Generator, Iterator
from dataclasses import dataclass, field

import simpy

from tests.simulation.benchmark.ground_truth.company import (
    WAIT_CAUSES,
    WEEK,
    Activity,
    And,
    Company,
    Distribution,
    Empty,
    Loop,
    Node,
    Sequence,
    Task,
    Traces,
    Xor,
)

EXTRA_TIME = 8 * WEEK  # dopo l'orizzonte gli arrivi si fermano; i casi aperti hanno questo tempo per finire
_CAUSE = {cause: index for index, cause in enumerate(WAIT_CAUSES)}


@dataclass(frozen=True, slots=True)
class Event:
    case: int
    activity: str
    resource: str
    enable: float
    start: float
    end: float
    waits: tuple[float, ...]  # secondi per causa, nell'ordine di WAIT_CAUSES; sommano a start - enable


@dataclass(frozen=True, slots=True)
class Case:
    id: int
    arrival: float
    urgent: bool
    end: float | None  # None: non finito entro l'orizzonte piu' EXTRA_TIME


@dataclass(frozen=True)
class Run:
    company: str
    seed: int
    cases: tuple[Case, ...]
    events: tuple[Event, ...]
    end: float  # dove la simulazione si e' fermata


def stream(seed: int, *labels: object) -> random.Random:
    """Un generatore indipendente per ogni flusso, dal seme e da un'etichetta stabile."""
    key = ":".join(map(str, (seed, *labels))).encode()
    return random.Random(int.from_bytes(hashlib.sha256(key).digest()[:8], "big"))


def sample(dist: Distribution, rng: random.Random) -> float:
    mean, cv = dist.mean, dist.cv
    match dist.kind:
        case "exponential":
            return rng.expovariate(1 / mean)
        case "lognormal":
            sigma2 = math.log(1 + cv * cv)
            return rng.lognormvariate(math.log(mean) - sigma2 / 2, math.sqrt(sigma2))
        case "gamma":
            shape = 1 / (cv * cv)
            return rng.gammavariate(shape, mean / shape)
        case "uniform":
            half = mean * cv * math.sqrt(3)
            return rng.uniform(mean - half, mean + half)


# ----------------------------------------------------------------------------- dispatcher


@dataclass(slots=True)
class _Item:
    seq: int
    case: int
    activity: str
    urgent: bool
    queued: float
    granted: simpy.Event
    resource: _Resource | None = None


@dataclass(slots=True)
class _Resource:
    id: str
    capacity: int
    activities: tuple[str, ...]
    on_shift: bool = False
    present: bool = True
    serving: list[_Item] = field(default_factory=list)

    def free(self) -> bool:
        return self.on_shift and self.present and len(self.serving) < self.capacity


@dataclass(slots=True)
class _History:
    """Lo stato di un'attivita' nel tempo, a gradini: chi puo' farla c'e'? Che seq sta servendo?"""

    times: list[float] = field(default_factory=list)
    available: list[bool] = field(default_factory=list)
    latest: list[int] = field(default_factory=list)  # seq piu' alto in servizio, -1 se nessuno

    def record(self, now: float, available: bool, latest: int) -> None:
        if self.times and self.available[-1] == available and self.latest[-1] == latest:
            return
        if self.times and self.times[-1] == now:
            self.available[-1], self.latest[-1] = available, latest
        else:
            self.times.append(now)
            self.available.append(available)
            self.latest.append(latest)

    def split(self, item: _Item, now: float) -> tuple[float, float, float]:
        """L'attesa in coda di ``item`` divisa in contesa, indisponibilita', priorita'."""
        contention = unavailable = prioritized = 0.0
        index = max(bisect.bisect_right(self.times, item.queued) - 1, 0)
        cursor = item.queued
        while cursor < now:
            following = self.times[index + 1] if index + 1 < len(self.times) else now
            until = min(following, now)
            if until > cursor:
                if not self.available[index]:
                    unavailable += until - cursor
                elif self.latest[index] > item.seq:
                    prioritized += until - cursor
                else:
                    contention += until - cursor
            cursor = until
            index += 1
        return contention, unavailable, prioritized


class _Dispatcher:
    def __init__(self, env: simpy.Environment, company: Company) -> None:
        self.env = env
        self.resources = [
            _Resource(
                r.id,
                r.capacity,
                tuple(a.id for a in company.activities if r.pool in a.pools),
            )
            for r in company.resources
        ]
        self.eligible: dict[str, list[_Resource]] = {
            a.id: [r for r in self.resources if a.id in r.activities] for a in company.activities
        }
        self.queues: dict[str, list[tuple[int, int, _Item]]] = {a.id: [] for a in company.activities}
        self.history = {a.id: _History() for a in company.activities}
        for history in self.history.values():
            history.record(0.0, False, -1)  # a mezzanotte del lunedi' nessuno e' ancora in turno
        self._seq = 0

    def request(self, case: int, activity: str, urgent: bool) -> _Item:
        item = _Item(self._seq, case, activity, urgent, self.env.now, self.env.event())
        self._seq += 1
        heapq.heappush(self.queues[activity], (0 if urgent else 1, item.seq, item))
        self.dispatch()
        return item

    def release(self, item: _Item) -> None:
        assert item.resource is not None
        item.resource.serving.remove(item)
        self._changed(item.resource)
        self.dispatch()

    def set_state(self, resource: _Resource, *, on_shift: bool | None = None, present: bool | None = None) -> None:
        if on_shift is not None:
            resource.on_shift = on_shift
        if present is not None:
            resource.present = present
        self._changed(resource)
        self.dispatch()

    def dispatch(self) -> None:
        for resource in self.resources:
            while resource.free():
                best: tuple[int, int, _Item] | None = None
                for activity in resource.activities:
                    queue = self.queues[activity]
                    if queue and (best is None or queue[0][:2] < best[:2]):
                        best = queue[0]
                if best is None:
                    break
                item = heapq.heappop(self.queues[best[2].activity])[2]
                item.resource = resource
                resource.serving.append(item)
                self._changed(resource)
                item.granted.succeed()

    def _changed(self, resource: _Resource) -> None:
        for activity in resource.activities:
            group = self.eligible[activity]
            available = any(r.on_shift and r.present for r in group)
            latest = max((i.seq for r in group for i in r.serving), default=-1)
            self.history[activity].record(self.env.now, available, latest)


# ----------------------------------------------------------------------------- simulazione


def _pick(branches: tuple[tuple[float, Node], ...], draw: float) -> Node:
    """Il ramo in cui cade ``draw`` in [0, 1); l'ultimo assorbe gli arrotondamenti delle probabilita'."""
    for probability, branch in branches:
        if draw < probability:
            return branch
        draw -= probability
    return branches[-1][1]


class _Simulation:
    def __init__(self, company: Company, seed: int) -> None:
        self.company = company
        self.seed = seed
        self.env = simpy.Environment()
        self.dispatcher = _Dispatcher(self.env, company)
        self.activities: dict[str, Activity] = {a.id: a for a in company.activities}
        self.events: list[Event] = []
        self.cases: dict[int, Case] = {}
        self._batches: dict[str, list[simpy.Event]] = {a: [] for a in self.activities}
        self._batch_round: dict[str, int] = dict.fromkeys(self.activities, 0)
        self._case_streams: dict[tuple[int, str], random.Random] = {}

    def run(self) -> Run:
        limit = self.company.horizon + EXTRA_TIME
        for spec, resource in zip(self.company.resources, self.dispatcher.resources, strict=True):
            self.env.process(self._shifts(resource, self.company.calendar(spec.calendar).intervals(limit)))
            for begin, end in spec.absences:
                self.env.process(self._absence(resource, begin, end))
        self.env.process(self._arrivals())
        self.env.run(until=limit)
        cases = tuple(sorted(self.cases.values(), key=lambda c: c.id))
        events = tuple(sorted(self.events, key=lambda e: (e.case, e.start, e.end, e.activity)))
        return Run(self.company.id, self.seed, cases, events, limit)

    def _rng(self, case: int, label: str) -> random.Random:
        key = (case, label)
        rng = self._case_streams.get(key)
        if rng is None:
            rng = self._case_streams[key] = stream(self.seed, "case", case, label)
        return rng

    def _shifts(self, resource: _Resource, intervals: Iterator[tuple[float, float]]) -> Generator[simpy.Event]:
        for begin, end in intervals:
            yield self.env.timeout(begin - self.env.now)
            self.dispatcher.set_state(resource, on_shift=True)
            yield self.env.timeout(end - self.env.now)
            self.dispatcher.set_state(resource, on_shift=False)

    def _absence(self, resource: _Resource, begin: float, end: float) -> Generator[simpy.Event]:
        yield self.env.timeout(begin)
        self.dispatcher.set_state(resource, present=False)
        yield self.env.timeout(end - begin)
        self.dispatcher.set_state(resource, present=True)

    def _arrivals(self) -> Generator[simpy.Event]:
        arrivals = self.company.arrivals
        rng = stream(self.seed, "arrivals")
        peak = arrivals.peak()
        rate = peak / arrivals.mean_interarrival
        horizon = self.company.horizon
        case = 0
        while True:
            gap = rng.expovariate(rate)
            if self.env.now + gap >= horizon:
                return
            yield self.env.timeout(gap)
            if rng.random() * peak <= arrivals.multiplier(self.env.now, horizon):
                urgent = self._rng(case, "priority").random() < self.company.priority_share
                self.env.process(self._case(case, urgent))
                case += 1

    def _case(self, case: int, urgent: bool) -> Generator[simpy.Event]:
        arrival = self.env.now
        self.cases[case] = Case(case, arrival, urgent, None)
        yield from self._node(self.company.process, case, urgent)
        self.cases[case] = Case(case, arrival, urgent, self.env.now)

    def _node(self, node: Node, case: int, urgent: bool) -> Generator[simpy.Event]:
        match node:
            case Task(activity):
                yield from self._perform(self.activities[activity], case, urgent)
            case Sequence(children):
                for child in children:
                    yield from self._node(child, case, urgent)
            case And(children):
                branches = [self.env.process(self._node(child, case, urgent)) for child in children]
                yield self.env.all_of(branches)
            case Xor(xor_id, branches):
                yield from self._node(_pick(branches, self._rng(case, xor_id).random()), case, urgent)
            case Loop(loop_id, body, repeat, redo):
                rng = self._rng(case, loop_id)
                yield from self._node(body, case, urgent)
                while rng.random() < repeat:
                    if redo is not None:
                        yield from self._node(redo, case, urgent)
                    yield from self._node(body, case, urgent)
            case Traces(traces_id, traces):
                for activity in traces[self._rng(case, traces_id).randrange(len(traces))]:
                    yield from self._perform(self.activities[activity], case, urgent)
            case Empty():
                return

    def _perform(self, activity: Activity, case: int, urgent: bool) -> Generator[simpy.Event]:
        rng = self._rng(case, activity.id)
        service = sample(activity.service, rng)  # estratti prima, in ordine fisso: CRN fra As-Is e To-Be
        delay = sample(activity.external_delay, rng) if activity.external_delay else 0.0
        enable = self.env.now
        if delay:
            yield self.env.timeout(delay)
        ready = self.env.now
        if activity.batch is not None:
            yield self._join_batch(activity)
        batched = self.env.now - ready
        item = self.dispatcher.request(case, activity.id, urgent)
        yield item.granted
        start = self.env.now
        contention, unavailable, prioritized = self.dispatcher.history[activity.id].split(item, start)
        service *= self.company.drift.multiplier(start) if self.company.drift.activity == activity.id else 1.0
        yield self.env.timeout(service)
        self.dispatcher.release(item)
        assert item.resource is not None
        waits = [0.0] * len(WAIT_CAUSES)
        waits[_CAUSE["extraneous"]] = delay
        waits[_CAUSE["batching"]] = batched
        waits[_CAUSE["contention"]] = contention
        waits[_CAUSE["unavailability"]] = unavailable
        waits[_CAUSE["prioritization"]] = prioritized
        self.events.append(Event(case, activity.id, item.resource.id, enable, start, self.env.now, tuple(waits)))

    def _join_batch(self, activity: Activity) -> simpy.Event:
        assert activity.batch is not None
        waiting = self._batches[activity.id]
        released = self.env.event()
        waiting.append(released)
        if len(waiting) >= activity.batch.size:
            self._release_batch(activity.id)
        elif len(waiting) == 1:
            self.env.process(self._batch_timeout(activity.id, activity.batch.timeout, self._batch_round[activity.id]))
        return released

    def _batch_timeout(self, activity: str, timeout: float, round_: int) -> Generator[simpy.Event]:
        yield self.env.timeout(timeout)
        if self._batch_round[activity] == round_:  # il lotto non e' gia' partito pieno
            self._release_batch(activity)

    def _release_batch(self, activity: str) -> None:
        waiting, self._batches[activity] = self._batches[activity], []
        self._batch_round[activity] += 1
        for released in waiting:
            released.succeed()


def simulate(company: Company, seed: int) -> Run:
    """Il log vero di ``company`` con il seme ``seed``: stessi argomenti, stesso risultato."""
    return _Simulation(company, seed).run()
