"""I numeri come li scrivono i file dei clienti."""

from __future__ import annotations

import pytest

from backend.eventlog.mapping import NumberFormat, parse_number


@pytest.mark.parametrize(("raw", "numbers", "expected"), [
    ("1234.5", NumberFormat(), 1234.5),
    ("2.6787987E7", NumberFormat(), 26_787_987.0),
    ("1e-2", NumberFormat(), 0.01),
    ("2,8E+07", NumberFormat(decimal=",", thousands="."), 28_000_000.0),
    ("1.234,50", NumberFormat(decimal=",", thousands="."), 1234.5),
    ("2.8E7", NumberFormat(decimal=",", thousands="."), None),
    ("E7", NumberFormat(), None),
    ("1E999", NumberFormat(), None),
    ("12 pezzi", NumberFormat(), None),
])
def test_a_number_is_read_in_the_format_of_the_file(raw: str, numbers: NumberFormat, expected: float | None) -> None:
    assert parse_number(raw, numbers) == expected
