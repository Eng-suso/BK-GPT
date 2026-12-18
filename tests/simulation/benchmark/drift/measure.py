"""DRIFT-01, passo 2: i rilevatori sui tre set e le misure della scheda (LOG.md).

    detect SET DETECTOR   i cambi trovati, in ``<cache>/drift01/detections/SET/DETECTOR.json``. ``delir`` e
                          ``delir_seg`` girano nel Python del repository; RINV, PGM, LCDD nel venv di
                          ``cdrift-evaluation`` (pm4py 2.2, Python 3.10)
    score                 la tabella delle misure (venv del framework), JSON su stdout

Il file di un rilevatore si riscrive per intero; un log gia' fatto si salta (``--fresh`` per rifarli tutti).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.simulation.benchmark.drift import framework  # noqa: E402

DELIR = ("delir", "delir_seg")
REFERENCES = ("RINV", "PGM", "LCDD")


def out_dir() -> Path:
    return framework.cache() / "drift01" / "detections"


def _detect_one(job: tuple[str, str, str]) -> tuple[str, dict]:
    detector, set_name, name = job
    from tests.simulation.benchmark.drift import sets  # noqa: PLC0415

    log = _LOGS[name]
    start = time.perf_counter()
    if detector in DELIR:
        from tests.simulation.benchmark.drift import delir  # noqa: PLC0415

        traces = sets.traces(log.path)
        found, cases = delir.DETECTORS[detector](traces), len(traces)
    else:
        from tests.simulation.benchmark.drift import detectors  # noqa: PLC0415

        framework.evaluation()
        from cdrift.utils.helpers import importLog  # noqa: PLC0415

        pm_log = importLog(str(log.path), verbose=False)
        found, cases = detectors.BASELINES[detector][1](pm_log), len(pm_log)
    return name, {"actual": list(log.actual), "detected": [float(x) for x in found], "cases": cases,
                  "group": log.group, "noisy": log.noisy, "seconds": round(time.perf_counter() - start, 3)}


_LOGS: dict = {}


def _init(set_name: str) -> None:
    from tests.simulation.benchmark.drift import sets  # noqa: PLC0415

    _LOGS.update({lg.name: lg for lg in sets.logs(set_name)})


def detect(set_name: str, detector: str, workers: int, fresh: bool) -> Path:
    from tests.simulation.benchmark.drift import sets  # noqa: PLC0415

    path = out_dir() / set_name / f"{detector}.json"
    done = {} if fresh or not path.exists() else json.loads(path.read_text())
    todo = [lg.name for lg in sets.logs(set_name) if lg.name not in done]
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(set_name,)) as pool:
        for i, (name, row) in enumerate(pool.map(_detect_one, [(detector, set_name, n) for n in todo]), 1):
            done[name] = row
            if i % 50 == 0:  # salva strada facendo: CDLG con i riferimenti dura ore
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(done, sort_keys=True))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(done, sort_keys=True))
    return path


def published() -> Path:
    """Su ``cdrift`` i riferimenti sono i rilevamenti pubblicati, all'impostazione scelta dalla tabella (A di
    ``reproduce.py``), su tutti i 90 log; i casi per log vengono dal file di ``delir``."""
    from tests.simulation.benchmark.drift import reproduce  # noqa: PLC0415

    import csv  # noqa: PLC0415

    with (framework.framework_dir() / "algorithm_results.csv").open(newline="", encoding="utf-8") as handle:
        rows = [r for r in csv.DictReader(handle) if r["Algorithm"] in reproduce.SHORT
                and reproduce.in_scope(r["Log Source"], r["Log"])]
    best = reproduce.recompute(reproduce.published_rows())
    base = json.loads((out_dir() / "cdrift" / "delir.json").read_text())
    for name, info in best.items():
        algo = info["algorithm"]
        out = {}
        for row in rows:
            if row["Algorithm"] == algo and dict(zip(reproduce.PARAMS[algo], reproduce.setting(row),
                                                     strict=True)) == info["best_setting"]:
                import ast  # noqa: PLC0415

                ref = base[row["Log"]]
                out[row["Log"]] = {**ref, "detected": [float(x) for x in ast.literal_eval(
                    row["Detected Changepoints"])], "seconds": float(row["Duration (Seconds)"] or 0)}
        (out_dir() / "cdrift" / f"published_{name.replace(' ', '_')}.json").write_text(json.dumps(out, sort_keys=True))
    return out_dir() / "cdrift"


def _runs(rows: dict, keep=lambda r: True) -> list[framework.Run]:
    return [framework.Run(name, tuple(r["actual"]), tuple(r["detected"]), r["cases"])
            for name, r in sorted(rows.items()) if keep(r)]


def score_all() -> dict:
    """Per set e rilevatore: tutte le misure, sul set intero, senza rumore e per gruppo."""
    out: dict = {}
    for set_dir in sorted(p for p in out_dir().iterdir() if p.is_dir()):
        for file in sorted(set_dir.glob("*.json")):
            rows = json.loads(file.read_text())
            entry = {"logs": len(rows), "all": framework.score(_runs(rows)).as_dict(),
                     "noiseless": framework.score(_runs(rows, lambda r: not r["noisy"])).as_dict(),
                     "seconds_per_log": round(sum(r["seconds"] for r in rows.values()) / max(1, len(rows)), 3),
                     "groups": {}}
            for group in sorted({r["group"] for r in rows.values()}):
                entry["groups"][group] = framework.score(_runs(rows, lambda r, g=group: r["group"] == g)).as_dict()
            out.setdefault(set_dir.name, {})[file.stem] = entry
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    d = sub.add_parser("detect")
    d.add_argument("set", choices=("cdrift", "cdlg", "existential"))
    d.add_argument("detector", choices=DELIR + REFERENCES)
    d.add_argument("--workers", type=int, default=4)
    d.add_argument("--fresh", action="store_true")
    sub.add_parser("published", help="i rilevamenti pubblicati degli 8 approcci su cdrift, impostazione della tabella")
    sub.add_parser("score")
    args = parser.parse_args(argv)
    if args.command == "detect":
        print(detect(args.set, args.detector, args.workers, args.fresh))
    elif args.command == "published":
        print(published())
    else:
        json.dump(score_all(), sys.stdout, indent=1)
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
