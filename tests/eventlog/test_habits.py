"""Le abitudini di un log: cio' che un disegno ammette e i casi non fanno, o fanno di rado."""

from __future__ import annotations

import random
from collections import Counter

import pytest

from backend.eventlog import habits as learned
from backend.eventlog import split
from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.alignment import Corrections
from backend.eventlog.discovery import discover
from backend.eventlog.habits import learn
from backend.eventlog.trial import held_out
from scripts.benchmark_generated import measure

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


def _side_by_side(cases: int) -> Counter[tuple[str, ...]]:
    """Due rami insieme: nel primo chi entra da «a» esce da «x» e chi entra da «b» da «y»; il secondo puo' mancare."""
    draw = random.Random(3)
    log: Counter[tuple[str, ...]] = Counter()
    for _ in range(cases):
        waiting = [list(draw.choice(("amnx", "bmny"))), list("pqrst") if draw.random() < 0.7 else []]
        case = ["inizio"]
        while any(waiting):
            case.append(draw.choice([branch for branch in waiting if branch]).pop(0))
        log[(*case, "fine")] += 1
    return log


def test_a_far_choice_is_read_in_its_branch_and_not_through_the_steps_of_the_other():
    log = _side_by_side(400)
    drawing = discover_adaptive(log)
    whole, in_branches = learn(log), learn(log, drawing=drawing)
    right = ("inizio", "a", "p", "m", "q", "r", "n", "s", "t", "x", "fine")
    crossed = tuple("y" if step == "x" else step for step in right)

    def gap(habits, surprises):
        return surprises(habits, crossed) - surprises(habits, right)

    assert {branch.own for branch in in_branches.branches} == {frozenset("abmnxy"), frozenset("pqrst")}
    assert gap(whole, lambda habits, case: sum(habits._surprises(case))) < 2
    (first,) = [branch for branch in in_branches.branches if "a" in branch.own]
    assert gap(in_branches, lambda _, case: sum(found for _, found in first.surprises(case))) > 5
    assert in_branches.rarity(crossed) > in_branches.rarity(right)


def test_a_branch_left_out_weighs_like_a_branch_taken():
    habits = learn(log := _side_by_side(400), drawing=discover_adaptive(log))
    (second,) = [branch for branch in habits.branches if "p" in branch.own]

    assert sum(found for _, found in second.surprises(("inizio", "a", "m", "n", "x", "fine"))) > 1
    assert "inizio" in second.opens


@pytest.mark.parametrize("detail", ["essential", "balanced", "detailed"])
def test_a_drawing_is_remembered_without_keeping_the_cases(detail):
    split._DRAWN.clear()
    first = split._drawn(FAR, detail)

    assert split._drawn(Counter(dict(reversed(FAR.items()))), detail) is first
    assert all(isinstance(key, bytes) for key in split._DRAWN)


def test_two_linked_choices_are_learned_even_from_a_log_with_mistakes():
    # Un caso su cinque ha un errore, e nessun caso alterato dell'esame viola il legame: prima la regola si spegneva.
    found = measure(4038)

    assert found["P"] > 0.95
    assert found["N"] > 0.95


def test_the_limit_of_a_combination_is_brought_to_the_number_of_cases_it_is_learned_from(monkeypatch):
    # La prova cresce con i casi: con il limite scelto su una parte, piu' casi rifiuterebbero piu' casi veri.
    monkeypatch.setattr(learned, "_proof", lambda trial, accepts: 40.0)
    log = Counter({("a", "b", "c"): 300, ("b", "a", "c"): 300})
    trial = held_out(log)
    assert trial is not None and trial.used.total() == 400

    assert learn(log, drawing=discover(log)).proof == 60.0


def test_a_drawing_that_no_case_follows_does_not_switch_the_combinations_on():
    log = Counter({("a", "b", "x", "d"): 450, ("a", "c", "y", "d"): 450})

    assert learn(log, drawing=discover(Counter({("d", "a"): 1}))).combinations is None
