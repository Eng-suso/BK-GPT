"""Date fuori periodo e casi tagliati ai bordi: segnalati, tolti solo se il consulente lo sceglie."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from pydantic import ValidationError

from backend.eventlog.mapping import ColumnMapping, Period, QualityReport, TimestampFormat, apply_mapping
from backend.eventlog.model import EventLog
from backend.eventlog.readers import Table

MAPPING = ColumnMapping(case_id=("caso",), activity=("passo",), end="fine", timestamps=TimestampFormat(timezone="UTC"))
START = datetime(2026, 1, 1)


def _apply(cases: dict[str, list[tuple[str, datetime]]], **choices) -> tuple[EventLog, QualityReport]:
    rows = tuple((case, step, when.isoformat()) for case, events in cases.items() for step, when in events)
    return apply_mapping(Table(header=("caso", "passo", "fine"), rows=rows), MAPPING.model_copy(update=choices))


def _day(days: float) -> datetime:
    return START + timedelta(days=days)


def _whole(count: int = 40) -> dict[str, list[tuple[str, datetime]]]:
    """Un caso ogni due giorni, chiuso in dieci."""
    return {f"c{i}": [("Ordine", _day(2 * i)), ("Merce", _day(2 * i + 5)), ("Paga", _day(2 * i + 10))] for i in range(count)}


def _counts(report: QualityReport) -> dict[str, int]:
    return {issue.code: issue.count for issue in report.issues}


def test_a_complete_log_has_nothing_to_report() -> None:
    _, report = _apply(_whole())
    assert report.issues == []


def test_an_isolated_date_is_reported_and_the_usual_period_leaves_it_out() -> None:
    cases = _whole() | {"vecchio": [("Ordine", datetime(1948, 1, 26)), ("Merce", _day(5)), ("Paga", _day(10))]}
    log, report = _apply(cases)

    assert _counts(report) == {"date_outside_period": 1}
    assert report.cases == 41
    assert report.period_start is not None and report.period_start.year == 1948
    assert report.usual_start is not None and report.usual_start.date() == date(2026, 1, 1)


def test_a_wrong_start_date_counts_like_a_wrong_end_date() -> None:
    mapping = MAPPING.model_copy(update={"start": "inizio"})
    rows = [
        (case, step, (when - timedelta(hours=1)).isoformat(), when.isoformat())
        for case, events in _whole().items() for step, when in events
    ]
    rows[1] = (rows[1][0], rows[1][1], "1948-01-26T00:00:00", rows[1][3])
    table = Table(header=("caso", "passo", "inizio", "fine"), rows=tuple(rows))

    _, report = apply_mapping(table, mapping)
    assert _counts(report) == {"date_outside_period": 1}
    log, _ = apply_mapping(table, mapping.model_copy(update={"period": Period(since=date(2025, 12, 1))}))
    assert rows[1][0] not in log.cases()


def test_the_chosen_period_drops_whole_cases_and_counts_their_rows() -> None:
    cases = _whole() | {"vecchio": [("Ordine", datetime(1948, 1, 26)), ("Merce", _day(5)), ("Paga", _day(10))]}
    log, report = _apply(cases, period=Period(since=date(2026, 1, 1)))

    assert "vecchio" not in log.cases()
    assert _counts(report) == {"dropped_outside_period": 3}
    assert report.rows_read == report.events + report.rows_excluded


def test_cases_cut_at_the_edges_are_reported_then_dropped_on_request() -> None:
    cases = _whole() | {
        "gia_iniziato": [("Merce", _day(1)), ("Paga", _day(6))],
        "ancora_aperto": [("Ordine", _day(84)), ("Merce", _day(87))],
        "abbandonato": [("Ordine", _day(30)), ("Merce", _day(35))],
    }
    _, report = _apply(cases)
    assert _counts(report) == {"cut_at_start": 1, "cut_at_end": 1}

    log, dropped = _apply(cases, drop_cut_cases=True)
    # L'abbandonato si ferma lontano dal bordo: non e' tagliato, resta.
    assert "abbandonato" in log.cases()
    assert not {"gia_iniziato", "ancora_aperto"} & set(log.cases())
    assert _counts(dropped) == {"dropped_cut": 4}


def test_a_process_with_many_endings_has_no_cut_cases() -> None:
    cases = {f"c{i}": [("Ordine", _day(i)), (f"Fine {i % 4}", _day(i + 10))] for i in range(40)}
    _, report = _apply(cases)
    assert report.issues == []


def test_a_period_that_ends_before_it_starts_is_refused() -> None:
    with pytest.raises(ValidationError):
        Period(since=date(2026, 2, 1), until=date(2026, 1, 1))


def test_a_case_that_ended_in_another_way_is_not_cut() -> None:
    cancelled = {f"annullato{i}": [("Ordine", _day(3 * i)), ("Annulla", _day(3 * i + 4))] for i in range(12)}
    cases = _whole() | cancelled | {
        "annullato_ora": [("Ordine", _day(82)), ("Annulla", _day(86))],
        "ancora_aperto": [("Ordine", _day(84)), ("Merce", _day(87))],
    }
    log, report = _apply(cases, drop_cut_cases=True)

    # L'annullamento chiude il caso anche se cade vicino al bordo; la merce arrivata no.
    assert "annullato_ora" in log.cases()
    assert "ancora_aperto" not in log.cases()
    assert _counts(report) == {"dropped_cut": 2}


def test_a_few_cases_stopped_at_a_step_do_not_make_it_an_ending() -> None:
    cases = _whole() | {f"raro{i}": [("Ordine", _day(3 * i)), ("Reclamo", _day(3 * i + 4))] for i in range(3)} | {
        "reclamo_ora": [("Ordine", _day(82)), ("Reclamo", _day(86))],
    }
    log, _ = _apply(cases, drop_cut_cases=True)

    assert "reclamo_ora" not in log.cases()
