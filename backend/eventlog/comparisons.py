"""Confronti fra gruppi di casi di un log: fornitori, categorie, sedi, qualunque colonna del file.

Risponde a domande che non hanno bisogno di un disegno:

- quanto passa fra due passi;
- quali passi si ripetono nello stesso caso;
- quali gruppi di casi durano di piu';
- quanto pesa un passo **a parita' di** gruppo. Due medie diverse possono nascere
  dal fatto che un passo capita soprattutto dai fornitori lenti: qui il confronto
  con e senza il passo si fa dentro ogni gruppo, e poi si pesa.

Le durate dei casi contano solo i casi conclusi, cioe' quelli con uno dei passi che
chiudono il lavoro: un caso ancora aperto sembrerebbe veloce. Un processo puo' finire
in piu' modi (pagato, annullato): i finali rimasti fuori si dicono, e li sceglie il
consulente.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from math import sqrt
from statistics import fmean, median, variance

from backend.eventlog.kpi import case_durations, percentile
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

#: Altri finali mostrati: i piu' frequenti.
MAX_OTHER_ENDINGS = 5
#: Errori standard da ogni lato della media per un intervallo di confidenza al 95%.
Z_95 = 1.959964

#: Fra i valori di un gruppo fatto da piu' colonne.
GROUP_JOINER = " · "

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
    #: Casi in cui il secondo passo comincia dopo il primo ma finisce prima: fra i due non c'e' attesa.
    overlapping: int


@dataclass(frozen=True, slots=True)
class Ending:
    activity: str
    cases: int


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
    #: La media vera sta fra ``average`` meno e piu' questo margine, con il 95% di confidenza.
    average_margin: float


@dataclass(frozen=True, slots=True)
class ParityEffect:
    """La stessa differenza misurata dentro ogni gruppo e pesata sui casi con il passo."""

    groups: int
    cases_with: int
    cases_without: int
    typical: float
    average: float
    average_margin: float


@dataclass(frozen=True, slots=True)
class Comparison:
    cases: int
    concluded: int
    closed_by: tuple[str, ...]
    #: Con quale passo finiscono i casi non conclusi: ancora aperti, o finiti in un altro modo.
    other_endings: tuple[Ending, ...]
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
    closed_by: Sequence[str] = (),
    group_by: Sequence[str] = (),
    first: str | None = None,
    then: str | None = None,
    step: str | None = None,
) -> Comparison:
    """I confronti chiesti sul log. Le scelte non indicate restano vuote nella risposta.

    ``closed_by`` sono i passi che concludono un caso; senza, l'ultimo passo piu' frequente.
    ``group_by`` puo' avere piu' colonne: un gruppo e' una combinazione dei loro valori,
    e a parita' vuol dire a parita' di tutte insieme.

    Raises:
        UnknownChoice: una scelta cita un passo o una colonna che il log non ha.
        ValueError: il log non ha eventi validi.
    """
    if not log.events:
        raise ValueError("Il log non contiene eventi validi: niente da confrontare.")
    cases = log.cases()
    steps = tuple(name for name, _ in Counter(event.activity for event in log.events).most_common())
    for name in (*closed_by, first, then, step):
        if name is not None and name not in steps:
            raise UnknownChoice(f"Il passo «{name}» non è nel log.")
    columns = _case_columns(cases, table, mapping)
    for column in group_by:
        if column not in columns:
            raise UnknownChoice(f"La colonna «{column}» non divide i casi in gruppi confrontabili.")
    group_of = _combined([columns[column] for column in dict.fromkeys(group_by)]) if group_by else None

    endings = {case: _last(events).activity for case, events in cases.items()}
    closing = tuple(dict.fromkeys(closed_by)) or (Counter(endings.values()).most_common(1)[0][0],)
    names = {case: [event.activity for event in events] for case, events in cases.items()}
    durations = {case: seconds for case, seconds in case_durations(log).items() if not set(closing).isdisjoint(names[case])}
    repeated = {case for case, activities in names.items() if len(set(activities)) < len(activities)}
    having = {case for case in durations if step in names[case]} if step else None
    waits, unfinished, overlapping = _between(cases, first, then) if first and then else ({}, 0, 0)
    groups, other_groups = _groups(group_of, durations, waits, repeated, having) if group_of else ((), 0)

    return Comparison(
        cases=len(cases),
        concluded=len(durations),
        closed_by=closing,
        other_endings=tuple(
            Ending(activity, count)
            for activity, count in Counter(
                activity for case, activity in endings.items() if case not in durations
            ).most_common(MAX_OTHER_ENDINGS)
        ),
        steps=steps,
        columns=tuple(columns),
        repeats=_repeats(names),
        repeated_cases=len(repeated),
        transition=Transition(_spread(list(waits.values())), unfinished, overlapping) if first and then else None,
        groups=groups,
        other_groups=other_groups,
        effect=_effect(durations, having) if having is not None else None,
        parity=_parity(group_of, durations, having) if having is not None and group_of else None,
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


def _combined(columns: list[dict[str, str]]) -> dict[str, str]:
    """Il gruppo di ogni caso: i valori delle colonne scelte. Vuoto se ne manca uno."""
    return {
        case: GROUP_JOINER.join(values) if all(values := [column[case] for column in columns]) else ""
        for case in columns[0]
    }


def _last(events: list[CanonicalEvent]) -> CanonicalEvent:
    """L'evento che finisce per ultimo; a pari ora, l'ultimo del caso."""
    return max(enumerate(events), key=lambda item: (item[1].end, item[0]))[1]


def _between(cases: Cases, first: str, then: str) -> tuple[dict[str, float], int, int]:
    """Secondi dalla prima volta che ``first`` finisce alla prima volta che ``then`` finisce dopo di lui.

    Con gli inizi nel log due passi possono sovrapporsi, e ``then`` finire mentre
    ``first`` e' in corso. Non e' un'attesa di zero: quei casi si contano a parte.
    """
    waits: dict[str, float] = {}
    unfinished = overlapping = 0
    for case, events in cases.items():
        # Ordine di fine; a pari ora, quello del caso.
        done = sorted(events, key=lambda event: event.end)
        begin = next((position for position, event in enumerate(done) if event.activity == first), None)
        if begin is None:
            continue
        after = next((event for event in done[begin + 1:] if event.activity == then), None)
        if after is not None:
            waits[case] = (after.end - done[begin].end).total_seconds()
        elif any(event.activity == then for event in events[events.index(done[begin]) + 1:]):
            overlapping += 1
        else:
            unfinished += 1
    return waits, unfinished, overlapping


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
        # Differenza di due medie con varianze diverse (Welch).
        average_margin=Z_95 * sqrt(variance(with_step) / len(with_step) + variance(without) / len(without)),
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
        average_margin=sqrt(sum((effect.average_margin * effect.cases_with) ** 2 for effect in effects)) / weight,
    )


def _spread(values: list[float]) -> Spread | None:
    if not values:
        return None
    return Spread(cases=len(values), typical=median(values), average=fmean(values), p90=percentile(values, 0.9))
