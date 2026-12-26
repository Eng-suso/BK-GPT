"""I tempi di un log a oggetti: ogni tipo di oggetto con i suoi, e quanto un oggetto fa aspettare gli altri.

Un evento con dieci articoli e' un lavoro solo: sta nella storia di ognuno, ma fra le ore lavorate conta una volta.
Le definizioni sono quelle di OPerA (Park, Adams, van der Aalst, 2022), sugli eventi con inizio e fine:

- un oggetto e' **pronto** per un evento quando finisce il suo evento precedente;
- **sincronizzazione** di un evento: dal primo oggetto pronto all'ultimo; **raccolta**: lo stesso fra quelli di un tipo;
- **attesa** di un oggetto: da quando e' pronto all'inizio dell'evento, e le sospensioni. La parte in cui un altro oggetto
  non era ancora pronto e' attesa **di altri oggetti**.

Di ogni tempo si dice la base: ``measured`` se il file scrive gli istanti che lo delimitano, ``derived`` se uno dei due e'
ricavato dall'evento precedente, ``None`` se non si puo' misurare. Un tempo che manca non vale zero.

Con un oggetto solo i numeri sono quelli di ``kpi`` e ``comparisons``: stessa durata, attesa, lavorazione, conclusione.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median
from typing import Literal
from zoneinfo import ZoneInfo

from backend.eventlog.comparisons import Spread, UnknownChoice, spread_of
from backend.eventlog.coverage import usual_period
from backend.eventlog.kpi import case_durations
from backend.eventlog.lifecycles import object_names
from backend.eventlog.linked_objects import linked_objects
from backend.eventlog.measured import WorkingTime
from backend.eventlog.model import CanonicalEvent
from backend.eventlog.object_rules import Endings, Views
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.rules import Checker, person
from backend.eventlog.workbench import Prepared

Basis = Literal["measured", "derived"]
Step = Literal["day", "week", "month"]

#: Un oggetto presente per almeno questa parte del log, che ripete le stesse attivita' almeno ``ALWAYS_REPEATS`` volte,
#: non attraversa il processo: lo accompagna (un cliente, un materiale, una persona).
ALWAYS_SHARE, ALWAYS_REPEATS = 0.5, 3.0
#: Risorse e coppie di oggetti restituite.
MAX_RESOURCES, MAX_SLOWEST = 50, 10
_DAYS, _WEEKS = 31, 366


@dataclass(frozen=True, slots=True)
class Period:
    """Gli oggetti iniziati e conclusi in un giorno, una settimana o un mese, e quelli aperti alla fine."""

    since: date
    started: int
    concluded: int
    open: int


@dataclass(frozen=True, slots=True)
class Flow:
    periods: tuple[Period, ...]
    #: Iniziati fuori dal periodo solito del log (una data sbagliata, un documento vecchio di anni): non hanno un posto nella serie.
    outside: int


@dataclass(frozen=True, slots=True)
class TypeTimes:
    name: str
    is_case: bool
    objects: int
    concluded: int
    #: Oggetti probabilmente gia' iniziati prima dell'estrazione: della durata si vede solo una parte.
    cut_at_start: int
    closed_by: tuple[str, ...]
    other_endings: tuple[tuple[str, int], ...]
    steps: tuple[str, ...]
    #: Dalla prima abilitazione all'ultima fine, sui conclusi. ``derived``: il file non scrive l'inizio della prima attivita'.
    duration: Spread | None
    duration_basis: Basis
    #: Sui conclusi che hanno l'inizio di ogni attivita'.
    waiting: Spread | None
    waiting_basis: Basis
    processing: Spread | None
    #: La parte dell'attesa in cui mancava un altro oggetto, su tutti i conclusi.
    for_others: Spread | None
    #: Quanti conclusi hanno aspettato un altro oggetto.
    waited_for_others: int


@dataclass(frozen=True, slots=True)
class Arrival:
    """Gli oggetti di un tipo davanti a un'attivita' che ne riunisce piu' d'uno."""

    object_type: str
    #: Fra il primo e l'ultimo oggetto pronto del tipo, sugli eventi che ne riuniscono almeno due.
    pooling: Spread | None
    #: Eventi in cui e' arrivato per ultimo, e di quanto dopo tutti gli altri tipi.
    last: int
    delay: Spread | None


@dataclass(frozen=True, slots=True)
class Meeting:
    """Un'attivita' in cui si incontrano piu' oggetti."""

    activity: str
    events: int
    synchronization: Spread
    arrivals: tuple[Arrival, ...]


