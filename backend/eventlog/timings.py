"""Tempi fra coppie di attivita', per popolazione di casi e per segmento.

Un tempo medio non vuol dire niente senza sapere su quali casi e' calcolato. Qui ogni
caso sta in una popolazione sola, decisa dalle attivita' che il consulente indica:

- **concluso**: ha una delle attivita' che chiudono il lavoro;
- **annullato**: ha una delle attivita' che lo annullano; se ha anche una chiusura, vale
  l'ultima delle due;
- **aperto**: non ha ne' l'una ne' l'altra.

Ogni tempo va dalla prima esecuzione della prima attivita' alla prima esecuzione della
seconda che finisce dopo; i casi che non l'hanno si contano a parte.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, get_args

from backend.eventlog.comparisons import (
    MAX_GROUPS,
    MIN_GROUP_CASES,
    Cases,
    Spread,
    UnknownChoice,
    between,
    case_columns,
    combined,
    spread_of,
)
from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.model import CanonicalEvent, EventLog, last_event
from backend.eventlog.readers import Table

Population = Literal["concluded", "cancelled", "open"]
POPULATIONS: tuple[Population, ...] = get_args(Population)
MAX_PAIRS = 8


@dataclass(frozen=True, slots=True)
class SegmentTime:
    value: str
    #: Casi del segmento nella popolazione scelta.
    cases: int
    #: ``None`` sotto ``MIN_GROUP_CASES`` tempi misurati: una mediana direbbe poco.
    spread: Spread | None
    measured: int


@dataclass(frozen=True, slots=True)
class PairTime:
    first: str
    then: str
    spread: Spread | None
    #: Casi con la prima attivita' ma senza la seconda dopo di lei.
    unfinished: int
    overlapping: int
    segments: tuple[SegmentTime, ...]


@dataclass(frozen=True, slots=True)
class Timings:
    cases: int
    closed_by: tuple[str, ...]
    cancelled_by: tuple[str, ...]
    #: Quanti casi in ognuna: la somma e' ``cases``.
    populations: dict[Population, int]
    steps: tuple[str, ...]
    columns: tuple[str, ...]
    pairs: tuple[PairTime, ...]
    #: Segmenti con meno di ``MIN_GROUP_CASES`` casi, o oltre i piu' numerosi.
    other_segments: int
    #: Casi della popolazione senza un valore, o con due valori diversi, nelle colonne scelte.
    unassigned: int


def measure_times(
    log: EventLog, table: Table, mapping: ColumnMapping, *,
    pairs: Sequence[tuple[str, str]] = (), population: Population | None = None,
    closed_by: Sequence[str] = (), cancelled_by: Sequence[str] = (), group_by: Sequence[str] = (),
) -> Timings:
    """I tempi chiesti. Senza ``population`` su tutti i casi; senza ``closed_by`` chiude l'ultima attivita' piu' frequente.

    Raises:
        UnknownChoice: un'attivita' o una colonna che il log non ha, o la stessa attivita' che chiude e annulla.
        ValueError: il log non ha eventi validi.
    """
    if not log.events:
        raise ValueError("Il log non contiene eventi validi: nessun tempo da misurare.")
    cases = log.cases()
    steps = tuple(name for name, _ in Counter(event.activity for event in log.events).most_common())
    for name in (*closed_by, *cancelled_by, *(step for pair in pairs for step in pair)):
        if name not in steps:
            raise UnknownChoice(f"L'attività «{name}» non è nel log.")
    cancelling = tuple(dict.fromkeys(cancelled_by))
    closing = tuple(dict.fromkeys(closed_by)) or _usual_ending(cases, cancelling)
    if both := set(closing) & set(cancelling):
        raise UnknownChoice(f"L'attività «{sorted(both)[0]}» non può sia concludere sia annullare un caso.")
    placed = {case: _population(events, closing, cancelling) for case, events in cases.items()}
    chosen = {case: events for case, events in cases.items() if population is None or placed[case] == population}

    columns = case_columns(cases, table, mapping)
    for column in group_by:
        if column not in columns:
            raise UnknownChoice(f"La colonna «{column}» non divide i casi in gruppi.")
    segment_of = combined([columns[column] for column in dict.fromkeys(group_by)]) if group_by else {}
    sizes = Counter(segment for case in chosen if (segment := segment_of.get(case)))
    ordered = sorted(sizes.items(), key=lambda item: (-item[1], item[0]))
    shown = [(segment, size) for segment, size in ordered if size >= MIN_GROUP_CASES][:MAX_GROUPS]
    counted = Counter(placed.values())
    return Timings(
        cases=len(cases),
        closed_by=closing,
        cancelled_by=cancelling,
        populations={name: counted[name] for name in POPULATIONS},
        steps=steps,
        columns=tuple(columns),
        pairs=tuple(_pair(chosen, first, then, segment_of, shown) for first, then in pairs),
        other_segments=len(sizes) - len(shown),
        unassigned=len(chosen) - sizes.total() if group_by else 0,
    )


def _usual_ending(cases: Cases, cancelling: Sequence[str]) -> tuple[str, ...]:
    endings = Counter(last_event(events).activity for events in cases.values())
    return tuple(name for name, _ in endings.most_common() if name not in cancelling)[:1]


def _population(events: list[CanonicalEvent], closing: Sequence[str], cancelling: Sequence[str]) -> Population:
    decisive = [event for event in events if event.activity in closing or event.activity in cancelling]
    if not decisive:
        return "open"
    return "cancelled" if last_event(decisive).activity in cancelling else "concluded"


def _pair(
    cases: Cases, first: str, then: str, segment_of: dict[str, str], shown: Sequence[tuple[str, int]]
) -> PairTime:
    waits, unfinished, overlapping = between(cases, first, then)
    inside: dict[str, list[float]] = {}
    for case, seconds in waits.items():
        inside.setdefault(segment_of.get(case, ""), []).append(seconds)
    return PairTime(
        first=first,
        then=then,
        spread=spread_of(list(waits.values())),
        unfinished=unfinished,
        overlapping=overlapping,
        segments=tuple(
            SegmentTime(
                value=value,
                cases=size,
                spread=spread_of(found) if len(found := inside.get(value, [])) >= MIN_GROUP_CASES else None,
                measured=len(found),
            )
            for value, size in shown
        ),
    )
