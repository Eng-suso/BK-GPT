"""Il registro dei log della ricerca sulla discovery: quanto sono grandi e se le divisioni sono quelle congelate.

    uv run python -m scripts.dataset_registry measure pdc2016 sepsis-cases   # conta i log in cache e scrive il registro
    uv run python -m scripts.dataset_registry check                         # le divisioni del PDC non sono cambiate

Non scarica niente: un log chiuso, se non e' in cache, resta chiuso (``scripts/fetch_datasets.py``).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any, BinaryIO, cast

from backend.eventlog.readers import read_table
from backend.eventlog.xes import stream_xes
from scripts.benchmark_pdc import TRAINING, dataset_dir, read_traces, test_log, training_logs
from scripts.fetch_datasets import REGISTRY, ROOT, dataset_path, load_manifest

SPLITS = ROOT / "datasets" / "splits.json"
Trace = tuple[str, ...]


def half(log: str) -> str:
    """La meta' fissa di un log del concorso: le varianti dello stesso modello restano insieme."""
    return "AB"[hashlib.md5(test_log(log).encode()).digest()[0] & 1]  # noqa: S324 - una divisione, non sicurezza


def halves(edition: str) -> dict[str, Any]:
    """Quanti log ha ogni meta' e l'impronta dell'elenco."""
    logs = {log: half(log) for log in sorted(training_logs(dataset_dir(edition)))}
    listed = "\n".join(f"{log} {part}" for log, part in logs.items())
    return {**{part: Counter(logs.values())[part] for part in "AB"}, "sha256": hashlib.sha256(listed.encode()).hexdigest()}


def measure(dataset_id: str) -> dict[str, Any]:
    """Impronte dei file e grandezza del log.

    Raises: FileNotFoundError se il dataset non e' in cache.
    """
    entry = load_manifest()[dataset_id]
    folder = dataset_path(entry)
    paths = [folder / one["file"] for one in entry.get("files", [entry])]
    prints = {path.name: _sha256(path) for path in paths}
    if dataset_id.startswith("pdc"):
        logs = [read_traces(folder, TRAINING, log) for log in training_logs(folder)]
        return {"sha256": prints, "logs": len(logs), **_size([_counted(log) for log in logs])}
    events = [path for path in paths if ".xes" in path.name]
    if events:
        return {"sha256": prints, "logs": len(events), **_size([_xes(path) for path in events])}
    found = [read_table(path.name, path.read_bytes()).linked for path in paths if path.suffix == ".json"]
    logs_of_objects = [one.source for one in found if one is not None]
    return {
        "sha256": prints, "logs": len(logs_of_objects), "events": sum(len(log.events) for log in logs_of_objects),
        "objects": sum(len(log.objects) for log in logs_of_objects),
    }


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _xes(path: Path) -> Counter[Trace]:
    """I casi di un XES: la sequenza dei nomi, nell'ordine del file."""
    with cast(BinaryIO, gzip.open(path) if path.suffix == ".gz" else path.open("rb")) as file:
        header, rows = stream_xes(file)
        cases: dict[str, list[str]] = {}
        for row in rows:
            at = {name: value for name, value in zip(header, row, strict=False) if name in ("case:concept:name", "concept:name")}
            cases.setdefault(at.get("case:concept:name", ""), []).append(at.get("concept:name", ""))
    return _counted(tuple(steps) for steps in cases.values())


def _counted(cases: Iterable[Trace]) -> Counter[Trace]:
    return Counter(cases)


def _size(logs: list[Counter[Trace]]) -> dict[str, Any]:
    """Con piu' log ``activities`` e' il minimo e il massimo; il resto e' la somma."""
    steps = [len({step for case in log for step in case}) for log in logs]
    return {
        "events": sum(len(case) * times for log in logs for case, times in log.items()),
        "cases": sum(log.total() for log in logs),
        "variants": sum(map(len, logs)),
        "activities": steps[0] if len(steps) == 1 else [min(steps), max(steps)],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("measure").add_argument("ids", nargs="+")
    commands.add_parser("check")
    args = parser.parse_args()
    if args.command == "check":
        frozen = json.loads(SPLITS.read_text(encoding="utf-8"))["pdc"]["editions"]
        changed = [edition for edition, expected in frozen.items() if halves(edition) != expected]
        print("cambiate:", ", ".join(changed)) if changed else print("divisioni invariate")
        return int(bool(changed))
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    for one in registry["datasets"]:
        if one["id"] in args.ids:
            one["measured"] = measure(one["id"])
            print(one["id"], {name: value for name, value in one["measured"].items() if name != "sha256"})
    REGISTRY.write_text(json.dumps(registry, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
