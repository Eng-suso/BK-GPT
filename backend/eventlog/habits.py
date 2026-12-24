"""Le abitudini di un log: cio' che i casi fanno sempre, e che un disegno non sa dire.

Un disegno BPMN dice che cosa puo' seguire che cosa, non che «chi e' passato da qui poi passa
sempre di la'», quando i due punti sono lontani. Queste regole fra due passi si leggono dai
casi: se una vale quasi sempre nel log da cui viene il disegno, un caso nuovo che la rompe e'
insolito anche quando segue il disegno. Le relazioni sono quelle del Log Skeleton (Verbeek,
Medeiros de Carvalho, 2018).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Trace = tuple[str, ...]

#: Quota di casi che puo' rompere un'abitudine senza che smetta di esserlo: gli errori di registrazione.
EXCEPTIONS = 0.003
#: Casi che servono per dire che e' un'abitudine e non una coincidenza.
MIN_CASES = 15
#: Le sequenze piu' frequenti bastano a impararle.
_MAX_VARIANTS = 20_000


@dataclass(frozen=True)
class Habits:
    steps: tuple[str, ...]
    #: Per ogni relazione di ``_broken``, primo passo e secondo passo: vero se e' un'abitudine.
    kept: NDArray[np.bool_]

    def broken_by(self, case: Trace) -> int:
        """Quanti passi del caso rompono almeno un'abitudine."""
        broken, _ = _broken(case, {step: at for at, step in enumerate(self.steps)})
        return int((broken & self.kept).any(axis=(0, 2)).sum())


def learn(variants: Counter[Trace], *, exceptions: float = EXCEPTIONS) -> Habits:
    """Le abitudini dei casi, con al piu' ``exceptions`` casi contrari."""
    steps = tuple(sorted({step for trace in variants for step in trace}))
    known = {step: at for at, step in enumerate(steps)}
    against = np.zeros((6, len(steps), len(steps)))
    having = np.zeros(len(steps))
    cases = 0
    for trace, times in variants.most_common(_MAX_VARIANTS):
        broken, present = _broken(trace, known)
        against += times * broken
        having += times * present
        cases += times
    first, other = having[:, None], having[None, :]
    fewer = np.broadcast_to(np.minimum(first, other), against[0].shape)
    more = np.broadcast_to(np.maximum(first, other), against[0].shape)
    whole = np.broadcast_to(first, against[0].shape)
    # In quanti casi la regola poteva essere smentita.
    chances = np.stack([whole, whole, fewer, whole, more, fewer])
    kept = (against <= exceptions * chances) & (chances >= MIN_CASES)
    # Due passi rari possono non essersi mai incontrati per caso.
    kept[[2, 5]] &= first * other / max(cases, 1) >= MIN_CASES / 2
    kept[5] &= ~kept[2]
    kept[:, range(len(steps)), range(len(steps))] = False
    return Habits(steps, kept)


def _broken(trace: Trace, known: dict[str, int]) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """Per ogni coppia di passi quali relazioni il caso smentisce, e quali passi ci sono."""
    size = len(known)
    times: NDArray[np.int64] = np.zeros(size, np.int64)
    begins, ends = np.full(size, len(trace)), np.full(size, -1)
    for at, step in enumerate(trace):
        if (index := known.get(step)) is not None:
            times[index] += 1
            begins[index] = min(begins[index], at)
            ends[index] = at
    present = times > 0
    one, other = present[:, None], present[None, :]
    return np.stack([
        one & ~(ends[None, :] > ends[:, None]),  # dopo il primo c'e' sempre l'altro
        one & ~(begins[None, :] < begins[:, None]),  # prima del primo c'e' sempre l'altro
        one & other,  # mai insieme
        one & ~other,  # se c'e' il primo c'e' l'altro
        times[:, None] != times[None, :],  # lo stesso numero di volte
        one & other & (ends[None, :] > begins[:, None]),  # l'altro mai dopo il primo
    ]), present
