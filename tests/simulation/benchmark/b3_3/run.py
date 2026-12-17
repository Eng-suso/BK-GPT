"""B3.3: control flow sound per costruzione, sul banco di G3b.

    uv run python tests/simulation/benchmark/b3_3/run.py [--logs K ...] [--configs C ...] [--phases validation_complete test]

Riusa il driver di G3b (``g3b/run.py``: log, fasi, repliche, budget, misura) con due configurazioni:

- ``simod_extr``: "SIMOD con ritardi estranei" di G3b, invariato (``g3b.simulate``), la base;
- ``b33_flow``: lo stesso SIMOD con ritardi estranei, ma sul control flow di ``discovery.py``
  (dato a SIMOD come modello, come G3b fa con il modello della variante senza ritardi); le
  probabilita' delle scelte sono quelle osservate da ``discovery.py`` (scheda B3.3-1);
- ``b33_seq``: il control flow della scheda B3.3-2 (rami per partizione, blocchi come scelta fra gli
  ordini osservati) con tutto il resto dello scenario della base, senza un secondo SIMOD (``transplant``);
- ``b33_m2``: come ``b33_seq`` con memoria 2 e frequenze dopo il cambio di regime (scheda B3.3-3).
- ``b33_m2n``: come ``b33_m2``, cambio di regime solo con almeno 100 casi dopo; pronto per la misura sugli arrivi
  di B3.1 (decisione di Sohayb del 2026-12-17), non misurato.

La discovery di SIMOD non ha seed: base e candidato si misurano qui sulla stessa cache
(``/var/tmp/delir-g3b/work/<log>/<fase>``). Risultati in ``b3_3/results/<log>/<fase>/<configurazione>.json``,
stesso formato di G3b.
"""

from __future__ import annotations

import argparse
import copy
from collections import defaultdict
import hashlib
import inspect
import json
import shutil
import sys
import time
import tracemalloc
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.simulation.benchmark import protocol
from tests.simulation.benchmark.b3_3.discovery import BPMN_NS, discover, to_bpmn
from tests.simulation.benchmark.eval_harness import DEFAULT_SEED, PAPER_REPLICAS
from tests.simulation.benchmark.g3b import run as g3b
from tests.simulation.benchmark.run_baseline import replicas_error

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"

CONFIGS = {
    "simod_extr": g3b.CONFIGS["simod_extr"],
    "b33_flow": "SIMOD con ritardi estranei sul control flow sound di B3.3",
    "b33_seq": "Control flow sound di B3.3, blocchi come scelta fra gli ordini osservati (scheda B3.3-2), con il resto "
               "dello scenario di SIMOD con ritardi estranei",
    "b33_m2": "Control flow sound di B3.3 con memoria 2 e cambio di regime (scheda B3.3-3), con il resto dello scenario "
              "di SIMOD con ritardi estranei",
    "b33_m2n": "Control flow sound di B3.3 con memoria 2 e cambio di regime con almeno 100 casi dopo, con il resto dello "
               "scenario di SIMOD con ritardi estranei",
}

# fase di B3.3 -> (fase di G3b, divisione del train): validazione su casi completi del §5 (ogni scheda nuova).
PHASES = {"validation_complete": ("validation", protocol.train_validation_complete), "test": ("test", protocol.train_validation)}


# Per configurazione: cache del modello, argomenti di ``discover``, blocchi come scelta fra gli ordini (schede in LOG.md).
FLOWS = {
    "b33_flow": ("b33_model", {}, False),
    "b33_seq": ("b33_seq_model", {"partition": True}, True),
    "b33_m2": ("b33_m2_model", {"partition": True, "memory": 2, "drift": True, "old": 0.01}, True),
    "b33_m2n": ("b33_m2n_model", {"partition": True, "memory": 2, "drift": True, "old": 0.01, "min_recent": 100}, True),
}
WAITING = {"b33_m2n"}  # pronte ma non da misurare finche' non chiude B3.1 (decisione di Sohayb, 2026-12-17)


def fingerprint(config: str) -> str:
    """L'impronta del codice di ``discovery.py`` e delle opzioni di ``config``: le cartelle in cache la portano nel
    nome, cosi' un cambio di discovery o di opzioni non riusa un modello vecchio (gli altri cambi di questo file no)."""
    source = (Path(__file__).parent / "discovery.py").read_bytes()
    return hashlib.sha256(source + repr(FLOWS[config]).encode()).hexdigest()[:10]


