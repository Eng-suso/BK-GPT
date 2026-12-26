"""Che cosa si accompagna a un esito, e quali di queste caratteristiche ne possono essere la causa.

Un log dice che due cose stanno insieme, non che una produce l'altra. Per ogni caratteristica di un oggetto si dice
quanto e' piu' frequente l'esito fra chi ce l'ha, e poi perche' potrebbe non essere una causa:

- **viene dopo**: nella maggior parte degli oggetti compare quando l'esito c'e' gia';
- **spiegata da un'altra**: a parita' di quella, la differenza sparisce;
- **non distinguibile**: due caratteristiche stanno quasi sempre insieme, e i dati non dicono quale conta.

Quello che resta e' una causa possibile. Una caratteristica che viene prima di quella che la spiega puo' agire
attraverso di lei: si dice, non si scarta. Cio' che il log non registra non si puo' escludere.

Le differenze passano un test di Mantel-Haenszel, corretto per quante caratteristiche si guardano (Holm, 1979).
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np

from backend.eventlog.anomalies import anomalies
from backend.eventlog.comparisons import MIN_COVERED_SHARE, UnknownChoice, case_columns
from backend.eventlog.lifecycles import object_names
from backend.eventlog.mapping import parse_number
from backend.eventlog.object_rules import Endings, Views
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.rules import Checker, Rule, person
from backend.eventlog.workbench import Prepared

OutcomeKind = Literal["duration", "activity", "rule", "anomaly"]
FactorKind = Literal["value", "amount", "activity", "repeat", "performer", "linked"]
Role = Literal["possible", "through", "inseparable", "explained", "after", "undated"]
ORDER: tuple[Role, ...] = ("possible", "through", "inseparable", "explained", "after", "undated")

#: Falsi allarmi ammessi, su tutte le caratteristiche insieme.
ALPHA = 0.05
#: Con meno oggetti da una delle due parti non si dice niente.
MIN_OBJECTS, MIN_SEEN = 30, 10
#: Una differenza vera ma piu' piccola non aiuta nessuno.
MIN_DIFFERENCE = 0.05
#: In quanti oggetti la caratteristica deve esserci prima, perche' possa essere una causa.
_BEFORE = 0.9
#: Cause possibili tenute insieme: con di piu' ogni gruppo di confronto resta vuoto.
MAX_POSSIBLE = 6
MAX_PERFORMERS, MAX_EXAMPLES = 50, 5
_Z = 1.959964
_DAY = 86_400.0


@dataclass(frozen=True, slots=True)
class Outcome:
    kind: OutcomeKind
    #: Solo ``duration``: oltre quanti secondi; senza, la durata superata da un oggetto concluso su quattro.
    seconds: float | None = None
    #: Solo ``activity``.
    activity: str | None = None
    #: Solo ``rule``: l'esito e' averla violata.
    rule: Rule | None = None


@dataclass(frozen=True, slots=True)
class Factor:
    kind: FactorKind
    #: La colonna, l'attivita', la persona o il tipo di oggetti collegati.
    name: str
    #: Solo ``value``: il valore della colonna.
    value: str = ""
    #: ``linked``: piu' di quanti; ``amount``: almeno quanto, il quarto piu' alto degli oggetti.
    above: float | None = None


@dataclass(frozen=True, slots=True)
class Association:
    factor: Factor
    #: Oggetti che ce l'hanno e che non ce l'hanno, e in quanti c'e' l'esito.
    having: int
    having_outcome: int
    others: int
    others_outcome: int
    #: Differenza fra le due quote, e dove sta quella vera con il 95% di confidenza.
    difference: float
    margin: tuple[float, float]
    role: Role
    #: Chi la spiega, o attraverso chi agisce, o da chi non si distingue.
    other: Factor | None = None
    #: La differenza a parita' delle altre cause possibili.
    adjusted: float | None = None
    #: Altre caratteristiche degli stessi, identici, oggetti.
    same: tuple[Factor, ...] = ()
    examples: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Associations:
    object_type: str
    choices: tuple[str, ...]
    outcome: Outcome
    #: Oggetti giudicati, quelli con l'esito, e quelli di cui non si puo' ancora dire.
    objects: int
    with_outcome: int
    unknown: int
    #: Caratteristiche confrontate.
    looked_at: int
    found: tuple[Association, ...]


def associations(
    prepared: Prepared, *, outcome: Outcome, object_type: str | None = None, closed_by: Sequence[str] = (), endings: Endings | None = None,
) -> Associations:
    """Raises: ``UnknownObjectType``, ``UnknownChoice`` per un'attivita' o una regola che il log non permette."""
    name = object_type or prepared.mapped()[1].case_type()
    chosen = tuple(sorted((kind, tuple(steps)) for kind, steps in (endings or {}).items()))
    asked = (outcome.kind, outcome.seconds, outcome.activity, outcome.rule.model_dump_json() if outcome.rule else None)
    key = ("associations", name, tuple(closed_by), chosen, asked)
    if key not in prepared.answers:
        views = Views(prepared, closed_by, endings or {})
        view = views.of(name)
        if view is None:
            raise UnknownObjectType(f"Il log non contiene oggetti di tipo «{name}».")
        if outcome.kind == "duration" and outcome.seconds is None:
            outcome = replace(outcome, seconds=_slow(view))
        judged = _judge(prepared, views, view, name, outcome, closed_by, endings)
        others = {kind: other for kind in object_names(prepared) if kind != name and (other := views.of(kind)) is not None}
        objects = [one for one in view.cases if one in judged]
        happened = np.array([judged[one][0] for one in objects], dtype=bool)
        when = np.array([judged[one][1] if judged[one][1] is not None else np.nan for one in objects], dtype=np.float64)
        own = outcome.activity if outcome.kind == "activity" else None
        factors = _factors(view, others, objects, own)
        prepared.answers[key] = Associations(
            object_type=name, choices=tuple(object_names(prepared)), outcome=outcome, objects=len(objects), with_outcome=int(happened.sum()),
            unknown=len(view.cases) - len(objects), looked_at=len(factors), found=_weigh(factors, objects, happened, when),
        )
    return prepared.answers[key]


# --------------------------------------------------------------------------- #
# L'esito di ogni oggetto, e quando
# --------------------------------------------------------------------------- #


def _judge(
    prepared: Prepared, views: Views, view: Checker, name: str, outcome: Outcome, closed_by: Sequence[str], endings: Endings | None,
) -> dict[str, tuple[bool, float | None]]:
    """Solo gli oggetti di cui si sa: se l'esito c'e', e da quando."""
    if outcome.kind == "duration":
        if outcome.seconds is None or outcome.seconds <= 0:
            raise UnknownChoice("Indica oltre quale durata un oggetto è lento.")
        return _long(view, outcome.seconds)
    if outcome.kind == "activity":
        if outcome.activity not in view.steps:
            raise UnknownChoice(f"L'attività «{outcome.activity}» non è nel log.")
        return _did(view, str(outcome.activity))
    if outcome.kind == "rule":
        if outcome.rule is None or (outcome.rule.object_type or prepared.mapped()[1].case_type()) != name:
            raise UnknownChoice("Indica una regola che riguarda questo tipo di oggetto.")
        if views.problem(outcome.rule) is not None:
            raise UnknownChoice("La regola scelta non si può verificare su questo log.")
        ends = {event.source_row: event.end.timestamp() for event in view.log_events}
        return {
            one: (verdict.outcome == "violated", max((ends[row] for row in verdict.rows if row in ends), default=None) if verdict.reason != "missing" else _closed(view, one))
            for one, verdict in views.verdicts(outcome.rule) if verdict.outcome in ("violated", "respected")
        }
    report = anomalies(prepared, object_type=name, closed_by=closed_by, endings=endings)
    ends = {event.source_row: event.end.timestamp() for event in view.log_events}
    odd = {one.object: min((ends[reason.row] for reason in one.reasons if reason.row in ends), default=None) for one in report.found}
    return {one: (one in odd, odd.get(one)) for one in view.cases if one in odd or one in view.concluded}


