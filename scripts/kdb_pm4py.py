"""PM4Py come giudice esterno del KDB: un metro in un ambiente a parte, non una dipendenza.

PM4Py e' AGPL e non entra nel prodotto. DeliR esporta un file, PM4Py lo misura:

    uv run python -m scripts.kdb_pm4py export-labels /tmp/etichette.json
    uv run --no-project --python 3.12 --with pm4py==2.7.23.18 \
        python scripts/kdb_pm4py.py check-labels /tmp/etichette.json

`check-labels` riesegue in PM4Py le sequenze che `tests/evals/kdb/behaviour.py`
ha etichettato valide o non valide, e conta i disaccordi.

    ... python scripts/kdb_pm4py.py logs LAVORI.json RISULTATI.jsonl

`logs` e' il protocollo di Kourani et al. (2024): fitness e precision con gli
allineamenti contro il log di verita', e la loro media armonica. Un lavoro e'
`{"id", "bpmn" oppure "pnml", "log"}`.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import resource
import signal
import sys
import tempfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

#: Per rete, nel comando `logs`.
SECONDS, MEMORY_BYTES = 180, 4 * 1024**3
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


class TooLong(BaseException):
    """Fuori da `Exception`: i `except Exception` di PM4Py non devono inghiottirla."""


def _too_long(*_: object) -> None:
    raise TooLong


def _measure(job: dict) -> dict:
    """Una rete contro il suo log. Oltre il limite non vale zero: non e' misurata, e si dice."""
    import pm4py

    signal.signal(signal.SIGALRM, _too_long)
    signal.alarm(SECONDS)
    try:
        net = _net(job)
        # I log pubblicati ripetono il prefisso «case:» nel nome del caso.
        log = pm4py.read_xes(job["log"])
        if "case:concept:name" not in log:
            log = log.rename(columns={"case:case:concept:name": "case:concept:name"})
        fitness = pm4py.fitness_alignments(log, *net)["log_fitness"]
        precision = pm4py.precision_alignments(log, *net)
    except (TooLong, MemoryError) as error:
        return {"id": job["id"], "f": None, "error": f"oltre il limite: {type(error).__name__}"}
    except Exception as error:  # noqa: BLE001 - un modello che PM4Py non esegue vale zero, col perche'
        return {"id": job["id"], "fitness": 0.0, "precision": 0.0, "f": 0.0, "error": f"{type(error).__name__}: {error}"[:200]}
    finally:
        signal.alarm(0)
    total = fitness + precision
    return {
        "id": job["id"],
        "fitness": round(fitness, 6),
        "precision": round(precision, 6),
        "f": round(2 * fitness * precision / total, 6) if total else 0.0,
    }


def _alone(job: dict) -> dict:
    """La misura in un processo suo: una rete che esaurisce la memoria uccide solo se stessa."""
    mine, theirs = multiprocessing.Pipe(duplex=False)

    def work() -> None:
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
        theirs.send(_measure(job))

    child = multiprocessing.get_context("fork").Process(target=work)
    child.start()
    theirs.close()
    # L'allarme dentro il figlio non interrompe il solutore nativo: la scadenza vera e' qui.
    try:
        if mine.poll(2 * SECONDS):
            return mine.recv()
        return {"id": job["id"], "f": None, "error": "oltre il limite: tempo"}
    except EOFError:
        return {"id": job["id"], "f": None, "error": "oltre il limite: memoria"}
    finally:
        child.kill()
        child.join()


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
    # Una riga per rete, appena c'e': una corsa interrotta riprende da li'.
    done = [json.loads(line) for line in args.target.read_text(encoding="utf-8").splitlines()] if args.target.exists() else []
    seen = {row["id"] for row in done}
    waiting = [job for job in json.loads(args.source.read_text(encoding="utf-8")) if job["id"] not in seen]
    with ThreadPoolExecutor(os.cpu_count()) as pool, args.target.open("a", encoding="utf-8") as book:
        for row in pool.map(_alone, waiting):
            done.append(row)
            book.write(json.dumps(row, ensure_ascii=False) + "\n")
            book.flush()
    measured = [row["f"] for row in done if row["f"] is not None]
    print(f"{len(measured)} modelli misurati su {len(done)}, f medio {sum(measured) / max(1, len(measured)):.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