def _combined(model: dict, other: dict) -> dict:
    """Il costo del candidato: il flusso piu' la discovery da cui prende il resto (tempo sommato, picco massimo)."""
    return {"seconds": round(model["seconds"] + other["seconds"], 1), "peak_mb": max(model["peak_mb"], other["peak_mb"]),
            "flow_seconds": model["seconds"]}


def flow(prepared: g3b.Prepared, config: str = "b33_flow") -> tuple[Path, dict]:
    """Il BPMN di ``discovery.py`` e le sue probabilita', dall'input della discovery, per ``config`` (``FLOWS``)."""
    cache, options, sequences = FLOWS[config]

    def build(folder: Path) -> dict:
        began = time.perf_counter()
        # Gira nel processo del driver: il picco e' quello allocato dalla discovery, non il log gia' in memoria.
        tracemalloc.start()
        try:
            bpmn, probabilities = to_bpmn(discover(prepared.source_events, **options), sequences=sequences)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        (folder / "model.bpmn").write_text(bpmn, encoding="utf-8")
        (folder / "probabilities.json").write_text(json.dumps(probabilities, indent=2), encoding="utf-8")
        return {"seconds": round(time.perf_counter() - began, 1), "peak_mb": round(peak / 2**20, 1)}

    return g3b._cached(prepared, f"{cache}_{fingerprint(config)}", build)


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
    simod_folder, simod = g3b._simod(prepared, "extr", model_folder / "model.bpmn",
                                     name=f"b33_simod_extr_{fingerprint('b33_flow')}")

    def build(folder: Path) -> dict:
        scenario = json.loads((simod_folder / "scenario.json").read_text(encoding="utf-8"))
        probabilities = json.loads((model_folder / "probabilities.json").read_text(encoding="utf-8"))
        shutil.copy(simod_folder / "model.bpmn", folder / "model.bpmn")
        (folder / "scenario.json").write_text(json.dumps(with_probabilities(scenario, probabilities)), encoding="utf-8")
        return {"seconds": 0.0, "peak_mb": 0.0}

    folder, _ = g3b._cached(prepared, f"b33_flow_{fingerprint('b33_flow')}", build)
    return folder, _combined(model, simod)


def _tasks(root: ET.Element) -> dict[str, str]:
    return {t.get("id"): t.get("name") for t in root.iter(f"{{{BPMN_NS}}}task")}


def transplant(base_bpmn: str, base_scenario: dict, bpmn: str, probabilities: list[dict]) -> tuple[str, dict]:
    """Il nostro control flow con tutto il resto dello scenario della base (scheda B3.3-2).

    Dalla base restano calendari, risorse, durate, arrivi e ritardi estranei, legati alle attivita' per nome;
    i timer dei ritardi si rimettono dove SIMOD li mette (sulla freccia che entra nell'attivita'), con gli
    stessi id. Cambiano solo i percorsi: il BPMN e le probabilita' delle scelte.
    """
    ET.register_namespace("", BPMN_NS)
    base_root, root = ET.fromstring(base_bpmn), ET.fromstring(bpmn)
    base_names, names = _tasks(base_root), _tasks(root)
    copies: dict[str, list[str]] = defaultdict(list)  # nome -> i nostri task (piu' d'uno con gli ordini come scelta)
    for task_id, name in names.items():
        copies[name].append(task_id)
    if sorted(base_names.values()) != sorted(copies):
        raise RuntimeError("attivita' diverse fra il modello della base e il nostro")
    q = lambda tag: f"{{{BPMN_NS}}}{tag}"  # noqa: E731
    base_flows = {f.get("id"): f for f in base_root.iter(q("sequenceFlow"))}
    process = next(root.iter(q("process")))
    flows = {f.get("targetRef"): f for f in process.iter(q("sequenceFlow"))}
    nodes = {n.get("id"): n for n in process}
    events: dict[str, list[str]] = {}  # timer della base -> i suoi timer nel nostro BPMN
    for timer in base_root.iter(q("intermediateCatchEvent")):
        if timer.find(q("timerEventDefinition")) is None:
            continue
        target = base_flows[timer.find(q("outgoing")).text].get("targetRef")
        if target not in base_names:
            raise RuntimeError(f"timer {timer.get('id')} non davanti a un'attivita'")
        events[timer.get("id")] = []
        for k, task in enumerate(copies[base_names[target]]):
            event_id = timer.get("id") if k == 0 else f"{timer.get('id')}_{k}"
            events[timer.get("id")].append(event_id)
            entering = flows[task]  # nel nostro BPMN ogni task ha una sola freccia in ingresso
            event = ET.SubElement(process, q("intermediateCatchEvent"), {"id": event_id})
            ET.SubElement(event, q("incoming")).text = entering.get("id")
            out_id = f"{event_id}_out"
            ET.SubElement(event, q("outgoing")).text = out_id
            ET.SubElement(event, q("timerEventDefinition"), {"id": f"{event_id}_def"})
            entering.set("targetRef", event_id)
            incoming = next(i for i in nodes[task].findall(q("incoming")) if i.text == entering.get("id"))
            incoming.text = out_id
            ET.SubElement(process, q("sequenceFlow"), {"id": out_id, "sourceRef": event_id, "targetRef": task})
    ours = {base_id: copies[name] for base_id, name in base_names.items()}
    scenario = copy.deepcopy(base_scenario)
    scenario["task_resource_distribution"] = [item | {"task_id": task} for item in scenario["task_resource_distribution"]
                                              for task in ours[item["task_id"]]]
    for profile in scenario["resource_profiles"]:
        for resource in profile["resource_list"]:
            resource["assignedTasks"] = [task for t in resource["assignedTasks"] for task in ours[t]]
    scenario["event_distribution"] = [item | {"event_id": event_id} for item in scenario["event_distribution"]
                                      for event_id in events.get(item["event_id"], [item["event_id"]])]
    scenario["gateway_branching_probabilities"] = probabilities
    return ET.tostring(root, encoding="unicode", xml_declaration=True), scenario


