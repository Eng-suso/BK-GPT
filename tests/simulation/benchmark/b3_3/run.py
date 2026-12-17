"""B3.3: control flow sound per costruzione, sul banco di G3b.

    uv run python tests/simulation/benchmark/b3_3/run.py [--logs K ...] [--configs C ...] [--phases validation_complete test]

Riusa il driver di G3b (``g3b/run.py``: log, fasi, repliche, budget, misura) con due configurazioni:

- ``simod_extr``: "SIMOD con ritardi estranei" di G3b, invariato (``g3b.simulate``), la base;
- ``b33_flow``: lo stesso SIMOD con ritardi estranei, ma sul control flow di ``discovery.py``
  (dato a SIMOD come modello, come G3b fa con il modello della variante senza ritardi); le
  probabilita' delle scelte sono quelle osservate da ``discovery.py``. Rispetto alla base cambia
  solo il control flow.

La discovery di SIMOD non ha seed: base e candidato si misurano qui sulla stessa cache
(``/var/tmp/delir-g3b/work/<log>/<fase>``). Risultati in ``b3_3/results/<log>/<fase>/<configurazione>.json``,
stesso formato di G3b.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import tracemalloc
from pathlib import Path

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.simulation.benchmark import protocol
from tests.simulation.benchmark.b3_3.discovery import discover, to_bpmn
from tests.simulation.benchmark.eval_harness import DEFAULT_SEED, PAPER_REPLICAS
from tests.simulation.benchmark.g3b import run as g3b
from tests.simulation.benchmark.run_baseline import replicas_error

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"

CONFIGS = {
    "simod_extr": g3b.CONFIGS["simod_extr"],
    "b33_flow": "SIMOD con ritardi estranei sul control flow sound di B3.3",
}

# fase di B3.3 -> (fase di G3b, divisione del train): validazione su casi completi del §5 (ogni scheda nuova).
PHASES = {"validation_complete": ("validation", protocol.train_validation_complete), "test": ("test", protocol.train_validation)}


def flow(prepared: g3b.Prepared) -> tuple[Path, dict]:
    """Il BPMN di ``discovery.py`` e le sue probabilita', dall'input della discovery."""

    def build(folder: Path) -> dict:
        began = time.perf_counter()
        # Gira nel processo del driver: il picco e' quello allocato dalla discovery, non il log gia' in memoria.
        tracemalloc.start()
        try:
            bpmn, probabilities = to_bpmn(discover(prepared.source_events))
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        (folder / "model.bpmn").write_text(bpmn, encoding="utf-8")
        (folder / "probabilities.json").write_text(json.dumps(probabilities, indent=2), encoding="utf-8")
        return {"seconds": round(time.perf_counter() - began, 1), "peak_mb": round(peak / 2**20, 1)}

    return g3b._cached(prepared, "b33_model", build)


def with_probabilities(scenario: dict, probabilities: list[dict]) -> dict:
    """Lo scenario di SIMOD con le probabilita' osservate al posto delle sue, scelta per scelta.

    SIMOD riscrive il BPMN con i suoi timer ma tiene gli id dei gateway e delle frecce: le scelte devono
    essere le stesse nei due elenchi; una che manca da una parte e' un errore, non una scelta lasciata a SIMOD.
    """
    def paths(gateways: list[dict]) -> dict[str, set[str]]:
        return {g["gateway_id"]: {p["path_id"] for p in g["probabilities"]} for g in gateways}

    theirs, ours = paths(scenario["gateway_branching_probabilities"]), paths(probabilities)
    if theirs != ours:
        different = sorted(g for g in theirs.keys() | ours.keys() if theirs.get(g) != ours.get(g))
        raise RuntimeError(f"scelte diverse nello scenario di SIMOD: {', '.join(different)}")
    return scenario | {"gateway_branching_probabilities": probabilities}


def b33_flow(prepared: g3b.Prepared) -> tuple[Path, dict]:
    model_folder, model = flow(prepared)
    simod_folder, simod = g3b._simod(prepared, "extr", model_folder / "model.bpmn", name="b33_simod_extr")

    def build(folder: Path) -> dict:
        scenario = json.loads((simod_folder / "scenario.json").read_text(encoding="utf-8"))
        probabilities = json.loads((model_folder / "probabilities.json").read_text(encoding="utf-8"))
        shutil.copy(simod_folder / "model.bpmn", folder / "model.bpmn")
        (folder / "scenario.json").write_text(json.dumps(with_probabilities(scenario, probabilities)), encoding="utf-8")
        return {"seconds": 0.0, "peak_mb": 0.0}

    folder, _ = g3b._cached(prepared, "b33_flow", build)
    return folder, {"seconds": round(model["seconds"] + simod["seconds"], 1), "peak_mb": max(model["peak_mb"], simod["peak_mb"]),
                    "flow_seconds": model["seconds"]}


def simulate(config: str, prepared: g3b.Prepared, out: Path, seed: int, replicas: int) -> tuple[list, dict]:
    if config == "simod_extr":
        return g3b.simulate(config, prepared, out, seed, replicas)
    if config != "b33_flow":
        raise ValueError(f"configurazione sconosciuta: {config}")
    folder, meta = b33_flow(prepared)
    run = g3b.prosimos(folder / "model.bpmn", folder / "scenario.json",
                       g3b.tool_args(prepared.cases, prepared.start, seed, replicas, out), out, replicas)
    timings = json.loads((out / "timings.json").read_text(encoding="utf-8"))
    return [out / f"sim_{r}.csv" for r in range(replicas)], {
        "discovery_seconds": meta["seconds"], "discovery_peak_mb": meta["peak_mb"], "flow_seconds": meta["flow_seconds"],
        "simulation_seconds": timings["simulation_seconds"], "simulation_peak_mb": run.peak_mb, "val01": g3b.val01(folder)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--logs", nargs="*", help="chiavi dei log di sviluppo (default: tutti)")
    parser.add_argument("--configs", nargs="*", default=list(CONFIGS), choices=list(CONFIGS))
    parser.add_argument("--phases", nargs="*", default=["validation_complete"], choices=list(PHASES))
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--replicas", type=int, default=PAPER_REPLICAS)
    parser.add_argument("--force", action="store_true", help="rifa' anche le misure gia' scritte")
    parser.add_argument("--retry-failed", action="store_true", help="riprova le configurazioni fallite")
    args = parser.parse_args(argv)
    if error := replicas_error(args.replicas):
        parser.error(error)

    logs = [log for log in protocol.development_logs() if not args.logs or log.key in args.logs]
    with protocol.selection_phase():
        for log in logs:
            todo = {
                phase: [c for c in args.configs if args.force or not g3b._done(
                    RESULTS / log.key / phase / f"{c}.json", retry_failed=args.retry_failed, seed=args.seed, replicas=args.replicas)]
                for phase in args.phases
            }
            if not any(todo.values()):
                continue
            loaded = g3b.periods(log)
            for phase in args.phases:
                if not todo[phase]:
                    continue
                g3b_phase, split = PHASES[phase]
                prepared = g3b.prepare(log, g3b_phase, loaded, split=split, name=phase if g3b_phase == "validation" else None)
                for config in todo[phase]:
                    began = time.time()
                    result = g3b.evaluate(config, prepared, seed=args.seed, replicas=args.replicas, simulate_fn=simulate,
                                          label=CONFIGS[config])
                    result |= {"phase": phase, "b3_3": "tests/simulation/benchmark/b3_3/run.py"}
                    target = RESULTS / log.key / phase / f"{config}.json"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    print(f"{log.key} {phase} {config}: {result['status']} ({time.time() - began:.0f} s)"
                          + (f" {result.get('reason', '')[:300]}" if result["status"] != "measured" else ""), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
