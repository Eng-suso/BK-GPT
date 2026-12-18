"""DRIFT-01, passo 1: la tabella pubblicata di Adams et al. (``evaluation_measures200.csv``) rifatta.

A. Dai rilevamenti pubblicati (``algorithm_results.csv``) si ricalcolano accuratezza (F1 della migliore
   impostazione) e ritardo (media della migliore impostazione per ritardo), con il metro del framework e la
   stessa scelta dei log (atomici di Ostovar, Ceravolo non composti, Bose; senza rumore).
B. Gli approcci si rieseguono sui log, all'impostazione migliore trovata in A, e si confrontano F1 e cambi
   trovati con quelli pubblicati (``--rerun``).

Uso: python reproduce.py [--rerun [ALGO ...]] > risultato JSON su stdout.
"""

from __future__ import annotations

import argparse
import ast
import csv
import functools
import json
import math
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.simulation.benchmark.drift import detectors, framework  # noqa: E402

SHORT = {"Zheng DBSCAN": "RINV", "ProDrift": "ProDrift", "Bose J": "J-Measure", "Bose WC": "Window Count",
         "Earth Mover's Distance": "EMD", "Process Graph Metrics": "PGM", "Martjushev ADWIN J": "ADWIN J",
         "LCDD": "LCDD"}
PARAMS = {"Bose J": ["Window Size", "SW Step Size"], "Bose WC": ["Window Size", "SW Step Size"],
          "Martjushev ADWIN J": ["Min Adaptive Window", "Max Adaptive Window", "P-Value", "ADWIN Step Size"],
          "ProDrift": ["Window Size", "SW Step Size"], "Earth Mover's Distance": ["Window Size", "SW Step Size"],
          "Process Graph Metrics": ["Min Adaptive Window", "Max Adaptive Window", "P-Value"],
          "Zheng DBSCAN": ["MRID", "Epsilon"],
          "LCDD": ["Complete-Window Size", "Detection-Window Size", "Stable Period"]}


def in_scope(source: str, log: str) -> bool:
    """I log della tabella: atomici di Ostovar, il log di Bose, Ceravolo senza i composti (IOR, ROI, ...)."""
    s, name = source.lower(), log.lower()
    return ((s == "ostovar" and name.startswith("atomic")) or name.startswith("bose")
            or (s == "ceravolo" and set(name.split("_")[-1]) != {"i", "o", "r"}))


def noiseless(source: str, log: str) -> bool:
    if source == "Ostovar":
        return not (log.endswith("_2") or log.endswith("_5"))
    if source == "Ceravolo":
        return log.split("_")[2] == "noise0"
    return source == "Bose"


@functools.lru_cache(maxsize=1)
def result_rows() -> tuple[dict, ...]:
    """Le righe pubblicate sui log della tabella (tutti, con rumore), con i cambi gia' letti."""
    with (framework.framework_dir() / "algorithm_results.csv").open(newline="", encoding="utf-8") as handle:
        rows = [r for r in csv.DictReader(handle) if in_scope(r["Log Source"], r["Log"])]
    for row in rows:
        row["detected"] = tuple(ast.literal_eval(row["Detected Changepoints"]))
        row["actual"] = tuple(ast.literal_eval(row["Actual Changepoints for Log"]))
        row["noisy"] = not noiseless(row["Log Source"], row["Log"])
    return tuple(rows)


def published_rows() -> list[dict]:
    """Le righe della tabella: gli 8 approcci sui log senza rumore."""
    return [r for r in result_rows() if r["Algorithm"] in SHORT and not r["noisy"]]


def setting(row: dict) -> tuple:
    return tuple(row[p] for p in PARAMS[row["Algorithm"]])


