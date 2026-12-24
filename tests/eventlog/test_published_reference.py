"""Il calcolo che riproduce gli studi pubblicati, su casi scritti a mano e di due domini."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.published_reference import Event, belongs, inside, precedence, read, reproduce, unmatched, waits


@pytest.mark.parametrize(
    ("activities", "each", "missing"),
    [
        ("AB", True, None),
        ("PR", True, 0),
        ("RP", True, 1),
        ("PRR", True, 1),
        ("PRR", False, 0),
        ("PPRR", True, 0),
        ("RPRP", True, 1),
        ("RR", True, 2),
        ("RR", False, 1),
    ],
)
def test_each_request_needs_a_step_of_its_own(activities: str, each: bool, missing: int | None):
    assert unmatched(activities, "P", "R", each=each) == missing


def test_the_percentage_is_of_the_cases_the_rule_concerns():
    broken = precedence(["RR", "PR", "A"], "P", "R", each=True)

    assert (broken.violations, broken.cases, broken.concerned, broken.percent) == (2, 1, 2, 50.0)


def _event(activity: str, day: int, note: str = "") -> Event:
    moment = f"2026-01-{day:02d}T10:00:00Z"
    return Event(activity, moment, (("concept:name", activity), ("time:timestamp", moment), ("nota", note)))


def test_a_wait_ignores_an_end_that_comes_before():
    case = [_event("Perizia", 1), _event("Denuncia", 2), _event("Perizia", 5)]

    assert waits([case, [_event("Denuncia", 1)]], ["Denuncia"], "Perizia") == [3.0]


def test_the_period_includes_its_last_day():
    assert len(inside([[_event("A", 1)], [_event("A", 3)], [_event("A", 4)]], "2026-01-01", "2026-01-03")) == 2


def test_another_domain_is_only_another_configuration():
    claims = [
        [_event("Denuncia", 1), _event("Perizia", 2), _event("Perizia", 2), _event("Liquidazione", 4), _event("Liquidazione", 5)],
        [_event("Denuncia", 1), _event("Liquidazione", 3)],
    ]
    config = {
        "period": {"since": "2026-01-01", "until": "2026-01-31"},
        "rules": [{"group": "auto", "step": "Perizia", "other": "Liquidazione", "each": True, "reported": {"violations": 1, "percent": 50.0}}],
        "waits": [{"group": "auto", "from": ["Denuncia"], "to": "Liquidazione", "reported": {}}],
    }

    result = reproduce(config, {"auto": claims})

    # Le due perizie uguali contano: tolta una, la seconda liquidazione resta scoperta.
    assert result["rules"][0]["all_rows_same"] is True
    assert result["rules"][0]["without_copies"]["violations"] == 2
    assert result["copies"] == {"total": 1, "by_activity": {"Perizia": 1}}
    assert result["waits"][0]["found"] == {"cases": 2, "mean": 2.5, "median": 2.5}


def test_cases_are_read_into_the_group_their_attributes_say(tmp_path: Path):
    log = tmp_path / "log.xes"
    event = '<event><string key="concept:name" value="A"/><date key="time:timestamp" value="2026-01-01T00:00:00Z"/></event>'
    log.write_text(
        f'<log><trace><string key="Tipo" value="x"/>{event}</trace><trace><string key="Tipo" value="y"/>{event}{event}</trace></log>',
        encoding="utf-8",
    )

    groups, astray = read(log, {"x": {"Tipo": {"is": "x"}}, "altri": {"Tipo": {"is_not": "x"}}, "y": {"Tipo": {"is": "y"}}})

    assert {name: [len(events) for events in cases] for name, cases in groups.items()} == {"x": [1], "altri": [2], "y": [2]}
    assert astray == 1  # il secondo caso sta in due gruppi
    assert not belongs({}, {"Tipo": {"is": "x"}})


def test_every_configured_check_points_to_a_group_that_exists():
    for path in Path("docs/vpt/bench-storico").glob("*.json"):
        if path.name.endswith(".result.json"):
            continue
        config = json.loads(path.read_text(encoding="utf-8"))
        assert {check["group"] for check in (*config["rules"], *config["waits"])} <= set(config["groups"])
