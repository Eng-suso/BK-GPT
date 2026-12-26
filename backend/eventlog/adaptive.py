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
- **un giro intero con rami paralleli che si ripete** (``passes``), e **una scelta dentro un ramo parallelo**
  (``_with_choices``): passo per passo sembrano rami indipendenti.
- **le pratiche interrotte** non contano (``unfinished``).
- **quanto raro e' un errore dipende dal log.** Si provano piu' quote e si tiene il disegno
  che riconosce meglio casi mai usati per farlo dagli stessi casi alterati - un passo
  tolto, spostato o ripetuto (``Trial.worth``);
- **gli errori sparsi** possono nascondere la forma: si prova anche senza i casi che lo sembrano (``slips``);
- **la stessa attivita' in due punti**: si prova a disegnarla in due riquadri (``roles``).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations, pairwise
from math import inf, lgamma, nextafter, sqrt
from typing import Any, Literal

from backend.eventlog.discovery import (
    Block,
    Follows,
    Groups,
    Kind,
    Trace,
    Variants,
    alternatives,
    in_order,
    project,
    split_choice,
    split_order,
    split_together,
    tidy,
)
from backend.eventlog.memory_paths import Walk, with_memory
from backend.eventlog.passes import passes
from backend.eventlog.refine import refined
from backend.eventlog.roles import Role, likely_roles, role_of, together
from backend.eventlog.slips import without_slips
from backend.eventlog.touch_up import recounted
from backend.eventlog.trial import Trial, held_out
from backend.eventlog.unfinished import finished

#: Le quote provate: sotto, un passaggio e' un errore di registrazione.
SHARES = (0.005, 0.01, 0.02, 0.035, 0.05, 0.08, 0.12, 0.18)
#: Con un'attivita' sola resta da dire se di solito si ripete.
_ONE_STEP_SHARE = 0.05
#: Oltre questa evidenza due passi hanno un ordine. Fra passi di rami diversi, sui processi
#: con verita' nota, non si supera 4,5; fra passi in fila non si scende sotto 6.
_ORDERED = 5.5
#: Due passi stanno insieme solo se i loro due ordini sono almeno questa quota delle volte che succedono.
_TOGETHER_SHARE = 0.05
#: Casi in cui due parti indipendenti dovrebbero capitare insieme, per dire che non e' un caso se non succede mai.
_EXPECTED = 8
#: Distinguere un'attivita' in piu' deve far salire il giudizio almeno di tanto; oltre ``_GOOD`` (il massimo e' 1,1) non si cerca.
_GAIN, _GOOD = 0.01, 1.08
#: Quanto sotto il migliore puo' stare una divisione perche' valga la pena di provarla con tutte le quote.
_PROMISING = 0.03
#: Quanto conta la precision nel giudizio.
_PRECISE = 0.1
#: Quanto puo' scendere il giudizio quando il disegno si rifa' su tutti i casi.
_WORSE = 0.02


def discover_adaptive(variants: Variants) -> Block:
    """I blocchi del processo, con la quota di percorsi rari e le attivita' ripetute in piu' punti scelte sul log stesso.

    Lo stesso log da' sempre lo stesso disegno.
    """
    log = everyone = finished(Counter(dict(sorted((trace, times) for trace, times in variants.items() if times))))
    if len({step for trace in log for step in trace}) == 1:
        # Alterare un caso ne cambia solo la lunghezza, e di solito ne da' un altro vero: l'esame non dice niente.
        return adaptive_with(log, _ONE_STEP_SHARE)
    trial = held_out(log)
    if trial is None:
        return adaptive_with(log, SHARES[0])
    found = _searched(trial, trial.used)
    # Gli errori sparsi possono nascondere la forma: si cerca anche senza i casi che lo sembrano, e deve vincere due esami.
    if (clean := without_slips(trial.used)) != trial.used:
        other = _searched(trial, clean)
        if other.worth > found.worth and other.among(trial.wider) > found.among(trial.wider):
            found, log = other, without_slips(log)
    counted_apart = log is not everyone
    for role in found.roles:
        log, everyone = role.apart(log), role.apart(everyone)
    drawing = adaptive_with(log, found.share, memory=found.cases.memory)
    # Con i casi tenuti da parte di nuovo nel log il disegno puo' cambiare forma: se peggiora vale quello provato.
    if trial.worth(together(drawing)) < found.distinguishes - _WORSE:
        drawing, log = adaptive_with(found.cases.log, found.share, memory=found.cases.memory), found.cases.log
    drawing = refined(drawing, trial, log)
    # Le percentuali sulle strade sono di tutti i casi, anche di quelli lasciati da parte per trovare la forma.
    return together(recounted(drawing, everyone) if counted_apart else drawing)


