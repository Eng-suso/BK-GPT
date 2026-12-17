"""PERF-01: lettura di BPIC 2019, campioni per dimensione e report, senza strumenti esterni."""

from __future__ import annotations

from datetime import UTC, datetime

from tests.simulation.benchmark.g3b import run as g3b
from tests.simulation.benchmark.log_distance import METRICS
from tests.simulation.benchmark.perf01 import report, run
from tests.simulation.benchmark.perf01.xes_stream import xes_events

XES = """<?xml version="1.0" encoding="UTF-8"?>
<log xmlns="http://www.xes-standard.org/">
  <string key="concept:name" value="log"/>
  <trace>
    <string key="concept:name" value="A"/>
    <event><string key="concept:name" value="Create"/><string key="org:resource" value="u1"/>
      <date key="time:timestamp" value="2018-01-02T12:53:00.000Z"/></event>
    <event><string key="concept:name" value="Pay"/><string key="org:resource" value="u2"/>
      <date key="time:timestamp" value="2018-01-03T10:00:00.000+01:00"/></event>
    <event><string key="concept:name" value="No time"/></event>
  </trace>
  <trace>
    <string key="concept:name" value="B"/>
    <event><string key="concept:name" value="Create"/><string key="org:resource" value="u1"/>
      <date key="time:timestamp" value="1948-01-26T22:59:00.000Z"/></event>
  </trace>
</log>
"""


def _row(case: str, day: int, month: int = 1, year: int = 2018) -> g3b.Row:
    return g3b.Row(case, "x", "r", None, datetime(year, month, day, tzinfo=UTC))


def test_xes_events_streams_cases_activities_resources_and_utc_instants(tmp_path):
    path = tmp_path / "log.xes"
    path.write_text(XES, encoding="utf-8")
    events = list(xes_events(path))
    assert [(c, a, r) for c, a, r, _ in events] == [
        ("A", "Create", "u1"),
        ("A", "Pay", "u2"),
        ("B", "Create", "u1"),
    ]
    assert events[1][3] == datetime(2018, 1, 3, 9, 0, tzinfo=UTC)
    assert all(e[3].tzinfo == UTC for e in events)


def test_clean_drops_whole_cases_with_an_event_outside_the_window():
    rows = [
        _row("A", 2),
        _row("A", 3),
        _row("B", 5),
        _row("B", 1, 1, 1948),
        _row("C", 1, 3, 2019),
    ]
    assert [r.case_id for r in run.clean(rows)] == ["A", "A"]


def test_first_cases_takes_the_earliest_cases_by_first_event():
    rows = [_row("late", 9), _row("early", 1), _row("early", 20), _row("mid", 5)]
    assert {r.case_id for r in run.first_cases(rows, "2")} == {"early", "mid"}
    assert len(run.first_cases(rows, "2")) == 3  # tutti gli eventi dei casi scelti
    assert run.first_cases(rows, run.FULL) is rows


def test_load_rows_reads_the_xes_once_then_the_cache(tmp_path, monkeypatch):
    path = tmp_path / "log.xes"
    path.write_text(XES, encoding="utf-8")
    monkeypatch.setattr(run, "STATE", tmp_path / "state")
    first = run.load_rows(path)
    assert [(r.case_id, r.activity) for r in first] == [
        ("A", "Create"),
        ("A", "Pay"),
    ]  # B e' del 1948
    path.unlink()  # la seconda lettura viene dalla cache
    again = run.load_rows()
    assert [(r.case_id, r.activity, r.resource, r.end) for r in again] == [
        (r.case_id, r.activity, r.resource, r.end) for r in first
    ]