def _slow(view: Checker) -> float:
    lasting = [end - (view.cases[one][0].start or view.cases[one][0].end).timestamp() for one in view.concluded if (end := _closed(view, one)) is not None]
    if not lasting:
        raise UnknownChoice("Nessun oggetto risulta concluso: scegli l'attività conclusiva.")
    usual = float(np.quantile(lasting, 0.75))
    # Un limite che si legge: giorni interi, o tre cifre se il processo e' breve.
    return max(1.0, round(usual / _DAY) * _DAY if usual >= 2 * _DAY else float(f"{usual / _DAY:.3g}") * _DAY)


def _closed(view: Checker, one: str) -> float | None:
    return min((event.end.timestamp() for event in view.cases[one] if event.activity in view.closed_by), default=None)


def _long(view: Checker, seconds: float) -> dict[str, tuple[bool, float | None]]:
    found: dict[str, tuple[bool, float | None]] = {}
    over = view.log_end.timestamp() if view.log_end else 0.0
    for one, events in view.cases.items():
        if one in view.cut_at_start:
            continue
        limit = (events[0].start or events[0].end).timestamp() + seconds
        end = _closed(view, one)
        # Un oggetto aperto oltre il limite e' gia' lento; aperto entro il limite, non si sa ancora.
        if end is not None or over > limit:
            found[one] = ((end if end is not None else over) > limit, limit)
    return found


