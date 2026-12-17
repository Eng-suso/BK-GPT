"""ANA-01: ogni motore sulle tre reti, contro la formula.

Nell'ambiente del runner Prosimos (Python 3.12, ``ops/prosimos/runner/requirements-test.txt``):

    python scripts/fetch_datasets.py fetch queuesim     # il comparatore, una volta
    python tests/simulation/benchmark/analytic/run.py [--engines prosimos queuesim] [--networks mm1 ...]
    python tests/simulation/benchmark/analytic/report.py

Protocollo fissato prima di guardare i numeri: repliche indipendenti con semi 1..R, la media delle
medie e il suo errore standard ``s / sqrt(R)``; la meta e' ``|media - formula| <= 3 SE`` su ogni
misura. Prosimos: 30 repliche da 50.000 casi, scartati il primo e l'ultimo 10% per arrivo.
QueueSim non ha warm-up: 30 repliche da 200.000 arrivi, cosi' lunghe che la partenza a vuoto pesa
poco. Un risultato per file in ``results/<motore>.json``.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(ROOT))
# Il venv del runner installa un pacchetto ``tests`` (da wittgenstein) che nasconde il nostro.
_loaded = sys.modules.get("tests")
_origin = getattr(_loaded, "__file__", None) if _loaded else getattr(importlib.util.find_spec("tests"), "origin", None)
if _origin and not Path(_origin).is_relative_to(ROOT):
    sys.modules["tests"] = types.ModuleType("tests")
    sys.modules["tests"].__path__ = [str(ROOT / "tests")]

from tests.simulation.benchmark.analytic import queueing  # noqa: E402
from tests.simulation.benchmark.analytic.scenarios import NETWORKS  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
WARMUP = COOLDOWN = 0.10
PROTOCOL = {
    "prosimos": {"replicas": 30, "cases": 50_000, "warmup": WARMUP, "cooldown": COOLDOWN},
    "queuesim": {"replicas": 30, "cases": 200_000, "warmup": 0.0, "cooldown": 0.0},
}


def replica(engine: str, network: queueing.Network, cases: int, seed: int) -> queueing.Replica:
    if engine == "prosimos":
        from tests.simulation.benchmark.analytic import prosimos_engine

        visits = prosimos_engine.run(network, cases, seed)
        return queueing.replica_from_visits(network, visits, warmup=WARMUP, cooldown=COOLDOWN)
    from tests.simulation.benchmark.analytic import queuesim_engine

    return queuesim_engine.run(network, cases, seed)


def compare(network: queueing.Network, replicas: list[queueing.Replica], k: float = 3.0) -> list[dict]:
    """Per misura: formula, media simulata, errore standard, scarto in SE e se sta entro ``k`` SE."""
    truth = queueing.truth(network)
    rows = []
    for metric, station in queueing.measures(network):
        est = queueing.estimate([r.values[(metric, station)] for r in replicas])
        expected = truth.value(metric, station)
        rows.append({
            "metric": metric,
            "station": station,
            "formula": expected,
            "mean": est.mean,
            "standard_error": est.standard_error,
            "z": (est.mean - expected) / est.standard_error if est.standard_error > 0 else 0.0,
            "within": queueing.within(est, expected, k),
        })
    return rows


def evaluate(engine: str, network: queueing.Network, *, replicas: int, cases: int) -> dict:
    started = time.perf_counter()
    runs = [replica(engine, network, cases, seed) for seed in range(1, replicas + 1)]
    rows = compare(network, runs)
    return {
        "network": network.name,
        "title": network.title,
        "replicas": replicas,
        "cases": cases,
        "seconds": round(time.perf_counter() - started, 1),
        "within": all(r["within"] for r in rows),
        "measures": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--engines", nargs="+", choices=sorted(PROTOCOL), default=sorted(PROTOCOL))
    parser.add_argument("--networks", nargs="+", choices=sorted(NETWORKS), default=list(NETWORKS))
    parser.add_argument("--replicas", type=int, help="al posto del protocollo, per una prova veloce")
    parser.add_argument("--cases", type=int, help="al posto del protocollo, per una prova veloce")
    args = parser.parse_args(argv)

    RESULTS.mkdir(parents=True, exist_ok=True)
    ok = True
    for engine in args.engines:
        protocol = {**PROTOCOL[engine]}
        protocol["replicas"] = args.replicas or protocol["replicas"]
        protocol["cases"] = args.cases or protocol["cases"]
        results = []
        for name in args.networks:
            result = evaluate(engine, NETWORKS[name], replicas=protocol["replicas"], cases=protocol["cases"])
            results.append(result)
            ok &= result["within"]
            print(f"{engine} {name}: {'entro 3 SE' if result['within'] else 'FUORI'} ({result['seconds']} s)")
        payload = {"engine": engine, "protocol": protocol, "networks": results}
        (RESULTS / f"{engine}.json").write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
