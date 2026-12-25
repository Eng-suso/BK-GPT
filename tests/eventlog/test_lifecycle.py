"""Il ciclo di vita intero di un'attivita': pianificata, avviata, sospesa, ripresa, completata o interrotta."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from backend.eventlog.kpi import summarize
from backend.eventlog.mapping import ColumnMapping, LifecycleValue, apply_mapping
from backend.eventlog.ocel_writing import from_table
from backend.eventlog.readers import Table

START = datetime(2026, 1, 5, 8, tzinfo=timezone.utc)
HOUR = 3600


def _read(steps: str, **choices):
    """Un caso, un passaggio all'ora: ``"schedule start complete"``."""
    return _table([("C1", "Verifica", step) for step in steps.split()], **choices)


def _table(rows: list[tuple[str, str, str]], **choices):
    written = tuple(
        (case, activity, "" if step == "-" else step, (START + timedelta(hours=hour)).isoformat())
        for hour, (case, activity, step) in enumerate(rows)
    )
    mapping = ColumnMapping(case_id=("caso",), activity=("passo",), timestamp="quando", lifecycle="fase", **choices)
    return apply_mapping(Table(("caso", "passo", "fase", "quando"), written, "csv"), mapping)


def _hours(event) -> tuple:
    def hour(moment):
        return None if moment is None else (moment - START).total_seconds() / HOUR

    return hour(event.enabled), hour(event.start), hour(event.end), event.paused() / HOUR


def _issues(report) -> dict[str, int]:
    return {issue.code: issue.count for issue in report.issues}


def test_a_suspended_activity_has_its_waiting_and_its_work_apart():
    log, report = _read("schedule assign start suspend resume suspend resume complete")
    assert [_hours(event) for event in log.events] == [(0, 2, 7, 2)]
    assert _issues(report) == {}
    summary = summarize(log)
    # Due ore di coda, due di sospensione, tre di lavoro.
    assert (summary["cycle"]["avg"], summary["waiting"]["avg"], summary["processing"]["avg"], summary["paused"]["avg"]) == (
        7 * HOUR, 4 * HOUR, 3 * HOUR, 2 * HOUR)


@pytest.mark.parametrize("last", ["complete", "ate_abort"])
def test_a_suspension_still_open_lasts_until_the_end(last):
    log, _ = _read(f"start suspend {last}", lifecycle_values=(LifecycleValue(value="ate_abort", phase="complete"),))
    assert [_hours(event) for event in log.events] == [(None, 0, 2, 1)]


@pytest.mark.parametrize(("steps", "code"), [
    ("schedule start suspend ate_abort", "interrupted"),
    ("schedule withdraw", "cancelled"),
    ("autoskip", "cancelled"),
    ("schedule", "never_started"),
    ("schedule start", "unpaired_start"),
    ("resume", "out_of_sequence"),
    ("suspend", "out_of_sequence"),
])
def test_what_was_not_completed_is_counted_and_left_out(steps, code):
    log, report = _read(steps + " complete") if code == "out_of_sequence" else _read(steps)
    assert len(log.events) == (code == "out_of_sequence")
    assert _issues(report) == {code: 1}
    assert report.rows_excluded == 1


def test_a_second_start_resumes_an_announced_activity_but_opens_a_new_one_otherwise():
    log, report = _read("schedule start suspend start complete")
    assert ([_hours(event) for event in log.events], _issues(report)) == ([(0, 1, 4, 1)], {})
    log, report = _read("start start complete complete")
    assert [_hours(event)[1:3] for event in log.events] == [(0, 2), (1, 3)]


def test_activities_and_cases_do_not_share_their_steps():
    log, report = _table([
        ("C1", "Verifica", "start"), ("C2", "Verifica", "start"), ("C1", "Paga", "start"),
        ("C2", "Verifica", "complete"), ("C1", "Paga", "complete"), ("C1", "Verifica", "complete"),
    ])
    assert {(event.case_id, event.activity): _hours(event)[1:3] for event in log.events} == {
        ("C1", "Verifica"): (0, 5), ("C2", "Verifica"): (1, 3), ("C1", "Paga"): (2, 4)}
    assert report.issues == []


def test_the_consultant_gives_a_meaning_to_the_words_of_the_company():
    steps = "Presa Chiusa"
    _, report = _read(steps)
    assert _issues(report) == {"unknown_lifecycle": 2}
    assert [(one.value, one.rows, one.phase) for one in report.lifecycle] == [("Presa", 1, None), ("Chiusa", 1, None)]
    log, report = _read(steps, lifecycle_values=(
        LifecycleValue(value="Presa", phase="start"), LifecycleValue(value="Chiusa", phase="complete")))
    assert [_hours(event)[1:3] for event in log.events] == [(0, 1)]
    assert [one.phase for one in report.lifecycle] == ["start", "complete"]


def test_a_value_can_be_set_aside():
    log, report = _read("start nota complete", lifecycle_values=(LifecycleValue(value="nota", phase="ignore"),))
    assert (len(log.events), report.issues) == (1, [])


def test_a_row_without_a_value_is_something_that_happened():
    log, _ = _read("- start -")
    assert [_hours(event)[1:3] for event in log.events] == [(None, 0), (1, 2)]


def test_the_meanings_need_their_column():
    with pytest.raises(ValidationError, match="ciclo di vita"):
        ColumnMapping(case_id=("c",), activity=("a",), timestamp="t", lifecycle_values=(LifecycleValue(value="x", phase="start"),))


def test_the_time_on_hold_leaves_with_the_export():
    rows = (("C1", "Verifica", "start", "2026-01-05T08:00:00Z"), ("C1", "Verifica", "suspend", "2026-01-05T09:00:00Z"),
            ("C1", "Verifica", "resume", "2026-01-05T12:00:00Z"), ("C1", "Verifica", "complete", "2026-01-05T13:00:00Z"))
    table = Table(("caso", "passo", "fase", "quando"), rows, "csv")
    mapping = ColumnMapping(case_id=("caso",), activity=("passo",), timestamp="quando", lifecycle="fase")
    exported = from_table(apply_mapping(table, mapping)[0], table, mapping)
    assert dict(exported.events[0].values)["suspended"] == "10800.0"
    assert exported.event_types["Verifica"]["suspended"] == "float"
