"""Quanti passi entrano in un disegno: anche un log con centinaia di attivita' resta leggibile."""

from collections import Counter
import random
from datetime import UTC, datetime, timedelta

import pytest

from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.model import CanonicalEvent, EventLog
from backend.eventlog.readers import Table
from backend.eventlog import split
from backend.eventlog.split import MAX_STEPS, MAX_STEPS_WHEN_REGULAR, Detail, split_groups

MAPPING = ColumnMapping.model_validate({
    "case_id": ["Caso"], "activity": ["Passo"], "end": "Quando", "timestamps": {"pattern": "%Y-%m-%d %H:%M"},
})


@pytest.mark.parametrize("detail", ["essential", "detailed"])
def test_a_drawing_keeps_the_most_frequent_steps_and_names_the_others(detail: Detail) -> None:
    most = MAX_STEPS_WHEN_REGULAR if detail == "detailed" else MAX_STEPS
    names = [f"Passo {index:03d}" for index in range(most + 40)]
    begin = datetime(2026, 1, 1, tzinfo=UTC)
    # Il passo n manca nei primi n casi: piu' il numero e' basso, piu' e' frequente.
    events = tuple(
        CanonicalEvent(case_id=f"C{case}", activity=name, end=begin + timedelta(hours=index))
        for case in range(200) for index, name in enumerate(names) if case >= index
    )
    table = Table(header=("Caso", "Passo", "Quando"), rows=(), format="csv")
    split = split_groups(EventLog(origin="real", events=events), table, MAPPING, column=None, detail=detail)
    sketch = split.groups[0].sketch
    assert sorted(sketch.steps) == names[:most]
    assert [(step.activity, step.cases) for step in sketch.left_out] == [
        (name, 200 - index) for index, name in enumerate(names) if index >= most
    ]


def test_an_irregular_process_keeps_fewer_steps_even_in_the_detailed_drawing() -> None:
    dice = random.Random(1)
    names = [f"Passo {index:03d}" for index in range(MAX_STEPS + 10)]
    begin = datetime(2026, 1, 1, tzinfo=UTC)
    events = tuple(
        CanonicalEvent(case_id=f"C{case}", activity=name, end=begin + timedelta(hours=at))
        for case in range(60) for at, name in enumerate(dice.sample(names, 30))
    )
    table = Table(header=("Caso", "Passo", "Quando"), rows=(), format="csv")
    sketch = split_groups(EventLog(origin="real", events=events), table, MAPPING, column=None, detail="detailed").groups[0].sketch
    assert len(sketch.steps) <= MAX_STEPS and len(sketch.steps) + len(sketch.left_out) == len(names)


@pytest.mark.parametrize("detail", ["essential", "balanced"])
def test_a_few_invoices_paid_before_approval_do_not_make_the_two_steps_independent(detail: Detail) -> None:
    begin = datetime(2026, 1, 1, tzinfo=UTC)
    usual, seldom = ("Registra", "Approva", "Paga", "Chiudi"), ("Registra", "Paga", "Approva", "Chiudi")
    events = tuple(
        CanonicalEvent(case_id=f"C{case}", activity=name, end=begin + timedelta(hours=index))
        for case in range(300) for index, name in enumerate(seldom if case < 5 else usual)
    )
    table = Table(header=("Caso", "Passo", "Quando"), rows=(), format="csv")
    block = split_groups(EventLog(origin="real", events=events), table, MAPPING, column=None, detail=detail).groups[0].sketch.block
    assert (block.kind, tuple(child.name for child in block.children)) == ("sequence", usual)


def test_a_case_as_long_as_the_log_does_not_decide_the_shape():
    usual = Counter({("a", "b", "c"): 200, ("a", "c"): 100})
    endless = ("c", "b", "a") * 4_000

    assert split._drawn(usual + Counter({endless: 1}), "detailed") == split._drawn(usual, "detailed")
    assert split._drawn(Counter({("a",) * 12_000: 2}), "detailed").steps() == {"a"}
