"""Il metro di DRIFT-01: ``cdrift-evaluation`` (Adams et al., VLDB 2023), eseguito dalla cache dei dataset.

Il repository non ha licenza (LIC-01): si importa dalla cache, non si copia. Da qui passano tutte le misure: i
veri positivi sono quelli dell'assegnazione del framework (un rilevamento per cambio, entro ``lag`` casi), il
ritardo e' la distanza fra rilevamento e cambio assegnati. Gira anche in Python 3.10 (il venv del framework).
"""

from __future__ import annotations

import dataclasses
import functools
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from scripts import fetch_datasets

LAG = 200  # tolleranza dichiarata, in casi: quella della tabella pubblicata (evaluation_measures200.csv)


def dataset_cache() -> Path:
    return fetch_datasets.cache_dir()


def dataset(entry_id: str) -> Path:
    """La cartella di un dataset del manifest nella cache."""
    return fetch_datasets.dataset_path(fetch_datasets.load_manifest()[entry_id])


def framework_dir() -> Path:
    path = dataset("cdrift-evaluation")
    if not (path / "cdrift" / "evaluation.py").exists():
        raise FileNotFoundError(f"{path}: scaricare con scripts/fetch_datasets.py fetch cdrift-evaluation")
    return path


def evaluation():
    """Il modulo ``cdrift.evaluation`` della cache."""
    root = str(framework_dir())
    if root not in sys.path:
        sys.path.insert(0, root)
    from cdrift import evaluation as module  # noqa: PLC0415 - solo dalla cache

    return module


@dataclass(frozen=True)
class Run:
    """Un rilevatore su un log: i cambi veri, quelli trovati (indici di caso) e quanti casi ha il log."""

    log: str
    actual: tuple[int, ...]
    detected: tuple[float, ...]  # RINV da' posizioni frazionarie
    cases: int


@dataclass(frozen=True)
class Score:
    precision: float
    recall: float
    f1: float
    mean_lag: float  # casi, sui veri positivi
    false_alarms_per_1000: float  # falsi positivi ogni 1.000 casi analizzati
    true_positives: int
    detected: int
    actual: int

    def as_dict(self) -> dict:
        return {k: round(v, 6) if isinstance(v, float) else v for k, v in dataclasses.asdict(self).items()}


@functools.lru_cache(maxsize=None)
def _assign(detected: tuple[float, ...], actual: tuple[int, ...], lag: int) -> tuple[tuple[float, int], ...]:
    """L'assegnazione del framework (un LP di CBC, ~14 ms): una volta per coppia, i doppioni sono molti."""
    if not detected or not actual:
        return ()
    return tuple(evaluation().assign_changepoints(list(detected), list(actual), lag))


def score(runs: Iterable[Run], lag: int = LAG) -> Score:
    """Precisione, richiamo e F1 sommando veri positivi e rilevamenti su tutti i log (come la tabella pubblicata).

    I veri positivi sono le coppie assegnate; gli altri rilevamenti sono falsi positivi, anche quelli vicini a un
    cambio gia' preso (``getTP_FP`` del framework con ``count_duplicate_detections``)."""
    tps = detected = actual = cases = 0
    lags: list[float] = []
    for run in runs:
        pairs = _assign(run.detected, run.actual, lag)
        tps += len(pairs)
        detected, actual, cases = detected + len(run.detected), actual + len(run.actual), cases + run.cases
        lags += [abs(d - a) for d, a in pairs]
    fps = detected - tps
    precision = tps / detected if detected else float("nan")
    recall = tps / actual if actual else float("nan")
    f1 = 2 * tps / (detected + actual) if tps else 0.0  # = 2PR/(P+R); 0 anche senza rilevamenti
    return Score(precision, recall, f1, sum(lags) / len(lags) if lags else float("nan"),
                 1000 * fps / cases if cases else float("nan"), tps, detected, actual)
