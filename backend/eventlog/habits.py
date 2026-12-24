"""Le abitudini di un log: cio' che i casi fanno di solito, e che un disegno non sa dire.

Un disegno BPMN dice che cosa puo' seguire che cosa. Non dice quanto e' raro un passaggio, ne'
che «chi e' passato da qui poi passa sempre di la'» quando i due punti sono lontani. Le due cose
si leggono dal log da cui viene il disegno:

- le regole fra due passi che valgono quasi sempre, le relazioni del Log Skeleton (Verbeek,
  Medeiros de Carvalho, 2018);
- quanto sorprende ogni passo dopo i quattro che lo precedono, con la stima di Witten e Bell;
- le condizioni che legano piu' di due passi (``combinations``).

Quante eccezioni ammette un'abitudine, e da quanta sorpresa un caso e' insolito, lo decide il
log: valgono i limiti che distinguono meglio i casi veri tenuti da parte dagli stessi alterati.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from math import inf, log2

import numpy as np
from numpy.typing import NDArray

from backend.eventlog.combinations import Combinations
from backend.eventlog.trial import Trial, held_out, worth
from backend.eventlog.unfinished import finished

Trace = tuple[str, ...]

#: Quote provate di casi che possono rompere un'abitudine: gli errori di registrazione. ``None``: nessuna regola.
_EXCEPTIONS = (0.003, 0.0, 0.01, 0.03, None)
#: Sorprese provate, in bit: a 10 un passo e' successo circa una volta su mille in quel punto.
_LIMITS = (inf, 14.0, 12.5, 11.0, 10.0, 9.3, 8.7, 7.9, 7.2, 6.5, 5.8, 5.0, 4.3, 3.6)
#: Prove che bastano a dire che una combinazione non capita mai (``Combinations.against``).
_PROOFS = (60.0, 40.0, 30.0, 24.0)
#: Casi che servono per dire che e' un'abitudine e non una coincidenza.
_MIN_CASES = 15
#: Casi tenuti da parte che servono per scegliere i limiti.
_MIN_COMPARED = 5
#: Le sequenze piu' frequenti bastano a impararle.
_MAX_VARIANTS = 20_000
#: Le regole crescono con il quadrato dei passi: oltre, valgono fra i piu' frequenti.
_MAX_STEPS = 100
_CONTEXT = 4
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
    #: Le combinazioni che non capitano mai, se servono, e quanta prova basta.
    combinations: Combinations | None = None
    proof: float = inf

    def rarity(self, case: Trace) -> float:
        """Quanto il caso e' lontano dalle abitudini, in media per passo: la sorpresa e le regole rotte.

        In media, perche' altrimenti un caso normale ma lungo sembrerebbe piu' raro di uno breve e sbagliato.
        """
        surprises = self._surprises(case)
        return (sum(surprises) + self._rules_broken(case)) / len(surprises)

    def unusual(self, case: Trace) -> bool:
        if self._rules_broken(case) > 0 or max(self._surprises(case)) > self.limit:
            return True
        return self.combinations is not None and self.combinations.against(case) > self.proof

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


def learn(variants: Counter[Trace], *, follows: Callable[[Trace], bool] | None = None) -> Habits:
    """Le abitudini dei casi, con i limiti scelti sul log stesso. Lo stesso log da' sempre le stesse.

    ``follows`` dice se un caso segue il disegno: le abitudini servono dove il disegno non basta, e i
    limiti si scelgono sui casi che ammette. Senza, su tutti. Le pratiche interrotte non insegnano niente.
    """
    cases = finished(variants)
    trial = held_out(cases)
    if trial is None or len(trial.real) < _MIN_COMPARED:
        return _learned(cases, (_EXCEPTIONS[0],), inf)[0]
    accepted = follows or (lambda case: True)
    exceptions, limit = _limits(trial, accepted)
    habits = _learned(cases, (exceptions,), limit)[0]
    # Le combinazioni costano di piu' da imparare: si aggiungono solo se servono oltre a tutto il resto.
    proof = _proof(trial, lambda case: accepted(case) and not habits.unusual(case))
    return habits if proof is None else replace(habits, combinations=Combinations.of(cases), proof=proof)


def _proof(trial: Trial, accepts: Callable[[Trace], bool]) -> float | None:
    """Quanta prova chiedere a una combinazione; ``None`` se non aiutano a distinguere i casi veri dagli alterati."""
    combinations = Combinations.of(trial.used)
    against = [
        (len(cases), np.array([combinations.against(case) for case in cases if accepts(case)]))
        for cases in (trial.real, trial.altered)
    ]
    best, chosen = worth(*(len(found) / size for size, found in against)), None
    for proof in _PROOFS:
        value = worth(*(int((found <= proof).sum()) / size for size, found in against))
        if value > best:
            best, chosen = value, proof
    return chosen


def _limits(trial: Trial, follows: Callable[[Trace], bool]) -> tuple[float | None, float]:
    best = 0.0
    chosen: tuple[float | None, float] = (_EXCEPTIONS[0], inf)
    # La sorpresa non dipende dalle eccezioni: si calcola una volta.
    tried = _learned(trial.used, _EXCEPTIONS, inf)
    groups = [(len(cases), [case for case in cases if follows(case)]) for cases in (trial.real, trial.altered)]
    peaks = [np.array([max(tried[0]._surprises(case)) for case in admitted]) for _, admitted in groups]
    for exceptions, habits in zip(_EXCEPTIONS, tried, strict=True):
        broken = [np.array([habits._rules_broken(case) > 0 for case in admitted], bool) for _, admitted in groups]
        for limit in _LIMITS:
            usual = (int((~(b | (p > limit))).sum()) / size for b, p, (size, _) in zip(broken, peaks, groups, strict=True))
            if (value := worth(*usual)) > best:
                best, chosen = value, (exceptions, limit)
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