def _did(view: Checker, activity: str) -> dict[str, tuple[bool, float | None]]:
    found: dict[str, tuple[bool, float | None]] = {}
    for one, events in view.cases.items():
        first = min((event.end.timestamp() for event in events if event.activity == activity), default=None)
        if first is not None or view.unseen(one) is None:
            found[one] = (first is not None, first)
    return found


# --------------------------------------------------------------------------- #
# Le caratteristiche di ogni oggetto, e da quando le ha
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class _Trait:
    factor: Factor
    #: Se l'oggetto ce l'ha.
    has: np.ndarray
    #: Da quando; ``nan`` se non ce l'ha.
    since: np.ndarray
    same: list[Factor] = field(default_factory=list)


def _factors(view: Checker, others: dict[str, Checker], objects: Sequence[str], own: str | None) -> list[_Trait]:
    at = {one: index for index, one in enumerate(objects)}
    moments: dict[Factor, dict[int, float]] = defaultdict(dict)
    working = Counter(name for event in view.log_events if (name := person(event)) is not None)
    people = {name for name, _ in working.most_common(MAX_PERFORMERS)}
    for one, index in at.items():
        seen: Counter[str] = Counter()
        for event in view.cases[one]:
            done = event.end.timestamp()
            seen[event.activity] += 1
            if event.activity != own and seen[event.activity] < 3:
                moments[Factor("activity" if seen[event.activity] == 1 else "repeat", event.activity)][index] = done
            if (who := person(event)) in people:
                moments[Factor("performer", str(who))].setdefault(index, done)
    _values(view, at, moments)
    _linked(view, others, at, moments)
    found = []
    for factor, held in moments.items():
        if MIN_SEEN <= len(held) <= len(objects) - MIN_SEEN:
            since = np.full(len(objects), np.nan)
            since[list(held)] = list(held.values())
            found.append(_Trait(factor, ~np.isnan(since), since))
    return _merged(found)


def _values(view: Checker, at: dict[str, int], moments: dict[Factor, dict[int, float]]) -> None:
    assert view.mapping is not None
    cases = {one: view.cases[one] for one in at}
    grouping = case_columns(cases, view.table, view.mapping)
    for position, column in enumerate(view.table.header):
        if column not in grouping and column not in view.mapping.structure() and column != view.mapping.resource:
            _amounts(view, position, at, moments)
    for column, values in grouping.items():
        if column == view.mapping.resource:
            continue
        position = view.table.header.index(column)
        for one, value in values.items():
            if value:
                # Il primo evento che porta il valore: scritto solo alla fine, non puo' aver causato cio' che c'era prima.
                first = next(event for event in cases[one] if view.table.cell(event, position))
                moments[Factor("value", column, value)][at[one]] = (first.start or first.end).timestamp()


def _amounts(view: Checker, position: int, at: dict[str, int], moments: dict[Factor, dict[int, float]]) -> None:
    """Una colonna di numeri, uno per oggetto: gli oggetti con quelli piu' alti contro gli altri."""
    assert view.mapping is not None
    numbers: dict[int, tuple[float, float]] = {}
    for one, index in at.items():
        for event in view.cases[one]:
            if not (written := view.table.cell(event, position)):
                continue
            number = parse_number(written, view.mapping.numbers)
            if number is None or numbers.setdefault(index, (number, (event.start or event.end).timestamp()))[0] != number:
                # Un testo, o un numero che cambia: non e' una misura dell'oggetto.
                return
    if len(numbers) < len(at) * MIN_COVERED_SHARE:
        return
    above = float(np.quantile([number for number, _ in numbers.values()], 0.75))
    for index, (number, since) in numbers.items():
        if number >= above:
            moments[Factor("amount", view.table.header[position], above=above)][index] = since


