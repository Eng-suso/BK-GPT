"""Le abitudini di un log: cio' che i casi fanno di solito, e che un disegno non sa dire.

Un disegno BPMN dice che cosa puo' seguire che cosa. Non dice quanto e' raro un passaggio, ne'
che «chi e' passato da qui poi passa sempre di la'» quando i due punti sono lontani. Le due cose
si leggono dal log da cui viene il disegno:

- le regole fra due passi che valgono quasi sempre, le relazioni del Log Skeleton (Verbeek,
  Medeiros de Carvalho, 2018);
- quanto sorprende ogni passo dopo i tre che lo precedono, con la stima di Witten e Bell.

Quante eccezioni ammette un'abitudine, e da quanta sorpresa un caso e' insolito, lo decide il
log: valgono i limiti che distinguono meglio i casi veri tenuti da parte dagli stessi alterati.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from math import inf, log2

import numpy as np
from numpy.typing import NDArray

from backend.eventlog.trial import held_out

Trace = tuple[str, ...]

#: Quote provate di casi che possono rompere un'abitudine: gli errori di registrazione. ``None``: nessuna regola.
_EXCEPTIONS = (0.003, 0.0, 0.01, 0.03, None)
#: Sorprese provate, in bit: a 10 un passo e' successo circa una volta su mille in quel punto.
_LIMITS = (inf, 10.0, 8.7, 7.9, 7.2, 6.5, 5.8, 5.0, 4.3, 3.6)
#: Un falso allarme pesa come quattro casi alterati non visti.
_FALSE_ALARM = 4
#: Casi che servono per dire che e' un'abitudine e non una coincidenza.
_MIN_CASES = 15
#: Le sequenze piu' frequenti bastano a impararle.
_MAX_VARIANTS = 20_000
#: Le regole crescono con il quadrato dei passi: oltre, valgono fra i piu' frequenti.
_MAX_STEPS = 100
_CONTEXT = 3
_BEGIN, _END = "", "\0"


@dataclass(frozen=True)
class Habits:
    #: Il posto in ``rules`` di ogni passo che ha regole.
    known: Mapping[str, int]
    #: Per ogni relazione di ``_broken``, primo passo e secondo passo: vero se e' un'abitudine.
    rules: NDArray[np.bool_]
    #: Che cosa segue ogni sequenza di al piu' ``_CONTEXT`` passi.
    after: Mapping[Trace, Counter[str]]
    #: La sorpresa piu' alta di un passo in un caso normale.
    limit: float = inf

    def rarity(self, case: Trace) -> float:
        """Quanto il caso e' lontano dalle abitudini: la sorpresa di ogni passo e le regole rotte."""
        return sum(self._surprises(case)) + self._rules_broken(case)

    def unusual(self, case: Trace) -> bool:
        return self._rules_broken(case) > 0 or max(self._surprises(case)) > self.limit

    def _rules_broken(self, case: Trace) -> int:
        """Quanti passi del caso rompono almeno una regola."""
        broken, _ = _broken(case, self.known)
        return int((broken & self.rules).any(axis=(0, 2)).sum())

    def _surprises(self, case: Trace) -> list[float]:
        found = []
        path = (_BEGIN, *case, _END)
        for at in range(1, len(path)):
            chance = 1 / max(len(self.after.get((), ())), 1)
            for length in range(min(at, _CONTEXT) + 1):
                if seen := self.after.get(path[at - length:at]):
                    chance = (seen[path[at]] + len(seen) * chance) / (seen.total() + len(seen))
            found.append(-log2(chance))
        return found


def learn(variants: Counter[Trace]) -> Habits:
    """Le abitudini dei casi, con i limiti scelti sul log stesso. Lo stesso log da' sempre le stesse."""
    exceptions, limit = _limits(variants)
    return _learned(variants, (exceptions,), limit)[0]


def _limits(variants: Counter[Trace]) -> tuple[float | None, float]:
    used, pairs = held_out(variants)
    best = 0.0
    chosen: tuple[float | None, float] = (_EXCEPTIONS[0], inf)
    if not pairs:
        return chosen
    # La sorpresa non dipende dalle eccezioni: si calcola una volta.
    tried = _learned(used, _EXCEPTIONS, inf)
    peaks = np.array([[max(tried[0]._surprises(case)) for case in pair] for pair in pairs])
    for exceptions, habits in zip(_EXCEPTIONS, tried, strict=True):
        broken = np.array([[habits._rules_broken(case) > 0 for case in pair] for pair in pairs])
        for limit in _LIMITS:
            unusual = broken | (peaks > limit)
            worth = (1 - unusual[:, 0].mean()) ** _FALSE_ALARM * unusual[:, 1].mean()
            if worth > best:
                best, chosen = worth, (exceptions, limit)
    return chosen


def _learned(variants: Counter[Trace], exceptions: tuple[float | None, ...], limit: float) -> list[Habits]:
    """Le abitudini per ognuna delle quote di eccezioni."""
    done: Counter[str] = Counter()
    for trace, times in variants.items():
        for step in set(trace):
            done[step] += times
    frequent = sorted(done, key=lambda step: (-done[step], step))[:_MAX_STEPS]
    known = {step: at for at, step in enumerate(frequent)}
    against = np.zeros((6, len(known), len(known)))
    having = np.zeros(len(known))
    after: defaultdict[Trace, Counter[str]] = defaultdict(Counter)
    cases = 0
    for trace, times in variants.most_common(_MAX_VARIANTS):
        broken, present = _broken(trace, known)
        against += times * broken
        having += times * present
        cases += times
        path = (_BEGIN, *trace, _END)
        for at in range(1, len(path)):
            for length in range(min(at, _CONTEXT) + 1):
                after[path[at - length:at]][path[at]] += times
    first, other = having[:, None], having[None, :]
    fewer = np.broadcast_to(np.minimum(first, other), against[0].shape)
    more = np.broadcast_to(np.maximum(first, other), against[0].shape)
    whole = np.broadcast_to(first, against[0].shape)
    # In quanti casi la regola poteva essere smentita.
    chances = np.stack([whole, whole, fewer, whole, more, fewer])
    proven = chances >= _MIN_CASES
    # Due passi rari possono non essersi mai incontrati per caso.
    proven[[2, 5]] &= first * other / max(cases, 1) >= _MIN_CASES / 2
    proven[:, range(len(known)), range(len(known))] = False
    return [
        Habits(known, proven & (against <= share * chances) if share is not None else np.zeros_like(proven), after, limit)
        for share in exceptions
    ]


def _broken(trace: Trace, known: Mapping[str, int]) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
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
