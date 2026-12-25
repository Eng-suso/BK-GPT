"""Le pratiche interrotte: casi che nel file si fermano prima della fine, spesso perche' ancora aperti.

Un disegno che li prende per buoni permette di finire ovunque. Si riconoscono da dove si fermano: in molti passi
diversi dopo i quali, di solito, si va avanti. Una chiusura rara ma vera (un rifiuto, un annullamento) sta invece
in uno o due passi, e resta.
"""

from __future__ import annotations

from collections import Counter

from backend.eventlog.discovery import Trace

#: Un passo su cui finisce meno di questa quota delle sue volte non e' una fine.
_RARELY_LAST = 0.05
#: Interruzioni in almeno tanti passi diversi e in questa quota dei casi: altrimenti sono errori o chiusure rare.
_SCATTERED, _SHARE = 5, 0.03
#: Se resterebbero meno casi di cosi', il processo finisce davvero in molti punti.
_LEFT = 0.1


def finished(log: Counter[Trace]) -> Counter[Trace]:
    """I casi arrivati in fondo; tutti, se il log non ha pratiche interrotte."""
    last: Counter[str] = Counter()
    done: Counter[str] = Counter()
    for trace, times in log.items():
        if trace:
            last[trace[-1]] += times
        for step in trace:
            done[step] += times
    halfway = {step for step, times in last.items() if times < _RARELY_LAST * done[step]}
    if len(halfway) < _SCATTERED or sum(last[step] for step in halfway) < _SHARE * log.total():
        return log
    whole = Counter({trace: times for trace, times in log.items() if trace and trace[-1] not in halfway})
    return whole if whole.total() >= _LEFT * log.total() else log
