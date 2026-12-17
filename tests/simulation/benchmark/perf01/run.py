"""PERF-01: scalabilita' delle configurazioni di G3b su BPIC 2019 (1.000, 10.000, 100.000 casi, intero).

    uv run python scripts/fetch_datasets.py fetch bpic2019     # 728 MB da 4TU, una volta
    tests/simulation/benchmark/g3b/setup_envs.sh               # venv di ricerca, una volta
    uv run python tests/simulation/benchmark/perf01/run.py [--sizes 1000 10000 ...] [--configs C ...]
    uv run python tests/simulation/benchmark/perf01/report.py

Riusa ``g3b/run.py`` per tutto (fase test, discovery in cache, Prosimos della ricerca, metriche,
budget del §6: discovery 2 h e 12 GB, replica 10 minuti) e cambia solo il log: i primi N casi di
BPIC 2019 per inizio, divisi a meta' per inizio come gli altri log pubblici del protocollo.
La discovery vede la prima meta', la simulazione produce tanti casi quanti la seconda, e le sei
distanze di B2 stanno accanto a tempi e memoria.

BPIC 2019 non ha istanti di inizio: ogni evento e' una fine. Si tengono i casi con tutti gli
eventi fra il 2018-01-01 e il 2019-01-31 (251.463 su 251.734): gli altri hanno date del 1948,
2001, 2020 e simili, errori di registrazione noti del log.

Un risultato per file in ``results/<casi>/<configurazione>.json``; la cache delle discovery in
``/var/tmp/delir-perf01/work`` (``PERF01_DIR``), separata da quella di G3b. Le dimensioni grandi
vanno lanciate da sole: due discovery da 12 GB insieme non stanno nel container da 15 GB.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import sys
import time
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from scripts import fetch_datasets
from tests.simulation.benchmark import protocol
from tests.simulation.benchmark.eval_harness import DEFAULT_SEED, PAPER_REPLICAS
from tests.simulation.benchmark.g3b import run as g3b
from tests.simulation.benchmark.log_distance import parse_instant
from tests.simulation.benchmark.perf01.xes_stream import xes_events
from tests.simulation.benchmark.run_baseline import replicas_error

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
STATE = Path(os.environ.get("PERF01_DIR", "/var/tmp/delir-perf01"))

FULL = "intero"
SIZES = ("1000", "10000", "100000", FULL)
WINDOW = (datetime(2018, 1, 1, tzinfo=UTC), datetime(2019, 2, 1, tzinfo=UTC))
ZONE = ZoneInfo(
    "Europe/Amsterdam"
)  # la multinazionale e' olandese; i timestamp del file sono in UTC


def rows_cache() -> Path:
    return STATE / "bpic2019.csv.gz"


def load_rows(xes: Path | None = None) -> list[g3b.Row]:
    """I casi di BPIC 2019 dentro la finestra, letti una volta e tenuti in cache come CSV."""
    cache = rows_cache()
    if not cache.is_file():
        if xes is None:
            entry = fetch_datasets.load_manifest()["bpic2019"]
            xes = fetch_datasets.fetch(entry) / entry["file"]
        rows = clean(
            [
                g3b.Row(case, activity, resource, None, end)
                for case, activity, resource, end in xes_events(xes)
            ]
        )
        cache.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(cache, "wt", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["case_id", "activity", "resource", "end_time"])
            writer.writerows(
                [r.case_id, r.activity, r.resource, r.end.isoformat()] for r in rows
            )
        return rows
    with gzip.open(cache, "rt", newline="", encoding="utf-8") as handle:
        return [
            g3b.Row(
                r["case_id"],
                r["activity"],
                r["resource"],
                None,
                parse_instant(r["end_time"]),
            )
            for r in csv.DictReader(handle)
        ]


def clean(rows: list[g3b.Row]) -> list[g3b.Row]:
    """Solo i casi con ogni evento nella finestra del log."""
    outside = {r.case_id for r in rows if not WINDOW[0] <= r.end < WINDOW[1]}
    return [r for r in rows if r.case_id not in outside]


def first_cases(rows: list[g3b.Row], size: str) -> list[g3b.Row]:
    """I primi ``size`` casi per inizio (il primo evento), tutti se ``size`` e' ``intero``."""
    if size == FULL:
        return rows
    starts: dict[str, datetime] = {}
    for r in rows:
        if r.case_id not in starts or r.end < starts[r.case_id]:
            starts[r.case_id] = r.end
    keep = set(sorted(starts, key=lambda case: (starts[case], case))[: int(size)])
    return [r for r in rows if r.case_id in keep]


def development_log(size: str) -> protocol.DevelopmentLog:
    return protocol.DevelopmentLog(
        f"bpic2019_{size}",
        protocol.PARTIAL,
        "manifest bpic2019 (4TU)",
        "meta' dei casi per inizio",
    )


def result_path(size: str, config: str) -> Path:
    return RESULTS / size / f"{config}.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--sizes", nargs="*", default=list(SIZES), choices=SIZES)
    parser.add_argument(
        "--configs", nargs="*", default=list(g3b.CONFIGS), choices=list(g3b.CONFIGS)
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--replicas", type=int, default=PAPER_REPLICAS)
    parser.add_argument(
        "--force", action="store_true", help="rifa' anche le misure gia' scritte"
    )
    parser.add_argument(
        "--retry-failed", action="store_true", help="riprova le configurazioni fallite"
    )
    args = parser.parse_args(argv)
    if error := replicas_error(args.replicas):
        parser.error(error)

    with ExitStack() as stack:
        stack.enter_context(mock.patch.object(g3b, "WORK", STATE / "work"))
        stack.enter_context(protocol.selection_phase())
        rows: list[g3b.Row] | None = None
        for size in args.sizes:
            todo = [
                c
                for c in args.configs
                if args.force
                or not g3b._done(
                    result_path(size, c),
                    retry_failed=args.retry_failed,
                    seed=args.seed,
                    replicas=args.replicas,
                )
            ]
            if not todo:
                continue
            rows = rows if rows is not None else load_rows()
            sample = first_cases(rows, size)
            began = time.perf_counter()
            prepared = g3b.prepare(
                development_log(size), "test", (*g3b._split(sample), ZONE)
            )
            prepare_seconds = round(time.perf_counter() - began, 1)
            for config in todo:
                began = time.time()
                result = g3b.evaluate(
                    config, prepared, seed=args.seed, replicas=args.replicas
                )
                result |= {
                    "perf01": "tests/simulation/benchmark/perf01/run.py",
                    "size": size,
                    "events": {
                        "source": len(prepared.source),
                        "target": len(prepared.target),
                    },
                    "prepare_seconds": prepare_seconds,
                    "wall_seconds": round(time.time() - began, 1),
                }
                target = result_path(size, config)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(
                    json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                print(
                    f"{size} {config}: {result['status']} ({result['wall_seconds']:.0f} s)"
                    + (
                        f" {result.get('reason', '')[:300]}"
                        if result["status"] != "measured"
                        else ""
                    ),
                    flush=True,
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
