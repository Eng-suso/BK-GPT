"""ANA-01: formule, misure dalle visite, BPMN generato, rapporto; e Prosimos contro la formula.

Le prove su Prosimos si saltano senza Prosimos nell'interprete: le esegue il job ``prosimos-runner``
della CI (``pytest --noconftest tests/simulation/benchmark/analytic``).
"""

from __future__ import annotations

import importlib.util
import math
import sys
import types
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
# Il venv del runner installa un pacchetto ``tests`` (da wittgenstein) che nasconde il nostro.
_loaded = sys.modules.get("tests")
_origin = getattr(_loaded, "__file__", None) if _loaded else getattr(importlib.util.find_spec("tests"), "origin", None)
if _origin and not Path(_origin).is_relative_to(ROOT):
    sys.modules["tests"] = types.ModuleType("tests")
    sys.modules["tests"].__path__ = [str(ROOT / "tests")]

from backend.simulation.ir import compile_for_prosimos  # noqa: E402
from tests.simulation.benchmark.analytic import prosimos_engine, queuesim_engine, report, run  # noqa: E402
from tests.simulation.benchmark.analytic.queueing import (  # noqa: E402
    Estimate,
    Network,
    Station,
    Visit,
    arrival_rates,
    estimate,
    measures,
    replica_from_visits,
    truth,
    within,
)
from tests.simulation.benchmark.analytic.scenarios import JACKSON, MM1, MMC, NETWORKS  # noqa: E402

BPMN = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"


def _single(c: int, service: float, interarrival: float = 600.0) -> Network:
    return Network("x", "x", interarrival, (Station("S", c, service),), (1.0,), ((0.0,),))


def test_mm1_is_the_closed_form():
    lam, mu = 1 / 600, 1 / 450
    t = truth(MM1).stations["Sportello"]
    assert t.utilization == pytest.approx(0.75)
    assert t.wait == pytest.approx((lam / mu) / (mu - lam))
    assert t.sojourn == pytest.approx(1 / (mu - lam))


def test_mmc_is_erlang_c():
    # M/M/2 con a = 1: P(attesa) = 1/3, Wq = P / (c mu - lam) = 1/3 su unita' di servizio.
    t = truth(_single(2, 600.0)).stations["S"]
    assert t.utilization == pytest.approx(0.5)
    assert t.wait == pytest.approx(600.0 / 3)


def test_jackson_traffic_equations_count_the_return():
    lam0 = 1 / 600
    lam_a, lam_b, lam_c = arrival_rates(JACKSON)
    assert lam_a == pytest.approx(lam0 / (1 - 0.7 * 0.2))
    assert lam_b == pytest.approx(0.7 * lam_a)
    assert lam_c == pytest.approx(0.3 * lam_a)
    t = truth(JACKSON)
    assert t.stations["Istruttoria"].visits == pytest.approx(1 / 0.86)
    # Chi esce passa da Verifica (e non torna) o da Archivio: le uscite fanno 1 per caso.
    assert 0.8 * t.stations["Verifica"].visits + t.stations["Archivio"].visits == pytest.approx(1.0)
    assert t.case_sojourn == pytest.approx(sum(s.visits * s.sojourn for s in t.stations.values()))


def test_every_scenario_is_stable_and_loaded():
    for network in NETWORKS.values():
        for station in truth(network).stations.values():
            assert 0.69 < station.utilization < 0.85


@pytest.mark.parametrize(
    ("entry", "routing"),
    [((0.5,), ((0.0,),)), ((1.0,), ((-0.1,),)), ((1.0,), ((1.2,),)), ((1.0, 0.0), ((0.0,),))],
)
def test_a_malformed_network_is_refused(entry, routing):
    with pytest.raises(ValueError):
        Network("x", "x", 600.0, (Station("S", 1, 100.0),), entry, routing)


def test_an_unstable_station_is_refused():
    with pytest.raises(ValueError, match="non e' stabile"):
        truth(_single(1, 700.0))
    with pytest.raises(ValueError, match="singolari"):
        truth(Network("x", "x", 600.0, (Station("S", 1, 100.0),), (1.0,), ((1.0,),)))


def test_matches_the_queuesim_analytic_formulas():
    if not queuesim_engine.available():
        pytest.skip("QueueSim non e' nella cache dei dataset")
    sys.path.insert(0, str(queuesim_engine.QUEUESIM_DIR))
    erlang_c = pytest.importorskip("queuesim.analytic").erlang_c
    for network in (MM1, MMC):
        station = network.stations[0]
        expected = erlang_c(1 / network.mean_interarrival, 1 / station.mean_service, station.servers)
        t = truth(network).stations[station.id]
        assert t.wait == pytest.approx(expected.EW, rel=1e-9)
        assert t.sojourn == pytest.approx(expected.EV, rel=1e-9)
        assert t.utilization == pytest.approx(expected.rho, rel=1e-9)


def test_replica_measures_from_visits_drop_warmup_and_cooldown():
    net = _single(1, 10.0)
    visits = [
        Visit("c0", "S", 0.0, 0.0, 10.0),  # warm-up: scartato
        Visit("c1", "S", 5.0, 10.0, 20.0),
        Visit("c2", "S", 15.0, 20.0, 25.0),
        Visit("c3", "S", 30.0, 30.0, 40.0),  # cool-down: scartato
    ]
    r = replica_from_visits(net, visits, warmup=0.25, cooldown=0.25)
    assert r.values[("wait", "S")] == pytest.approx((5 + 5) / 2)
    assert r.values[("sojourn", "S")] == pytest.approx((15 + 10) / 2)
    # Finestra fra gli arrivi tenuti, 5..15: occupato da c0 (5..10) e c1 (10..15), tutta.
    assert r.values[("utilization", "S")] == pytest.approx(1.0)
    assert r.values[("case_sojourn", None)] == pytest.approx(12.5)


