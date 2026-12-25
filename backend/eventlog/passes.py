"""Un giro intero che si ripete, anche quando dentro il giro piu' cose vanno avanti insieme.

L'Inductive Miner riconosce un ciclo da dove finisce e ricomincia. Se il giro contiene rami paralleli puo' finire e
ricominciare con qualunque passo, e il ciclo non si vede: ogni ramo sembra ripetersi per conto suo. Qui il giro si
riconosce dai casi che lo fanno una volta sola: i passi che ci stanno insieme. Un caso piu' lungo e' una fila di giri.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from backend.eventlog.discovery import Trace

#: Quota delle ripetizioni che devono sparire dividendo i casi in giri: rami che si ripetono da soli ne lasciano.
_EXPLAINED = 0.5
#: Un giro visto una volta sola puo' essere un errore di registrazione.
_SEEN = 2
#: Con meno casi di cosi', fra quelli che si ripetono, non si decide.
_ENOUGH = 5


def passes(log: Counter[Trace]) -> tuple[Counter[Trace], Counter[Trace]] | None:
    """I giri dei casi e cio' che si fa fra un giro e l'altro; ``None`` se i casi non sono file di giri interi."""
    once: Counter[frozenset[str]] = Counter()
    again = repeats = 0
    for trace, times in log.items():
        if extra := _repeats(trace):
            again += times
            repeats += times * extra
        else:
            once[frozenset(trace)] += times
    whole = {steps for steps, times in once.items() if times >= _SEEN and len(steps) > 1}
    if again < _ENOUGH or not whole:
        return None
    inside = frozenset(step for lap in whole for step in lap)
    laps: Counter[Trace] = Counter()
    between: Counter[Trace] = Counter()
    left = 0
    for trace, times in log.items():
        cut = _cut(trace, whole, inside) if _repeats(trace) else None
        if cut is None:
            laps[trace] += times
            left += times * _repeats(trace)
            continue
        for lap in cut[0]:
            laps[lap] += times
            left += times * _repeats(lap)
        for gap in cut[1]:
            between[gap] += times
    return (laps, between) if left <= (1 - _EXPLAINED) * repeats else None


def _repeats(trace: Trace) -> int:
    return len(trace) - len(set(trace))


@dataclass(frozen=True, slots=True)
class _Done:
    """Fin qui il caso e' una fila di giri interi: quanti, e dove comincia e finisce cio' che viene prima dell'ultimo."""

    laps: int
    begin: int = 0
    before: int = 0


def _cut(trace: Trace, whole: set[frozenset[str]], inside: frozenset[str]) -> tuple[list[Trace], list[Trace]] | None:
    """Il caso diviso nel maggior numero di giri interi; ``None`` se e' un giro solo o non si divide."""
    largest = max(map(len, whole))
    done: dict[int, _Done] = {0: _Done(0)}
    for begin, step in enumerate(trace):
        before = _nearest(trace, begin, done, inside)
        if step not in inside or before is None:
            continue
        laps = done[before].laps + 1
        seen: set[str] = set()
        for end, step in enumerate(trace[begin:], begin + 1):
            seen.add(step)
            if step not in inside or len(seen) > largest:
                break
            if seen in whole and (end not in done or done[end].laps < laps):
                done[end] = _Done(laps, begin, before)
    at = len(trace)
    if at not in done or done[at].laps < 2:
        return None
    laps_done, gaps = [], []
    while at:
        last = done[at]
        laps_done.append(trace[last.begin:at])
        if last.before:
            gaps.append(trace[last.before:last.begin])
        at = last.before
    return laps_done, gaps


def _nearest(trace: Trace, begin: int, done: dict[int, _Done], inside: frozenset[str]) -> int | None:
    """Dove finisce il giro prima di ``begin``: in mezzo possono esserci solo passi che nessun giro contiene."""
    for at in range(begin, 0, -1):
        if at in done:
            return at
        if trace[at - 1] in inside:
            return None
    return 0 if begin == 0 else None
