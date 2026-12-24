"""Il disegno che distingue meglio i casi veri: l'Inductive Miner di ``discovery``, adattato al log.

L'Inductive Miner si arrende - «qualunque passo, in qualunque ordine» - in tre situazioni
comuni nei processi veri, e una quota fissa per i percorsi rari ne sbaglia una quarta. Qui:

- **rami paralleli mai visti in ogni ordine.** Due passi indipendenti, quando capitano
  vicini, capitano nei due ordini con frequenza simile; se uno domina, c'e' un ordine. La
  prova e' statistica (rapporto fra due evidenze bayesiane), non chiede di aver visto
  ogni coppia. L'idea di pesare le relazioni invece di contarle si'/no e' del
  Probabilistic Inductive Miner (Brons, Scheepens, Fahland, 2021).
- **cicli con piu' entrate o uscite.** Nessun albero di blocchi li dice senza ripetere dei
  passi. Un tratto cosi' resta un percorso (``flow``): ogni passo con quelli che lo
  seguono. In BPMN sono gateway esclusivi, e non puo' bloccarsi.
- **gruppi di passi insieme dentro un ciclo**: diventano un nodo solo del percorso.
- **quanto raro e' un errore dipende dal log.** Si provano piu' quote e si tiene il disegno
  che riconosce meglio casi mai usati per farlo dagli stessi casi alterati - un passo
  tolto, spostato o ripetuto (``_told_apart``).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256
from itertools import pairwise
from math import lgamma

from backend.eventlog.alignment import Corrections
from backend.eventlog.discovery import (
    Block,
    Follows,
    Groups,
    Trace,
    Variants,
    alternatives,
    in_order,
    split_choice,
    split_order,
    split_together,
    tidy,
)
from backend.eventlog.habits import learn
from backend.eventlog.trial import held_out

#: Le quote provate: sotto, un passaggio e' un errore di registrazione.
SHARES = (0.005, 0.01, 0.02, 0.035, 0.05, 0.08, 0.12, 0.18)
#: Oltre questa evidenza due passi hanno un ordine. Fra passi di rami diversi, sui processi
#: con verita' nota, non si supera 4,5; fra passi in fila non si scende sotto 6.
_ORDERED = 5.5
#: Due passi stanno insieme solo se i loro due ordini sono almeno questa quota delle volte che succedono.
_TOGETHER_SHARE = 0.05
#: Un quarto del confronto basta a scartare i disegni peggiori; questi restano per il confronto intero.
_FINALISTS = 3
#: Gli ultimi disegni calcolati, per impronta del log.
_DRAWN: dict[bytes, Block] = {}
_MAX_DRAWN = 32


def discover_adaptive(variants: Variants) -> Block:
    """I blocchi del processo, con la quota di percorsi rari scelta sul log stesso.

    Lo stesso log da' sempre lo stesso disegno.
    """
    log = Counter(dict(sorted((trace, times) for trace, times in variants.items() if times)))
    # Chi guarda i gruppi di un log poi ne crea il processo: il secondo disegno e' lo stesso.
    # Si ricorda con l'impronta del log, non con i suoi casi, che possono occupare molta memoria.
    mark = sha256()
    for item in log.items():
        mark.update(repr(item).encode())
    key = mark.digest()
    block = _DRAWN.get(key)
    if block is None:
        block = _DRAWN[key] = _mined(log, _best_share(log))
        while len(_DRAWN) > _MAX_DRAWN:
            _DRAWN.pop(next(iter(_DRAWN)), None)
    return block


def _mined(log: Counter[Trace], share: float) -> Block:
    return tidy(_AdaptiveMiner(share).mine(log))


# --------------------------------------------------------------------------- #
# Quale quota
# --------------------------------------------------------------------------- #


def _best_share(log: Counter[Trace]) -> float:
    used, pairs = held_out(log)
    if not pairs:
        return SHARES[0]
    # Un caso insolito si riconosce anche se il disegno lo ammette: al disegno restano gli altri.
    habits = learn(used)
    trial = [(case, altered, habits.unusual(case), habits.unusual(altered)) for case, altered in pairs]
    # Quote vicine danno spesso lo stesso disegno, che si giudica una volta. Vale quella in mezzo:
    # ai bordi, con i casi tenuti da parte di nuovo nel log, il disegno puo' cambiare.
    drawings: dict[Block, list[float]] = {}
    for share in SHARES:
        drawings.setdefault(_mined(used, share), []).append(share)
    finalists = list(drawings)
    if len(finalists) > _FINALISTS:
        first = {block: _told_apart(block, trial[::4]) for block in finalists}
        finalists.sort(key=lambda block: (first[block], drawings[block]))
        finalists = finalists[-_FINALISTS:]
    if len(finalists) > 1:
        finalists.sort(key=lambda block: (_told_apart(block, trial), drawings[block]))
    shares = drawings[finalists[-1]]
    return shares[len(shares) // 2]


def _told_apart(block: Block, trial: Sequence[tuple[Trace, Trace, bool, bool]]) -> float:
    """Quanto il disegno e le abitudini riconoscono i casi veri dagli alterati, fra 0 e 1.

    Media armonica dei casi veri ammessi e degli alterati rifiutati. I primi scendono se si toglie
    comportamento vero, i secondi se si tengono gli errori.
    """
    corrections = Corrections(block)
    admitted = refused = 0
    for case, altered, unusual, altered_unusual in trial:
        admitted += not unusual and corrections.of(case) == 0
        refused += altered_unusual or corrections.of(altered) > 0
    return 2 * admitted * refused / ((admitted + refused) * len(trial)) if admitted + refused else 0.0


# --------------------------------------------------------------------------- #
# Il disegno, data la quota
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class _AdaptiveMiner:
    share: float

    def mine(self, log: Counter[Trace]) -> Block:
        cases = log.total()
        if empty := log.get((), 0):
            rest = Counter({trace: times for trace, times in log.items() if trace})
            if not rest:
                return Block("nothing", cases)
            if empty <= cases * self.share:
                return self.mine(rest)
            return Block("choice", cases, children=(Block("nothing", empty), self.mine(rest)))
        follows = Follows.of(log)
        if len(follows.steps) == 1:
            return self._single(follows.steps[0], log)
        graph = self._without_errors(follows)
        if len(parts := alternatives(graph)) > 1:
            return Block("choice", cases, children=tuple(self.mine(part) for part in split_choice(log, parts) if part))
        if len(parts := in_order(graph)) > 1:
            return Block("sequence", cases, children=tuple(map(self.mine, split_order(log, parts))))
        if len(parts := _independent(follows)) > 1:
            return Block("parallel", cases, children=tuple(map(self.mine, split_together(log, parts))))
        return self._path(log)

    def _single(self, step: str, log: Counter[Trace]) -> Block:
        cases = log.total()
        repeated = sum(times for trace, times in log.items() if len(trace) > 1)
        if repeated <= cases * self.share:
            return Block("step", cases, step)
        done = sum(len(trace) * times for trace, times in log.items())
        return Block("loop", cases, children=(Block("step", done, step), Block("nothing", done - cases)))

    def _without_errors(self, follows: Follows) -> Follows:
        """Un passaggio resta se non e' raro per almeno uno dei due passi che unisce."""
        leaving = {step: follows.after[step].total() + follows.ends[step] for step in follows.steps}
        arriving = Counter(follows.starts)
        for after in follows.after.values():
            arriving.update(after)
        cases = follows.starts.total()
        kept = Follows(follows.steps)
        for step in follows.steps:
            for then, times in follows.after[step].items():
                if times >= self.share * min(leaving[step], arriving[then]):
                    kept.after[step][then] = times
        for mine, theirs in ((follows.starts, kept.starts), (follows.ends, kept.ends)):
            theirs.update({step: times for step, times in mine.items() if times >= self.share * cases})
        return kept

    def _path(self, log: Counter[Trace]) -> Block:
        """Ogni passo con quelli che lo seguono; i passi che lavorano insieme sono un nodo solo."""
        steps = sorted({step for trace in log for step in trace})
        groups = Groups(steps)
        for one, other in _interleaved(log):
            groups.join(one, other)
        parts = groups.parts()
        if len(parts) == 1:
            parts = [frozenset({step}) for step in steps]
        part_of = {step: at for at, part in enumerate(parts) for step in part}
        inside: list[Counter[Trace]] = [Counter() for _ in parts]
        passages: Counter[tuple[int | None, int | None]] = Counter()
        for trace, times in log.items():
            visits: list[tuple[int, list[str]]] = []
            for step in trace:
                at = part_of[step]
                if visits and visits[-1][0] == at and len(parts[at]) > 1:
                    visits[-1][1].append(step)
                else:
                    visits.append((at, [step]))
            for at, done in visits:
                inside[at][tuple(done)] += times
            for link in pairwise([None, *(at for at, _ in visits), None]):
                passages[link] += times
        children = tuple(
            Block("step", done.total(), next(iter(part))) if len(part) == 1 else self.mine(done)
            for part, done in zip(parts, inside, strict=True)
        )
        return Block("flow", log.total(), children=children, links=self._links(passages, len(parts)))

    def _links(
        self, passages: Counter[tuple[int | None, int | None]], size: int
    ) -> tuple[tuple[int | None, int | None, int], ...]:
        """I passaggi non rari, piu' i piu' frequenti che servono perche' ogni nodo stia su una strada intera."""
        leaving: Counter[int | None] = Counter()
        arriving: Counter[int | None] = Counter()
        for (begin, end), times in passages.items():
            leaving[begin] += times
            arriving[end] += times
        kept = {
            link for link, times in passages.items() if times >= self.share * min(leaving[link[0]], arriving[link[1]])
        }
        for near, far in ((0, 1), (1, 0)):
            while missing := set(range(size)) - _touched(kept, near):
                reached = _touched(kept, near) | {None}
                kept.add(max(
                    (link for link in passages if link[near] in reached and link[far] in missing),
                    key=lambda link: (passages[link], str(link)),
                ))
        ordered = sorted(kept, key=lambda link: (-passages[link], str(link)))
        return tuple((begin, end, passages[begin, end]) for begin, end in ordered)