def _linked(view: Checker, others: dict[str, Checker], at: dict[str, int], moments: dict[Factor, dict[int, float]]) -> None:
    for kind, other in others.items():
        around: dict[int, list[str]] = defaultdict(list)
        for event in other.log_events:
            if event.source_row is not None:
                around[event.source_row].append(event.case_id)
        reached: dict[int, list[float]] = {}
        for one, index in at.items():
            codes: dict[str, float] = {}
            for event in view.cases[one]:
                for code in around.get(event.source_row or 0, ()):
                    codes.setdefault(code, event.end.timestamp())
            reached[index] = list(codes.values())
        above = int(np.median([len(times) for times in reached.values()])) if reached else 0
        for index, times in reached.items():
            if len(times) > above:
                moments[Factor("linked", kind, above=above)][index] = sorted(times)[above]


def _merged(traits: list[_Trait]) -> list[_Trait]:
    """Due caratteristiche degli stessi, identici, oggetti sono una sola: si contano e si mostrano insieme."""
    kept: dict[bytes, _Trait] = {}
    for trait in sorted(traits, key=lambda one: ("value", "amount", "activity", "repeat", "linked", "performer").index(one.factor.kind)):
        held = kept.setdefault(trait.has.tobytes(), trait)
        if held is not trait:
            held.same.append(trait.factor)
            # Fra due che dicono lo stesso vale la prima che si e' vista.
            held.since = np.fmin(held.since, trait.since)
    return list(kept.values())


# --------------------------------------------------------------------------- #
# Associate, e poi: possibile causa, o no
# --------------------------------------------------------------------------- #


def _score(has: np.ndarray, happened: np.ndarray, group: np.ndarray | None = None) -> tuple[float, float]:
    """Mantel-Haenszel: quanto la differenza e' oltre il caso (in errori standard) e quanto vale, gruppo per gruppo."""
    if group is None:
        group = np.zeros(len(has), dtype=np.int64)
    size = int(group.max()) + 1 if len(group) else 1
    total: np.ndarray = np.bincount(group, minlength=size).astype(np.float64)
    ones = np.bincount(group, weights=has, minlength=size)
    hits = np.bincount(group, weights=happened, minlength=size)
    both = np.bincount(group, weights=has & happened, minlength=size)
    usable = (total > 1) & (ones > 0) & (ones < total)
    total, ones, hits, both = total[usable], ones[usable], hits[usable], both[usable]
    if not len(total):
        return 0.0, 0.0
    rest = total - ones
    excess = float((both - ones * hits / total).sum())
    spread = float((ones * rest * hits * (total - hits) / (total * total * (total - 1))).sum())
    weight = ones * rest / total
    gap = float((weight * (both / ones - (hits - both) / rest)).sum() / weight.sum())
    if spread <= 0:
        return 0.0, gap
    return math.copysign(max(0.0, abs(excess) - 0.5) / math.sqrt(spread), excess), gap


def _chance(score: float) -> float:
    return math.erfc(abs(score) / math.sqrt(2))


def _weigh(traits: list[_Trait], objects: Sequence[str], happened: np.ndarray, when: np.ndarray) -> tuple[Association, ...]:
    if len(objects) < MIN_OBJECTS or not MIN_SEEN <= int(happened.sum()) <= len(objects) - MIN_SEEN:
        return ()
    scored = sorted(((*_score(trait.has, happened), trait) for trait in traits), key=lambda item: _chance(item[0]))
    real: list[_Trait] = []
    for number, (score, _, trait) in enumerate(scored):
        if _chance(score) > ALPHA / (len(scored) - number):
            break
        real.append(trait)
    gaps = {id(trait): gap for _, gap, trait in scored}
    real = _without_mirrors([trait for trait in real if abs(gaps[id(trait)]) >= MIN_DIFFERENCE], gaps)
    roles: dict[int, Role] = {id(trait): role for trait in real if (role := _timing(trait, happened, when)) is not None}
    dated = [trait for trait in real if id(trait) not in roles]
    selected = _select(dated, happened, len(traits))
    found = []
    for trait in real:
        role, other, adjusted = roles.get(id(trait)), None, None
        if role is None:
            role, other, adjusted = _role(trait, selected, happened, len(traits))
        found.append(_association(trait, objects, happened, role, other.factor if other else None, adjusted))
    return tuple(sorted(found, key=lambda one: (ORDER.index(one.role), -abs(one.difference))))