def transplanted(prepared: g3b.Prepared, config: str) -> tuple[Path, dict]:
    """Il control flow di ``config`` con il resto dello scenario della base (schede B3.3-2 e successive)."""
    model_folder, model = flow(prepared, config)
    base_folder, base = g3b.simod_extr(prepared)

    def build(folder: Path) -> dict:
        bpmn, scenario = transplant((base_folder / "model.bpmn").read_text(encoding="utf-8"),
                                    json.loads((base_folder / "scenario.json").read_text(encoding="utf-8")),
                                    (model_folder / "model.bpmn").read_text(encoding="utf-8"),
                                    json.loads((model_folder / "probabilities.json").read_text(encoding="utf-8")))
        (folder / "model.bpmn").write_text(bpmn, encoding="utf-8")
        (folder / "scenario.json").write_text(json.dumps(scenario), encoding="utf-8")
        return {"seconds": 0.0, "peak_mb": 0.0}

    transplant_code = hashlib.sha256(inspect.getsource(transplant).encode()).hexdigest()[:6]
    folder, _ = g3b._cached(prepared, f"{config}_{fingerprint(config)}_{transplant_code}", build)
    # Il resto dello scenario e' quello della base: il suo costo conta tutto.
    return folder, _combined(model, base)


def simulate(config: str, prepared: g3b.Prepared, out: Path, seed: int, replicas: int) -> tuple[list, dict]:
    if config == "simod_extr":
        return g3b.simulate(config, prepared, out, seed, replicas)
    if config not in FLOWS:
        raise ValueError(f"configurazione sconosciuta: {config}")
    folder, meta = b33_flow(prepared) if config == "b33_flow" else transplanted(prepared, config)
    run = g3b.prosimos(folder / "model.bpmn", folder / "scenario.json",
                       g3b.tool_args(prepared.cases, prepared.start, seed, replicas, out), out, replicas)
    timings = json.loads((out / "timings.json").read_text(encoding="utf-8"))
    return [out / f"sim_{r}.csv" for r in range(replicas)], {
        "discovery_seconds": meta["seconds"], "discovery_peak_mb": meta["peak_mb"], "flow_seconds": meta["flow_seconds"],
        "simulation_seconds": timings["simulation_seconds"], "simulation_peak_mb": run.peak_mb, "val01": g3b.val01(folder)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--logs", nargs="*", help="chiavi dei log di sviluppo (default: tutti)")
    parser.add_argument("--configs", nargs="*", default=[c for c in CONFIGS if c not in WAITING], choices=list(CONFIGS))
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