def _touched(links: set[tuple[int | None, int | None]], near: int) -> set[int | None]:
    """I nodi a cui si arriva dal bordo seguendo i collegamenti, in avanti (``near`` 0) o all'indietro (1)."""
    seen: set[int | None] = set()
    waiting: list[int | None] = [None]
    while waiting:
        node = waiting.pop()
        for link in links:
            then = link[1 - near]
            if link[near] == node and then is not None and then not in seen:
                seen.add(then)
                waiting.append(then)
    return seen


# --------------------------------------------------------------------------- #
# In ordine o indipendenti
# --------------------------------------------------------------------------- #


def _evidence_of_order(forth: int, back: int) -> float:
    """Quanto i dati dicono che fra due passi c'e' un ordine (positivo) o che sono indipendenti (negativo).

    Logaritmo del rapporto fra due spiegazioni: il verso raro e' un errore (Beta(1, 20), in
    media uno su venti), o i due versi sono entrambi normali (Beta(3, 3), attorno a meta').
    """
    rare, common = sorted((forth, back))
    error = _log_beta(rare + 1, common + 20) - _log_beta(1, 20)
    normal = _log_beta(rare + 3, common + 3) - _log_beta(3, 3)
    return error - normal


def _log_beta(a: float, b: float) -> float:
    return lgamma(a) + lgamma(b) - lgamma(a + b)


