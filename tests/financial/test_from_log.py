"""Le inefficienze che un event log mostra: ripetizioni e passi in piu', riportati a un anno."""

from __future__ import annotations

import csv
import hashlib
import io
import os
import secrets
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from random import Random

import pytest

from backend.eventlog.mapping import ColumnMapping, TimestampFormat
from backend.eventlog.workbench import LogFile, run
from backend.financial import from_log

START = datetime(2026, 1, 5, 9)
OFFICE = [(day * 86_400 + 9 * 3600, day * 86_400 + 17 * 3600) for day in range(5)]
MAPPING = ColumnMapping(
    case_id=("pratica",), activity=("passo",), start="inizio", end="fine", timestamps=TimestampFormat(timezone="UTC")
)


def _find(rows: list[tuple[str, str, datetime, int]], mapping: ColumnMapping = MAPPING, **choices):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(("pratica", "passo", "inizio", "fine"))
    writer.writerows((case, step, at.isoformat(), (at + timedelta(minutes=lasts)).isoformat()) for case, step, at, lasts in rows)
    payload = out.getvalue().encode()
    file = LogFile("log.csv", hashlib.sha256(payload).hexdigest(), len(payload), None, load=lambda: payload)
    return run(file, mapping, from_log.find, windows=OFFICE, **choices)


def _clinic(cases: int = 100, every: timedelta = timedelta(days=1)) -> list[tuple[str, str, datetime, int]]:
    """Un ambulatorio: l'esame si ripete una volta ogni quattro pazienti, il consulto allunga uno su dieci."""
    rows = []
    for n in range(cases):
        # Solo giorni feriali: le durate si misurano nell'orario di lavoro.
        day = START + every * n
        day += timedelta(days=(7 - day.weekday()) if day.weekday() > 4 else 0)
        rows += [(f"p{n}", "Accettazione", day, 5), (f"p{n}", "Esame", day + timedelta(minutes=10), 20)]
        if n % 4 == 0:
            rows.append((f"p{n}", "Esame", day + timedelta(hours=1), 20))
        if n % 10 == 0:
            rows.append((f"p{n}", "Consulto esterno", day + timedelta(hours=2), 30))
        rows.append((f"p{n}", "Dimissione", day + timedelta(hours=3 if n % 10 == 0 else 2), 5))
    return rows


def test_repeats_and_extra_steps_are_measured_and_brought_to_a_year():
    found = _find(_clinic())
    by = {(item.kind, item.activity): item for item in found.candidates}
    exam = by["repeated", "Esame"]
    assert (exam.cases, exam.observed, exam.work_minutes, exam.timed) == (25, 25, pytest.approx(20), 125)
    assert exam.yearly == pytest.approx(25 * 365.25 / found.days)
    visit = by["extra_step", "Consulto esterno"]
    assert (visit.cases, visit.share, visit.work_minutes) == (10, pytest.approx(0.1), pytest.approx(30))
    assert visit.extra_seconds == pytest.approx(3600)
    assert found.yearly_cases == pytest.approx(100 * 365.25 / found.days)
    assert not found.short_period


def test_a_short_period_is_declared():
    assert _find(_clinic(60, timedelta(hours=20))).short_period


def test_without_a_start_the_work_is_unknown_not_zero():
    found = _find(_clinic(), MAPPING.model_copy(update={"start": None}))
    assert all(item.work_minutes is None and item.timed == 0 for item in found.candidates)
    assert found.candidates


def test_a_single_repeat_is_not_a_habit():
    rows = [row for row in _clinic(40) if row[1] != "Esame"] + [("p1", "Dimissione", START + timedelta(days=3), 5)]
    assert not [item for item in _find(rows).candidates if item.kind == "repeated"]


def test_a_single_moment_cannot_become_a_year():
    with pytest.raises(ValueError, match="meno di un giorno"):
        _find([("a", "x", START, 5), ("b", "x", START, 5)])


def test_a_far_away_date_does_not_stretch_the_year():
    """Un 2099 scritto per sbaglio diviso sul periodo darebbe un caso ogni tanto."""
    rows = [*_clinic(), ("strano", "Accettazione", datetime(2099, 1, 1, 9), 5)]
    assert _find(rows).yearly_cases == pytest.approx(_find(_clinic()).yearly_cases, rel=0.02)


@pytest.mark.parametrize("_round", range(int(os.environ.get("DELIR_SECRET_ROUNDS") or 25)))
def test_unseen_logs_agree_with_a_plain_count(_round):
    seed = int(os.environ.get("DELIR_SECRET_SEED") or secrets.randbelow(10**9))
    print(f"DELIR_SECRET_SEED={seed}")
    dice = Random(seed)
    rows = [
        (f"c{case}", dice.choice("abcde"), START + timedelta(days=dice.uniform(0, 300)), 1)
        for case in range(80) for _ in range(dice.randint(1, 8))
    ]
    per_case: dict[str, Counter[str]] = defaultdict(Counter)
    for case, step, _, _ in rows:
        per_case[case][step] += 1
    expected = {
        step: (sum(c[step] > 1 for c in per_case.values()), sum(max(0, c[step] - 1) for c in per_case.values())) for step in "abcde"
    }
    found = {item.activity: (item.cases, item.observed) for item in _find(rows).candidates if item.kind == "repeated"}
    assert found == {step: counted for step, counted in expected.items() if counted[0] >= from_log.MIN_REPEATING_CASES}
