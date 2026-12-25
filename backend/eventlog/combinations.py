"""Combinazioni che non capitano mai: «senza la perizia, la firma non viene mai dopo il sollecito».

Una regola fra due passi (``habits``) non vede le condizioni che ne legano tre o quattro. Qui ogni caso e' un insieme
di fatti - un passo c'e', manca, si ripete, viene prima di un altro - e due fatti che dovrebbero capitare insieme
decine di volte, e non lo fanno, sono una regola. La prova e' il rapporto di verosimiglianza fra le volte attese,
se i due fatti non c'entrassero l'uno con l'altro, e quelle viste.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

type Trace = tuple[str, ...]
#: ("c'e'" | "manca" | "ripetuto" | "prima", passo, secondo passo o vuoto).
type _Fact = tuple[str, str, str]

#: I fatti di meno casi non bastano a dire niente; oltre ``_MAX_FACTS`` si tengono i piu' vari.
_MIN_CASES, _MAX_FACTS = 15, 2_500
#: Una combinazione vista piu' di questa quota delle volte attese e' rara, non impossibile.
_NEVER = 0.02


@dataclass(frozen=True)
class Combinations:
    steps: tuple[str, ...]
    known: Mapping[_Fact, int]
    #: Quanto e' provato che due fatti non vanno insieme; zero se ci vanno.
    proof: NDArray[np.float32]

    @classmethod
    def of(cls, log: Counter[Trace]) -> Combinations:
        steps = tuple(sorted({step for trace in log for step in trace}))
        facts = [(_facts(trace, steps), times) for trace, times in log.items()]
        seen: Counter[_Fact] = Counter()
        for found, times in facts:
            seen.update(dict.fromkeys(found, times))
        cases = log.total()
        varied = sorted((-min(times, cases - times), fact) for fact, times in seen.items() if _MIN_CASES <= times < cases)
        known = {fact: at for at, (_, fact) in enumerate(varied[:_MAX_FACTS])}
        having: NDArray[np.float32] = np.zeros((len(facts), len(known)), np.float32)
        for row, (found, _) in enumerate(facts):
            having[row, [known[fact] for fact in found if fact in known]] = 1
        weights = np.array([times for _, times in facts], np.float32)
        one = having.T @ weights
        expected = np.outer(one, one) / max(cases, 1)
        both = having.T @ (having * weights[:, None])
        proof = expected - both + both * np.log(np.maximum(both, 1) / np.maximum(expected, 1e-9))
        return cls(steps, known, np.where(both < _NEVER * expected, proof, 0).astype(np.float32))

    def against(self, case: Trace) -> float:
        """La prova piu' forte che il caso mette insieme due fatti che non vanno insieme."""
        here = [self.known[fact] for fact in _facts(case, self.steps) if fact in self.known]
        return float(self.proof[np.ix_(here, here)].max()) if here else 0.0


def _facts(trace: Trace, steps: tuple[str, ...]) -> list[_Fact]:
    first: dict[str, int] = {}
    last: dict[str, int] = {}
    for at, step in enumerate(trace):
        first.setdefault(step, at)
        last[step] = at
    times = Counter(trace)
    return [
        *(("c'e'", step, "") if step in first else ("manca", step, "") for step in steps),
        *(("ripetuto", step, "") for step, count in times.items() if count > 1),
        *(("prima", one, other) for one in first for other in first if last[one] < first[other]),
    ]
