"""ANA-01: la stessa ``Network`` su QueueSim, il comparatore indipendente.

QueueSim (A. Herzog, Apache-2.0) e' un simulatore a eventi discreti scritto per le code: non passa
dall'IR ne' dal BPMN, quindi sbaglia per conto suo. Lo si legge dalla cache dei dataset
(``scripts/fetch_datasets.py``, voce ``queuesim``) o da ``QUEUESIM_DIR``.

Le stazioni si collegano qui con ``set_next`` e ``Decide``: ``models.build_network_model`` non
sa mandare una stazione con un'unica uscita al Dispose (prende l'indice fra le stazioni), e
``statistic_station_residence`` non viene mai riempita. QueueSim non ha un warm-up: le sue medie
contano tutti i clienti, dal sistema vuoto in poi.
"""

from __future__ import annotations

import os
import random
import sys
from pathlib import Path

from tests.simulation.benchmark.analytic.queueing import Network, Replica

QUEUESIM_DIR = Path(os.environ.get("QUEUESIM_DIR", Path.home() / ".cache" / "delir-datasets" / "queuesim"))


def available() -> bool:
    return (QUEUESIM_DIR / "queuesim" / "__init__.py").is_file()


def ensure_importable() -> None:
    """Rende importabile ``queuesim`` dalla cache."""
    if str(QUEUESIM_DIR) not in sys.path:
        sys.path.insert(0, str(QUEUESIM_DIR))


def run(network: Network, cases: int, seed: int) -> Replica:
    """Una replica di ``cases`` arrivi: le medie che QueueSim registra."""
    ensure_importable()
    from queuesim import Simulator
    from queuesim.random_dist import exp
    from queuesim.stations import Decide, Dispose, Process, Source

    random.seed(seed)  # le estrazioni di ``random_dist.exp`` sono ``random.expovariate``
    simulator = Simulator()
    source = Source(simulator, cases, exp(network.mean_interarrival))
    processes = [Process(simulator, exp(s.mean_service), s.servers) for s in network.stations]
    dispose = Dispose(simulator)

    def route(station, targets: list[tuple[object, float]]) -> None:
        if len(targets) == 1:
            station.set_next(targets[0][0])
            return
        decide = Decide(simulator)
        station.set_next(decide)
        for target, p in targets:
            decide.add_next(target, p)

    route(source, [(processes[j], p) for j, p in enumerate(network.entry) if p > 0])
    for i, process in enumerate(processes):
        route(process, [(dispose if j is None else processes[j], p) for j, p in network.successors(i)])
    simulator.run()

    out: Replica = {}
    for station, process in zip(network.stations, processes, strict=True):
        out[("wait", station.id)] = process.statistic_station_waiting.mean
        # ``statistic_station_residence`` resta vuota (vale 0): attesa piu' servizio, sugli stessi clienti.
        out[("sojourn", station.id)] = (
            process.statistic_station_waiting.mean + process.statistic_station_service.mean
        )
        out[("utilization", station.id)] = process.statistic_workload.mean / station.servers
    out[("case_wait", None)] = dispose.statistic_client_waiting.mean
    out[("case_sojourn", None)] = dispose.statistic_client_residence.mean
    return out
