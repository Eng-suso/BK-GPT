"""DRIFT-01, passo 2: i rilevatori sui tre set e le misure della scheda (LOG.md).

    detect SET DETECTOR   i cambi trovati, in ``<cache>/drift01/detections/SET/DETECTOR.json``. ``delir`` e
                          ``delir_seg`` girano nel Python del repository; RINV, PGM, LCDD nel venv di
                          ``cdrift-evaluation`` (pm4py 2.2, Python 3.10)
    published             su ``cdrift``, i rilevamenti pubblicati degli 8 approcci all'impostazione della tabella
    score                 la tabella delle misure (venv del framework), JSON su stdout

Un log gia' fatto si salta (``--fresh`` per rifarli tutti).
"""

from __future__ import annotations

import argparse
import functools
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.simulation.benchmark.drift import detectors, framework, reproduce, sets  # noqa: E402

DELIR = ("delir", "delir_seg")  # i nomi di delir.DETECTORS: delir non si importa nel venv 3.10


def out_dir() -> Path:
    return framework.dataset_cache() / "drift01" / "detections"


def _detect_one(detector: str, log: sets.Log) -> tuple[str, dict]:
    start = time.perf_counter()
    if detector in DELIR:
        from tests.simulation.benchmark.drift import delir  # noqa: PLC0415 - Python 3.11+

        cases = delir.traces(log.path)
        found, count = delir.DETECTORS[detector](cases), len(cases)
    else:
        found, count = detectors.run(detector, log.path)
    return log.name, {"actual": list(log.actual), "detected": [float(x) for x in found], "cases": count,
                      "group": log.group, "noisy": log.noisy, "seconds": round(time.perf_counter() - start, 3)}


def detect(set_name: str, detector: str, workers: int, fresh: bool) -> Path:
    path = out_dir() / set_name / f"{detector}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {} if fresh or not path.exists() else json.loads(path.read_text())

    def save() -> None:
        path.write_text(json.dumps(done, sort_keys=True))

    todo = [lg for lg in sets.logs(set_name) if lg.name not in done]
    with ProcessPoolExecutor(workers) as pool:
        futures = [pool.submit(_detect_one, detector, lg) for lg in todo]
        for i, future in enumerate(as_completed(futures), 1):
            name, row = future.result()
            done[name] = row
            if i % 50 == 0:  # salva strada facendo: CDLG con i riferimenti dura ore
                save()
    save()
    return path


def published() -> Path:
    """Su ``cdrift`` i riferimenti sono i rilevamenti pubblicati, all'impostazione scelta dalla tabella (A di
    ``reproduce.py``), su tutti i 90 log; i casi per log vengono dal file di ``delir``."""
    base = json.loads((out_dir() / "cdrift" / "delir.json").read_text())
    best = reproduce.recompute(reproduce.published_rows())
    for name, by_log in reproduce.at_best(reproduce.result_rows(), best).items():
        out = {log: {**base[log], "detected": [float(x) for x in row["detected"]],
                     "seconds": float(row["Duration (Seconds)"] or 0)} for log, row in by_log.items()}
        (out_dir() / "cdrift" / f"published_{name.replace(' ', '_')}.json").write_text(json.dumps(out, sort_keys=True))
    return out_dir() / "cdrift"


def _score(rows: dict, keep=None) -> dict:
    runs = [framework.Run(name, tuple(r["actual"]), tuple(r["detected"]), r["cases"])
            for name, r in sorted(rows.items()) if keep is None or keep(r)]
    return framework.score(runs).as_dict()


def score_all() -> dict:
    """Per set e rilevatore: tutte le misure, sul set intero, senza rumore e per gruppo (l'assegnazione di ogni
    log si calcola una volta: ``framework._assign`` la tiene)."""
    out: dict = {}
    for set_dir in sorted(p for p in out_dir().iterdir() if p.is_dir()):
        for file in sorted(set_dir.glob("*.json")):
            rows = json.loads(file.read_text())
            out.setdefault(set_dir.name, {})[file.stem] = {
                "logs": len(rows), "all": _score(rows), "noiseless": _score(rows, lambda r: not r["noisy"]),
                "seconds_per_log": round(sum(r["seconds"] for r in rows.values()) / max(1, len(rows)), 3),
                "groups": {g: _score(rows, functools.partial(lambda r, g: r["group"] == g, g=g))
                           for g in sorted({r["group"] for r in rows.values()})}}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    d = sub.add_parser("detect")
    d.add_argument("set", choices=sets.SETS)
    d.add_argument("detector", choices=DELIR + detectors.REFERENCES)
    d.add_argument("--workers", type=int, default=4)
    d.add_argument("--fresh", action="store_true")
    sub.add_parser("published")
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