def test_replica_case_measures_add_up_the_visits_of_a_case():
    net = Network("x", "x", 600.0, (Station("A", 1, 1.0), Station("B", 1, 1.0)), (1.0, 0.0), ((0.0, 1.0), (0.0, 0.0)))
    visits = [Visit("c", "A", 0.0, 2.0, 3.0), Visit("c", "B", 3.0, 7.0, 8.0), Visit("d", "A", 1.0, 3.0, 4.0)]
    r = replica_from_visits(net, visits, warmup=0.0, cooldown=0.0)
    assert r.values[("case_wait", None)] == pytest.approx(((2 + 4) + 2) / 2)
    assert r.values[("case_sojourn", None)] == pytest.approx((8 + 3) / 2)


def test_a_replica_needs_cases_left_after_the_cuts():
    with pytest.raises(ValueError, match="pochi casi"):
        replica_from_visits(_single(1, 1.0), [Visit("c", "S", 0, 0, 1)], warmup=0.1, cooldown=0.1)


def test_three_standard_errors_is_the_target():
    est = estimate([1.0, 3.0])
    assert est == Estimate(2.0, 1.0, 2)
    assert within(est, 5.0) and not within(est, 5.01)
    with pytest.raises(ValueError):
        estimate([1.0])


def test_case_measures_only_where_they_differ_from_the_station():
    assert [m for m, _ in measures(MM1)] == ["wait", "sojourn", "utilization"]
    assert measures(JACKSON)[-2:] == [("case_wait", None), ("case_sojourn", None)]


def test_the_jackson_bpmn_has_the_routing_as_gateways():
    bpmn, model = prosimos_engine.build(JACKSON)
    process = ET.fromstring(bpmn).find(f"{BPMN}process")
    gateways = {g.get("id") for g in process.iter(f"{BPMN}exclusiveGateway")}
    # Un bivio dopo Istruttoria e Verifica; un'unione davanti a Istruttoria (ritorno) e alla fine.
    assert gateways == {"G_Istruttoria", "G_Verifica", "J_Istruttoria", "J_Fine"}
    flows = {f.get("id"): (f.get("sourceRef"), f.get("targetRef")) for f in process.iter(f"{BPMN}sequenceFlow")}
    assert flows["F_Verifica_Istruttoria"] == ("G_Verifica", "J_Istruttoria")
    assert flows["F_Archivio_Fine"] == ("Archivio", "J_Fine")
    probabilities = {b.flow_id: b.probability for g in model.gateways for b in g.branches}
    assert probabilities == {
        "F_Istruttoria_Verifica": 0.7, "F_Istruttoria_Archivio": 0.3,
        "F_Verifica_Istruttoria": 0.2, "F_Verifica_Fine": pytest.approx(0.8),
    }
    scenario = compile_for_prosimos(model)
    assert {r["amount"] for p in scenario["resource_profiles"] for r in p["resource_list"]} == {1, 2}


def test_a_single_station_bpmn_is_a_straight_line():
    bpmn, model = prosimos_engine.build(MMC)
    assert "exclusiveGateway" not in bpmn and model.gateways == ()
    assert math.isclose(model.activities[0].assignments[0].duration.mean, 1500.0)


def test_the_report_shows_every_measure_and_the_verdict():
    rows = run.compare(MM1, [_replica(1300.0, 0.74), _replica(1400.0, 0.76)])
    payload = {"engine": "prosimos", "protocol": {**run.PROTOCOL["prosimos"], "replicas": 2},
               "networks": [{"network": "mm1", "title": "M/M/1", "replicas": 2, "cases": 50_000,
                             "seconds": 3.0, "within": True, "measures": rows}]}
    text = report.render([payload])
    assert "| prosimos | M/M/1 | 2 × 50.000 | 3/3 | 0,00 | 3 s |" in text
    assert "| Sportello | attesa in coda per visita (s) | 1.350,0 | 1.350,0 ± 50,0 | +0,00 | sì |" in text


def _replica(wait: float, utilization: float):
    from tests.simulation.benchmark.analytic.queueing import Replica

    return Replica({("wait", "Sportello"): wait, ("sojourn", "Sportello"): wait + 450.0,
                    ("utilization", "Sportello"): utilization})


@pytest.mark.parametrize("network", [MM1, JACKSON], ids=lambda n: n.name)
def test_prosimos_reproduces_the_formula(network):
    # Guardia della CI, non la meta (quella e' run.py: 30 repliche, 3 SE). 10 repliche da 5.000 casi:
    # l'SE viene da 9 gradi di liberta', e con t_9 P(|t| > 5) ~ 0,0007 per misura, ~1% sulle 14 di
    # M/M/1 e Jackson. Basta a non diventare rossa per un cambio innocuo dei semi o di Prosimos, e
    # coglie ancora un servizio letto male del 5% (sull'utilizzo l'SE e' ~0,006).
    pytest.importorskip("prosimos")
    replicas = [run.replica("prosimos", network, 5000, seed) for seed in range(1, 11)]
    outside = [r for r in run.compare(network, replicas, k=5.0) if not r["within"]]
    assert outside == []
