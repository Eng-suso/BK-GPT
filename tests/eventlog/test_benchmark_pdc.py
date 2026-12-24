"""Il punteggio del Process Discovery Contest: le regole ufficiali, senza rete e senza DeliR acceso."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from backend.eventlog.readers import read_xes
from scripts import benchmark_pdc as pdc


def test_a_test_case_is_positive_only_when_it_needs_fewer_corrections_than_its_base_case():
    found = pdc.score("x", test=[0, 3, 1, 5], base=[2, 1, 1, 6], truth=[True, True, False, False])

    # Il secondo chiede piu' correzioni, il terzo e' in parita' e quindi negativo, il quarto e' un falso positivo.
    assert (found.positive, found.negative, found.ties) == (0.5, 0.5, 0.25)
    assert found.f == pytest.approx(0.5)


def test_a_model_that_allows_everything_scores_zero():
    found = pdc.score("fiore", test=[0] * 4, base=[0] * 4, truth=[True, True, False, False])

    assert (found.positive, found.negative, found.f) == (0.0, 1.0, 0.0)


def test_the_final_score_is_the_mean_of_f_not_the_f_of_the_means():
    scores = [pdc.Score("a", 1.0, 1.0, 0.0), pdc.Score("b", 0.0, 1.0, 0.0)]

    assert pdc.average(scores) == (50.0, 100.0, 50.0)


def test_the_added_dates_keep_the_order_of_the_contest_file():
    table = read_xes(pdc.to_xes([("caso 0", ("t2", "t1", "t2")), ("caso <1>", ("t1",))]))

    column = {name: position for position, name in enumerate(table.header)}
    rows = [(row[column["case:concept:name"]], row[column["concept:name"]]) for row in table.rows]
    assert rows == [("caso 0", "t2"), ("caso 0", "t1"), ("caso 0", "t2"), ("caso <1>", "t1")]
    moments = [datetime.fromisoformat(row[column["time:timestamp"]]) for row in table.rows[:3]]
    assert moments == sorted(set(moments))


def test_the_training_logs_of_a_process_share_the_test_log():
    assert {pdc.test_log(f"pdc2025_121111{end}") for end in ("00", "10", "11")} == {"pdc2025_121111"}
    assert pdc.test_log("pdc2021_1211114") == "pdc2021_121111"
    assert pdc.test_log("pdc_2020_1211111") == "pdc_2020_1211111"
    assert pdc.test_log("pdc_2016_10") == "pdc_2016_10"


def test_the_holdout_editions_cannot_be_opened_during_development():
    catalogue = json.loads((Path(pdc.__file__).parents[1] / "datasets" / "manifest.json").read_text(encoding="utf-8"))

    assert pdc.HOLDOUT == {"pdc2023", "pdc2024"} and pdc.HOLDOUT.isdisjoint(pdc.EDITIONS)
    assert pdc.HOLDOUT.isdisjoint(entry["id"] for entry in catalogue["datasets"])
    for edition in pdc.HOLDOUT:
        with pytest.raises(SystemExit, match="holdout"):
            pdc.dataset_dir(edition)


def _saved(path: Path, scores: dict[str, float]) -> Path:
    body = {"dataset": "pdc2025", "detail": "balanced", "logs": 288, "server_peak_mb": None, "scores": [
        {"log": log, "positive": f, "negative": f, "ties": 0.0, "seconds": 1.0} for log, f in scores.items()
    ]}
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def test_a_drop_hidden_by_the_average_is_still_a_regression(tmp_path, capsys):
    before = _saved(tmp_path / "prima.json", {"pdc2025_00000000": 0.8, "pdc2025_01000000": 0.8})
    after = _saved(tmp_path / "dopo.json", {"pdc2025_00000000": 0.9, "pdc2025_01000000": 0.75})

    assert pdc.compare(before, before) == 0
    assert pdc.compare(before, after) == 1
    assert "| cicli 1 | 80.0% | 75.0% | -5.0 PEGGIORA |" in capsys.readouterr().out


def test_a_log_the_product_cannot_finish_counts_as_zero(tmp_path):
    path = _saved(tmp_path / "misura.json", {"pdc2025_00000000": 1.0})
    saved = json.loads(path.read_text(encoding="utf-8")) | {"failed": {"pdc2025_01000000": "409"}}
    path.write_text(json.dumps(saved), encoding="utf-8")

    assert pdc.average(pdc.load(path)[1]) == (50.0, 50.0, 50.0)