@dataclass(frozen=True, slots=True)
class Resource:
    name: str
    #: Esecuzioni, una per evento anche se riguarda piu' oggetti.
    events: int
    #: Giorni diversi in cui ha lavorato.
    days: int
    #: Secondi con almeno un lavoro in corso; ``None`` se il file non scrive gli inizi.
    busy: float | None
    #: Secondi in cui i lavori in corso erano piu' d'uno, contati oltre il primo.
    overlapping: float | None
    #: Parte dell'orario dichiarato, fra il suo primo e ultimo evento, in cui lavorava. ``None`` senza orario o senza inizi.
    utilization: float | None
    #: Secondi lavorati fuori dall'orario dichiarato.
    outside: float | None


@dataclass(frozen=True, slots=True)
class Work:
    """Il lavoro del log, ogni evento una volta."""

    events: int
    #: Quante volte in piu' un conto oggetto per oggetto avrebbe contato quegli eventi.
    repeated: int
    #: Eventi con l'inizio, le loro ore, e quelle che il conto per oggetto avrebbe sommato in piu'.
    timed: int
    seconds: float | None
    repeated_seconds: float | None


@dataclass(frozen=True, slots=True)
class Performance:
    types: tuple[TypeTimes, ...]
    #: Tipi che accompagnano il processo e non sono fra i misurati, e tutti quelli che si possono scegliere.
    always: tuple[str, ...]
    choices: tuple[str, ...]
    step: Step
    #: Per tipo di oggetto.
    flow: dict[str, Flow]
    meetings: tuple[Meeting, ...]
    work: Work
    resources: tuple[Resource, ...]
    other_resources: int
    #: Risorse ed eventi senza una persona, su tutto il log.
    nobody: int


@dataclass(frozen=True, slots=True)
class SlowPair:
    one: str
    other: str
    seconds: float


@dataclass(frozen=True, slots=True)
class Delays:
    """Il tempo da un'attivita' di un oggetto a un'attivita' di quelli collegati."""

    #: Oggetti del primo tipo con l'attivita' di partenza.
    objects: int
    #: Quelli senza oggetti collegati, e quelli di cui i dati non dicono tutti i collegati.
    alone: int
    unclear: int
    #: Coppie arrivate, in ordine inverso (la seconda attivita' solo prima della prima) e mai arrivate.
    pairs: Spread | None
    reversed: int
    missing: int
    #: Fino all'ultimo collegato, dove sono arrivati tutti.
    whole: Spread | None
    slowest: tuple[SlowPair, ...]


@dataclass(slots=True)
class _Row:
    """Un evento del file e, per ogni tipo misurato, il primo e l'ultimo oggetto pronto."""

    event: CanonicalEvent
    ready: dict[str, tuple[float, float, int]]
    #: Quante volte sta nella storia di un oggetto.
    times: int = 0

    def last(self) -> float | None:
        return max((latest for _, latest, _ in self.ready.values()), default=None)

    def synchronization(self) -> float | None:
        """``None`` se gli oggetti gia' in corso sono meno di due: nessuno ne aspetta un altro."""
        if sum(count for *_, count in self.ready.values()) < 2:
            return None
        return max(latest for _, latest, _ in self.ready.values()) - min(first for first, *_ in self.ready.values())


def performance(
    prepared: Prepared, *, closed_by: Sequence[str] = (), endings: Endings | None = None, types: Sequence[str] = (),
    hours: Sequence[tuple[float, float]] = (),
) -> Performance:
    """I tempi del log. Senza ``types`` si misurano i tipi che attraversano il processo.

    ``closed_by`` ed ``endings`` come nelle regole; ``hours`` e' l'orario di lavoro, in secondi dal lunedi' a mezzanotte.

    Raises:
        UnknownObjectType: il log non ha oggetti di un tipo di ``types``.
    """
    chosen = tuple(sorted((name, tuple(steps)) for name, steps in (endings or {}).items()))
    key = ("performance", tuple(closed_by), chosen, tuple(types), tuple(hours))
    if key not in prepared.answers:
        prepared.answers[key] = _measure(prepared, Views(prepared, closed_by, endings or {}), types, hours)
    return prepared.answers[key]


