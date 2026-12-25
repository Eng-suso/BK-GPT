"""Le abitudini di un log: cio' che i casi fanno di solito, e che un disegno non sa dire.

Un disegno BPMN dice che cosa puo' seguire che cosa. Non dice quanto e' raro un passaggio, ne'
che «chi e' passato da qui poi passa sempre di la'» quando i due punti sono lontani. Le due cose
si leggono dal log da cui viene il disegno:

- le regole fra due passi che valgono quasi sempre, le relazioni del Log Skeleton (Verbeek,
  Medeiros de Carvalho, 2018);
- quanto sorprende ogni passo dopo i quattro che lo precedono, con la stima di Witten e Bell;
- le condizioni che legano piu' di due passi (``combinations``).

Quando piu' rami vanno avanti insieme, i passi di uno si infilano fra quelli dell'altro e coprono cio' che
conta: quanto un caso e' raro si legge ramo per ramo (``_Branch``).

Quante eccezioni ammette un'abitudine, e da quanta sorpresa un caso e' insolito, lo decide il
log: valgono i limiti che distinguono meglio i casi veri tenuti da parte dagli stessi alterati.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace
from itertools import permutations
from math import inf, log2

import numpy as np
from numpy.typing import NDArray

from backend.eventlog.combinations import Combinations
from backend.eventlog.discovery import Block
from backend.eventlog.paths import Paths
from backend.eventlog.trial import Trial, held_out, worth
from backend.eventlog.unfinished import finished

Trace = tuple[str, ...]

#: Quote provate di casi che possono rompere un'abitudine: gli errori di registrazione. ``None``: nessuna regola.
_EXCEPTIONS = (0.003, 0.0, 0.01, 0.03, None)
#: Sorprese provate, in bit: a 10 un passo e' successo circa una volta su mille in quel punto.
_LIMITS = (inf, 14.0, 12.5, 11.0, 10.0, 9.3, 8.7, 7.9, 7.2, 6.5, 5.8, 5.0, 4.3, 3.6)
#: Prove che bastano a dire che una combinazione non capita mai (``Combinations.against``).
_PROOFS = (60.0, 40.0, 30.0, 24.0)
#: Dove tanti casi veri sono rifiutati dal resto il log ha errori: per ognuno, quanti ammessi sono errori anche loro.
_MISTAKEN = 0.05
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
class _Branch:
    """Un ramo che nel disegno va avanti insieme ad altri: i suoi passi, e che cosa li segue senza quelli degli altri."""

    own: frozenset[str]
    #: I passi degli altri rami.
    others: frozenset[str]
    after: Mapping[Trace, Counter[str]]
    #: I passi dopo cui il ramo puo' cominciare o riprendere: li' anche non passarci dice qualcosa.
    opens: frozenset[str]

    @classmethod
    def learned(cls, own: frozenset[str], others: frozenset[str], variants: Counter[Trace]) -> _Branch:
        seen: Counter[Trace] = Counter()
        for trace, times in variants.most_common(_MAX_VARIANTS):
            seen[tuple(step for step in trace if step not in others)] += times
        after = _what_follows(seen)
        opens = frozenset(path[0] for path, then in after.items() if len(path) == 1 and not own.isdisjoint(then))
        return cls(own, others, after, opens)

    def surprises(self, case: Trace) -> Iterator[tuple[int, float]]:
        """La sorpresa dei passi che dicono qualcosa di questo ramo, con il loro posto nel caso; la fine e' l'ultimo."""
        places = [at for at, step in enumerate(case) if step not in self.others]
        path = (_BEGIN, *(case[at] for at in places), _END)
        for at, place in enumerate([*places, len(case)], start=1):
            if path[at] in self.own or path[at - 1] in self.own or path[at - 1] in self.opens:
                yield place, _surprise(self.after, path, at)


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
    #: I rami che vanno avanti insieme. Vuoto: il caso si legge tutto di fila.
    branches: tuple[_Branch, ...] = ()

    def rarity(self, case: Trace) -> float:
        """Quanto il caso e' lontano dalle abitudini, in media per passo: la sorpresa e le regole rotte.

        In media, perche' altrimenti un caso normale ma lungo sembrerebbe piu' raro di uno breve e sbagliato.
        """
        surprises = self._surprises(case)
        in_branches = [found for branch in self.branches for found in branch.surprises(case)]
        # Un passo che nessun ramo spiega vale per quello che lo precede nel caso.
        explained = {place for place, _ in in_branches}
        whole = sum(surprise for place, surprise in enumerate(surprises) if place not in explained)
        return (whole + sum(surprise for _, surprise in in_branches) + self._rules_broken(case)) / len(surprises)

    def unusual(self, case: Trace) -> bool:
        if self._rules_broken(case) > 0 or max(self._surprises(case)) > self.limit:
            return True
        return self.combinations is not None and self.combinations.against(case) > self.proof

    def _rules_broken(self, case: Trace) -> int:
        """Quanti passi del caso rompono almeno una regola."""
        broken, _ = _broken(case, self.known)
        return int((broken & self.rules).any(axis=(0, 2)).sum())

    def _surprises(self, case: Trace) -> list[float]:
        path = (_BEGIN, *case, _END)
        return [_surprise(self.after, path, at) for at in range(1, len(path))]


def _surprise(after: Mapping[Trace, Counter[str]], path: Trace, at: int) -> float:
    """Quanto e' raro, in bit, il passo in quel posto dopo quelli che lo precedono."""
    chance = 1 / max(len(after.get((), ())), 1)
    for length in range(min(at, _CONTEXT) + 1):
        if seen := after.get(path[at - length:at]):
            chance = (seen[path[at]] + len(seen) * chance) / (seen.total() + len(seen))
    return -log2(chance)


