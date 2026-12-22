"""Confronti fra gruppi di casi: tempi fra i passi, ripetizioni e differenze a parita' di gruppo."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from backend.eventlog.comparisons import Comparison, UnknownChoice, compare_groups
from backend.eventlog.mapping import ColumnMapping, TimestampFormat, apply_mapping
from backend.eventlog.readers import Table

DAY = 86_400
MAPPING = ColumnMapping(case_id=("caso",), activity=("passo",), end="fine", timestamps=TimestampFormat(timezone="UTC"))
Trace = tuple[str, list[tuple[str, float]]]


def _compare(traces: list[Trace], **choices: str | None) -> Comparison:
    base = datetime(2026, 1, 5)
    rows = tuple(
        (f"c{case}", step, (base + timedelta(days=day)).isoformat(), supplier, f"c{case}")
        for case, (supplier, steps) in enumerate(traces)
        for step, day in steps
    )
    table = Table(header=("caso", "passo", "fine", "fornitore", "documento"), rows=rows)
    log, _ = apply_mapping(table, MAPPING)
    return compare_groups(log, table, MAPPING, **choices)


def _order(supplier: str, days: float, *, block: bool = False) -> Trace:
    middle = [("Sblocca", days / 2)] if block else []
    return supplier, [("Ordine", 0), *middle, ("Paga", days)]


# Il passo capita soprattutto dal fornitore lento, ma dentro ogni fornitore non cambia nulla.
CONFOUNDED = (
    [_order("lento", 100, block=True)] * 30 + [_order("lento", 100)] * 10
    + [_order("rapido", 20, block=True)] * 10 + [_order("rapido", 20)] * 30
)


def test_a_difference_that_comes_from_the_supplier_disappears_at_parity() -> None:
    result = _compare(CONFOUNDED, step="Sblocca", group_by="fornitore")

    assert result.effect is not None and result.parity is not None
    assert result.effect.typical == 80 * DAY
    assert result.parity.typical == result.parity.average == 0
    assert (result.parity.groups, result.parity.cases_with, result.parity.cases_without) == (2, 40, 40)


def test_a_real_difference_stays_at_parity() -> None:
    traces = [
        _order(supplier, days + (15 if block else 0), block=block)
        for supplier, days in (("lento", 100), ("rapido", 20))
        for block in (True, False)
        for _ in range(12)
    ]
    result = _compare(traces, step="Sblocca", group_by="fornitore")

    assert result.parity is not None
    assert result.parity.typical == pytest.approx(15 * DAY)


def test_no_parity_when_no_group_has_enough_cases_on_both_sides() -> None:
    traces = [_order("lento", 100, block=True)] * 20 + [_order("rapido", 20)] * 20
    result = _compare(traces, step="Sblocca", group_by="fornitore")

    assert result.effect is not None
    assert result.parity is None


def test_open_cases_do_not_shorten_the_durations() -> None:
    open_case: Trace = ("lento", [("Ordine", 0), ("Sblocca", 1)])
    result = _compare([*CONFOUNDED, *[open_case] * 15], group_by="fornitore")

    assert (result.cases, result.concluded, result.closed_by) == (95, 80, "Paga")
    assert [(group.value, group.duration.cases, group.duration.typical / DAY) for group in result.groups] == [
        ("lento", 40, 100), ("rapido", 40, 20),
    ]


def test_groups_tell_how_often_the_chosen_step_happens() -> None:
    result = _compare(CONFOUNDED, step="Sblocca", group_by="fornitore")
    assert {group.value: group.step_share for group in result.groups} == {"lento": 0.75, "rapido": 0.25}


def test_time_between_two_steps_follows_the_order_of_the_case() -> None:
    traces: list[Trace] = [
        ("a", [("Merce", 0), ("Fattura", 4), ("Fattura", 9)]),
        ("a", [("Fattura", 0), ("Merce", 2), ("Fattura", 8)]),
        ("a", [("Fattura", 0), ("Merce", 3)]),
        ("a", [("Fattura", 0)]),
    ]
    transition = _compare(traces, first="Merce", then="Fattura").transition

    assert transition is not None and transition.spread is not None
    assert (transition.spread.cases, transition.unfinished) == (2, 1)
    assert (transition.spread.typical, transition.spread.average) == (5 * DAY, 5 * DAY)


def test_repeated_steps_count_cases_and_extra_runs() -> None:
    result = _compare([
        ("a", [("Merce", 0), ("Merce", 1), ("Merce", 2), ("Paga", 3)]),
        ("a", [("Merce", 0), ("Merce", 1), ("Paga", 3)]),
        ("a", [("Merce", 0), ("Paga", 3)]),
    ])

    assert [(r.activity, r.cases, r.extra) for r in result.repeats] == [("Merce", 2, 3)]
    assert result.repeated_cases == 2


def test_only_columns_that_split_the_cases_are_offered() -> None:
    # Il documento ha un valore per caso: e' un identificativo, non un gruppo.
    assert _compare(CONFOUNDED).columns == ("fornitore",)


def test_unknown_choices_are_refused() -> None:
    with pytest.raises(UnknownChoice, match="Spedisci"):
        _compare(CONFOUNDED, step="Spedisci")
    with pytest.raises(UnknownChoice, match="documento"):
        _compare(CONFOUNDED, group_by="documento")
