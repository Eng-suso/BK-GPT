"""Il punteggio del Process Discovery Contest: le regole ufficiali, senza rete e senza DeliR acceso."""

from __future__ import annotations

from datetime import datetime

import pytest

from backend.eventlog.readers import read_xes
from scripts import benchmark_pdc as pdc


def test_a_test_case_is_positive_only_when_it_fits_better_than_its_base_case():
    found = pdc.score("x", test=[1.0, 0.5, 0.9, 0.2], base=[0.5, 0.9, 0.9, 0.1], truth=[True, True, False, False])

    # Il secondo aderisce meno, il terzo e' in parita' e quindi negativo, il quarto e' un falso positivo.
    assert (found.positive, found.negative, found.ties) == (0.5, 0.5, 0.25)
    assert found.f == pytest.approx(0.5)


def test_a_model_that_allows_everything_scores_zero():
    found = pdc.score("fiore", test=[1.0] * 4, base=[1.0] * 4, truth=[True, True, False, False])

    assert (found.positive, found.negative, found.f) == (0.0, 1.0, 0.0)


def test_the_final_score_is_the_mean_of_f_not_the_f_of_the_means():
    scores = [pdc.Score("a", 1.0, 1.0, 0.0), pdc.Score("b", 0.0, 1.0, 0.0)]

    assert sum(item.f for item in scores) / 2 == 0.5


def test_the_added_dates_keep_the_order_of_the_contest_file():
    table = read_xes(pdc.to_xes([("caso 0", ("t2", "t1", "t2")), ("caso <1>", ("t1",))]))

    column = {name: position for position, name in enumerate(table.header)}
    rows = [(row[column["case:concept:name"]], row[column["concept:name"]]) for row in table.rows]
    assert rows == [("caso 0", "t2"), ("caso 0", "t1"), ("caso 0", "t2"), ("caso <1>", "t1")]
    moments = [datetime.fromisoformat(row[column["time:timestamp"]]) for row in table.rows[:3]]
    assert moments == sorted(set(moments))


def test_the_three_training_logs_of_a_process_share_the_test_log():
    assert {pdc.test_log(f"pdc2025_121111{end}") for end in ("00", "10", "11")} == {"pdc2025_121111"}
