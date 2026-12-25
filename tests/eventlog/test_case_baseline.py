"""Le risposte dei motori Case-Centric sul log del repository sono quelle congelate prima di OC-M1."""

import json
from pathlib import Path

import pytest

from scripts import case_baseline

CONFIG = Path(__file__).resolve().parents[2] / "docs/vpt/bench-oc/bpic2019-demo.json"


def test_every_engine_still_gives_the_frozen_answer():
    frozen = json.loads(CONFIG.with_suffix(".result.json").read_text(encoding="utf-8"))["answers"]
    now = case_baseline.measure(json.loads(CONFIG.read_text(encoding="utf-8")))["answers"]
    assert now.keys() == case_baseline.ENGINES.keys()
    assert case_baseline.differences(frozen, now) == []


def test_a_changed_answer_is_named_with_its_value():
    before = {"kpi": case_baseline.frozen({"cases": 10, "events": [1, 2]})}
    after = {"kpi": case_baseline.frozen({"cases": 11, "events": [1, 2]})}
    assert case_baseline.differences(before, after) == ["kpi.cases: 10 -> 11"]


def test_a_change_past_the_shown_values_is_still_found():
    before = {"kpi": case_baseline.frozen(list(range(100)))}
    after = {"kpi": case_baseline.frozen([*range(99), 0])}
    assert case_baseline.differences(before, after) == ["kpi: cambia una parte non mostrata"]


def test_an_engine_that_disappears_is_a_difference():
    assert case_baseline.differences({"kpi": case_baseline.frozen(1)}, {}) == ["kpi: c'e' solo prima"]


def test_sets_and_sums_do_not_depend_on_their_order():
    assert case_baseline.plain({"b": {3, 1}, "a": 0.1 + 0.2}) == {"a": 0.3, "b": [1, 3]}
    with pytest.raises(TypeError):
        case_baseline.plain(object())


def test_single_cases_are_counted_and_not_written():
    answer = {"per_case": {"A1": 3, "A2": 4}, "examples": [{"case_id": "A1", "late": True}], "longest": ["A2", "A1"], "cases": 2}
    assert case_baseline.frozen(answer, {"A1", "A2"})["values"] == {
        "per_case": "2 casi", "examples": ["(un caso)"], "longest": "2 casi", "cases": 2,
    }


def test_the_whole_log_is_checked_for_content_memory_and_time():
    """Lo stesso controllo che gira ogni settimana su BPI 2019 intero, qui su un esito gia' misurato."""
    folder = CONFIG.parent
    config = json.loads((folder / "bpic2019.json").read_text(encoding="utf-8"))
    measured = json.loads((folder / "bpic2019.result.json").read_text(encoding="utf-8"))
    assert case_baseline.outside(config, measured) == []

    measured["content"]["events"] -= 1
    measured["run"]["peak_mb"] = config["budget"]["peak_mb"] + 1
    measured["run"]["seconds"]["read"] += config["budget"]["seconds"]
    assert [line.split(":")[0] for line in case_baseline.outside(config, measured)] == ["events", "memoria", "tempo"]
