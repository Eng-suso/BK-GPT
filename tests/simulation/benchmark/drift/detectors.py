"""I rilevatori pubblicati, chiamati dal framework all'impostazione migliore della tabella (``reproduce.py`` A).

Ognuno prende un ``EventLog`` di pm4py e da' gli indici di caso dei cambi. Le impostazioni sono quelle che la
tabella pubblicata sceglie (migliore F1 sui log senza rumore): si fissano qui e non si ritoccano sugli altri set.
"""

from __future__ import annotations

from collections.abc import Callable

from tests.simulation.benchmark.drift import framework


def _approaches():
    framework.evaluation()  # mette la cache nel path
    from cdrift.approaches import bose, earthmover, lcdd, martjushev  # noqa: PLC0415
    from cdrift.approaches import process_graph_metrics as pgm  # noqa: PLC0415
    from cdrift.approaches.zheng import applyMultipleEps  # noqa: PLC0415

    return bose, earthmover, lcdd, martjushev, pgm, applyMultipleEps


def rinv(log) -> list[float]:
    *_, apply_eps = _approaches()
    return list(apply_eps(log, mrid=400, epsList=[160.0], show_progress_bar=False)[160.0])


def pgm(log) -> list[int]:
    _, _, _, _, module, _ = _approaches()
    return list(module.detectChange(log, 300, 700, pvalue=0.1, show_progress_bar=False))


def lcdd(log) -> list[int]:
    _, _, module, *_ = _approaches()
    return list(module.calculate(log, 400, 400, 5))


def adwin_j(log) -> list[int]:
    _, _, _, module, *_ = _approaches()
    return list(module.detectChange_ADWIN_JMeasure_KS(log, 300, 400, 0.4, 50, return_pvalues=False,
                                                       show_progress_bar=False))


def emd(log) -> list[int]:
    _, module, *_ = _approaches()
    return list(module.detect_change(log, 300, 2, show_progress_bar=False))


def j_measure(log) -> list[int]:
    module, *_ = _approaches()
    pvalues = module.detectChange_JMeasure_KS_Step(log, 200, step_size=2, show_progress_bar=False)
    return list(module.visualInspection_Step(pvalues, 200, 2))


# nome della tabella -> (nome in algorithm_results.csv, rilevatore). ProDrift (Java) e Window Count restano fuori:
# il primo non e' nel framework, il secondo e' J-Measure con un'altra caratteristica.
BASELINES: dict[str, tuple[str, Callable]] = {
    "RINV": ("Zheng DBSCAN", rinv), "PGM": ("Process Graph Metrics", pgm), "LCDD": ("LCDD", lcdd),
    "ADWIN J": ("Martjushev ADWIN J", adwin_j), "EMD": ("Earth Mover's Distance", emd),
    "J-Measure": ("Bose J", j_measure),
}
FAST = ("RINV", "PGM", "LCDD", "ADWIN J")  # secondi per log; EMD e J-Measure minuti per log
