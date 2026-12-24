"""Dove guardare per primo: lotti, ricorrenze, esecuzioni registrate su piu' casi, scostamenti per impatto.

- **Lotto**: la stessa attivita' su almeno ``MIN_BATCH`` casi nello stesso minuto, per la stessa
  risorsa. Quando le attivita' si fanno a lotti, un caso aspetta il lotto e non la persona.
- **Esecuzione condivisa**: un documento con piu' righe registra lo stesso evento su ogni caso.
  Con la colonna che lo identifica si contano le esecuzioni vere, non le righe.
- **Scostamento**: i casi in cui un'attivita' c'e', o si ripete, contro gli altri: quanti sono e
  quanto durano in piu'. E' una differenza osservata, non una causa.

Un log che registra solo il giorno non dice i minuti: li' i lotti non si misurano, e lo si dichiara.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from statistics import median
from typing import Literal
from zoneinfo import ZoneInfo

from backend.eventlog.comparisons import MIN_GROUP_CASES, Cases, UnknownChoice, case_columns, combined
from backend.eventlog.kpi import case_durations
from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.model import CanonicalEvent, EventLog, last_event
from backend.eventlog.readers import Table

MIN_BATCH = 3
#: Un gestionale che registra solo la data scrive uno di questi orari, quasi sempre.
NO_CLOCK = ((0, 0), (23, 59))
NO_CLOCK_SHARE = 0.9
#: Sotto queste esecuzioni un ritmo non si vede.
MIN_EXECUTIONS = 20
MAX_DEVIATIONS = 20
#: I casi di uno stesso documento nascono insieme, almeno in questa quota: un numero di riga si ripete
#: su documenti che non c'entrano fra loro.
MIN_BORN_TOGETHER = 0.3

DeviationKind = Literal["present", "repeated"]


@dataclass(frozen=True, slots=True)
class Recurrence:
    activity: str
    executions: int
    #: Esecuzioni distinte: le righe con lo stesso documento, momento e risorsa sono una. ``None`` senza una colonna scelta.
    distinct: int | None
    #: Il log registra solo la data: i lotti non si misurano.
    day_only: bool
    batches: int
    #: Quota di esecuzioni fatte in un lotto.
    batched_share: float
    #: Casi in un lotto, di solito.
    batch_size: float | None
    #: Secondi fra un lotto e il successivo, di solito.
    batch_every: float | None
    #: Quota di esecuzioni per giorno della settimana, da lunedi'.
    weekdays: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class Deviation:
    kind: DeviationKind
    activity: str
    cases: int
    share: float
    #: Secondi in piu' di durata mediana rispetto agli altri casi.
    extra: float
    #: ``extra`` per ogni caso con lo scostamento: ordina la lista, non e' tempo recuperabile.
    impact: float
    #: I segmenti in cui il confronto si e' potuto fare; ``None`` senza segmentazione.
    segments: int | None


@dataclass(frozen=True, slots=True)
class Diagnostics:
    cases: int
    concluded: int
    closed_by: tuple[str, ...]
    #: Le colonne che possono dire quali casi stanno nello stesso documento.
    shared_columns: tuple[str, ...]
    segment_columns: tuple[str, ...]
    recurrences: tuple[Recurrence, ...]
    deviations: tuple[Deviation, ...]


def diagnose(
    log: EventLog, table: Table, mapping: ColumnMapping, *,
    closed_by: Sequence[str] = (), shared_by: str | None = None, group_by: Sequence[str] = (),
) -> Diagnostics:
    """Raises: ``UnknownChoice`` per un'attivita' o una colonna che il log non ha, ``ValueError`` senza eventi."""
    if not log.events:
        raise ValueError("Il log non contiene eventi validi: nessuna diagnosi da fare.")
    cases = log.cases()
    counted = Counter(event.activity for event in log.events)
    for step in closed_by:
        if step not in counted:
            raise UnknownChoice(f"L'attività «{step}» non è nel log.")
    closing = tuple(dict.fromkeys(closed_by)) or tuple(
        step for step, _ in Counter(last_event(events).activity for events in cases.values()).most_common(1)
    )
    columns = case_columns(cases, table, mapping)
    for column in group_by:
        if column not in columns:
            raise UnknownChoice(f"La colonna «{column}» non divide i casi in gruppi.")
    segment_of = combined([columns[column] for column in dict.fromkeys(group_by)]) if group_by else None
    shared = _shared_columns(cases, table, mapping)
    if shared_by is not None and shared_by not in shared:
        raise UnknownChoice(f"La colonna «{shared_by}» non riunisce più casi in un documento.")
    position = table.header.index(shared_by) if shared_by is not None else None

    by_activity: dict[str, list[CanonicalEvent]] = defaultdict(list)
    for event in log.events:
        by_activity[event.activity].append(event)
    names = {case: Counter(event.activity for event in events) for case, events in cases.items()}
    durations = {case: seconds for case, seconds in case_durations(log).items() if any(step in names[case] for step in closing)}
    return Diagnostics(
        cases=len(cases),
        concluded=len(durations),
        closed_by=closing,
        shared_columns=shared,
        segment_columns=tuple(columns),
        recurrences=tuple(
            _recurrence(activity, by_activity[activity], table, position, ZoneInfo(mapping.timestamps.timezone))
            for activity, count in counted.most_common() if count >= MIN_EXECUTIONS
        ),
        deviations=_deviations(durations, names, segment_of, closing),
    )


def _shared_columns(cases: Cases, table: Table, mapping: ColumnMapping) -> tuple[str, ...]:
    """Il documento e' lo stesso su tutto il caso, e in media riunisce fra uno e molti casi: non e' una categoria."""
    skipped = mapping.structure() | {mapping.resource, mapping.role, mapping.cost}
    found = []
    # Una colonna gia' usata per comporre il caso (ordine + riga) puo' essere proprio il documento.
    composed = set(mapping.case_id) if len(mapping.case_id) > 1 else set()
    for position, column in enumerate(table.header):
        if column in skipped and column not in composed:
            continue
        values = Counter[str]()
        births = Counter[tuple[str, datetime]]()
        changing = 0
        for events in cases.values():
            seen = {table.rows[event.source_row - 2][position].strip() for event in events if event.source_row} - {""}
            changing += len(seen) > 1
            if len(seen) == 1:
                value = seen.pop()
                values[value] += 1
                births[value, _minute(events[0].end)] += 1
        if values and not changing and 1 < values.total() / len(values) and len(values) > len(cases) ** 0.5:
            several = sum(count for count in values.values() if count > 1)
            if sum(count for count in births.values() if count > 1) >= several * MIN_BORN_TOGETHER:
                found.append(column)
    return tuple(found)


def _minute(moment: datetime) -> datetime:
    return moment.replace(second=0, microsecond=0)


def _recurrence(activity: str, events: list[CanonicalEvent], table: Table, position: int | None, zone: ZoneInfo) -> Recurrence:
    local = [event.end.astimezone(zone) for event in events]
    day_only = sum((moment.hour, moment.minute) in NO_CLOCK for moment in local) >= len(events) * NO_CLOCK_SHARE
    together: dict[tuple[datetime, str | None], set[str]] = defaultdict(set)
    rows: Counter[tuple[datetime, str | None]] = Counter()
    for event in events:
        key = (_minute(event.end), event.resource)
        together[key].add(event.case_id)
        rows[key] += 1
    batches = {} if day_only else {key: cases for key, cases in together.items() if len(cases) >= MIN_BATCH}
    moments = sorted({moment for moment, _ in batches})
    gaps = [(later - earlier).total_seconds() for earlier, later in zip(moments, moments[1:], strict=False)]
    days = Counter(moment.weekday() for moment in local)
    distinct = None
    if position is not None:
        # Senza documento la riga vale per se'.
        distinct = len({
            (table.rows[event.source_row - 2][position].strip() or event.case_id, event.end, event.resource)
            for event in events if event.source_row
        })
    return Recurrence(
        activity=activity,
        executions=len(events),
        distinct=distinct,
        day_only=day_only,
        batches=len(batches),
        batched_share=sum(rows[key] for key in batches) / len(events),
        batch_size=median(len(cases) for cases in batches.values()) if batches else None,
        batch_every=median(gaps) if gaps else None,
        weekdays=tuple(days[day] / len(events) for day in range(7)),
    )


def _deviations(
    durations: dict[str, float], names: dict[str, Counter[str]], segment_of: dict[str, str] | None, closing: Sequence[str]
) -> tuple[Deviation, ...]:
    having: dict[tuple[DeviationKind, str], set[str]] = defaultdict(set)
    for case in durations:
        for activity, times in names[case].items():
            # Chi chiude il caso c'e' sempre: e' il suo finale, non uno scostamento.
            if activity not in closing:
                having["present", activity].add(case)
            if times > 1:
                having["repeated", activity].add(case)
    found = []
    for (kind, activity), cases in having.items():
        # Se ce l'hanno quasi tutti e' il processo; lo scostamento sarebbe non averla.
        if len(cases) > len(durations) / 2:
            continue
        measured = _extra(durations, cases, segment_of)
        if measured is not None and measured[0] > 0:
            extra, segments, inside = measured
            found.append(Deviation(kind, activity, inside, inside / len(durations), extra, extra * inside, segments))
    return tuple(sorted(found, key=lambda item: -item.impact)[:MAX_DEVIATIONS])


def _extra(durations: dict[str, float], cases: set[str], segment_of: dict[str, str] | None) -> tuple[float, int | None, int] | None:
    """Differenza fra le mediane, segmento per segmento se si e' scelto, pesata sui casi con lo scostamento."""
    parts: dict[str, tuple[list[float], list[float]]] = defaultdict(lambda: ([], []))
    for case, seconds in durations.items():
        segment = segment_of[case] if segment_of is not None else "*"
        if segment:
            parts[segment][case not in cases].append(seconds)
    usable = [(ones, others) for ones, others in parts.values() if min(len(ones), len(others)) >= MIN_GROUP_CASES]
    if not usable:
        return None
    inside = sum(len(ones) for ones, _ in usable)
    extra = sum((median(ones) - median(others)) * len(ones) for ones, others in usable) / inside
    return extra, len(usable) if segment_of is not None else None, inside