def recompute(rows: list[dict], lag: int = framework.LAG) -> dict[str, dict]:
    """Per approccio: F1 e ritardo della migliore impostazione, come nella tabella pubblicata."""
    grouped: dict[str, dict[tuple, list[framework.Run]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["Algorithm"]][setting(row)].append(framework.Run(row["Log"], row["actual"], row["detected"], 0))
    out = {}
    for algo, by_setting in grouped.items():
        scores = {s: framework.score(runs, lag) for s, runs in by_setting.items()}
        best_f1 = max(scores, key=lambda s: scores[s].f1)
        best_lag = min((s for s in scores if not math.isnan(scores[s].mean_lag)), key=lambda s: scores[s].mean_lag)
        out[SHORT[algo]] = {"algorithm": algo, "f1": scores[best_f1].f1, "best_key": best_f1,
                            "best_setting": dict(zip(PARAMS[algo], best_f1, strict=True)),
                            "lag": scores[best_lag].mean_lag, "logs": len(by_setting[best_f1])}
    return out


def at_best(rows, best: dict[str, dict]) -> dict[str, dict[str, dict]]:
    """Per approccio, le righe all'impostazione della tabella, per log."""
    keys = {(info["algorithm"], info["best_key"]): name for name, info in best.items()}
    out: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in rows:
        if row["Algorithm"] in PARAMS and (name := keys.get((row["Algorithm"], setting(row)))):
            out[name][row["Log"]] = row
    return out


def published_table() -> dict[str, dict]:
    path = framework.framework_dir() / "Evaluation_Results" / "evaluation_measures200.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        return {r["Algorithm"]: {"f1": float(r["Accuracy"]), "lag": float(r["Latency"])}
                for r in csv.DictReader(handle)}


def compare() -> dict[str, dict]:
    """A: la tabella ricalcolata accanto a quella pubblicata."""
    mine, theirs = recompute(published_rows()), published_table()
    return {name: {**got, "best_key": list(got["best_key"]), "published_f1": theirs[name]["f1"],
                   "published_lag": theirs[name]["lag"],
                   "f1_matches": abs(got["f1"] - theirs[name]["f1"]) < 1e-9,
                   "lag_matches": abs(got["lag"] - theirs[name]["lag"]) < 1e-6}
            for name, got in sorted(mine.items())}


def _rerun_one(job: tuple[str, str, str]) -> tuple[str, str, list]:
    """Un approccio su un log, con la cache (``<cache>/drift01/rerun``): rifarlo costa minuti."""
    name, source, log = job
    out = framework.dataset_cache() / "drift01" / "rerun" / name.replace(" ", "_") / f"{log}.json"
    if out.exists():
        return name, log, json.loads(out.read_text())
    found, _ = detectors.run(name, framework.framework_dir() / "EvaluationLogs" / source / f"{log}.xes.gz")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(found))
    return name, log, found


def _same(a, b) -> bool:
    return len(a) == len(b) and all(abs(x - y) < 1e-6 for x, y in zip(a, b, strict=True))


def rerun(names: list[str], workers: int) -> dict[str, dict]:
    """B: gli approcci rieseguiti; per log, i cambi trovati contro quelli pubblicati alla stessa impostazione."""
    rows = published_rows()
    best = recompute(rows)
    published = {name: by_log for name, by_log in at_best(rows, best).items() if name in names}
    jobs = [(name, row["Log Source"], log) for name, by_log in sorted(published.items())
            for log, row in sorted(by_log.items())]
    with ProcessPoolExecutor(workers) as pool:
        found = {(name, log): cps for name, log, cps in pool.map(_rerun_one, jobs)}
    out = {}
    for name, by_log in published.items():
        runs = [framework.Run(log, row["actual"], tuple(found[name, log]), 0) for log, row in by_log.items()]
        same = [log for log, row in by_log.items() if _same(found[name, log], row["detected"])]
        f1 = framework.score(runs).f1
        out[name] = {"logs": len(by_log), "same_changepoints": len(same), "f1": f1, "published_f1": best[name]["f1"],
                     "f1_matches": abs(f1 - best[name]["f1"]) < 1e-9, "different": sorted(set(by_log) - set(same)),
                     "detector": detectors.BASELINES[name][0]}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rerun", nargs="*", default=None, help="approcci da rieseguire (B); vuoto: tutti")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    if args.rerun is not None:
        report = rerun(args.rerun or list(detectors.BASELINES), args.workers)
        ok = all(r["f1_matches"] for r in report.values())
    else:
        report = compare()
        ok = all(r["f1_matches"] and r["lag_matches"] for r in report.values())
    json.dump(report, sys.stdout, indent=1)
    print()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
