"""Le inefficienze che un event log mostra, con quante volte succedono in un anno.

- **Ripetizione**: la stessa attivita' rifatta nello stesso caso. Si contano le esecuzioni oltre la
  prima. Non e' sempre uno spreco: tre consegne dello stesso ordine sono tre esecuzioni legittime,
  quindi e' il consulente a dire quali voci sono inefficienze;
- **passo in piu'**: un'attivita' che c'e' in una minoranza dei casi, e i casi che ce l'hanno durano
  di piu' (``eventlog.diagnostics``).

Il minuto di lavoro si misura solo se il log registra inizio e fine. L'anno si ricava dal periodo
osservato: sotto ``SHORT_PERIOD_DAYS`` la stagionalita' non si vede, e lo si dice.

Funzioni pure: per i file grandi girano nel processo dei log (``eventlog.workbench``).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from backend.eventlog.diagnostics import diagnose
from backend.eventlog.measured import WorkingTime, activity_durations
from backend.eventlog.workbench import Prepared

DAYS_IN_YEAR = 365.25
SHORT_PERIOD_DAYS = 90
MAX_CANDIDATES = 20
#: Sotto questi casi una ripetizione e' un episodio, non un'abitudine da riportare a un anno.
MIN_REPEATING_CASES = 5

CandidateKind = Literal["repeated", "extra_step"]


@dataclass(frozen=True, slots=True)
class Candidate:
    kind: CandidateKind
    activity: str
    #: Casi in cui succede, e quota sui casi del log.
    cases: int
    share: float
    #: Episodi nel periodo osservato, e riportati a un anno.
    observed: int
    yearly: float
    #: Minuti di lavoro medi per esecuzione, e su quante si misurano; assenti senza inizio e fine.
    work_minutes: float | None
    timed: int
    #: Secondi di durata in piu' dei casi che ce l'hanno (mediane); assente se il confronto non si puo' fare.
    extra_seconds: float | None


@dataclass(frozen=True, slots=True)
class LogInefficiencies:
    cases: int
    since: datetime
    until: datetime
    days: float
    short_period: bool
    yearly_cases: float
    candidates: tuple[Candidate, ...]


def find(prepared: Prepared, *, windows: Sequence[tuple[float, float]], closed_by: Sequence[str] = ()) -> LogInefficiencies:
    """Raises: ``ValueError`` se il log non ha eventi o copre un solo istante, ``UnknownChoice`` per un finale che non c'e'."""
    log, mapping, quality = prepared.mapped()
    report = diagnose(log, prepared.table, mapping, closed_by=closed_by)
    since = quality.usual_start or min(event.start or event.end for event in log.events)
    until = quality.usual_end or max(event.end for event in log.events)
    days = (until - since).total_seconds() / 86_400
    if days < 1:
        raise ValueError("Il log copre meno di un giorno: il numero di episodi in un anno non si può stimare.")
    per_year = DAYS_IN_YEAR / days

    repeated: Counter[str] = Counter()
    repeating: Counter[str] = Counter()
    present: Counter[str] = Counter()
    having: dict[str, int] = defaultdict(int)
    cases = 0
    for events in log.cases().values():
        inside = [event for event in events if since <= event.end <= until]
        cases += bool(inside)
        for activity, times in Counter(event.activity for event in inside).items():
            present[activity] += times
            having[activity] += 1
            if times > 1:
                repeated[activity] += times - 1
                repeating[activity] += 1

    zone = ZoneInfo(mapping.timestamps.timezone)
    lasting = {
        item.target_id: item for item in activity_durations(
            log, {name: name for name in present}, WorkingTime(windows),
            lambda moment: moment.astimezone(zone).replace(tzinfo=None),
        )
    }
    extra = {(item.kind, item.activity): item.extra for item in report.deviations}

    def candidate(kind: CandidateKind, activity: str, touched: int, observed: int, seconds: float | None) -> Candidate:
        timed = lasting.get(activity)
        return Candidate(
            kind, activity, touched, touched / cases, observed, observed * per_year,
            timed.value if timed else None, timed.observations if timed else 0, seconds,
        )

    found = [
        candidate("repeated", activity, repeating[activity], times, extra.get(("repeated", activity)))
        for activity, times in repeated.items() if repeating[activity] >= MIN_REPEATING_CASES
    ]
    found += [
        candidate("extra_step", activity, having[activity], present[activity], seconds)
        for (kind, activity), seconds in extra.items() if kind == "present" and having[activity]
    ]
    # Prima chi assorbe piu' lavoro; senza durate, chi succede piu' spesso.
    found.sort(key=lambda item: (-(item.yearly * (item.work_minutes or 0)), -item.yearly, item.activity))
    return LogInefficiencies(
        cases=cases, since=since, until=until, days=days, short_period=days < SHORT_PERIOD_DAYS,
        yearly_cases=cases * per_year, candidates=tuple(found[:MAX_CANDIDATES]),
    )