def _without_mirrors(real: list[_Trait], gaps: dict[int, float]) -> list[_Trait]:
    """«Canale web» e «canale negozio», se sono i soli due, dicono la stessa cosa: resta quella con piu' esiti."""
    held = {trait.has.tobytes(): trait for trait in real}
    return [trait for trait in real if gaps[id(trait)] > 0 or (~trait.has).tobytes() not in held]


def _timing(trait: _Trait, happened: np.ndarray, when: np.ndarray) -> Role | None:
    """``None`` se compare prima dell'esito, e quindi puo' esserne una causa."""
    both = trait.has & ~np.isnan(when)
    both = both & happened if (both & happened).any() else both
    if not both.any():
        return "undated"
    return None if float((trait.since[both] < when[both]).mean()) >= _BEFORE else "after"


def _groups(traits: Sequence[_Trait], count: int) -> np.ndarray:
    group: np.ndarray = np.zeros(count, dtype=np.int64)
    for trait in traits:
        group = group * 2 + trait.has
    return group


def _select(traits: list[_Trait], happened: np.ndarray, looked_at: int) -> list[_Trait]:
    """Quelle la cui differenza resta a parita' di tutte le altre: una alla volta, la piu' netta."""
    selected: list[_Trait] = []
    limit = ALPHA / max(1, looked_at)
    # Chi esce puo' rientrare: tre che si spiegano a vicenda girerebbero in tondo.
    for _ in range(4 * MAX_POSSIBLE):
        if len(selected) == MAX_POSSIBLE:
            break
        left = [trait for trait in traits if all(trait is not one for one in selected)]
        if not left:
            break
        group = _groups(selected, len(happened))
        best = max(left, key=lambda trait: abs(_score(trait.has, happened, group)[0]))
        score, gap = _score(best.has, happened, group)
        if _chance(score) > limit or abs(gap) < MIN_DIFFERENCE / 2:
            break
        selected.append(best)
        # Una scelta per prima puo' non servire piu', ora che c'e' quella che la spiega.
        selected = [
            one for one in selected
            if one is best or _chance(_score(one.has, happened, _groups([other for other in selected if other is not one], len(happened)))[0]) <= limit
        ]
    return selected


def _role(trait: _Trait, selected: list[_Trait], happened: np.ndarray, looked_at: int) -> tuple[Role, _Trait | None, float]:
    limit = ALPHA / max(1, looked_at)
    rest = [one for one in selected if one is not trait]
    _, adjusted = _score(trait.has, happened, _groups(rest, len(happened)))
    if any(one is trait for one in selected):
        return "possible", None, adjusted
    if not rest:
        return "possible", None, adjusted
    # Chi la spiega: quella che, da sola, le toglie di piu'.
    by = min(rest, key=lambda one: abs(_score(trait.has, happened, _groups([one], len(happened)))[0]))
    if _chance(_score(by.has, happened, _groups([trait], len(happened)))[0]) > limit:
        return "inseparable", by, adjusted
    together = trait.has & by.has
    if together.any() and float((trait.since[together] < by.since[together]).mean()) >= _BEFORE:
        return "through", by, adjusted
    return "explained", by, adjusted


def _association(
    trait: _Trait, objects: Sequence[str], happened: np.ndarray, role: Role, other: Factor | None, adjusted: float | None,
) -> Association:
    having, others = int(trait.has.sum()), int((~trait.has).sum())
    hits, rest = int((trait.has & happened).sum()), int((~trait.has & happened).sum())
    one, one_low, one_high = _wilson(hits, having)
    two, two_low, two_high = _wilson(rest, others)
    gap = one - two
    # Intervallo di Newcombe per la differenza fra due quote.
    margin = (gap - math.hypot(one - one_low, two_high - two), gap + math.hypot(one_high - one, two - two_low))
    shown = np.flatnonzero(trait.has & (happened if gap > 0 else ~happened))[:MAX_EXAMPLES]
    return Association(
        factor=trait.factor, having=having, having_outcome=hits, others=others, others_outcome=rest, difference=gap, margin=margin, role=role,
        other=other, adjusted=adjusted, same=tuple(trait.same), examples=tuple(objects[int(index)] for index in shown),
    )


def _wilson(hits: int, count: int) -> tuple[float, float, float]:
    share = hits / count
    middle = (share + _Z * _Z / (2 * count)) / (1 + _Z * _Z / count)
    half = _Z / (1 + _Z * _Z / count) * math.sqrt(share * (1 - share) / count + _Z * _Z / (4 * count * count))
    return share, middle - half, middle + half
