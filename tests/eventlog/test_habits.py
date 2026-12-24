"""Le abitudini di un log: cio' che un disegno ammette e i casi non fanno, o fanno di rado."""

from __future__ import annotations

from collections import Counter

import pytest


from backend.eventlog import split
from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.alignment import Corrections
from backend.eventlog.habits import learn

#: Chi entra da «a» esce da «x», chi entra da «b» esce da «y»: il disegno ammette anche gli incroci.
FAR = Counter({("a", "m", "n", "o", "x"): 500, ("b", "m", "n", "o", "y"): 500})
CROSSED = ("a", "m", "n", "o", "y")


def test_a_choice_that_depends_on_a_far_one_is_unusual_even_if_the_drawing_allows_it():
    habits = learn(FAR)

    assert Corrections(discover_adaptive(FAR)).of(CROSSED) == 0
    assert habits.unusual(CROSSED)
    assert not any(habits.unusual(case) for case in FAR)
    assert all(habits.rarity(CROSSED) > habits.rarity(case) for case in FAR)


def test_a_recording_error_does_not_cancel_a_habit_and_a_real_path_does():
    assert learn(FAR + Counter({CROSSED: 1})).unusual(CROSSED)
    assert not learn(FAR + Counter({CROSSED: 100})).unusual(CROSSED)


def test_a_rare_passage_is_rarer_than_a_common_one():
    habits = learn(Counter({("a", "b", "d"): 950, ("a", "c", "d"): 50}))

    assert habits.rarity(("a", "b", "d")) < habits.rarity(("a", "c", "d")) < habits.rarity(("a", "d", "c"))


def test_few_cases_are_a_coincidence_and_not_a_habit():
    assert not learn(Counter({("a", "b"): 5})).unusual(("b", "a"))


def test_unknown_steps_and_empty_logs_are_accepted():
    assert learn(FAR).rarity(("a", "m", "nuovo", "n", "o", "x")) > 0
    assert not learn(Counter()).unusual(("a",))


def test_the_same_log_always_teaches_the_same():
    assert learn(FAR).limit == learn(FAR).limit
    assert (learn(FAR).rules == learn(FAR).rules).all()


def test_a_log_with_very_many_steps_keeps_the_rules_of_the_frequent_ones():
    rare = Counter({(f"raro {n}", f"raro {n + 1}"): 1 for n in range(0, 2_000, 2)})
    habits = learn(FAR + rare)

    assert len(habits.known) == 100 and {"a", "b", "x", "y"} <= habits.known.keys()
    assert habits.rarity(CROSSED) > habits.rarity(("a", "m", "n", "o", "x"))


@pytest.mark.parametrize("detail", ["essential", "balanced", "detailed"])
def test_a_drawing_is_remembered_without_keeping_the_cases(detail):
    split._DRAWN.clear()
    first = split._drawn(FAR, detail)

    assert split._drawn(Counter(dict(reversed(FAR.items()))), detail) is first
    assert all(isinstance(key, bytes) for key in split._DRAWN)