def _measure(prepared: Prepared, views: Views, wanted: Sequence[str], hours: Sequence[tuple[float, float]]) -> Performance:
    _, mapping, _ = prepared.mapped()
    seen = {name: view for name in object_names(prepared) if (view := views.of(name)) is not None}
    if unknown := next((name for name in wanted if name not in seen), None):
        raise UnknownObjectType(f"Il log non contiene oggetti di tipo «{unknown}».")
    period = usual_period(event for view in seen.values() for event in view.log_events) or _whole(seen.values())
    always = {name for name, view in seen.items() if _accompanies(view, period)}
    # Se accompagnano tutti, il caso scelto dal consulente e' comunque cio' che si misura.
    measured = [name for name in seen if name in wanted] or [name for name in seen if name not in always] or [mapping.case_type()]
    rows = _rows({name: seen[name] for name in measured})
    zone = ZoneInfo(mapping.timestamps.timezone)
    step = _step(period)
    # Una persona lavora anche sugli oggetti che non si misurano: le sue ore non dipendono dai tipi scelti.
    everything = {event.source_row: event for view in seen.values() for event in view.log_events}
    resources, others, nobody = _resources(everything.values(), zone, hours)
    return Performance(
        types=tuple(_type_times(name, name == mapping.case_type(), seen[name], rows) for name in measured),
        always=tuple(name for name in seen if name in always and name not in measured),
        choices=tuple(seen),
        step=step,
        flow={name: _flow(seen[name], period, step, zone) for name in measured},
        meetings=_meetings(rows.values()),
        work=_work(rows.values()),
        resources=resources,
        other_resources=others,
        nobody=nobody,
    )


def _whole(views: Iterable[Checker]) -> tuple[datetime, datetime]:
    moments = [moment for view in views for event in view.log_events for moment in (event.start or event.end, event.end)]
    return min(moments), max(moments)


def _accompanies(view: Checker, period: tuple[datetime, datetime]) -> bool:
    length = (period[1] - period[0]).total_seconds()
    lives, repeats = [], []
    for events in view.cases.values():
        lives.append((events[-1].end - events[0].end).total_seconds())
        repeats.append(len(events) / len({event.activity for event in events}))
    return length > 0 and median(lives) >= length * ALWAYS_SHARE and median(repeats) >= ALWAYS_REPEATS


def _rows(views: dict[str, Checker]) -> dict[int, _Row]:
    rows: dict[int, _Row] = {}
    for name, view in views.items():
        for events in view.cases.values():
            previous: float | None = None
            for event in events:
                assert event.source_row is not None
                row = rows.get(event.source_row)
                if row is None:
                    row = rows[event.source_row] = _Row(event, {})
                row.times += 1
                if previous is not None:
                    first, latest, count = row.ready.get(name, (previous, previous, 0))
                    row.ready[name] = (min(first, previous), max(latest, previous), count + 1)
                end = event.end.timestamp()
                previous = end if previous is None else max(previous, end)
    return rows


# --------------------------------------------------------------------------- #
# Un tipo di oggetto
# --------------------------------------------------------------------------- #


def _type_times(name: str, is_case: bool, view: Checker, rows: dict[int, _Row]) -> TypeTimes:
    durations = case_durations(view.log)
    waits: list[float] = []
    works: list[float] = []
    others: list[float] = []
    waited = 0
    for case in view.concluded:
        events = view.cases[case]
        timed = all(event.start is not None for event in events)
        previous: float | None = None
        wait = work = other = 0.0
        ever = False
        for event in events:
            end = event.end.timestamp()
            begin = event.start.timestamp() if event.start else end
            ready = event.enabled.timestamp() if event.enabled else previous if previous is not None else begin
            wait += max(0.0, begin - ready) + event.paused()
            work += max(0.0, end - begin - event.paused())
            if previous is not None:
                assert event.source_row is not None
                last = rows[event.source_row].last()
                assert last is not None
                # Un oggetto arrivato a evento iniziato non ha fatto aspettare oltre l'inizio.
                missing = min(last, begin) - previous
                if missing > 0:
                    other += missing
                    ever = True
            previous = end if previous is None else max(previous, end)
        others.append(other)
        waited += ever
        if timed:
            waits.append(wait)
            works.append(work)
    first = [events[0] for events in view.cases.values()]
    return TypeTimes(
        name=name, is_case=is_case, objects=len(view.cases), concluded=len(view.concluded), cut_at_start=len(view.cut_at_start),
        closed_by=view.closed_by, other_endings=view.other_endings(), steps=view.steps,
        duration=spread_of([durations[case] for case in view.concluded]),
        duration_basis="measured" if all(event.start or event.enabled for event in first) else "derived",
        waiting=spread_of(waits),
        waiting_basis="measured" if all(event.enabled for event in view.log_events) else "derived",
        processing=spread_of(works),
        for_others=spread_of(others),
        waited_for_others=waited,
    )


