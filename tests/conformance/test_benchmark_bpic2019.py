"""I valori letti nel prodotto e pubblicati nel benchmark restano quelli del calcolo indipendente."""

import json

from scripts.benchmark_bpic2019 import OUT, expected, observed, shown


def test_published_screen_values_match_the_independent_calculation() -> None:
    screen = json.loads((OUT / "screen.json").read_text(encoding="utf-8"))["screen"]

    assert observed(screen) == expected()


def test_durations_are_cut_like_the_interface() -> None:
    assert shown(84 * 86_400 + 43 * 60) == "84g"
    assert shown(86 * 86_400 + 20 * 3_600 + 59 * 60) == "86g 20h"
    assert shown(3_600 + 5 * 60) == "1h 5 min"