@dataclass(frozen=True)
class _Relations:
    follows: Follows

    @cached_property
    def evidence(self) -> dict[tuple[str, str], float]:
        after = self.follows.after
        return {
            (one, other): _evidence_of_order(after[one][other], after[other][one])
            for position, one in enumerate(self.follows.steps)
            for other in self.follows.steps[position + 1:]
            if after[one][other] or after[other][one]
        }

    def between(self, one: frozenset[str], other: frozenset[str]) -> float:
        return sum(self.evidence.get((min(a, b), max(a, b)), 0.0) for a in one for b in other)


def _independent(follows: Follows) -> list[frozenset[str]]:
    """Le parti del processo che vanno avanti ognuna per conto suo. Una sola, se non ce ne sono."""
    relations = _Relations(follows)
    groups = Groups(follows.steps)
    for (one, other), evidence in relations.evidence.items():
        if evidence > _ORDERED:
            groups.join(one, other)
    parts = groups.parts()

    def stands_alone(part: frozenset[str]) -> bool:
        rest = sum(relations.between(part, other) for other in parts if other is not part)
        opens, closes = (any(edge[step] for step in part) for edge in (follows.starts, follows.ends))
        return opens and closes and rest < -_ORDERED

    # Una parte non provata indipendente si unisce a quella con cui ha piu' ordine.
    while len(parts) > 1:
        unproven = next((part for part in parts if not stands_alone(part)), None)
        if unproven is None:
            break
        others = [part for part in parts if part is not unproven]
        nearest = max(others, key=lambda part: relations.between(unproven, part))
        parts = [part for part in others if part is not nearest] + [nearest | unproven]
    return sorted(parts, key=min)


def _interleaved(log: Counter[Trace]) -> list[tuple[str, str]]:
    """Le coppie di passi vicini nei due ordini senza che sia un ciclo di due (a, b, a)."""
    pairs: Counter[tuple[str, str]] = Counter()
    done: Counter[str] = Counter()
    for trace, times in log.items():
        for step in trace:
            done[step] += times
        for at, (one, other) in enumerate(pairwise(trace)):
            around = (trace[at - 1] if at else None, trace[at + 2] if at + 2 < len(trace) else None)
            if one != other and around[0] != other and around[1] != one:
                pairs[one, other] += times
    return [
        (one, other) for (one, other), forth in pairs.items()
        if one < other and (back := pairs[other, one])
        and forth + back >= _TOGETHER_SHARE * min(done[one], done[other])
        and _evidence_of_order(forth, back) < 0
    ]
