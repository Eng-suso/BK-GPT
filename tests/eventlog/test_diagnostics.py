"""Lotti, esecuzioni condivise e scostamenti su un processo di manutenzione."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.diagnostics import diagnose
from backend.eventlog.mapping import ColumnMapping, TimestampFormat, apply_mapping
from backend.eventlog.readers import Table

MAPPING = ColumnMapping(case_id=("intervento",), activity=("fase",), end="quando", resource="chi", timestamps=TimestampFormat(timezone="UTC"))
MONDAY = datetime(2026, 1, 5, 9)
DAY = 86_400


def _log():
    """60 interventi, 4 per ordine di lavoro. «Chiude» a lotti il venerdi'; «Attende ricambio» allunga di 7 giorni; «Avvisa» ha solo la data."""
    rows = []
    for number in range(60):
        order, week = number // 4, number // 4
        start = MONDAY + timedelta(weeks=week, minutes=7 * week)
        slow = number % 5 == 0
        steps = [
            ("Apre", start, f"p{number}"), ("Avvisa", start.replace(hour=0, minute=0) + timedelta(days=1), "sistema"),
            *([("Attende ricambio", start + timedelta(days=2), f"p{number}")] if slow else []),
            ("Chiude", (MONDAY + timedelta(weeks=week + slow, days=4)).replace(hour=18, minute=0), "sistema"),
        ]
        rows += [(f"i{number}", step, when.isoformat(), who, f"OL{order}", "nord" if number % 2 else "sud", f"{number % 4 * 10 + number // 20}") for step, when, who in steps]
    table = Table(header=("intervento", "fase", "quando", "chi", "ordine di lavoro", "zona", "riga"), rows=tuple(rows))
    return apply_mapping(table, MAPPING)[0], table, MAPPING


def test_batches_their_rhythm_and_the_shared_executions() -> None:
    found = diagnose(*_log(), shared_by="ordine di lavoro")
    assert found.shared_columns == ("ordine di lavoro",)
    by_name = {item.activity: item for item in found.recurrences}
    closing = by_name["Chiude"]
    assert closing.batched_share > 0.9 and closing.batch_every == 7 * DAY and closing.weekdays[4] == 1
    # Quattro interventi dello stesso ordine, chiusi insieme, sono una chiusura sola: meno righe che esecuzioni.
    assert closing.distinct is not None and closing.distinct < closing.executions == 60
    assert by_name["Apre"].batches == 0 and by_name["Apre"].distinct == 60


def test_a_log_with_dates_only_has_no_batches() -> None:
    notice = next(item for item in diagnose(*_log()).recurrences if item.activity == "Avvisa")
    assert notice.day_only and notice.batches == 0 and notice.batch_size is None and notice.distinct is None


def test_deviations_come_by_impact_and_within_segments() -> None:
    found = diagnose(*_log(), closed_by=["Chiude"])
    assert [(item.kind, item.activity, item.cases, item.segments) for item in found.deviations] == [("present", "Attende ricambio", 12, None)]
    worst = found.deviations[0]
    assert worst.extra == pytest.approx(7 * DAY, rel=0.02) and worst.impact == pytest.approx(worst.extra * 12)
    # Sei casi per zona: troppo pochi per un confronto.
    assert diagnose(*_log(), group_by=["zona"]).deviations == ()


@pytest.mark.parametrize("choices", [{"closed_by": ["Manca"]}, {"shared_by": "zona"}, {"group_by": ["Manca"]}])
def test_choices_the_log_cannot_answer(choices: dict) -> None:
    with pytest.raises(UnknownChoice):
        diagnose(*_log(), **choices)
