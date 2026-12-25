"""I valori della simulazione misurati su un event log.

Gli stessi parametri che si leggono nelle interviste (``parameter_proposals``), ma
contati sui casi reali: ogni quanto arriva un caso, quanto dura un'attivita', in quanti
lavorano in un ruolo, come si dividono i casi a una decisione. Stesse unita' della
bozza, stesso calendario: dichiarato e misurato si confrontano senza conversioni.

Cosa significa ogni numero:

- **arrivi**: ore di lavoro fra il primo e l'ultimo caso, diviso i casi. Le date isolate
  (un anno scritto male) restano fuori, come nel periodo del report di qualita';
- **durata**: ore di lavoro fra inizio e fine. Un'attivita' chiusa il giorno dopo non dura
  la notte. Se il lavoro si svolge soprattutto fuori calendario vale il tempo
  dell'orologio, e lo si dice;
- **persone**: quante persone diverse lavorano nel ruolo in un giorno tipico (la mediana),
  non quante ne compaiono in un anno;
- **quote dei rami**: quante volte il replay prende ogni ramo, sui soli casi che seguono il
  disegno. Un caso fuori strada non dice niente sulla decisione.

Il costo orario non si ricava: una colonna «importo» e' spesso il valore dell'ordine.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from statistics import median
from typing import Literal
from zoneinfo import ZoneInfo

from backend.eventlog.bpmn_match import normalize
from backend.eventlog.conformance import ConformanceModelError, branch_choices, repeated_steps
from backend.eventlog.model import EventLog

MeasuredKind = Literal["arrival", "duration", "headcount", "branch"]
MeasuredReason = Literal["few_cases", "outside_calendar", "partial_fit"]

#: Sotto queste osservazioni un valore si mostra ma non si inserisce da solo.
MIN_OBSERVATIONS = 10
#: Oltre questa quota di esecuzioni fuori orario, il calendario non descrive quel lavoro.
MAX_OUTSIDE = 0.1
#: Le quote dei rami valgono per il processo se almeno questi casi seguono il disegno.
MIN_FITTING_SHARE = 0.5

_DAY = 86_400.0
_WEEK = 7 * _DAY
_MONDAY = datetime(2001, 1, 1)


@dataclass(frozen=True, slots=True)
class Measured:
    kind: MeasuredKind
    target_id: str | None
    parent_id: str | None
    value: float
    #: Casi, esecuzioni, giorni o passaggi su cui si basa.
    observations: int
    reasons: tuple[MeasuredReason, ...] = ()

    @property
    def usable(self) -> bool:
        """Si puo' inserire subito, senza che il consulente scelga."""
        return not self.reasons


class WorkingTime:
    """Il tempo di lavoro fra due momenti, su un calendario settimanale.

    ``windows`` sono gli intervalli aperti in secondi dal lunedi' a mezzanotte.
    """

    def __init__(self, windows: Iterable[tuple[float, float]]) -> None:
        merged: list[list[float]] = []
        for start, end in sorted(w for w in windows if w[1] > w[0]):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        self._windows = merged
        self._starts = [start for start, _ in merged]
        self._before = [0.0]
        for start, end in merged:
            self._before.append(self._before[-1] + end - start)

    @property
    def week(self) -> float:
        return self._before[-1]

    def _elapsed(self, moment: datetime) -> float:
        weeks, seconds = divmod((moment - _MONDAY).total_seconds(), _WEEK)
        index = bisect_right(self._starts, seconds)
        worked = self._before[index]
        if index:
            worked -= max(0.0, self._windows[index - 1][1] - seconds)
        return weeks * self.week + worked

    def between(self, start: datetime, end: datetime) -> float:
        return max(0.0, self._elapsed(end) - self._elapsed(start))

    def open_at(self, moment: datetime) -> bool:
        seconds = (moment - _MONDAY).total_seconds() % _WEEK
        index = bisect_right(self._starts, seconds)
        return index > 0 and seconds <= self._windows[index - 1][1]


def measure(
    log: EventLog,
    *,
    bpmn_xml: str,
    matches: Mapping[str, str | None],
    roles: Mapping[str, tuple[str, Sequence[str]]],
    windows: Sequence[tuple[float, float]],
    timezone: str,
    since: datetime | None = None,
    until: datetime | None = None,
) -> list[Measured]:
    """I valori che il log misura. ``roles``: ruolo -> (nome, attivita' che svolge)."""
    calendar = WorkingTime(windows)
    zone = ZoneInfo(timezone)

    def local(moment: datetime) -> datetime:
        return moment.astimezone(zone).replace(tzinfo=None)

    durations = {item.target_id: item for item in activity_durations(log, matches, calendar, local)}
    # Il log non dice in quale dei suoi riquadri sta un'esecuzione: la durata vale per tutti.
    repeated = repeated_steps(bpmn_xml, {element for element in matches.values() if element})
    return [
        *_arrival(log, calendar, local, since, until),
        *durations.values(),
        *(replace(durations[owner], target_id=element) for element, owner in repeated.items() if owner in durations),
        *_people(log, matches, roles, local),
        *_branches(log, bpmn_xml, matches),
    ]


