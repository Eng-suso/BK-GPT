"""DRIFT-01: il metro del framework e la tabella pubblicata ricalcolata.

Girano solo se ``cdrift-evaluation`` e' nella cache e i suoi pacchetti (pulp, pandas, matplotlib) ci sono: il venv
di DRIFT-01 (HANDOFF), Python 3.10. Per questo qui non si importa il rilevatore di DeliR (Python 3.11+).
"""

from __future__ import annotations

import pytest

from tests.simulation.benchmark.drift import framework


def _framework_or_skip():
    pytest.importorskip("pulp")
    pytest.importorskip("pandas")
    pytest.importorskip("matplotlib")
    try:
        framework.evaluation()
    except FileNotFoundError:
        pytest.skip("cdrift-evaluation non e' nella cache")


def test_score_counts_one_detection_per_change_within_the_lag():
    _framework_or_skip()
    runs = [framework.Run("a", (1000, 2000), (1050, 1060, 2500), 3000), framework.Run("b", (), (10.0,), 1000)]
    got = framework.score(runs, lag=200)
    assert (got.true_positives, got.detected, got.actual) == (1, 4, 2)
    assert got.mean_lag == 50 and got.false_alarms_per_1000 == pytest.approx(1000 * 3 / 4000)
    assert got.f1 == pytest.approx(2 * 0.25 * 0.5 / 0.75)


def test_score_is_zero_not_nan_without_detections():
    _framework_or_skip()
    got = framework.score([framework.Run("a", (1000,), (), 3000)])
    assert got.f1 == 0.0 and got.recall == 0.0 and got.false_alarms_per_1000 == 0.0


def test_published_table_is_reproduced_from_the_published_detections():
    _framework_or_skip()
    from tests.simulation.benchmark.drift import reproduce

    report = reproduce.compare()
    assert set(report) == set(reproduce.published_table())
    for name, row in report.items():
        assert row["f1_matches"] and row["lag_matches"] and row["logs"] == 24, name
