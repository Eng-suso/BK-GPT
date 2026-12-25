"""PM4Py come giudice esterno del KDB: un metro in un ambiente a parte, non una dipendenza.

PM4Py e' AGPL e non entra nel prodotto. DeliR esporta un file, PM4Py lo misura:

    uv run python -m scripts.kdb_pm4py export-labels /tmp/etichette.json
    uv run --no-project --python 3.12 --with pm4py==2.7.23.18 \
        python scripts/kdb_pm4py.py check-labels /tmp/etichette.json

`check-labels` riesegue in PM4Py le sequenze che `tests/evals/kdb/behaviour.py`
ha etichettato valide o non valide, e conta i disaccordi.

    ... python scripts/kdb_pm4py.py logs LAVORI.json RISULTATI.json

`logs` e' il protocollo di Kourani et al. (2024): fitness e precision con gli
allineamenti contro il log di verita', e la loro media armonica. Un lavoro e'
`{"id", "bpmn" oppure "pnml", "log"}`.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

#: PM4Py non traduce i messaggi e le scelte sugli eventi, e approssima i join inclusivi.
_UNSUPPORTED = {"inclusiveGateway", "complexGateway", "eventBasedGateway"}


def export_labels(target: Path) -> None:
    from tests.evals.bef4llm import parse
    from tests.evals.kdb import corpus
    from tests.evals.kdb.behaviour import Net, probes

    jobs = []
    for item in corpus.load("pmo"):
        model = parse(item.truth.bpmn or "")
        if model.message_flows or any(node.tag in _UNSUPPORTED for node in model.nodes.values()):
            continue
        tests = probes(Net(model, {node.id: node.name for node in model.activities}), item.id)
        jobs.append({"id": item.id, "bpmn": item.truth.bpmn, "valid": tests.valid, "invalid": tests.invalid})
    target.write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
    print(f"{len(jobs)} modelli esportati")


def _net(job: dict):
    import pm4py

    if "pnml" in job:
        return pm4py.read_pnml(job["pnml"])
    with tempfile.NamedTemporaryFile("w", suffix=".bpmn", encoding="utf-8") as handle:
        handle.write(job["bpmn"])
        handle.flush()
        return pm4py.convert_to_petri_net(pm4py.read_bpmn(handle.name))


def _log(traces: Iterator[list[str]]):
    from datetime import datetime, timedelta

    import pandas as pd

    origin = datetime(2026, 1, 1)
    return pd.DataFrame(
        [
            {"case:concept:name": str(case), "concept:name": name, "time:timestamp": origin + timedelta(minutes=step)}
            for case, trace in enumerate(traces)
            for step, name in enumerate(trace)
        ]
    )


def _fits(job: dict, traces: list[list[str]]) -> list[bool]:
    import pm4py

    if not traces:
        return []
    results = pm4py.conformance_diagnostics_alignments(_log(iter(traces)), *_net(job))
    return [result["fitness"] > 1 - 1e-9 for result in results]


def check_labels(source: Path) -> int:
    wrong = checked = 0
    for job in json.loads(source.read_text(encoding="utf-8")):
        for expected in ("valid", "invalid"):
            traces = [trace for trace in job[expected] if trace]
            answers = _fits(job, traces)
            bad = [t for t, fits in zip(traces, answers, strict=True) if fits != (expected == "valid")]
            wrong, checked = wrong + len(bad), checked + len(traces)
            for trace in bad[:3]:
                print(f"{job['id']}: {expected} per DeliR, il contrario per PM4Py: {trace}")
    print(f"{checked} sequenze, {wrong} disaccordi")
    return 1 if wrong else 0


def _measure(job: dict) -> dict:
    import pm4py

    try:
        net = _net(job)
        # I log pubblicati ripetono il prefisso «case:» nel nome del caso.
        log = pm4py.read_xes(job["log"]).rename(columns={"case:case:concept:name": "case:concept:name"})
        fitness = pm4py.fitness_alignments(log, *net)["log_fitness"]
        precision = pm4py.precision_alignments(log, *net)
    except Exception as error:  # noqa: BLE001 - un modello che PM4Py non esegue vale zero, col perche'
        return {"id": job["id"], "fitness": 0.0, "precision": 0.0, "f": 0.0, "error": f"{type(error).__name__}: {error}"[:200]}
    total = fitness + precision
    return {
        "id": job["id"],
        "fitness": round(fitness, 6),
        "precision": round(precision, 6),
        "f": round(2 * fitness * precision / total, 6) if total else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("export-labels", "check-labels", "logs"))
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path, nargs="?")
    args = parser.parse_args()
    if args.command == "export-labels":
        export_labels(args.source)
        return 0
    if args.command == "check-labels":
        return check_labels(args.source)
    if args.target is None:
        parser.error("logs vuole anche il file dei risultati")
    with ProcessPoolExecutor() as pool:
        rows = list(pool.map(_measure, json.loads(args.source.read_text(encoding="utf-8"))))
    args.target.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} modelli, f medio {sum(row['f'] for row in rows) / len(rows):.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