def _step(period: tuple[datetime, datetime]) -> Step:
    days = (period[1] - period[0]).days
    return "day" if days <= _DAYS else "week" if days <= _WEEKS else "month"


def _flow(view: Checker, period: tuple[datetime, datetime], step: Step, zone: ZoneInfo) -> Flow:
    """Chi e' iniziato prima del periodo solito conta fra gli aperti; quanti ne restano fuori si dice."""
    first, last = (_floor(moment.astimezone(zone).date(), step) for moment in period)
    started: dict[date, int] = defaultdict(int)
    concluded: dict[date, int] = defaultdict(int)
    for case, events in view.cases.items():
        started[_floor((events[0].start or events[0].end).astimezone(zone).date(), step)] += 1
        if case in view.concluded:
            concluded[_floor(max(event.end for event in events).astimezone(zone).date(), step)] += 1
    still = sum(count for day, count in started.items() if day < first) - sum(count for day, count in concluded.items() if day < first)
    found = []
    day = first
    while day <= last:
        still += started[day] - concluded[day]
        found.append(Period(day, started[day], concluded[day], still))
        day = _next(day, step)
    return Flow(tuple(found), sum(count for since, count in started.items() if not first <= since <= last))


def _floor(day: date, step: Step) -> date:
    return day if step == "day" else day - timedelta(days=day.weekday()) if step == "week" else day.replace(day=1)


def _next(day: date, step: Step) -> date:
    return (day.replace(day=1) + timedelta(days=32)).replace(day=1) if step == "month" else day + timedelta(days=7 if step == "week" else 1)


# --------------------------------------------------------------------------- #
# Piu' oggetti insieme
# --------------------------------------------------------------------------- #


def _meetings(rows: Iterable[_Row]) -> tuple[Meeting, ...]:
    by_activity: dict[str, list[tuple[_Row, float]]] = defaultdict(list)
    for row in rows:
        gap = row.synchronization()
        if gap is not None:
            by_activity[row.event.activity].append((row, gap))
    found = []
    for activity, together in by_activity.items():
        spread = spread_of([gap for _, gap in together])
        assert spread is not None
        names = dict.fromkeys(name for row, _ in together for name in row.ready)
        found.append(Meeting(activity, len(together), spread, tuple(_arrival(name, [row for row, _ in together]) for name in names)))
    # Prima dove si perde piu' tempo in tutto.
    return tuple(sorted(found, key=lambda one: (-one.synchronization.average * one.events, one.activity)))


def _arrival(name: str, rows: list[_Row]) -> Arrival:
    pooled, delays = [], []
    for row in rows:
        if name not in row.ready:
            continue
        first, latest, count = row.ready[name]
        if count > 1:
            pooled.append(latest - first)
        rest = max((moment for other, (_, moment, _) in row.ready.items() if other != name), default=None)
        if rest is not None and latest > rest:
            delays.append(latest - rest)
    return Arrival(name, spread_of(pooled), len(delays), spread_of(delays))


def _work(rows: Iterable[_Row]) -> Work:
    events = repeated = timed = 0
    seconds = again = 0.0
    for row in rows:
        events += 1
        repeated += row.times - 1
        if row.event.start is not None:
            timed += 1
            worked = max(0.0, (row.event.end - row.event.start).total_seconds() - row.event.paused())
            seconds += worked
            again += worked * (row.times - 1)
    return Work(events, repeated, timed, seconds if timed else None, again if timed else None)


# --------------------------------------------------------------------------- #
# Chi lavora
# --------------------------------------------------------------------------- #


def _resources(events: Iterable[CanonicalEvent], zone: ZoneInfo, hours: Sequence[tuple[float, float]]) -> tuple[tuple[Resource, ...], int, int]:
    by_person: dict[str, list[CanonicalEvent]] = defaultdict(list)
    nobody = 0
    for event in events:
        name = person(event)
        if name is None:
            nobody += 1
        else:
            by_person[name].append(event)
    ordered = sorted(by_person.items(), key=lambda item: (-len(item[1]), item[0]))
    calendar = WorkingTime(hours) if hours else None
    return tuple(_resource(name, done, zone, calendar) for name, done in ordered[:MAX_RESOURCES]), max(0, len(ordered) - MAX_RESOURCES), nobody


