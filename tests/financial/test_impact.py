"""Il calcolo dell'impatto economico, contro conti fatti a mano e contro un secondo calcolo su casi mai visti."""

from __future__ import annotations

import itertools
import math
import os
import random
import secrets

import pytest
from pydantic import ValidationError

from backend.financial.impact import Amount, Inefficiency, Share, assess

ROUNDS = int(os.environ.get("DELIR_SECRET_ROUNDS") or 25)


def _item(id: str = "a", **values) -> Inefficiency:
    numbers = {
        name: (Share if name in ("reduction", "cash_share") else Amount)(**(value if isinstance(value, dict) else {"value": value}))
        for name, value in values.items() if name not in ("name", "activity", "kind", "included")
    }
    rest = {name: value for name, value in values.items() if name in ("name", "activity", "kind", "included")}
    return Inefficiency(id=id, **{"name": "Voce", **rest, **numbers})


def _one(**values):
    return assess([_item(**values)], hours_per_person=1720).items[0]


REWORK = {"occurrences": 10_000, "work_minutes": 15, "hourly_cost": 35, "reduction": 60}


def test_the_rework_of_the_roadmap():
    """10.000 rilavorazioni da 15 minuti a 35 euro: 2.500 ore, 87.500 euro, 52.500 di capacita' liberata."""
    found = _one(**REWORK)
    assert (found.hours.value, found.cost.value, found.freed_hours.value) == (2500, 87_500, 1500)
    assert found.potential.value == pytest.approx(52_500)
    # Capacita' liberata non e' denaro risparmiato, finche' nessuno dichiara che lo diventa.
    assert found.cash_saving.value == 0
    assert found.missing == ()


def test_only_what_is_declared_becomes_cash():
    found = _one(**REWORK, direct_cost=2, cash_share=25)
    assert found.direct_cost.value == 20_000
    # 12.000 di costi diretti evitati, piu' un quarto dei 52.500 di capacita'.
    assert found.cash_saving.value == pytest.approx(12_000 + 13_125)


def test_a_wait_is_hours_and_never_euro():
    found = _one(**REWORK, wait_hours=48)
    assert found.wait_hours.value == 480_000
    assert found.cost.value == 87_500


@pytest.mark.parametrize(("dropped", "missing"), [
    ("occurrences", ("occurrences",)), ("work_minutes", ("work_minutes",)), ("hourly_cost", ("hourly_cost",)), ("reduction", ("reduction",)),
])
def test_a_missing_value_is_asked_not_counted_as_zero(dropped, missing):
    found = _one(**{name: value for name, value in REWORK.items() if name != dropped})
    assert found.missing == missing
    assert found.potential is None
    assert (found.cost is None) == (dropped != "reduction")


def test_a_direct_cost_alone_is_enough():
    found = _one(occurrences=200, direct_cost=50, reduction=10)
    assert (found.cost.value, found.capacity_cost.value, found.cash_saving.value, found.missing) == (10_000, 0, 1000, ())


def test_the_payback_counts_cash_only_and_says_when_there_is_none():
    # 10.000 l'anno evitati, 4.000 di canone, 12.000 una volta: due anni.
    paying = _one(occurrences=100, direct_cost=100, reduction=100, one_off_cost=12_000, yearly_cost=4000)
    assert paying.payback.value == pytest.approx(24)
    assert _one(**REWORK, one_off_cost=12_000).payback is None
    uncertain = _one(occurrences=100, direct_cost={"value": 100, "low": 30, "high": 150}, reduction=100, one_off_cost=12_000, yearly_cost=4000)
    assert uncertain.payback.high is None and uncertain.payback.low < 24


def test_two_views_of_the_same_activity_count_once():
    impact = assess([
        _item("small", activity="Registra  fattura", **{**REWORK, "occurrences": 100}),
        _item("big", activity="registra fattura", **REWORK),
        _item("elsewhere", activity="Paga", **REWORK),
        _item("off", activity="registra fattura", included=False, **{**REWORK, "occurrences": 1e6}),
    ], hours_per_person=1000)
    assert [item.counted_in for item in impact.items] == ["big", None, None, None]
    assert impact.totals.items == 2
    assert (impact.totals.cost.value, impact.totals.people.value) == (175_000, 5)


def test_the_totals_say_what_they_leave_out():
    totals = assess([
        _item("a", occurrences=1), _item("b", **{k: v for k, v in REWORK.items() if k != "reduction"}), _item("c", **REWORK),
        _item("d", **REWORK, one_off_cost=5),
    ], hours_per_person=1720).totals
    assert (totals.without_cost, totals.without_reduction, totals.without_intervention) == (1, 2, 1)
    assert assess([], hours_per_person=1720).totals.cost.value == 0


def test_assumptions_are_told_apart_from_evidence():
    found = _one(occurrences={"value": 3, "origin": "measured"}, work_minutes={"value": 3, "origin": "declared"}, hourly_cost=30, reduction=10)
    assert found.assumed == ("hourly_cost", "reduction")


@pytest.mark.parametrize("values", [
    {"value": -1}, {"value": math.inf}, {"value": math.nan}, {"value": 5, "low": 6}, {"value": 5, "high": 4}, {"value": 1e13}, {"value": 5, "origin": "guessed"},
])
def test_impossible_values_are_refused(values):
    with pytest.raises(ValidationError):
        Amount(**values)


def test_a_share_stays_within_a_hundred():
    with pytest.raises(ValidationError):
        Share(value=60, high=101)


@pytest.mark.parametrize("_round", range(ROUNDS))
def test_unseen_cases_agree_with_a_second_calculation(_round):
    """Il risultato e i suoi estremi contro tutte le combinazioni di minimo, valore e massimo."""
    seed = int(os.environ.get("DELIR_SECRET_SEED") or secrets.randbelow(10**9))
    print(f"DELIR_SECRET_SEED={seed}")
    dice = random.Random(seed)

    def band(top: float) -> dict[str, float]:
        low, value, high = sorted(dice.uniform(0, top) for _ in range(3))
        return {"value": value, "low": low, "high": high}

    tops = {"occurrences": 1e5, "work_minutes": 600, "hourly_cost": 200, "direct_cost": 500, "reduction": 100, "cash_share": 100}
    inputs = {name: band(top) for name, top in tops.items()}
    found = _one(**inputs)

    def cash(n, minutes, rate, direct, reduction, share):
        return n * reduction / 100 * (direct + minutes / 60 * rate * share / 100)

    corners = [cash(*combination) for combination in itertools.product(*(values.values() for values in inputs.values()))]
    assert found.cash_saving.value == pytest.approx(cash(*(values["value"] for values in inputs.values())))
    assert found.cash_saving.low == pytest.approx(min(corners))
    assert found.cash_saving.high == pytest.approx(max(corners))
    assert found.potential.value >= found.cash_saving.value * (1 - 1e-9)
    assert found.cost.value * (1 + 1e-9) >= found.potential.value