def learn(variants: Counter[Trace], *, drawing: Block | None = None) -> Habits:
    """Le abitudini dei casi, con i limiti scelti sul log stesso. Lo stesso log da' sempre le stesse.

    Le abitudini servono dove ``drawing`` non basta: i limiti si scelgono sui casi che ammette, e i suoi rami
    paralleli dicono quali passi vanno letti insieme. Senza, su tutti i casi e tutti i passi. Le pratiche interrotte non insegnano niente.
    """
    cases = finished(variants)
    trial = held_out(cases)
    if trial is None or len(trial.real) < _MIN_COMPARED:
        return _learned(cases, (_EXCEPTIONS[0],), inf)[0]
    accepted: Callable[[Trace], bool] = Paths(drawing).admits if drawing is not None else (lambda case: True)
    exceptions, limit = _limits(trial, accepted)
    habits = _learned(cases, (exceptions,), limit)[0]
    if drawing is not None:
        habits = replace(habits, branches=tuple(_Branch.learned(own, others, cases) for own, others in _side_by_side(drawing)))
    # Le combinazioni costano di piu' da imparare: si aggiungono solo se servono oltre a tutto il resto.
    proof = _proof(trial, lambda case: accepted(case) and not habits.unusual(case))
    if proof is None:
        return habits
    usual = Counter(dict(cases.most_common(_MAX_VARIANTS)))
    # La prova cresce con i casi: il limite scelto su una parte va riportato a tutti.
    return replace(habits, combinations=Combinations.of(usual), proof=proof * usual.total() / trial.used.total())


def _proof(trial: Trial, accepts: Callable[[Trace], bool]) -> float | None:
    """Quanta prova chiedere a una combinazione; ``None`` se rifiuterebbero casi veri senza niente in cambio.

    A pari valore si tengono: i casi alterati quasi mai violano una combinazione, e il loro silenzio non la smentisce.
    """
    combinations = Combinations.of(trial.used)
    against = [
        (len(cases), np.array([combinations.against(case) for case in cases if accepts(case)]))
        for cases in (trial.real, trial.altered)
    ]
    best, chosen = worth(*(len(found) / size for size, found in against)), None
    (real, usual), (altered, unseen) = against
    mistaken = _MISTAKEN * (real - len(usual))
    for proof in _PROOFS:
        kept = min(int((usual <= proof).sum()) + mistaken, len(usual))
        value = worth(kept / real, int((unseen <= proof).sum()) / altered)
        if value >= best:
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
    cases = 0
    usual = Counter(dict(variants.most_common(_MAX_VARIANTS)))
    after = _what_follows(usual)
    for trace, times in usual.items():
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
    proven = chances >= _MIN_CASES
    # Due passi rari possono non essersi mai incontrati per caso.
    proven[[2, 5]] &= first * other / max(cases, 1) >= _MIN_CASES / 2
    proven[:, range(len(known)), range(len(known))] = False
    return [
        Habits(known, proven & (against <= share * chances) if share is not None else np.zeros_like(proven), after, limit)
        for share in exceptions
    ]


def _what_follows(variants: Counter[Trace]) -> Mapping[Trace, Counter[str]]:
    """Che cosa segue ogni sequenza di al piu' ``_CONTEXT`` passi."""
    after: defaultdict[Trace, Counter[str]] = defaultdict(Counter)
    for trace, times in variants.items():
        path = (_BEGIN, *trace, _END)
        for at in range(1, len(path)):
            for length in range(min(at, _CONTEXT) + 1):
                after[path[at - length:at]][path[at]] += times
    return after


def _side_by_side(drawing: Block) -> list[tuple[frozenset[str], frozenset[str]]]:
    """I passi che hanno gli stessi altri in parallelo, con questi. Due passi che stanno anche in fila non lo sono."""
    beside: defaultdict[str, set[str]] = defaultdict(set)
    in_line: defaultdict[str, set[str]] = defaultdict(set)

    def steps_of(block: Block) -> frozenset[str]:
        parts = [steps_of(child) for child in block.children]
        relation = beside if block.kind == "parallel" else in_line
        for part, other in permutations(parts, 2):
            for step in part:
                relation[step] |= other
        return frozenset({block.name}) if block.kind == "step" else frozenset().union(*parts)

    together: defaultdict[frozenset[str], set[str]] = defaultdict(set)
    for step in steps_of(drawing):
        together[frozenset(beside[step] - in_line[step] - {step})].add(step)
    return sorted(((frozenset(own), others) for others, own in together.items() if others), key=lambda pair: sorted(pair[0]))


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