def _resource(name: str, events: list[CanonicalEvent], zone: ZoneInfo, calendar: WorkingTime | None) -> Resource:
    days = {event.end.astimezone(zone).date() for event in events}
    # Con un inizio che manca le ore sarebbero solo una parte: non si sommano.
    if any(event.start is None for event in events):
        return Resource(name, len(events), len(days), None, None, None, None)
    spans = sorted(span for event in events for span in _worked(event))
    merged: list[tuple[datetime, datetime]] = []
    for since, until in spans:
        if merged and since <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], until))
        else:
            merged.append((since, until))
    busy = sum((until - since).total_seconds() for since, until in merged)
    overlapping = sum((until - since).total_seconds() for since, until in spans) - busy
    if calendar is None:
        return Resource(name, len(events), len(days), busy, overlapping, None, None)

    def local(moment: datetime) -> datetime:
        return moment.astimezone(zone).replace(tzinfo=None)

    inside = sum(calendar.between(local(since), local(until)) for since, until in merged)
    available = calendar.between(local(min(event.start or event.end for event in events)), local(max(event.end for event in events)))
    return Resource(name, len(events), len(days), busy, overlapping, inside / available if available else None, max(0.0, busy - inside))


def _worked(event: CanonicalEvent) -> list[tuple[datetime, datetime]]:
    """Gli intervalli di lavoro di un evento, senza le sospensioni."""
    assert event.start is not None
    spans, since = [], event.start
    for stop, again in sorted(event.pauses):
        if stop > since:
            spans.append((since, stop))
        since = max(since, again)
    if event.end > since:
        spans.append((since, event.end))
    return spans


# --------------------------------------------------------------------------- #
# Fra oggetti collegati
# --------------------------------------------------------------------------- #


def delays(prepared: Prepared, *, object_type: str, first: str, linked_type: str, then: str) -> Delays:
    """Dalla prima volta che ``first`` finisce su un oggetto alla prima volta che ``then`` finisce, da li' in poi, su ogni collegato.

    Raises:
        UnknownObjectType: il log non ha oggetti di uno dei tipi.
        UnknownChoice: i tipi sono uguali, o l'attivita' non riguarda quegli oggetti.
    """
    if object_type == linked_type:
        raise UnknownChoice("Scegli due tipi di oggetto diversi.")
    views = Views(prepared, (), {})
    mine, theirs = views.of(object_type), views.of(linked_type)
    for name, view, step in ((object_type, mine, first), (linked_type, theirs, then)):
        if view is None:
            raise UnknownObjectType(f"Il log non contiene oggetti di tipo «{name}».")
        if step not in view.steps:
            raise UnknownChoice(f"L'attività «{step}» non riguarda gli oggetti di tipo «{name}».")
    assert mine is not None and theirs is not None
    pair = linked_objects(prepared).pair(object_type, linked_type)
    ends = {code: sorted(event.end for event in events if event.activity == then) for code, events in theirs.cases.items()}
    arrived: list[SlowPair] = []
    whole: list[float] = []
    objects = alone = unclear = backwards = missing = 0
    for code, events in mine.cases.items():
        begin = min((event.end for event in events if event.activity == first), default=None)
        if begin is None:
            continue
        objects += 1
        unclear += code in pair.unclear
        others = sorted(pair.of.get(code, ()))
        if not others:
            alone += code not in pair.unclear
            continue
        waits = []
        for other in others:
            moments = ends.get(other, [])
            after = next((moment for moment in moments if moment >= begin), None)
            if after is not None:
                waits.append((after - begin).total_seconds())
                arrived.append(SlowPair(code, other, waits[-1]))
            elif moments:
                backwards += 1
            else:
                missing += 1
        if len(waits) == len(others) and code not in pair.unclear:
            whole.append(max(waits))
    slowest = sorted(arrived, key=lambda one: (-one.seconds, one.one, one.other))[:MAX_SLOWEST]
    return Delays(
        objects=objects, alone=alone, unclear=unclear, pairs=spread_of([one.seconds for one in arrived]), reversed=backwards,
        missing=missing, whole=spread_of(whole), slowest=tuple(slowest),
    )
