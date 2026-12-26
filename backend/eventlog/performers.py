"""Chi ha eseguito il lavoro: persone, bot o AI. Volumi, attivita', tempi, passaggi di mano, e come cambiano nel tempo.

Il tipo di esecutore non si deduce: viene da una colonna del file (``User``, ``Bot``) o dal consulente, che dice di
ogni valore di quella colonna che cos'e'. Un nome che lo suggerisce (``renovate[bot]``) e' solo una proposta. Finche'
nessuno lo dice, un esecutore resta «non determinato».

Ogni evento conta una volta, e sta in un tipo solo.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Literal
from zoneinfo import ZoneInfo

from backend.eventlog.comparisons import Spread, UnknownChoice, spread_of
from backend.eventlog.coverage import usual_period
from backend.eventlog.lifecycles import object_names
from backend.eventlog.model import CanonicalEvent
from backend.eventlog.object_rules import Views
from backend.eventlog.periods import Step, floor, following, step_of
from backend.eventlog.rules import person
from backend.eventlog.workbench import Prepared

Performer = Literal["person", "bot", "ai"]
#: ``unknown``: c'e' un esecutore ma non si sa di che tipo; ``nobody``: il file non dice chi.
Who = Literal["person", "bot", "ai", "unknown", "nobody"]
WHO: tuple[Who, ...] = ("person", "bot", "ai", "unknown", "nobody")

#: Valori elencati, i piu' frequenti, e attivita' per tipo.
MAX_VALUES, MAX_ACTIVITIES = 200, 10
#: Una colonna puo' dire chi ha lavorato se riempie almeno questa parte degli eventi e i suoi valori si ripetono.
_MIN_FILLED, _MIN_REPEATS, _MAX_COLUMNS = 0.2, 5, 40
#: Eventi guardati per scegliere le colonne, presi a distanza regolare.
_LOOKED = 5_000

_AI = re.compile(r"\b(ai|ia|llm|gpt|chatgpt|openai|copilot|claude|gemini|genai)\b")
_BOT = re.compile(r"\b(bot|bots|robot|rpa|batch|system|sistema|automatic\w*|automat\w*|scheduler|cron)\b")
_PERSON = re.compile(r"(user|human|person|persona|umano|utente|dipendente|employee|manual|manuale)")


@dataclass(frozen=True, slots=True)
class Performers:
    """Come si legge il tipo di esecutore. ``column`` vuota: la colonna della risorsa."""

    column: str | None = None
    kinds: Mapping[str, Performer] = field(default_factory=dict)

    @property
    def key(self) -> tuple:
        return self.column, tuple(sorted(self.kinds.items()))


@dataclass(frozen=True, slots=True)
class Value:
    """Un valore della colonna: di che tipo e', se qualcuno l'ha detto, o quale suggerisce il nome."""

    name: str
    events: int
    kind: Performer | None
    proposed: Performer | None


@dataclass(frozen=True, slots=True)
class KindWork:
    who: Who
    events: int
    #: Valori diversi della colonna.
    performers: int
    activities: tuple[tuple[str, int], ...]
    #: Da quando l'oggetto era pronto all'inizio dell'evento, una volta per evento.
    waiting: Spread | None
    #: ``None`` se il file non scrive gli inizi.
    processing: Spread | None


@dataclass(frozen=True, slots=True)
class Handover:
    """Due eventi di seguito sullo stesso caso, fatti da esecutori diversi."""

    before: Who
    after: Who
    times: int
    waiting: Spread | None


@dataclass(frozen=True, slots=True)
class PerformerPeriod:
    since: date
    events: dict[Who, int]


@dataclass(frozen=True, slots=True)
class PerformersReport:
    #: La colonna letta e quelle che si possono scegliere; ``None`` se il file non dice chi ha lavorato.
    column: str | None
    columns: tuple[str, ...]
    values: tuple[Value, ...]
    other_values: int
    events: int
    kinds: tuple[KindWork, ...]
    handovers: tuple[Handover, ...]
    step: Step
    periods: tuple[PerformerPeriod, ...]
    #: Eventi con date lontane dal periodo del log: contano sopra, non nella serie.
    outside: int


def proposed(value: str) -> Performer | None:
    """Il tipo che il nome suggerisce, da confermare."""
    words = re.sub(r"[\W_]+", " ", value.casefold()).strip()
    if _AI.search(words):
        return "ai"
    if _BOT.search(words):
        return "bot"
    return "person" if _PERSON.fullmatch(words) else None


class Reader:
    """Il valore e il tipo di esecutore di un evento."""

    def __init__(self, prepared: Prepared, performers: Performers) -> None:
        _, mapping, _ = prepared.mapped()
        self._table, self._kinds = prepared.table, dict(performers.kinds)
        self.column = performers.column or mapping.resource
        self._is_nobody = mapping.is_nobody
        self._resource = self.column == mapping.resource
        self._position = -1
        if self.column is not None:
            if self.column not in prepared.table.header:
                raise UnknownChoice(f"La colonna «{self.column}» non è nel log.")
            self._position = prepared.table.header.index(self.column)

    def values(self, event: CanonicalEvent) -> tuple[str, ...]:
        """Di solito uno; piu' d'uno se l'evento e' di piu' esecutori insieme."""
        if self._position < 0:
            return ()
        if self._resource and self._table.linked is None:
            name = person(event)
            return (name,) if name else ()
        found = (code.strip() for code in self._table.each(event, self._position))
        return tuple(sorted({code for code in found if code and not self._is_nobody(code)}))

    def who(self, values: tuple[str, ...]) -> Who:
        """Esecutori di tipi diversi insieme non fanno un tipo: l'evento resta non determinato."""
        if not values:
            return "nobody"
        kinds = {self._kinds.get(value) for value in values}
        only = kinds.pop() if len(kinds) == 1 else None
        return only or "unknown"