def _searched(trial: Trial, log: Counter[Trace]) -> _Found:
    """Il disegno migliore che viene da questi casi."""
    return _remembering(_apart(_best_share(trial, _Cases(log), ()), trial))


def adaptive_with(log: Counter[Trace], share: float, *, memory: bool = False) -> Block:
    """I blocchi con una quota data."""
    return tidy(_AdaptiveMiner(share).mine(_Cases(log, memory=memory)))


# --------------------------------------------------------------------------- #
# Quale quota, e quali attivita' stanno in piu' punti
# --------------------------------------------------------------------------- #
#: Quante deviazioni sopra gli errori attesi perche' un passaggio di una copia non sia un errore.
_MARGIN = 3


@dataclass(frozen=True)
class _Found:
    trial: Trial
    #: Quanto distingue i casi veri tenuti da parte dagli alterati.
    distinguishes: float
    #: Le quote che danno questo disegno.
    shares: tuple[float, ...]
    block: Block
    roles: tuple[Role, ...]
    #: I casi da cui viene, con i punti distinti.
    cases: _Cases

    @property
    def share(self) -> float:
        """Quella in mezzo: ai bordi, con i casi tenuti da parte di nuovo nel log, il disegno puo' cambiare."""
        return self.shares[len(self.shares) // 2]

    @cached_property
    def worth(self) -> float:
        """Un caso alterato cambia un passo: da solo non vede che un disegno permette di saltare mezzo processo."""
        return self.distinguishes + _PRECISE * self.trial.precision(self.block)

    def among(self, trial: Trial) -> float:
        """Come ``worth``, sui casi di un altro esame."""
        return trial.worth(self.block) + _PRECISE * self.trial.precision(self.block)

    def reaches(self, worth: float) -> bool:
        """Se vale almeno ``worth``. La precision costa: si misura solo se puo' bastare."""
        return self.distinguishes + _PRECISE >= worth and self.worth >= worth


def _best_share(
    trial: Trial, cases: _Cases, roles: tuple[Role, ...], shares: Sequence[float] = SHARES, *, known: _Found | None = None
) -> _Found:
    """Il disegno migliore fra quelli delle quote date; ``known`` e' il migliore di una parte di queste, gia' trovato."""
    # Quote vicine danno spesso lo stesso disegno, che si giudica una volta.
    drawings: dict[Block, list[float]] = {}
    for share in shares:
        drawings.setdefault(cases.drawn(share), []).append(share)
    block, distinguishes = (known.block, known.distinguishes) if known else (next(iter(drawings)), -1.0)
    judged = drawings[block][0] if known else inf
    for tried, same in drawings.items():
        if tried == block and known:
            continue
        # A parita' vale la quota piu' bassa.
        beat = distinguishes if same[0] > judged else nextafter(distinguishes, -inf)
        if (value := trial.worth(tried, beat=beat)) > beat:
            block, distinguishes, judged = tried, value, same[0]
    return _Found(trial, distinguishes, tuple(drawings[block]), block, roles, cases)


def _apart(plain: _Found, trial: Trial) -> _Found:
    """Il disegno migliore dopo aver distinto le attivita' che stanno in due punti, se ce ne sono.

    Si distinguono una sull'altra, dalla piu' probabile: due attivita' ripetute negli stessi due punti
    migliorano il disegno solo insieme. Ognuna si prova anche sul disegno migliore trovato fin li', che una
    divisione sbagliata non deve nascondere. Poi si tolgono quelle che non servivano.
    """
    if plain.worth >= _GOOD:
        return plain
    best = last = plain
    for step in likely_roles(plain.cases.log):
        for base in (last, best) if best is not last else (last,):
            role = role_of(base.cases.log, step)
            if role is None:
                continue
            cases, roles = _Cases(role.apart(base.cases.log), known=plain.cases.known), (*base.roles, role)
            # Quasi sempre bastano le quote vicine a dire che la divisione non serve.
            at = SHARES.index(base.share)
            tried = _best_share(trial, cases, roles, SHARES[max(at - 1, 0):at + 2])
            if tried.reaches(best.worth - _PROMISING):
                tried = _best_share(trial, cases, roles, known=tried)
            if base is last:
                last = tried
            if tried.reaches(best.worth + _GAIN * (len(tried.roles) - len(best.roles))):
                best = tried
    for role in best.roles[:-1]:
        fewer = tuple(other for other in best.roles if other is not role)
        log = plain.cases.log
        for other in fewer:
            log = other.apart(log)
        without = _best_share(trial, _Cases(log, known=plain.cases.known), fewer, (best.share,))
        if without.reaches(best.worth - _GAIN):
            best = without
    return best


def _remembering(plain: _Found) -> _Found:
    """Lo stesso disegno con percorsi che ricordano da dove si arriva, se non distingue peggio.

    Un caso alterato cambia un passo solo e quasi mai rompe un legame lontano: l'esame non vede il guadagno, e non lo si
    chiede. La prova sta nei casi (``memory_paths``), e ricordare toglie strade senza aggiungerne.
    """
    at = SHARES.index(plain.share)
    cases = _Cases(plain.cases.log, memory=True, known=plain.cases.known)
    tried = _best_share(plain.trial, cases, plain.roles, SHARES[max(at - 1, 0):at + 2])
    return tried if tried.reaches(plain.worth) else plain


# --------------------------------------------------------------------------- #
# Il disegno, data la quota
# --------------------------------------------------------------------------- #


type _Parts = list[frozenset[str]]
#: Da un nodo a un altro; ``None`` e' l'inizio o la fine.
type _Link = tuple[int | None, int | None]
type _Known = dict[tuple[frozenset[tuple[Trace, int]], bool], _Cases]


class _Cases:
    """I casi di un pezzo di processo, che ricordano come sono stati divisi.

    Quote diverse danno quasi sempre le stesse divisioni: il lavoro sui casi si fa una volta sola.
    """

    def __init__(self, log: Counter[Trace], *, memory: bool = False, known: _Known | None = None) -> None:
        self.log = log
        #: Le parti gia' viste: dividere un'attivita' cambia un pezzo di processo, gli altri restano uguali.
        self.known: _Known = {} if known is None else known
        #: Se i percorsi ricordano da dove si arriva (``memory_paths``).
        self.memory = memory
        self.total = log.total()
        self._drawn: dict[float, Block] = {}
        self._split: dict[tuple[Callable[..., Any], tuple[frozenset[str], ...]], list[_Cases]] = {}

    def drawn(self, share: float) -> Block:
        """Il disegno con questa quota, con i nomi veri delle attivita' divise."""
        if share not in self._drawn:
            self._drawn[share] = together(tidy(_AdaptiveMiner(share).mine(self)))
        return self._drawn[share]

    def split(self, how: Callable[[Counter[Trace], _Parts], list[Counter[Trace]]], parts: _Parts) -> list[_Cases]:
        """I casi divisi fra le parti; quelle vuote non ci sono."""
        key = (how, tuple(parts))
        if key not in self._split:
            self._split[key] = [self._part(part) for part in how(self.log, parts) if part]
        return self._split[key]

    def _part(self, log: Counter[Trace]) -> _Cases:
        key = frozenset(log.items()), self.memory
        found = self.known.get(key)
        if found is None:
            found = self.known[key] = _Cases(log, memory=self.memory, known=self.known)
        return found

    @cached_property
    def follows(self) -> Follows:
        return Follows.of(self.log)

    @cached_property
    def not_empty(self) -> _Cases:
        return self._part(Counter({trace: times for trace, times in self.log.items() if trace}))

    @cached_property
    def together(self) -> tuple[Literal["loop", "parallel"], list[_Cases]] | None:
        """Le parti che vanno avanti insieme, o il giro che si ripete intero; ``None`` se c'e' una parte sola."""
        parts = _independent(self.follows)
        if len(parts) > 1:
            parts = _with_choices(parts, self.log)
            back = [part for part in parts if any(_seen_again(trace, part) for trace in self.log)]
            joined = frozenset(step for part in back for step in part)
            # Se si ripetono insieme e' un giro solo, non tanti cicli indipendenti.
            if len(back) > 1 and (found := passes(project(self.log, joined))):
                if len(back) == len(parts):
                    return "loop", list(map(self._part, found))
                parts = sorted([joined, *(part for part in parts if part not in back)], key=min)
        return ("parallel", self.split(split_together, parts)) if len(parts) > 1 else None

    @cached_property
    def path(self) -> tuple[_Parts, list[int], list[_Cases], Counter[_Link]]:
        """I nodi del percorso, di quale nodo e' ogni copia, che cosa succede dentro ognuno e i passaggi dall'uno all'altro.

        I passi che lavorano insieme sono un nodo solo.
        """
        steps = self.follows.steps
        groups = Groups(steps)
        for one, other in _interleaved(self.log):
            groups.join(one, other)
        parts = groups.parts()
        if len(parts) == 1:
            parts = [frozenset({step}) for step in steps]
        part_of = {step: at for at, part in enumerate(parts) for step in part}
        visited: list[tuple[Walk, list[Trace], int]] = []
        walks: Counter[Walk] = Counter()
        for trace, times in self.log.items():
            visits: list[tuple[int, list[str]]] = []
            for step in trace:
                at = part_of[step]
                if visits and visits[-1][0] == at and len(parts[at]) > 1:
                    visits[-1][1].append(step)
                else:
                    visits.append((at, [step]))
            walk = tuple(at for at, _ in visits)
            visited.append((walk, [tuple(done) for _, done in visits], times))
            walks[walk] += times
        node_of, on_copies = with_memory(walks, len(parts)) if self.memory else (
            list(range(len(parts))), {walk: walk for walk in walks})
        inside: list[Counter[Trace]] = [Counter() for _ in node_of]
        passages: Counter[_Link] = Counter()
        for walk, pieces, times in visited:
            copies = on_copies[walk]
            for at, done in zip(copies, pieces, strict=True):
                inside[at][done] += times
            for link in pairwise([None, *copies, None]):
                passages[link] += times
        return parts, node_of, list(map(self._part, inside)), passages


@dataclass(frozen=True, slots=True)
class _AdaptiveMiner:
    share: float

    def mine(self, cases: _Cases) -> Block:
        if empty := cases.log.get((), 0):
            if empty == cases.total:
                return Block("nothing", cases.total)
            rest = self.mine(cases.not_empty)
            return rest if empty <= cases.total * self.share else Block(
                "choice", cases.total, children=(Block("nothing", empty), rest))
        if len(cases.follows.steps) == 1:
            return self._single(cases.follows.steps[0], cases)
        graph = self._without_errors(cases.follows)
        if len(parts := alternatives(graph)) > 1:
            return self._block("choice", cases, cases.split(split_choice, parts))
        if len(parts := in_order(graph)) > 1:
            return self._block("sequence", cases, cases.split(split_order, parts))
        return self._block(cases.together[0], cases, cases.together[1]) if cases.together else self._path(cases)

    def _block(self, kind: Kind, cases: _Cases, parts: list[_Cases]) -> Block:
        return Block(kind, cases.total, children=tuple(map(self.mine, parts)))

    def _single(self, step: str, inside: _Cases) -> Block:
        log, cases = inside.log, inside.total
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

    def _path(self, cases: _Cases) -> Block:
        """Ogni passo con quelli che lo seguono."""
        nodes, node_of, inside, passages = cases.path
        between: Counter[_Link] = Counter()
        for (begin, end), times in passages.items():
            between[None if begin is None else node_of[begin], None if end is None else node_of[end]] += times
        links = self._links(between, len(nodes))
        if len(node_of) > len(nodes):
            links = self._links_of_copies(passages, node_of, between, links)
        used = sorted({at for link in links for at in link if at is not None})
        place: dict[int | None, int | None] = {None: None, **{copy: at for at, copy in enumerate(used)}}
        children = tuple(
            Block("step", inside[copy].total, next(iter(part))) if len(part := nodes[node_of[copy]]) == 1 else self.mine(inside[copy])
            for copy in used
        )
        return Block("flow", cases.total, children=children, links=tuple(
            (place[begin], place[end], passages[begin, end])
            for begin, end in sorted(links, key=lambda link: (-passages[link], str(link)))
        ))

    def _links(self, passages: Counter[_Link], size: int) -> set[_Link]:
        """I passaggi non rari, piu' i piu' frequenti che servono perche' ogni nodo stia su una strada intera."""
        leaving, arriving = _ends(passages)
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
        return kept

    def _links_of_copies(
        self, passages: Counter[_Link], node_of: list[int], between: Counter[_Link], links: set[_Link]
    ) -> set[_Link]:
        """I passaggi fra le copie: solo quelli che valgono gia' fra i nodi, perche' ricordare restringe e non allarga.

        Una copia si visita poco, e anche un errore solo sembra frequente: un passaggio deve superare gli errori attesi
        con un margine. Chi resta fuori da ogni strada intera era nato da un errore e sparisce, ma di ogni nodo resta
        almeno una copia.
        """
        of: dict[int | None, int | None] = {None: None, **dict(enumerate(node_of))}
        leaving, visits = _ends(passages)
        leaving_node, arriving_node = _ends(between)

        def frequent(link: _Link, times: int) -> bool:
            begin, end = link
            if leaving[begin] == leaving_node[of[begin]]:
                return True
            errors = self.share * min(leaving[begin], arriving_node[of[end]])
            return times >= errors + _MARGIN * sqrt(errors)

        allowed = Counter({link: times for link, times in passages.items() if (of[link[0]], of[link[1]]) in links})
        kept = {link for link, times in allowed.items() if frequent(link, times)}
        while True:
            whole = (_touched(kept, 0) & _touched(kept, 1)) - {None}
            missing = set(node_of) - {of[copy] for copy in whole}
            if not missing:
                return {link for link in kept if all(at is None or at in whole for at in link)}
            copy = max((copy for copy, node in enumerate(node_of) if node in missing), key=lambda copy: (visits[copy], -copy))
            for near in (0, 1):
                kept |= _strongest_way(passages, _touched(kept, near) | {None}, copy, near)


def _ends(passages: Counter[_Link]) -> tuple[Counter[int | None], Counter[int | None]]:
    """Quante volte si esce da ogni nodo, e quante ci si arriva."""
    leaving: Counter[int | None] = Counter()
    arriving: Counter[int | None] = Counter()
    for (begin, end), times in passages.items():
        leaving[begin] += times
        arriving[end] += times
    return leaving, arriving


def _strongest_way(passages: Counter[_Link], reached: set[int | None], goal: int, near: int) -> set[_Link]:
    """I passaggi piu' frequenti che portano a ``goal`` da dove si e' gia' arrivati."""
    came: dict[int | None, _Link] = {}
    known = set(reached)
    while goal not in known:
        link = max(
            (link for link in passages if link[near] in known and link[1 - near] not in known),
            key=lambda link: (passages[link], str(link)),
        )
        came[link[1 - near]] = link
        known.add(link[1 - near])
    way: set[_Link] = set()
    at: int | None = goal
    while at in came:
        way.add(came[at])
        at = came[at][near]
    return way


def _touched(links: set[tuple[int | None, int | None]], near: int) -> set[int | None]:
    """I nodi a cui si arriva dal bordo seguendo i collegamenti, in avanti (``near`` 0) o all'indietro (1)."""
    beyond: defaultdict[int | None, list[int]] = defaultdict(list)
    for link in links:
        if (then := link[1 - near]) is not None:
            beyond[link[near]].append(then)
    seen: set[int | None] = set()
    waiting: list[int | None] = [None]
    while waiting:
        for then in beyond[waiting.pop()]:
            if then not in seen:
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


def _seen_again(trace: Trace, part: frozenset[str]) -> bool:
    mine = [step for step in trace if step in part]
    return len(set(mine)) < len(mine)


def _with_choices(parts: list[frozenset[str]], log: Counter[Trace]) -> list[frozenset[str]]:
    """Le parti che non capitano mai nello stesso caso non sono indipendenti: sono strade di una scelta, una parte sola."""
    of = {step: at for at, part in enumerate(parts) for step in part}
    having: Counter[int] = Counter()
    both: Counter[tuple[int, int]] = Counter()
    for trace, times in log.items():
        here = sorted({of[step] for step in trace})
        having.update(dict.fromkeys(here, times))
        both.update(dict.fromkeys(combinations(here, 2), times))
    cases = log.total()
    apart = {
        (one, other) for one, other in combinations(range(len(parts)), 2)
        if having[one] * having[other] >= _EXPECTED * cases
        and both[one, other] <= _TOGETHER_SHARE * min(having[one], having[other])
    }
    choices = Groups(range(len(parts)))
    for one, other in apart:
        choices.join(one, other)
    found = []
    for choice in choices.parts():
        # E' una scelta solo se si divide in strade: fra due strade diverse non capita mai insieme niente.
        ways = Groups(choice)
        for one, other in combinations(sorted(choice), 2):
            if (one, other) not in apart:
                ways.join(one, other)
        whole = [frozenset(step for at in choice for step in parts[at])]
        found += whole if len(ways.parts()) > 1 else [parts[at] for at in sorted(choice)]
    return sorted(found, key=min)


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
