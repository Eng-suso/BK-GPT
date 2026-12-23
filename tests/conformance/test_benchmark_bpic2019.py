"""I valori letti nel prodotto e pubblicati nel benchmark restano quelli del calcolo indipendente."""

import json

import pytest

from scripts.benchmark_bpic2019 import OUT, exact, expected, observed, shown


def test_published_screen_values_match_the_independent_calculation() -> None:
    screen = json.loads((OUT / "screen.json").read_text(encoding="utf-8"))["screen"]

    assert observed(screen) == expected()


def test_durations_are_cut_like_the_interface() -> None:
    assert shown(84 * 86_400 + 43 * 60) == "84g"
    assert shown(86 * 86_400 + 20 * 3_600 + 59 * 60) == "86g 20h"
    assert shown(3_600 + 5 * 60) == "1h 5 min"


def test_the_numbers_behind_the_screen_match_to_the_microsecond() -> None:
    values = exact()
    assert len(values) == 14
    assert {key: mine for key, (mine, _) in values.items()} == pytest.approx({key: theirs for key, (_, theirs) in values.items()}, rel=0, abs=1e-6)
