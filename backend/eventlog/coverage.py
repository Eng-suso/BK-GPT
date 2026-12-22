"""Il periodo che il log copre davvero: date fuori posto e casi tagliati ai bordi.

Un'estrazione prende gli eventi fra due date. Chi era a meta' in quel momento resta
nel file senza l'inizio o senza la fine, e sembra piu' veloce di quello che e'; una
data sbagliata (1948, 2099) allunga il periodo e falsa le durate. Qui si trovano; che
cosa farne lo decide il consulente nel mapping.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from backend.eventlog.model import CanonicalEvent

#: Con meno date, o meno casi, non c'e' un «solito» da cui scostarsi.
MIN_EVENTS = 20
MIN_CASES = 10
#: Un passo apre o chiude di solito il processo se sta almeno in questa quota di casi.
USUAL_SHARE = 0.5

Cases = dict[str, list[CanonicalEvent]]


def _moments(event: CanonicalEvent) -> tuple[datetime, ...]:
    """Le date registrate di un evento: anche l'inizio puo' essere quella sbagliata."""
    return (event.end,) if event.start is None else (event.start, event.end)


def usual_period(events: Iterable[CanonicalEvent]) -> tuple[datetime, datetime] | None:
    """Prima e ultima data del log senza quelle isolate. None se le date sono poche.

    Una data e' isolata se dista dal grosso degli eventi (dal 5% al 95%) piu' di quanto
    quel grosso dura.
    """
    moments = sorted(moment for event in events for moment in _moments(event))
    if len(moments) < MIN_EVENTS:
        return None
    low, high = moments[int(len(moments) * 0.05)], moments[int(len(moments) * 0.95)]
    margin = max(high - low, timedelta(days=1))
    usual = [moment for moment in moments if low - margin <= moment <= high + margin]
    return usual[0], usual[-1]


def outside_usual(cases: Cases, period: tuple[datetime, datetime]) -> dict[str, CanonicalEvent]:
    """I casi con almeno una data fuori dal periodo solito, con il primo evento che ci cade."""
    start, end = period
    return {
        case: event for case, events in cases.items()
        if (event := next((item for item in events if any(not start <= moment <= end for moment in _moments(item))), None))
    }


def outside_dates(cases: Cases, since: date | None, until: date | None, zone: ZoneInfo) -> set[str]:
    """I casi con almeno un evento prima di ``since`` o dopo ``until`` (giorni compresi)."""
    def outside(moment: datetime) -> bool:
        day = moment.astimezone(zone).date()
        return (since is not None and day < since) or (until is not None and day > until)

    return {case for case, events in cases.items() if any(outside(moment) for event in events for moment in _moments(event))}


def cut_cases(cases: Cases, period: tuple[datetime, datetime] | None) -> tuple[set[str], set[str]]:
    """I casi probabilmente tagliati all'inizio e alla fine dell'estrazione.

    Manca un passo che apre (o chiude) il processo, e il caso comincia (o si ferma) a
    meno di una durata tipica dal bordo: lontano dal bordo e' un'altra storia, un
    percorso diverso o un caso abbandonato.
    """
    if period is None or len(cases) < MIN_CASES:
        return set(), set()
    opening = _usual_step(cases, 0)
    closing = _usual_step(cases, -1)
    whole = [
        (events[-1].end - events[0].end).total_seconds() for events in cases.values()
        if {opening, closing} - {None} <= {event.activity for event in events}
    ]
    if not whole:
        return set(), set()
    typical = timedelta(seconds=median(whole))
    start, end = period
    openings = _edge_steps([events for events in cases.values() if events[0].end - start >= typical], 0, opening)
    endings = _edge_steps([events for events in cases.values() if end - events[-1].end >= typical], -1, closing)

    def lacks(events: list[CanonicalEvent], steps: set[str]) -> bool:
        return bool(steps) and all(event.activity not in steps for event in events)

    return (
        {case for case, events in cases.items() if lacks(events, openings) and events[0].end - start < typical},
        {case for case, events in cases.items() if lacks(events, endings) and end - events[-1].end < typical},
    )


def _usual_step(cases: Cases, position: int) -> str | None:
    step, count = Counter(events[position].activity for events in cases.values()).most_common(1)[0]
    return step if count >= len(cases) * USUAL_SHARE else None


def _edge_steps(settled: list[list[CanonicalEvent]], position: int, usual: str | None) -> set[str]:
    """I passi che aprono (o chiudono) il processo: quello solito, e gli altri modi di cominciare o finire.

    Un processo puo' finire in piu' modi: pagato, oppure annullato. Lo dicono i casi
    lontani dal bordo, che nessuno ha tagliato: un passo e' un finale se, quando c'e',
    di solito dopo non succede altro.
    """
    if usual is None:
        return set()
    present = Counter(step for events in settled for step in {event.activity for event in events})
    at_edge = Counter(events[position].activity for events in settled)
    return {usual} | {
        step for step, count in at_edge.items() if count >= MIN_CASES and count >= present[step] * USUAL_SHARE
    }
