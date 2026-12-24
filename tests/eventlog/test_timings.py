"""Tempi fra attivita' per popolazione e segmento, su un processo di assistenza: niente acquisti nel motore."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.mapping import ColumnMapping, TimestampFormat, apply_mapping
from backend.eventlog.readers import Table
from backend.eventlog.timings import measure_times

MAPPING = ColumnMapping(case_id=("ticket",), activity=("evento",), end="quando", timestamps=TimestampFormat(timezone="UTC"))
START = datetime(2026, 1, 1)


def _tickets():
    """Per sede: 12 risolti in 2 giorni a Roma, 10 in 4 a Bari; 3 ritirati, 1 riaperto e risolto, 2 aperti, 1 ritirato dopo la soluzione."""
    paths: list[tuple[str, list[tuple[str, float]]]] = [
        *[("Roma", [("Apre", 0), ("Assegna", 1), ("Risolve", 2)])] * 12,
        *[("Bari", [("Apre", 0), ("Assegna", 1), ("Risolve", 4)])] * 10,
        *[("Roma", [("Apre", 0), ("Ritira", 1)])] * 3,
        ("Roma", [("Apre", 0), ("Ritira", 1), ("Risolve", 6)]),
        ("Roma", [("Apre", 0), ("Risolve", 1), ("Ritira", 6)]),
        *[("", [("Apre", 0), ("Assegna", 1)])] * 2,
    ]
    rows = tuple(
        (f"T{number}", step, (START + timedelta(days=number + day)).isoformat(), site)
        for number, (site, steps) in enumerate(paths) for step, day in steps
    )
    table = Table(header=("ticket", "evento", "quando", "sede"), rows=rows)
    log, _ = apply_mapping(table, MAPPING)
    return log, table, MAPPING


def test_every_case_is_in_one_population_and_the_last_decisive_step_wins() -> None:
    found = measure_times(*_tickets(), closed_by=["Risolve"], cancelled_by=["Ritira"])
    assert found.populations == {"concluded": 23, "cancelled": 4, "open": 2}
    assert sum(found.populations.values()) == found.cases == 29


def test_times_state_their_population_and_segments() -> None:
    choices = {"closed_by": ["Risolve"], "cancelled_by": ["Ritira"], "pairs": [("Apre", "Risolve"), ("Apre", "Ritira")], "group_by": ["sede"]}
    done = measure_times(*_tickets(), population="concluded", **choices)
    solved, withdrawn = done.pairs
    assert solved.spread is not None and solved.spread.cases == 23 and solved.unfinished == 0
    assert [(s.value, s.cases, s.spread and s.spread.typical / 86400) for s in solved.segments] == [("Roma", 13, 2.0), ("Bari", 10, 4.0)]
    # Un solo tempo a Roma: si dice quanti sono, non la mediana.
    assert [(s.measured, s.spread) for s in withdrawn.segments] == [(1, None), (0, None)]
    assert withdrawn.unfinished == 22

    everyone = measure_times(*_tickets(), **choices)
    assert everyone.pairs[0].spread.cases == 24 and everyone.pairs[0].unfinished == 5
    assert everyone.unassigned == 2


def test_the_usual_ending_never_is_a_cancellation() -> None:
    assert measure_times(*_tickets(), cancelled_by=["Risolve"]).closed_by == ("Ritira",)


@pytest.mark.parametrize("choices", [
    {"pairs": [("Apre", "Manca")]}, {"cancelled_by": ["Manca"]}, {"group_by": ["Manca"]},
    {"closed_by": ["Ritira"], "cancelled_by": ["Ritira"]},
])
def test_choices_the_log_cannot_answer_are_explained(choices: dict) -> None:
    with pytest.raises(UnknownChoice):
        measure_times(*_tickets(), **choices)
