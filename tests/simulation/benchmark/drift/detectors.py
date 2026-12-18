"""I rilevatori pubblicati, chiamati dal framework all'impostazione migliore della tabella (``reproduce.py`` A).

Ognuno prende un ``EventLog`` di pm4py e da' gli indici di caso dei cambi. Le impostazioni sono quelle che la
tabella pubblicata sceglie (migliore F1 sui log senza rumore): si fissano qui e non si ritoccano sugli altri set.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from pathlib import Path

from tests.simulation.benchmark.drift import framework


def _approach(name: str):
    framework.evaluation()  # mette la cache nel path
    return importlib.import_module(f"cdrift.approaches.{name}")


def rinv(log) -> list[float]:
    return list(_approach("zheng").applyMultipleEps(log, mrid=400, epsList=[160.0], show_progress_bar=False)[160.0])


def pgm(log) -> list[int]:
    return list(_approach("process_graph_metrics").detectChange(log, 300, 700, pvalue=0.1, show_progress_bar=False))


def lcdd(log) -> list[int]:
    return list(_approach("lcdd").calculate(log, 400, 400, 5))


def adwin_j(log) -> list[int]:
    return list(_approach("martjushev").detectChange_ADWIN_JMeasure_KS(log, 300, 400, 0.4, 50, return_pvalues=False,
                                                                        show_progress_bar=False))


def emd(log) -> list[int]:
    return list(_approach("earthmover").detect_change(log, 300, 2, show_progress_bar=False))


def j_measure(log) -> list[int]:
    bose = _approach("bose")
    return list(bose.visualInspection_Step(bose.detectChange_JMeasure_KS_Step(log, 200, step_size=2,
                                                                                show_progress_bar=False), 200, 2))


# nome della tabella -> (nome in algorithm_results.csv, rilevatore). ProDrift (Java) e Window Count restano fuori:
# il primo non e' nel framework, il secondo e' J-Measure con un'altra caratteristica.
BASELINES: dict[str, tuple[str, Callable]] = {
    "RINV": ("Zheng DBSCAN", rinv), "PGM": ("Process Graph Metrics", pgm), "LCDD": ("LCDD", lcdd),
    "ADWIN J": ("Martjushev ADWIN J", adwin_j), "EMD": ("Earth Mover's Distance", emd),
    "J-Measure": ("Bose J", j_measure),
}
REFERENCES = ("RINV", "PGM", "LCDD")  # sugli altri set: secondi per log (EMD e J-Measure minuti, ADWIN J ~1)


def run(name: str, path: Path) -> tuple[list[float], int]:
    """Il rilevatore ``name`` sul log XES: i cambi trovati e quanti casi ha il log."""
    framework.evaluation()
    from cdrift.utils.helpers import importLog  # noqa: PLC0415 - solo dalla cache

    log = importLog(str(path), verbose=False)
    return [float(x) for x in BASELINES[name][1](log)], len(log)
