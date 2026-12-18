"""DRIFT-01, passo 1: la tabella pubblicata di Adams et al. (``evaluation_measures200.csv``) rifatta.

A. Dai rilevamenti pubblicati (``algorithm_results.csv``) si ricalcolano accuratezza (F1 della migliore
   impostazione) e ritardo (media della migliore impostazione per ritardo), con il metro del framework e la
   stessa scelta dei log (atomici di Ostovar, Ceravolo non composti, Bose; senza rumore).
B. Gli approcci si rieseguono sui log, all'impostazione migliore trovata in A, e si confrontano F1 e cambi
   trovati con quelli pubblicati (``rerun``).

Uso: python reproduce.py [--rerun ALGO ...] > risultato JSON su stdout.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import framework  # noqa: E402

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


def published_rows() -> list[dict]:
    import csv  # noqa: PLC0415

    path = framework.framework_dir() / "algorithm_results.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    out = []
    for row in rows:
        if row["Algorithm"] not in SHORT or not in_scope(row["Log Source"], row["Log"]):
            continue
        if not noiseless(row["Log Source"], row["Log"]):
            continue
        row["detected"] = tuple(ast.literal_eval(row["Detected Changepoints"]))
        row["actual"] = tuple(ast.literal_eval(row["Actual Changepoints for Log"]))
        out.append(row)
    return out


def setting(row: dict) -> tuple:
    return tuple(row[p] for p in PARAMS[row["Algorithm"]])


def recompute(rows: list[dict], lag: int = framework.LAG) -> dict[str, dict]:
    """Per approccio: F1 e ritardo della migliore impostazione, come nella tabella pubblicata."""
    grouped: dict[str, dict[tuple, list[framework.Run]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["Algorithm"]][setting(row)].append(
            framework.Run(row["Log"], row["actual"], row["detected"], 0))
    out = {}
    for algo, by_setting in grouped.items():
        scores = {s: framework.score(runs, lag) for s, runs in by_setting.items()}
        best_f1 = max(scores, key=lambda s: -1 if math.isnan(scores[s].f1) else scores[s].f1)
        best_lag = min((s for s in scores if not math.isnan(scores[s].mean_lag)), key=lambda s: scores[s].mean_lag)
        out[SHORT[algo]] = {"algorithm": algo, "f1": scores[best_f1].f1, "best_setting": dict(
            zip(PARAMS[algo], best_f1, strict=True)), "lag": scores[best_lag].mean_lag,
            "logs": len(by_setting[best_f1])}
    return out


def published_table() -> dict[str, dict]:
    import csv  # noqa: PLC0415

    path = framework.framework_dir() / "Evaluation_Results" / "evaluation_measures200.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        return {r["Algorithm"]: {"f1": float(r["Accuracy"]), "lag": float(r["Latency"])}
                for r in csv.DictReader(handle)}


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    mine, theirs = recompute(published_rows()), published_table()
    report = {}
    for name, got in sorted(mine.items()):
        want = theirs[name]
        report[name] = {**got, "published_f1": want["f1"], "published_lag": want["lag"],
                        "f1_matches": abs(got["f1"] - want["f1"]) < 1e-9,
                        "lag_matches": abs(got["lag"] - want["lag"]) < 1e-6}
    json.dump(report, sys.stdout, indent=1, default=str)
    print()
    return 0 if all(r["f1_matches"] and r["lag_matches"] for r in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
