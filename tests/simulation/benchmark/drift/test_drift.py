"""DRIFT-01: il rilevatore di DeliR su log con cambi piantati e i lettori dei set."""

from __future__ import annotations

import gzip
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.simulation.benchmark.drift import delir, framework, sets

T0 = datetime(2024, 1, 1, tzinfo=UTC)


def _log(regimes: list[tuple[int, dict[str, float]]], seed: int = 7) -> list[list[tuple[str, datetime]]]:
    """Casi a -> (b | c) -> d; in ogni regime la quota di b e' quella data."""
    rng = random.Random(seed)
    out = []
    for count, share in regimes:
        for _ in range(count):
            i = len(out)
            middle = "b" if rng.random() < share["b"] else "c"
            out.append([(a, T0 + timedelta(hours=i, minutes=k)) for k, a in enumerate(("a", middle, "d"))])
    return out


def test_delir_finds_a_planted_change_near_its_case():
    found = delir.delir(_log([(800, {"b": 0.8}), (800, {"b": 0.2})]))
    assert len(found) == 1 and abs(found[0] - 800) <= framework.LAG


def test_delir_stays_silent_without_change():
    assert delir.delir(_log([(1600, {"b": 0.5})])) == []
    assert delir.delir_seg(_log([(1600, {"b": 0.5})])) == []


def test_delir_reports_at_most_one_change_and_segmentation_finds_both():
    log = _log([(700, {"b": 0.9}), (700, {"b": 0.1}), (700, {"b": 0.9})])
    assert len(delir.delir(log)) == 1
    found = delir.delir_seg(log)
    assert len(found) == 2 and all(abs(f - t) <= framework.LAG for f, t in zip(found, (700, 1400), strict=True))


def test_delir_indices_count_empty_cases_in_file_order():
    log = _log([(800, {"b": 0.8}), (800, {"b": 0.2})])
    padded = [[] for _ in range(100)] + log
    assert delir.delir(padded)[0] == delir.delir(log)[0] + 100


XES = """<?xml version="1.0" encoding="utf-8" ?>
<log xmlns="http://www.xes-standard.org/">
  <string key="drift:info" value="temp">
    <string key="change_trace_index" value="[1932]" />
    <string key="change_trace_index" value="[3236, 3570]" />
  </string>
  <trace><string key="concept:name" value="2" />
    <event><string key="concept:name" value="x" /><date key="time:timestamp" value="2024-01-01T08:00:00" /></event>
    <event><string key="concept:name" value="y" /></event>
  </trace>
  <trace><string key="concept:name" value="1" />
    <event><string key="concept:name" value="z" /><date key="time:timestamp" value="2024-01-02T08:00:00+01:00" /></event>
  </trace>
</log>
"""


@pytest.mark.parametrize("gz", [False, True])
def test_traces_keep_file_order_and_skip_events_without_time(tmp_path: Path, gz: bool):
    path = tmp_path / ("log.xes.gz" if gz else "log.xes")
    path.write_bytes(gzip.compress(XES.encode()) if gz else XES.encode())
    got = delir.traces(path)
    assert [[a for a, _ in t] for t in got] == [["x"], ["z"]]
    assert got[0][0][1] == datetime(2024, 1, 1, 8, tzinfo=UTC)
    assert got[1][0][1] == datetime(2024, 1, 2, 7, tzinfo=UTC)


def test_cdlg_truth_has_every_change_and_both_ends_of_gradual_drifts(tmp_path: Path):
    path = tmp_path / "log.xes"
    path.write_text(XES, encoding="utf-8")
    assert sets._cdlg_truth(sets._head(path)) == (1932, 3236, 3570)


def test_existential_truth_takes_start_and_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    family = tmp_path / "existential-drifts" / "existence_only" / "gradual"
    family.mkdir(parents=True)
    (family / "drift_info.csv").write_text(
        "log_name;drift_or_noise_id;drift_attribute;drift_sub_attribute;value\n"
        "l.xes;drift_1;change_info_1;change_start;2026-08-14 10:40:04.972835 [2000]\n"
        "l.xes;drift_1;change_info_1;change_end;2027-12-01 16:23:12.744568 [3000]\n"
        "m.xes;drift_1;change_info_1;change_start;2024-05-01 00:00:00.000000 [2500]\n"
        "m.xes;drift_1;change_info_1;change_end;\n", encoding="utf-8")
    for name in ("l.xes", "m.xes", "n.xes"):  # n.xes non e' in drift_info: log senza drift
        (family / name).write_text(XES, encoding="utf-8")
    monkeypatch.setenv("DELIR_DATASETS_CACHE", str(tmp_path))
    got = {lg.name: lg.actual for lg in sets.logs("existential")}
    assert got == {"gradual/l.xes": (2000, 3000), "gradual/m.xes": (2500,), "gradual/n.xes": ()}
