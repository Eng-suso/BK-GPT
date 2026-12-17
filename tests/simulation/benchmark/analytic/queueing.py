"""ANA-01: reti di code aperte con la loro verita' analitica.

Una ``Network`` descrive stazioni M/M/c (c serventi, servizio esponenziale), arrivi di Poisson
dall'esterno e un instradamento probabilistico fra le stazioni: e' una rete di Jackson aperta.
Da essa escono le formule (qui), il modello Prosimos (``engines.prosimos``) e quello di QueueSim
(``engines.queuesim``): tre letture dello stesso sistema.

Formule: equazioni di traffico ``lambda = lambda0 e (I - P)^-1``; per ogni stazione Erlang C
(``backend.simulation.advisor._mmc_wait``, la funzione che il prodotto usa) per l'attesa in coda per
visita, ``W = Wq + S`` per il tempo in stazione, ``rho = lambda S / c``; per il caso, la somma sulle
stazioni pesata dalle visite medie ``v = lambda / lambda0`` (Jackson: le stazioni sono M/M/c
indipendenti nello stato stazionario, e il tempo medio si somma per linearita').
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from backend.simulation.advisor import _mmc_wait

# Le misure confrontate, per stazione e per caso, con l'unita'.
STATION_METRICS = ("wait", "sojourn", "utilization")
CASE_METRICS = ("case_wait", "case_sojourn")


@dataclass(frozen=True)
class Station:
    id: str  # id dell'attivita' nel BPMN, lettere e cifre
    servers: int
    mean_service: float  # secondi


@dataclass(frozen=True)
class Network:
    name: str
    title: str
    mean_interarrival: float  # secondi
    stations: tuple[Station, ...]
    entry: tuple[float, ...]  # probabilita' che un arrivo cominci dalla stazione i
    routing: tuple[tuple[float, ...], ...]  # P[i][j]; 1 - somma della riga = uscita

    def __post_init__(self) -> None:
        n = len(self.stations)
        if len(self.entry) != n or len(self.routing) != n or any(len(r) != n for r in self.routing):
            raise ValueError(f"{self.name}: entry e routing devono essere {n} x {n}")
        if not math.isclose(sum(self.entry), 1.0):
            raise ValueError(f"{self.name}: le probabilita' d'ingresso non sommano a 1")
        if any(p < 0 for row in self.routing for p in row) or any(sum(r) > 1 + 1e-12 for r in self.routing):
            raise ValueError(f"{self.name}: una riga dell'instradamento non e' una distribuzione")

    def exit_probability(self, i: int) -> float:
        return max(0.0, 1.0 - sum(self.routing[i]))

    def successors(self, i: int) -> list[tuple[int | None, float]]:
        """Dove va chi esce dalla stazione ``i``: ``(indice, probabilita')``, ``None`` e' l'uscita."""
        out: list[tuple[int | None, float]] = [(j, p) for j, p in enumerate(self.routing[i]) if p > 0]
        leave = self.exit_probability(i)
        return out + [(None, leave)] if leave > 1e-12 else out


@dataclass(frozen=True)
class StationTruth:
    visits: float
    utilization: float
    wait: float
    sojourn: float


@dataclass(frozen=True)
class Truth:
    stations: dict[str, StationTruth]
    case_wait: float
    case_sojourn: float

    def value(self, metric: str, station: str | None = None) -> float:
        if station is None:
            return getattr(self, metric)
        return getattr(self.stations[station], metric)


def _solve(matrix: list[list[float]], rhs: list[float]) -> list[float]:
    """Gauss-Jordan con pivot parziale: le reti qui hanno poche stazioni."""
    n = len(rhs)
    a = [row[:] + [b] for row, b in zip(matrix, rhs, strict=True)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            raise ValueError("equazioni di traffico singolari: un ciclo senza uscita")
        a[col], a[pivot] = a[pivot], a[col]
        for r in range(n):
            if r != col:
                factor = a[r][col] / a[col][col]
                a[r] = [x - factor * y for x, y in zip(a[r], a[col], strict=True)]
    return [a[i][n] / a[i][i] for i in range(n)]


def arrival_rates(network: Network) -> list[float]:
    """Le equazioni di traffico: lambda_j = lambda0 e_j + sum_i lambda_i P_ij."""
    lam0 = 1.0 / network.mean_interarrival
    n = len(network.stations)
    # (I - P)^T lambda = lambda0 e
    matrix = [[(1.0 if i == j else 0.0) - network.routing[i][j] for i in range(n)] for j in range(n)]
    return _solve(matrix, [lam0 * e for e in network.entry])


def truth(network: Network) -> Truth:
    lam0 = 1.0 / network.mean_interarrival
    stations = {}
    for station, lam in zip(network.stations, arrival_rates(network), strict=True):
        mu = 1.0 / station.mean_service
        wait = _mmc_wait(lam, mu, station.servers)
        if math.isinf(wait):
            raise ValueError(f"{network.name}: la stazione {station.id} non e' stabile")
        stations[station.id] = StationTruth(
            visits=lam / lam0,
            utilization=lam / (station.servers * mu),
            wait=wait,
            sojourn=wait + station.mean_service,
        )
    return Truth(
        stations=stations,
        case_wait=sum(s.visits * s.wait for s in stations.values()),
        case_sojourn=sum(s.visits * s.sojourn for s in stations.values()),
    )


# --------------------------------------------------------------------------- #
# Dalle visite simulate alle misure di una replica
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Visit:
    case: str
    station: str
    enable: float  # la visita entra in coda
    start: float
    end: float


# Le medie di una replica, per misura: ``(metrica, stazione | None) -> valore``.
type Replica = dict[tuple[str, str | None], float]


def _overlap(start: float, end: float, low: float, high: float) -> float:
    return max(0.0, min(end, high) - max(start, low))


def replica_from_visits(network: Network, visits: Iterable[Visit], *, warmup: float, cooldown: float) -> Replica:
    """Le misure di una replica dalle visite registrate dal motore.

    I casi sono ordinati per arrivo (la prima ``enable``); si scartano la prima quota ``warmup``
    (il sistema parte vuoto) e l'ultima ``cooldown`` (dopo l'ultimo arrivo la rete si svuota e chi
    ritorna in una stazione trova meno coda). L'utilizzo e' il tempo occupato di tutte le visite
    dentro la finestra fra il primo e l'ultimo arrivo tenuti, diviso ``c`` per la sua durata.
    """
    by_case: dict[str, list[Visit]] = {}
    for visit in visits:
        by_case.setdefault(visit.case, []).append(visit)
    arrival = {case: min(v.enable for v in vs) for case, vs in by_case.items()}
    ordered = sorted(by_case, key=arrival.__getitem__)
    first, last = int(len(ordered) * warmup), int(len(ordered) * (1 - cooldown))
    kept = ordered[first:last]
    if len(kept) < 2:
        raise ValueError("troppi pochi casi dopo warm-up e cool-down")
    low, high = arrival[kept[0]], arrival[kept[-1]]

    out: Replica = {}
    case_waits, case_sojourns = [], []
    per_station: dict[str, tuple[list[float], list[float]]] = {s.id: ([], []) for s in network.stations}
    for case in kept:
        vs = by_case[case]
        case_waits.append(sum(v.start - v.enable for v in vs))
        case_sojourns.append(max(v.end for v in vs) - arrival[case])
        for v in vs:
            waits, sojourns = per_station[v.station]
            waits.append(v.start - v.enable)
            sojourns.append(v.end - v.enable)
    out[("case_wait", None)] = statistics.fmean(case_waits)
    out[("case_sojourn", None)] = statistics.fmean(case_sojourns)

    busy: dict[str, float] = dict.fromkeys(per_station, 0.0)
    for vs in by_case.values():
        for v in vs:
            busy[v.station] += _overlap(v.start, v.end, low, high)
    for station in network.stations:
        waits, sojourns = per_station[station.id]
        out[("wait", station.id)] = statistics.fmean(waits)
        out[("sojourn", station.id)] = statistics.fmean(sojourns)
        out[("utilization", station.id)] = busy[station.id] / (station.servers * (high - low))
    return out


@dataclass(frozen=True)
class Estimate:
    mean: float
    standard_error: float


def estimate(values: Sequence[float]) -> Estimate:
    """Media delle repliche indipendenti e suo errore standard Monte Carlo (s / sqrt(R))."""
    if len(values) < 2:
        raise ValueError("servono almeno due repliche per l'errore standard")
    return Estimate(statistics.fmean(values), statistics.stdev(values) / math.sqrt(len(values)))


def within(estimate_: Estimate, expected: float, k: float = 3.0) -> bool:
    """La meta di ANA-01: la formula sta entro ``k`` errori standard dalla media simulata."""
    return abs(estimate_.mean - expected) <= k * estimate_.standard_error


def measures(network: Network) -> list[tuple[str, str | None]]:
    """Le misure confrontate di una rete, nell'ordine del rapporto.

    Con una sola stazione le misure del caso coincidono con quelle della stazione: non si ripetono.
    """
    keys: list[tuple[str, str | None]] = [(m, s.id) for s in network.stations for m in STATION_METRICS]
    if len(network.stations) == 1:
        return keys
    return keys + [(m, None) for m in CASE_METRICS]