def _result(
    config: str,
    status: str = "measured",
    mean: float = 1.0,
    discovery: float = 10.0,
    size: str = "1000",
) -> dict:
    identifiability = {m: "identificabile" for m in METRICS}
    base = {
        "config": config,
        "status": status,
        "size": size,
        "identifiability": identifiability,
        "cases": {"source": int(size) // 2 if size.isdigit() else 5, "target": 5},
        "events": {"source": 30, "target": 30},
    }
    if status != "measured":
        return base | {"cost": {"seconds": 7200.0, "peak_mb": 900.0}}
    metric = {"mean": mean, "ci95": 0.01, "replicas": [mean] * 10}
    return base | {
        "metrics": {m: dict(metric) for m in METRICS},
        "cost": {
            "discovery_seconds": discovery,
            "simulation_seconds": [1.0, 2.0, 3.0],
            "discovery_peak_mb": 500.0,
        },
    }


def test_against_base_counts_identifiable_metrics_and_budget_losses():
    base = _result("naive", mean=2.0)
    assert report.against_base(_result("simod", mean=1.0), base) == (6, 0, 0)
    assert report.against_base(_result("simod", status="out_of_budget"), base) == (
        0,
        0,
        6,
    )
    not_identifiable = base | {"identifiability": {m: "NOT VALIDATED" for m in METRICS}}
    assert report.against_base(_result("simod", mean=1.0), not_identifiable) == (
        0,
        0,
        0,
    )


def test_growth_is_the_log_log_slope_between_extremes():
    assert report.growth([(1_000, 10.0), (100_000, 1_000.0)]) == 1.0
    assert round(report.growth([(1_000, 1.0), (10_000, 100.0)]), 6) == 2.0
    assert report.growth([(1_000, 1.0)]) is None


def test_report_shows_cost_fidelity_growth_and_budget_outcomes():
    scale = {
        ("1000", "naive"): _result("naive", mean=2.0, discovery=-0.0),
        ("1000", "simod"): _result("simod", mean=1.0, discovery=100.0),
        ("10000", "naive"): _result("naive", mean=2.0, size="10000"),
        ("10000", "simod"): _result("simod", status="out_of_budget", size="10000"),
    }
    g3b_results = {
        ("Log", "test", "naive"): _result("naive", mean=2.0),
        ("Log", "test", "simod"): _result("simod", mean=1.0),
    }
    text = report.report(g3b_results, scale)
    assert (
        "| SIMOD, calendari fissi | 100 · 2 · 500 | fuori budget (7200 s, 900 MB) |"
        in text
    )
    assert "1 · 1.00 (6 / 0 / 0)" in text
    assert (
        '| "B = A" (gemello ingenuo di SIM-36) | 0 · 2 · 500 |' in text
        and "| -0 ·" not in text
    )
    assert (
        "| SIMOD, calendari fissi | 1 | 0 | 0 | 10 / 10 | 2 / 3 | 500 / 500 | 6 / 0 / 0 |"
        in text
    )
    assert report.report({}, {}).count("Nessuna misura ancora") == 1


def test_report_marks_unidentified_metrics_and_keeps_kills_out_of_g3b_cost():
    unidentified = _result("simod", mean=5.0) | {
        "identifiability": {m: "NOT VALIDATED" for m in METRICS}
    }
    slow_replica = _result("prosit", discovery=4.0) | {"status": "out_of_budget"}
    crashed = {**_result("agentsim"), "status": "failed"}
    del crashed["cost"]
    scale = {
        ("1000", "naive"): _result("naive"),
        ("1000", "simod"): unidentified,
        ("1000", "prosit"): slow_replica,
        ("1000", "agentsim"): crashed,
    }
    g3b_results = {
        ("log", "test", "naive"): _result("naive"),
        ("log", "test", "simod"): _result("simod", discovery=20.0),
        ("other", "test", "simod"): _result("simod", status="out_of_budget"),
    }
    text = report.report(g3b_results, scale)
    assert "5 n.i. · 5.00 n.i." in text
    # una replica oltre budget mostra discovery + repliche, un crash solo lo stato
    assert "fuori budget (10 s, 500 MB)" in text
    assert "| fallito |" in text
    # il tempo al kill (7200 s) non entra nel costo di G3b
    assert "7200" not in text.split("## Costo e fedeltà di G3b")[1]