def _reasons(observations: int, *more: MeasuredReason) -> tuple[MeasuredReason, ...]:
    return (*(("few_cases",) if observations < MIN_OBSERVATIONS else ()), *more)


def _arrival(log, calendar, local, since, until) -> list[Measured]:
    starts = sorted(
        moment for events in log.cases().values()
        for moment in [events[0].enabled or events[0].start or events[0].end]
        if (since is None or moment >= since) and (until is None or moment <= until)
    )
    if len(starts) < 2:
        return []
    worked = calendar.between(local(starts[0]), local(starts[-1]))
    if worked <= 0:
        return []
    return [Measured("arrival", None, None, worked / (len(starts) - 1) / 60, len(starts), _reasons(len(starts)))]


def activity_durations(
    log: EventLog, matches: Mapping[str, str | None], calendar: WorkingTime, local: Callable[[datetime], datetime]
) -> list[Measured]:
    """Quanto dura in media ogni elemento a cui ``matches`` abbina un'attivita' del log."""
    clock: dict[str, list[float]] = defaultdict(list)
    worked: dict[str, float] = defaultdict(float)
    outside: Counter[str] = Counter()
    with_hours: set[str] = set()
    for event in log.events:
        element = matches.get(event.activity)
        if not element or event.start is None:
            continue
        start, end = local(event.start), local(event.end)
        clock[element].append(max(0.0, (end - start).total_seconds() - event.paused()))
        worked[element] += calendar.between(start, end) - sum(
            calendar.between(local(since), local(until)) for since, until in event.pauses
        )
        if not (calendar.open_at(start) and calendar.open_at(end)):
            outside[element] += 1
        if start.time() != time(0) or end.time() != time(0):
            with_hours.add(element)
    found: list[Measured] = []
    # Con le sole date non si sa quanto si e' lavorato in un giorno.
    for element in sorted(clock.keys() & with_hours):
        count = len(clock[element])
        odd = outside[element] / count > MAX_OUTSIDE
        seconds = (sum(clock[element]) if odd else worked[element]) / count
        if seconds > 0:
            more: tuple[MeasuredReason, ...] = ("outside_calendar",) if odd else ()
            found.append(Measured("duration", element, None, seconds / 60, count, _reasons(count, *more)))
    return found


def _people(log, matches, roles, local) -> list[Measured]:
    role_of = {element: role for role, (_, elements) in roles.items() for element in elements}
    days: dict[str, dict[date, set[str]]] = defaultdict(lambda: defaultdict(set))
    names: dict[str, set[str]] = defaultdict(set)
    for event in log.events:
        role = role_of.get(matches.get(event.activity) or "")
        if role is None or not event.resource:
            continue
        days[role][local(event.end).date()].add(event.resource)
        names[role].add(event.resource)
    found: list[Measured] = []
    for role in sorted(days):
        # Il log scrive l'ufficio, non le persone: contarlo darebbe sempre uno.
        if {normalize(name) for name in names[role]} == {normalize(roles[role][0])}:
            continue
        per_day = [len(people) for people in days[role].values()]
        people = max(1, round(median(per_day)))
        if people <= 1000:
            found.append(Measured("headcount", role, None, float(people), len(per_day), _reasons(len(per_day))))
    return found


def _branches(log, bpmn_xml, matches) -> list[Measured]:
    try:
        choices = branch_choices(log, bpmn_xml, matches)
    except ConformanceModelError:
        return []
    more: tuple[MeasuredReason, ...] = () if choices.fitting_share >= MIN_FITTING_SHARE else ("partial_fit",)
    found: list[Measured] = []
    for gateway, flows in sorted(choices.taken.items()):
        total = sum(flows.values())
        if not total:
            continue
        shares = {flow: round(count / total * 100, 2) for flow, count in flows.items()}
        # Le quote arrotondate devono tornare a 100: la differenza va al ramo piu' percorso.
        largest = max(shares, key=lambda flow: shares[flow])
        shares[largest] = round(shares[largest] + 100 - sum(shares.values()), 2)
        found.extend(Measured("branch", flow, gateway, share, total, _reasons(total, *more)) for flow, share in shares.items())
    return found
