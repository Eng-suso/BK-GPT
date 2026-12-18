"""Il rilevatore di DeliR sotto misura: il cambio di regime di B3.3 (``discovery.change_point``).

Tutto come in ``discover(..., drift=True)``: blocchi paralleli trovati su tutti i casi, casi tradotti in passi, G-test
sulle scelte prima e dopo ogni taglio (p < 1e-6, almeno il 10% dei casi e 30 per parte, griglia di 40 tagli). Unica
differenza: i casi stanno nell'ordine del file invece che per inizio, perche' e' l'ordine in cui il framework conta
i cambi (nei log del benchmark coincidono quasi sempre).

Due rilevatori, fissati prima della misura (scheda DRIFT-01 in LOG.md):
- ``delir``: ``change_point`` com'e', al massimo un cambio per log;
- ``delir_seg``: lo stesso test applicato di nuovo a ciascuna parte finche' trova cambi (segmentazione binaria):
  stessi p, quota e griglia, calcolati sulla parte.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.simulation.benchmark.b3_3 import discovery  # noqa: E402
from tests.simulation.benchmark.log_distance import Event  # noqa: E402


def _cases_steps(traces):
    events = [[Event(f"{i:07d}", a, t, t) for a, t in trace] for i, trace in enumerate(traces) if trace]
    ordered = [discovery.ordered(evs) for evs in events]
    found = discovery.blocks(discovery.concurrency(ordered), len(ordered), discovery.THETA, discovery.ORDER,
                             discovery.SUPPORT)
    groups = [b.activities for b in found]
    keep = [i for i, trace in enumerate(traces) if trace]  # indice nel file di ogni caso non vuoto
    return [discovery.steps(t, groups) for t in ordered], keep


def delir(traces) -> list[int]:
    by_file, keep = _cases_steps(traces)
    cut = discovery.change_point(by_file)
    return [] if cut is None else [keep[cut]]


def delir_seg(traces) -> list[int]:
    by_file, keep = _cases_steps(traces)
    found: list[int] = []
    todo = [(0, len(by_file))]
    while todo:
        lo, hi = todo.pop()
        cut = discovery.change_point(by_file[lo:hi])
        if cut is None:
            continue
        found.append(lo + cut)
        todo += [(lo, lo + cut), (lo + cut, hi)]
    return sorted(keep[i] for i in found)


DETECTORS = {"delir": delir, "delir_seg": delir_seg}
