"""I giri ripetuti del banco: la serie dice quanto del risultato e' caso."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.evals.l3_trajectory.repeats import ci95, summarize_repeats


def _score(task_id: str, passed: bool):
    return SimpleNamespace(passed=passed, run=SimpleNamespace(task_id=task_id))


def test_one_round_has_no_interval():
    summary = summarize_repeats([[_score("a", True), _score("b", False)]])

    assert summary["repeats"] == 1
    assert summary["task_success_mean"] == 0.5
    assert summary["task_success_ci95"] is None


def test_rounds_give_mean_interval_and_unstable_tasks():
    rounds = [
        [_score("a", True), _score("b", True)],
        [_score("a", True), _score("b", False)],
        [_score("a", True), _score("b", True)],
    ]

    summary = summarize_repeats(rounds)

    assert summary["task_success_per_round"] == [1.0, 0.5, 1.0]
    assert summary["task_success_mean"] == pytest.approx(0.8333, abs=1e-4)
    low, high = summary["task_success_ci95"]
    assert 0.0 <= low < summary["task_success_mean"] < high <= 1.0
    assert summary["task_pass_rate"] == {"a": 1.0, "b": pytest.approx(0.6667, abs=1e-4)}
    assert summary["unstable_tasks"] == ["b"]


def test_identical_rounds_have_a_point_interval():
    assert ci95([0.5, 0.5, 0.5]) == (0.5, 0.5)


def test_interval_uses_student_t_for_few_rounds():
    low, high = ci95([0.0, 1.0])

    # t(1) = 12.706: con due giri l'intervallo copre tutto, e va detto.
    assert (low, high) == (0.0, 1.0)
