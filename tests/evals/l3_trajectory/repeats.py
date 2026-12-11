"""Il banco ripetuto: quanto del risultato e' agente e quanto e' caso.

Diciotto compiti girati una volta sola non distinguono un miglioramento dal
rumore: lo stesso agente, sullo stesso compito, passa a un giro e cade al
successivo. Con `DELIR_BENCH_REPEATS=N` ogni compito gira N volte; qui si legge
la serie: la media del successo per giro, il suo intervallo al 95% (t di
Student sui giri, che sono indipendenti fra loro), il tasso di passaggio di
ogni compito e i compiti instabili, quelli che a volte passano e a volte no.

Una meta come "successo >= 80%" si dichiara raggiunta sul limite basso
dell'intervallo, non sulla media di un giro fortunato.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from statistics import mean, stdev
from typing import Any

# Quantili t di Student a due code al 95%, per gradi di liberta' (giri - 1).
# Oltre la tabella vale l'approssimazione normale.
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228}
_Z95 = 1.96


def ci95(values: Sequence[float]) -> tuple[float, float] | None:
    """L'intervallo al 95% della media, o `None` con un giro solo (non c'e' varianza da stimare)."""
    if len(values) < 2:
        return None
    center = mean(values)
    half = _T95.get(len(values) - 1, _Z95) * stdev(values) / math.sqrt(len(values))
    return (max(0.0, center - half), min(1.0, center + half))


def summarize_repeats(rounds: Sequence[Sequence[Any]]) -> dict[str, Any]:
    """La serie dei giri: successo per giro, intervallo, compiti instabili.

    Args:
        rounds: I `TaskScore` di ogni giro, gli stessi compiti in ogni giro.

    Returns:
        Il riassunto da aggiungere al rapporto del banco.
    """
    per_round = [sum(score.passed for score in scores) / len(scores) for scores in rounds if scores]
    rates: dict[str, list[bool]] = {}
    for scores in rounds:
        for score in scores:
            rates.setdefault(score.run.task_id, []).append(score.passed)
    pass_rate = {key: round(sum(passes) / len(passes), 4) for key, passes in rates.items()}
    interval = ci95(per_round)
    return {
        "repeats": len(per_round),
        "task_success_per_round": [round(value, 4) for value in per_round],
        "task_success_mean": round(mean(per_round), 4) if per_round else 0.0,
        "task_success_ci95": [round(bound, 4) for bound in interval] if interval else None,
        "task_pass_rate": pass_rate,
        "unstable_tasks": sorted(key for key, rate in pass_rate.items() if 0 < rate < 1),
    }
