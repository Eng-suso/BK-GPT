"""GT-01: i KPI veri di un'azienda e l'effetto vero di ogni intervento.

I KPI si misurano sui casi arrivati fra la fine del warm-up e l'orizzonte. L'effetto di un
intervento e' la differenza appaiata To-Be meno As-Is sugli stessi semi (common random numbers):
per ogni KPI la media sulle repliche e il suo errore standard.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from tests.simulation.benchmark.ground_truth.company import HOUR, WAIT_CAUSES, WEEK, Company
from tests.simulation.benchmark.ground_truth.interventions import apply
from tests.simulation.benchmark.ground_truth.simpy_generator import Run, simulate

# KPI per caso (ore) e di sistema; l'ordine e' quello dei file di verita'.
CASE_KPIS = ("cycle_time_mean", "cycle_time_p90", "wait_mean", *(f"wait_{cause}" for cause in WAIT_CAUSES))
SYSTEM_KPIS = ("throughput_week", "unfinished")

type Kpis = dict[str, float]


def _overlap(a: float, b: float, c: float, d: float) -> float:
    return max(0.0, min(b, d) - max(a, c))


def _quantile(values: Sequence[float], q: float) -> float:
    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def available_seconds(company: Company, resource_id: str, begin: float, end: float) -> float:
    """Secondi in turno e presente di una risorsa in ``[begin, end)``, per la sua capacita'."""
    resource = next(r for r in company.resources if r.id == resource_id)
    total = 0.0
    for start, stop in company.calendar(resource.calendar).intervals(end):
        on = _overlap(start, stop, begin, end)
        if on:
            low, high = max(start, begin), min(stop, end)
            on -= sum(_overlap(a, b, low, high) for a, b in resource.absences)
            total += on
    return total * resource.capacity


def kpis(company: Company, run: Run) -> Kpis:
    begin, end = company.warmup, company.horizon
    window = [c for c in run.cases if begin <= c.arrival < end]
    if not window:
        raise ValueError(f"{company.id}: nessun caso nella finestra dei KPI")
    done = [c for c in window if c.end is not None]
    ids = {c.id for c in done}
    waits: dict[int, list[float]] = {c.id: [0.0] * len(WAIT_CAUSES) for c in done}
    for event in run.events:
        if event.case in ids:
            row = waits[event.case]
            for index, seconds in enumerate(event.waits):
                row[index] += seconds
    cycle = [(c.end - c.arrival) / HOUR for c in done if c.end is not None]
    result: Kpis = {
        "cycle_time_mean": statistics.fmean(cycle),
        "cycle_time_p90": _quantile(cycle, 0.9),
        "wait_mean": statistics.fmean(sum(w) for w in waits.values()) / HOUR,
    }
    for index, cause in enumerate(WAIT_CAUSES):
        result[f"wait_{cause}"] = statistics.fmean(w[index] for w in waits.values()) / HOUR
    finished = sum(1 for c in run.cases if c.end is not None and begin <= c.end < end)
    result["throughput_week"] = finished / ((end - begin) / WEEK)
    result["unfinished"] = float(len(window) - len(done))
    for pool in sorted({r.pool for r in company.resources}):
        members = {r.id for r in company.resources if r.pool == pool}
        busy = sum(_overlap(e.start, e.end, begin, end) for e in run.events if e.resource in members)
        capacity = sum(available_seconds(company, r, begin, end) for r in members)
        result[f"utilization[{pool}]"] = busy / capacity if capacity else math.inf
    return result


@dataclass(frozen=True)
class Effect:
    mean: float  # To-Be meno As-Is, media sulle repliche
    standard_error: float
    as_is: float  # As-Is, media sulle repliche
    to_be: float


@dataclass(frozen=True)
class Truth:
    company: str
    seeds: tuple[int, ...]
    as_is: tuple[Kpis, ...]  # una per seme
    effects: dict[str, dict[str, Effect]]  # intervento -> KPI -> effetto


def _effect(before: Iterable[float], after: Iterable[float]) -> Effect:
    a, b = list(before), list(after)
    differences = [y - x for x, y in zip(a, b, strict=True)]
    error = statistics.stdev(differences) / math.sqrt(len(differences)) if len(differences) > 1 else math.nan
    return Effect(statistics.fmean(differences), error, statistics.fmean(a), statistics.fmean(b))


def truth(company: Company, seeds: Sequence[int]) -> tuple[Truth, Run]:
    """KPI veri ed effetti di ogni intervento; restituisce anche la corsa As-Is del primo seme."""
    runs = [simulate(company, seed) for seed in seeds]
    as_is = tuple(kpis(company, run) for run in runs)
    effects: dict[str, dict[str, Effect]] = {}
    for intervention in company.interventions:
        to_be_company = apply(company, intervention)
        to_be = [kpis(to_be_company, simulate(to_be_company, seed)) for seed in seeds]
        names = sorted(set(as_is[0]) & set(to_be[0]))
        effects[intervention.id] = {k: _effect((m[k] for m in as_is), (m[k] for m in to_be)) for k in names}
    return Truth(company.id, tuple(seeds), as_is, effects), runs[0]
