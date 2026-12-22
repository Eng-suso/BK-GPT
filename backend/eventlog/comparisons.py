"""Confronti fra gruppi di casi di un log: fornitori, categorie, sedi, qualunque colonna del file.

Risponde a domande che non hanno bisogno di un disegno:

- quanto passa fra due passi;
- quali passi si ripetono nello stesso caso;
- quali gruppi di casi durano di piu';
- quanto pesa un passo **a parita' di** gruppo. Due medie diverse possono nascere
  dal fatto che un passo capita soprattutto dai fornitori lenti: qui il confronto
  con e senza il passo si fa dentro ogni gruppo, e poi si pesa.

Le durate dei casi contano solo i casi conclusi, cioe' quelli con il passo che
chiude il lavoro: un caso ancora aperto sembrerebbe veloce.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from statistics import fmean, median

from backend.eventlog.kpi import case_durations
from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.model import CanonicalEvent, EventLog
from backend.eventlog.readers import Table

#: Sotto questo numero di casi una durata tipica dice poco: il gruppo non si confronta.
MIN_GROUP_CASES = 10
#: Gruppi restituiti: i piu' numerosi.
MAX_GROUPS = 50
#: Una colonna descrive il caso se cambia valore al massimo in questa quota di casi.
MAX_CHANGING_SHARE = 0.01
#: I gruppi confrontabili devono coprire almeno questa quota di casi, o la colonna e' un identificativo.
MIN_COVERED_SHARE = 0.5

Cases = dict[str, list[CanonicalEvent]]


class UnknownChoice(ValueError):
    """Un passo o una colonna che il log non ha."""


@dataclass(frozen=True, slots=True)
class Spread:
    """Quanto dura di solito (mediana), in media e per 9 casi su 10, in secondi."""

    cases: int
    typical: float
    average: float
    p90: float


@dataclass(frozen=True, slots=True)
class Repeat:
    activity: str
    cases: int
    #: Esecuzioni oltre la prima, sommate su tutti i casi.
    extra: int


@dataclass(frozen=True, slots=True)
class Transition:
    spread: Spread | None
    #: Casi con il primo passo ma senza il secondo dopo di lui.
    unfinished: int


@dataclass(frozen=True, slots=True)
class Group:
    value: str
    duration: Spread
    transition: Spread | None
    repeated_share: float
    step_share: float | None


@dataclass(frozen=True, slots=True)
class Effect:
    """Differenza di durata fra i casi con e senza un passo, in secondi."""

    cases_with: int
    cases_without: int
    typical: float
    average: float


@dataclass(frozen=True, slots=True)
class ParityEffect:
    """La stessa differenza misurata dentro ogni gruppo e pesata sui casi con il passo."""

    groups: int
    cases_with: int
    cases_without: int
    typical: float
    average: float


@dataclass(frozen=True, slots=True)
class Comparison:
    cases: int
    concluded: int
    closed_by: str
    steps: tuple[str, ...]
    columns: tuple[str, ...]
    repeats: tuple[Repeat, ...]
    repeated_cases: int
    transition: Transition | None
    groups: tuple[Group, ...]
    #: Gruppi lasciati fuori dalla tabella: troppo piccoli, o oltre i piu' numerosi.
    other_groups: int
    effect: Effect | None
    parity: ParityEffect | None


def compare_groups(
    log: EventLog,
    table: Table,
    mapping: ColumnMapping,
    *,
    closed_by: str | None = None,
    group_by: str | None = None,
    first: str | None = None,
    then: str | None = None,
    step: str | None = None,
) -> Comparison:
    """I confronti chiesti sul log. Le scelte non indicate restano vuote nella risposta.

    ``closed_by`` e' il passo che conclude un caso; senza, l'ultimo passo piu' frequente.

    Raises:
        UnknownChoice: una scelta cita un passo o una colonna che il log non ha.
        ValueError: il log non ha eventi validi.
    """
    if not log.events:
        raise ValueError("Il log non contiene eventi validi: niente da confrontare.")
    cases = log.cases()
    steps = tuple(name for name, _ in Counter(event.activity for event in log.events).most_common())
    for name in (closed_by, first, then, step):
        if name is not None and name not in steps:
            raise UnknownChoice(f"Il passo «{name}» non è nel log.")
    columns = _case_columns(cases, table, mapping)
    if group_by is not None and group_by not in columns:
        raise UnknownChoice(f"La colonna «{group_by}» non divide i casi in gruppi confrontabili.")

    closing = closed_by or Counter(events[-1].activity for events in cases.values()).most_common(1)[0][0]
    names = {case: [event.activity for event in events] for case, events in cases.items()}
    durations = {case: seconds for case, seconds in case_durations(log).items() if closing in names[case]}
    repeated = {case for case, activities in names.items() if len(set(activities)) < len(activities)}
    having = {case for case in durations if step in names[case]} if step else None
    waits, unfinished = _between(cases, first, then) if first and then else ({}, 0)
    groups, other_groups = _groups(columns[group_by], durations, waits, repeated, having) if group_by else ((), 0)

    return Comparison(
        cases=len(cases),
        concluded=len(durations),
        closed_by=closing,
        steps=steps,
        columns=tuple(columns),
        repeats=_repeats(names),
        repeated_cases=len(repeated),
        transition=Transition(_spread(list(waits.values())), unfinished) if first and then else None,
        groups=groups,
        other_groups=other_groups,
        effect=_effect(durations, having) if having is not None else None,
        parity=_parity(columns[group_by], durations, having) if having is not None and group_by else None,
    )


def _case_columns(cases: Cases, table: Table, mapping: ColumnMapping) -> dict[str, dict[str, str]]:
    """Le colonne del file che dividono i casi in gruppi, con il valore di ogni caso.

    Si leggono dal file: il consulente non deve abbinarle prima. Restano fuori quelle
    gia' usate per caso, passo e tempi, quelle che cambiano dentro il caso e quelle con
    quasi un valore per caso.
    """
    used = {*mapping.case_id, *mapping.activity, mapping.start, mapping.enable, mapping.end, mapping.timestamp, mapping.lifecycle}
    found: dict[str, dict[str, str]] = {}
    for position, column in enumerate(table.header):
        if column in used:
            continue
        values: dict[str, str] = {}
        changing = 0
        for case, events in cases.items():
            seen = {table.rows[event.source_row - 2][position].strip() for event in events if event.source_row} - {""}
            changing += len(seen) > 1
            if changing > len(cases) * MAX_CHANGING_SHARE:
                break
            # Un caso con due valori non sta in un gruppo solo: resta senza valore, non se ne sceglie uno.
            values[case] = seen.pop() if len(seen) == 1 else ""
        else:
            sizes = [size for value, size in Counter(values.values()).items() if value and size >= MIN_GROUP_CASES]
            if len(sizes) > 1 and sum(sizes) >= len(cases) * MIN_COVERED_SHARE:
                found[column] = values
    return found


def _between(cases: Cases, first: str, then: str) -> tuple[dict[str, float], int]:
    """Secondi dalla prima esecuzione di ``first`` alla prima di ``then`` che la segue, per caso."""
    waits: dict[str, float] = {}
    unfinished = 0
    for case, events in cases.items():
        begin = next((position for position, event in enumerate(events) if event.activity == first), None)
        if begin is None:
            continue
        after = next((event for event in events[begin + 1:] if event.activity == then), None)
        if after is None:
            unfinished += 1
        else:
            waits[case] = max(0.0, (after.end - events[begin].end).total_seconds())
    return waits, unfinished


def _repeats(names: dict[str, list[str]]) -> tuple[Repeat, ...]:
    cases: Counter[str] = Counter()
    extra: Counter[str] = Counter()
    for activities in names.values():
        for activity, times in Counter(activities).items():
            if times > 1:
                cases[activity] += 1
                extra[activity] += times - 1
    return tuple(Repeat(activity, count, extra[activity]) for activity, count in cases.most_common())


def _groups(
    values: dict[str, str], durations: dict[str, float], waits: dict[str, float], repeated: set[str],
    having: set[str] | None,
) -> tuple[tuple[Group, ...], int]:
    members: dict[str, list[str]] = {}
    for case in durations:
        if values[case]:
            members.setdefault(values[case], []).append(case)
    ordered = sorted(members.items(), key=lambda item: (-len(item[1]), item[0]))
    groups: list[Group] = []
    for value, inside in ordered[:MAX_GROUPS]:
        duration = _spread([durations[case] for case in inside])
        if duration is None or len(inside) < MIN_GROUP_CASES:
            break
        measured = [waits[case] for case in inside if case in waits]
        groups.append(Group(
            value=value,
            duration=duration,
            transition=_spread(measured) if len(measured) >= MIN_GROUP_CASES else None,
            repeated_share=sum(case in repeated for case in inside) / len(inside),
            step_share=None if having is None else sum(case in having for case in inside) / len(inside),
        ))
    return tuple(groups), len(ordered) - len(groups)


def _effect(durations: dict[str, float], having: set[str]) -> Effect | None:
    with_step = [seconds for case, seconds in durations.items() if case in having]
    without = [seconds for case, seconds in durations.items() if case not in having]
    if min(len(with_step), len(without)) < MIN_GROUP_CASES:
        return None
    return Effect(
        cases_with=len(with_step),
        cases_without=len(without),
        typical=median(with_step) - median(without),
        average=fmean(with_step) - fmean(without),
    )


def _parity(values: dict[str, str], durations: dict[str, float], having: set[str]) -> ParityEffect | None:
    inside: dict[str, dict[str, float]] = {}
    for case, seconds in durations.items():
        if values[case]:
            inside.setdefault(values[case], {})[case] = seconds
    effects = [effect for group in inside.values() if (effect := _effect(group, having))]
    if not effects:
        return None
    weight = sum(effect.cases_with for effect in effects)
    return ParityEffect(
        groups=len(effects),
        cases_with=weight,
        cases_without=sum(effect.cases_without for effect in effects),
        typical=sum(effect.typical * effect.cases_with for effect in effects) / weight,
        average=sum(effect.average * effect.cases_with for effect in effects) / weight,
    )


def _spread(values: list[float]) -> Spread | None:
    if not values:
        return None
    ordered = sorted(values)
    place = (len(ordered) - 1) * 0.9
    low = int(place)
    high = min(low + 1, len(ordered) - 1)
    return Spread(
        cases=len(ordered),
        typical=median(ordered),
        average=fmean(ordered),
        p90=ordered[low] + (ordered[high] - ordered[low]) * (place - low),
    )