def on_log(prepared: Prepared, saved: Performers) -> Performers:
    """Le scelte salvate sul processo, se questo log ha la colonna di cui parlano: un altro export puo' non averla."""
    return saved if saved.column is None or saved.column in prepared.table.header else Performers()


def performers(prepared: Prepared, *, chosen: Performers, saved: bool = False) -> PerformersReport:
    """Il lavoro del log per tipo di esecutore. I passaggi di mano si contano lungo il caso.

    ``saved``: la scelta e' quella del processo, e se qui la colonna manca si legge quella della risorsa.

    Raises:
        UnknownChoice: il log non ha la colonna scelta.
    """
    if saved:
        chosen = on_log(prepared, chosen)
    key = ("performers", *chosen.key)
    if key not in prepared.answers:
        prepared.answers[key] = _report(prepared, Reader(prepared, chosen), chosen)
    return prepared.answers[key]


def _report(prepared: Prepared, reader: Reader, chosen: Performers) -> PerformersReport:
    log, mapping, _ = prepared.mapped()
    zone = ZoneInfo(mapping.timestamps.timezone)
    views = Views(prepared, (), {})
    # Ogni evento del file una volta, anche se non riguarda il caso scelto.
    rows: dict[int | None, CanonicalEvent] = {}
    for name in object_names(prepared):
        if len(rows) < len(prepared.table.rows) and (view := views.of(name)) is not None:
            rows |= {event.source_row: event for event in view.log_events}
    values = {row: reader.values(event) for row, event in rows.items()}
    who = {row: reader.who(names) for row, names in values.items()}

    waits: dict[int | None, float] = {}
    passed: dict[tuple[Who, Who], dict[tuple[int | None, int | None], float]] = defaultdict(dict)
    for events in log.cases().values():
        ready, before = None, None
        for event in events:
            begin, end = (event.start or event.end).timestamp(), event.end.timestamp()
            if ready is not None and before is not None:
                wait = max(0.0, begin - ready)
                # Con piu' oggetti pronti in momenti diversi l'evento ha aspettato dall'ultimo.
                waits[event.source_row] = min(wait, waits.get(event.source_row, wait))
                if values[before] and values[event.source_row] and values[before] != values[event.source_row]:
                    passed[who[before], who[event.source_row]][before, event.source_row] = wait
            ready, before = end if ready is None else max(ready, end), event.source_row

    count = Counter(name for names in values.values() for name in names)
    by_kind: dict[Who, list[int | None]] = defaultdict(list)
    for row, kind in who.items():
        by_kind[kind].append(row)
    period = usual_period(rows.values()) or (min(event.end for event in rows.values()), max(event.end for event in rows.values()))
    step = step_of(period)
    periods = _periods(rows, who, (period[0].astimezone(zone).date(), period[1].astimezone(zone).date()), step, zone)
    return PerformersReport(
        column=reader.column,
        columns=_columns(prepared, rows.values()),
        values=tuple(Value(name, times, chosen.kinds.get(name), proposed(name)) for name, times in count.most_common(MAX_VALUES)),
        other_values=max(0, len(count) - MAX_VALUES),
        events=len(rows),
        kinds=tuple(_work(kind, by_kind[kind], rows, values, waits) for kind in WHO if by_kind[kind]),
        handovers=tuple(sorted(
            (Handover(one, other, len(times), spread_of(list(times.values()))) for (one, other), times in passed.items()),
            key=lambda one: (-one.times, one.before, one.after),
        )),
        step=step,
        periods=periods,
        outside=len(rows) - sum(sum(one.events.values()) for one in periods),
    )


