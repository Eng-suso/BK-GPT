"""Le abitudini fra passi lontani: cio' che un disegno ammette e i casi non fanno mai."""

from __future__ import annotations

from collections import Counter

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.alignment import Corrections
from backend.eventlog.habits import learn

#: Chi entra da «a» esce da «x», chi entra da «b» esce da «y»: il disegno ammette anche gli incroci.
FAR = Counter({("a", "m", "n", "x"): 500, ("b", "m", "n", "y"): 500})


def test_a_choice_that_depends_on_a_far_one_is_unusual_even_if_the_drawing_allows_it():
    crossed = ("a", "m", "n", "y")
    habits = learn(FAR)

    assert Corrections(discover_adaptive(FAR)).of(crossed) == 0
    assert habits.broken_by(crossed) > 0
    assert all(habits.broken_by(case) == 0 for case in FAR)


def test_a_recording_error_does_not_cancel_a_habit():
    dirty = FAR + Counter({("a", "m", "n", "y"): 1})

    assert learn(dirty).broken_by(("a", "m", "n", "y")) > 0
    assert learn(FAR + Counter({("a", "m", "n", "y"): 100})).broken_by(("a", "m", "n", "y")) == 0


def test_few_cases_are_a_coincidence_and_not_a_habit():
    assert learn(Counter({("a", "b"): 5})).broken_by(("b", "a")) == 0


def test_an_unknown_step_breaks_nothing_and_an_empty_log_has_no_habits():
    assert learn(FAR).broken_by(("a", "m", "nuovo", "n", "x")) == 0
    assert learn(Counter()).broken_by(("a",)) == 0
