"""GT-01: un'azienda sintetica come dati, con la sua dinamica vera.

DeliR vede solo il log As-Is osservato (``observe.py``); tutto il resto di questo modulo e' la
verita' che il generatore usa e che si salva a parte: arrivi, risorse con calendari e assenze,
attivita' con tempi di servizio, control flow ad albero, attese (batching, priorita', timer
esterni), drift e gli interventi con il loro To-Be.

Unita': secondi dall'inizio della simulazione, che cade di lunedi' a mezzanotte (``START``).
Le 8 dimensioni del radar (docs/vpt/RESEARCH_RADAR.md) sono in ``DIMENSIONS``: ogni azienda ne
dichiara una variante per dimensione in ``Company.variants``.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

START = "2026-01-05T00:00:00+00:00"  # un lunedi'
HOUR = 3600.0
DAY = 24 * HOUR
WEEK = 7 * DAY

# Le dimensioni del radar e le loro varianti. L'ordine conta: ``sample.py`` stratifica su questo.
DIMENSIONS: dict[str, tuple[str, ...]] = {
    "arrivals": ("stationary", "seasonal", "trend", "spikes"),
    "resources": ("calendars", "absences", "skills", "multitasking"),
    "control_flow": ("loop", "xor", "and", "rework", "exceptions", "declarative"),
    "waits": ("congestion", "batching", "priority", "external_timers"),
    "interventions": ("no_staffing", "no_automation", "no_capacity", "no_routing"),
    "data_quality": ("missing_events", "noise", "censoring"),
    "dynamics": ("sudden", "gradual", "recurring"),
    "uncertainty": ("hidden_parameters", "incomplete_sources", "contradictory_sources"),
}

# Le cause delle attese di Kronos (Lashkevich et al. 2023): ogni attesa vera si divide fra queste.
WAIT_CAUSES = ("contention", "unavailability", "prioritization", "batching", "extraneous")

type DistributionKind = Literal["exponential", "lognormal", "gamma", "uniform"]


@dataclass(frozen=True)
class Distribution:
    kind: DistributionKind
    mean: float  # secondi
    cv: float = 1.0  # coefficiente di variazione; l'esponenziale ha 1

    def __post_init__(self) -> None:
        if self.mean <= 0 or self.cv < 0:
            raise ValueError(f"distribuzione non valida: {self}")
        if self.kind == "uniform" and self.cv > 1 / math.sqrt(3):
            raise ValueError("un'uniforme non negativa ha cv al massimo 1/sqrt(3)")


@dataclass(frozen=True)
class Arrivals:
    """Poisson non omogeneo: ``rate(t) = rate0 * profile(t)``, campionato per thinning."""

    pattern: Literal["stationary", "seasonal", "trend", "spikes"]
    mean_interarrival: float  # secondi, al profilo medio 1
    weekly_profile: tuple[float, ...] = ()  # seasonal: moltiplicatore per ora della settimana (168 valori)
    trend_end: float = 1.0  # trend: moltiplicatore alla fine dell'orizzonte (1 all'inizio)
    spikes: tuple[tuple[float, float, float], ...] = ()  # (inizio, durata, moltiplicatore)

    def multiplier(self, t: float, horizon: float) -> float:
        match self.pattern:
            case "stationary":
                return 1.0
            case "seasonal":
                return self.weekly_profile[int(t % WEEK // HOUR)]
            case "trend":
                return 1.0 + (self.trend_end - 1.0) * min(t / horizon, 1.0)
            case "spikes":
                return next((m for start, length, m in self.spikes if start <= t < start + length), 1.0)

    def peak(self) -> float:
        match self.pattern:
            case "stationary":
                return 1.0
            case "seasonal":
                return max(self.weekly_profile)
            case "trend":
                return max(1.0, self.trend_end)
            case "spikes":
                return max([1.0, *(m for _, _, m in self.spikes)])


@dataclass(frozen=True)
class Calendar:
    """Turni settimanali: ``(giorno 0-6, ora d'inizio, ora di fine)``, ore decimali nello stesso giorno."""

    id: str
    shifts: tuple[tuple[int, float, float], ...]

    def __post_init__(self) -> None:
        for day, begin, end in self.shifts:
            if not (0 <= day < 7 and 0 <= begin < end <= 24):
                raise ValueError(f"turno non valido in {self.id}: {(day, begin, end)}")

    def weekly_hours(self) -> float:
        return sum(end - begin for _, begin, end in self.shifts)

    def intervals(self, horizon: float) -> Iterator[tuple[float, float]]:
        """Gli intervalli di lavoro in secondi fino a ``horizon``, in ordine."""
        weeks = int(horizon // WEEK) + 1
        for week in range(weeks):
            for day, begin, end in sorted(self.shifts):
                start = week * WEEK + day * DAY + begin * HOUR
                if start >= horizon:
                    return
                yield start, min(week * WEEK + day * DAY + end * HOUR, horizon)


@dataclass(frozen=True)
class Resource:
    id: str
    pool: str
    calendar: str
    capacity: int = 1  # casi in lavorazione insieme (multitasking)
    absences: tuple[tuple[float, float], ...] = ()  # (inizio, fine) in secondi


@dataclass(frozen=True)
class Batch:
    """Il lavoro si accumula e parte quando arrivano ``size`` casi o dopo ``timeout`` dal primo."""

    size: int
    timeout: float


@dataclass(frozen=True)
class Activity:
    id: str
    name: str  # il nome nel log, in lingua di business
    pools: tuple[str, ...]  # chi puo' farla; piu' di uno = competenze condivise
    service: Distribution
    batch: Batch | None = None
    external_delay: Distribution | None = None  # attesa di un terzo prima che il lavoro sia pronto


# ----------------------------------------------------------------------------- control flow


@dataclass(frozen=True)
class Task:
    activity: str


@dataclass(frozen=True)
class Sequence:
    children: tuple[Node, ...]


@dataclass(frozen=True)
class Xor:
    id: str
    branches: tuple[tuple[float, Node], ...]  # (probabilita', ramo); sommano a 1

    def __post_init__(self) -> None:
        if not math.isclose(sum(p for p, _ in self.branches), 1.0) or any(p < 0 for p, _ in self.branches):
            raise ValueError(f"{self.id}: le probabilita' dei rami non sono una distribuzione")


@dataclass(frozen=True)
class And:
    children: tuple[Node, ...]


@dataclass(frozen=True)
class Loop:
    """``body``, poi con probabilita' ``repeat`` ``redo`` e di nuovo ``body`` (rilavorazione)."""

    id: str
    body: Node
    repeat: float
    redo: Node | None = None

    def __post_init__(self) -> None:
        if not 0 <= self.repeat < 1:
            raise ValueError(f"{self.id}: la probabilita' di ripetere deve stare in [0, 1)")


@dataclass(frozen=True)
class Empty:
    """Un ramo che non fa nulla (XOR che salta)."""


@dataclass(frozen=True)
class Traces:
    """Processo dichiarativo: ogni caso estrae una traccia dal campione generato da un modello Declare."""

    id: str
    traces: tuple[tuple[str, ...], ...]

    def __post_init__(self) -> None:
        if not self.traces:
            raise ValueError(f"{self.id}: nessuna traccia")


type Node = Task | Sequence | Xor | And | Loop | Empty | Traces


def tasks(node: Node) -> Iterator[str]:
    match node:
        case Task(activity):
            yield activity
        case Sequence(children) | And(children):
            for child in children:
                yield from tasks(child)
        case Xor(_, branches):
            for _, child in branches:
                yield from tasks(child)
        case Loop(_, body, _, redo):
            yield from tasks(body)
            if redo is not None:
                yield from tasks(redo)
        case Traces(_, traces):
            yield from sorted({a for trace in traces for a in trace})
        case Empty():
            return


def expected_visits(node: Node, weight: float = 1.0, into: dict[str, float] | None = None) -> dict[str, float]:
    """Le visite medie per caso di ogni attivita' (geometriche nei loop), dalla struttura."""
    visits = {} if into is None else into
    match node:
        case Task(activity):
            visits[activity] = visits.get(activity, 0.0) + weight
        case Sequence(children) | And(children):
            for child in children:
                expected_visits(child, weight, visits)
        case Xor(_, branches):
            for p, child in branches:
                expected_visits(child, weight * p, visits)
        case Loop(_, body, repeat, redo):
            rounds = 1 / (1 - repeat)
            expected_visits(body, weight * rounds, visits)
            if redo is not None:
                expected_visits(redo, weight * (rounds - 1), visits)
        case Traces(_, traces):
            for trace in traces:
                for activity in trace:
                    visits[activity] = visits.get(activity, 0.0) + weight / len(traces)
        case Empty():
            pass
    return visits


# ----------------------------------------------------------------------------- drift, osservazione


@dataclass(frozen=True)
class Drift:
    """Un cambio della dinamica: moltiplica il tempo di servizio di ``activity``.

    ``sudden``: da ``start`` in poi; ``gradual``: da 1 a ``factor`` fra ``start`` e ``end``;
    ``recurring``: ``factor`` nelle finestre ``[start + k*period, start + k*period + period/2)``.
    """

    kind: Literal["sudden", "gradual", "recurring"]
    activity: str
    factor: float
    start: float
    end: float = 0.0  # gradual
    period: float = 0.0  # recurring

    def multiplier(self, t: float) -> float:
        if t < self.start:
            return 1.0
        match self.kind:
            case "sudden":
                return self.factor
            case "gradual":
                share = min((t - self.start) / (self.end - self.start), 1.0)
                return 1.0 + (self.factor - 1.0) * share
            case "recurring":
                return self.factor if (t - self.start) % self.period < self.period / 2 else 1.0


@dataclass(frozen=True)
class Observation:
    """Come il log arriva a DeliR: la qualita' dei dati. La verita' resta intera."""

    variant: Literal["missing_events", "noise", "censoring"]
    missing_events: float = 0.0  # quota di eventi persi
    missing_resource: float = 0.0  # quota di eventi senza risorsa
    timestamp_noise: float = 0.0  # deviazione standard in secondi dell'errore sui tempi
    censor_start: float = 0.0  # il log comincia qui: i casi aperti prima si vedono a meta'
    censor_end: float = math.inf  # il log finisce qui: i casi aperti dopo restano a meta'


@dataclass(frozen=True)
class Intervention:
    """Una modifica operativa. Il suo To-Be e' la verita' nascosta che CF-01 deve prevedere."""

    id: str
    kind: Literal["staffing", "automation", "capacity", "routing"]
    description: str  # in lingua di business, come lo direbbe il consulente
    pool: str = ""  # staffing, capacity
    added_resources: int = 0  # staffing
    added_hours: float = 0.0  # capacity: ore in piu' a ogni turno (estensione d'orario)
    added_capacity: int = 0  # capacity: casi in piu' per risorsa
    activity: str = ""  # automation
    service_factor: float = 1.0  # automation: moltiplica il tempo di servizio
    node: str = ""  # routing: id del loop o dello XOR
    repeat: float = -1.0  # routing su loop: nuova probabilita' di ripetere
    branches: tuple[float, ...] = ()  # routing su XOR: nuove probabilita'


@dataclass(frozen=True)
class Source:
    """Una fonte che il cliente da' a DeliR: intervista, mansionario, report del gestionale.

    Puo' essere incompleta (mancano parametri) o contraddire un'altra fonte e la verita'; la
    verita' e' sempre e solo in ``Company``.
    """

    name: str
    staff: tuple[tuple[str, int], ...] = ()  # (gruppo, persone)
    durations: tuple[tuple[str, float], ...] = ()  # (nome dell'attivita', minuti in media)
    hours: str = ""  # l'orario dichiarato, in parole


@dataclass(frozen=True)
class Company:
    id: str
    sector: str
    variants: dict[str, str]  # dimensione -> variante (DIMENSIONS)
    horizon: float  # secondi: gli arrivi si fermano qui
    warmup: float  # secondi: i casi arrivati prima non entrano nei KPI veri
    arrivals: Arrivals
    calendars: tuple[Calendar, ...]
    resources: tuple[Resource, ...]
    activities: tuple[Activity, ...]
    process: Node
    priority_share: float  # quota di casi urgenti (passano avanti in coda)
    drift: Drift
    observation: Observation
    interventions: tuple[Intervention, ...]
    declared: tuple[Source, ...] = ()  # quello che il cliente racconta (uncertainty)
    declare_model: tuple[tuple[str, str, str], ...] = ()  # declarative: (template, a, b) del modello vero

    def __post_init__(self) -> None:
        if set(self.variants) != set(DIMENSIONS) or any(self.variants[d] not in v for d, v in DIMENSIONS.items()):
            raise ValueError(f"{self.id}: varianti non valide {self.variants}")
        known = {a.id for a in self.activities}
        if missing := set(tasks(self.process)) - known:
            raise ValueError(f"{self.id}: attivita' senza definizione {sorted(missing)}")
        pools = {r.pool for r in self.resources}
        if orphan := {p for a in self.activities for p in a.pools} - pools:
            raise ValueError(f"{self.id}: gruppi senza risorse {sorted(orphan)}")
        calendars = {c.id for c in self.calendars}
        if unknown := {r.calendar for r in self.resources} - calendars:
            raise ValueError(f"{self.id}: calendari sconosciuti {sorted(unknown)}")

    def activity(self, activity_id: str) -> Activity:
        return next(a for a in self.activities if a.id == activity_id)

    def calendar(self, calendar_id: str) -> Calendar:
        return next(c for c in self.calendars if c.id == calendar_id)