def _work(
    kind: Who, mine: list[int | None], rows: Mapping[int | None, CanonicalEvent], values: Mapping[int | None, tuple[str, ...]], waits: Mapping[int | None, float],
) -> KindWork:
    events = [rows[row] for row in mine]
    timed = [event for event in events if event.start is not None]
    return KindWork(
        who=kind, events=len(events), performers=len({name for row in mine for name in values[row]}),
        activities=tuple(Counter(event.activity for event in events).most_common(MAX_ACTIVITIES)),
        waiting=spread_of([waits[row] for row in mine if row in waits]),
        processing=spread_of([max(0.0, (event.end - event.start).total_seconds() - event.paused()) for event in timed if event.start]) if len(timed) == len(events) else None,
    )


def _periods(
    rows: Mapping[int | None, CanonicalEvent], who: Mapping[int | None, Who], period: tuple[date, date], step: Step, zone: ZoneInfo,
) -> tuple[PerformerPeriod, ...]:
    counts: dict[date, Counter[Who]] = defaultdict(Counter)
    for row, event in rows.items():
        counts[floor(event.end.astimezone(zone).date(), step)][who[row]] += 1
    found, day = [], floor(period[0], step)
    while day <= period[1]:
        found.append(PerformerPeriod(day, {kind: counts[day][kind] for kind in WHO if counts[day][kind]}))
        day = following(day, step)
    return tuple(found)


def _columns(prepared: Prepared, events: Iterable[CanonicalEvent]) -> tuple[str, ...]:
    """Le colonne che possono dire chi ha lavorato: prima la risorsa, poi quelle con valori che si riconoscono."""
    key = ("performer_columns",)
    if key in prepared.answers:
        return prepared.answers[key]
    _, mapping, _ = prepared.mapped()
    table, rows = prepared.table, list(events)
    rows = rows[::max(1, len(rows) // _LOOKED)]
    used = mapping.structure()
    found: list[tuple[bool, int, int, str]] = []
    for position, name in enumerate(table.header):
        if name in used and name != mapping.resource:
            continue
        counts: Counter[str] = Counter()
        limit = max(10, len(rows) // _MIN_REPEATS)
        for event in rows:
            counts.update({code.strip() for code in table.each(event, position)} - {""})
            if len(counts) > limit:
                break
        else:
            if len(counts) > 0 and counts.total() >= len(rows) * _MIN_FILLED:
                known = sum(times for value, times in counts.items() if proposed(value))
                found.append((name != mapping.resource, -known, position, name))
    names = tuple(name for *_, name in sorted(found)[:_MAX_COLUMNS])
    prepared.answers[key] = names
    return names
