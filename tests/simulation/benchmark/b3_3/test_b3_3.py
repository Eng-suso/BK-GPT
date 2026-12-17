"""B3.3: discovery del control flow sound e verdetto della scheda B3.3-1."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from backend.simulation.ir.model import Branch, Gateway
from backend.simulation.ir.soundness import check_soundness
from tests.simulation.benchmark.b3_3.discovery import (
    BPMN_NS,
    _choices,
    change_point,
    END,
    Block,
    blocks,
    concurrency,
    discover,
    ordered,
    steps,
    to_bpmn,
    waves,
)
from tests.simulation.benchmark.b3_3.report import meta
from tests.simulation.benchmark.b3_3.run import FLOWS, WAITING, fingerprint, transplant, with_probabilities
from tests.simulation.benchmark.log_distance import Event, cases

T0 = datetime(2026, 1, 5, 9, tzinfo=UTC)


def _case(case: str, *spans: tuple[str, float, float]) -> list[Event]:
    """Un caso da (attivita', inizio, fine) in ore dal suo inizio."""
    return [Event(case, a, T0 + timedelta(hours=s), T0 + timedelta(hours=e)) for a, s, e in spans]


def _log() -> list[Event]:
    """A, poi B e C in parallelo (sovrapposti), poi D; un caso su quattro finisce dopo A."""
    log = []
    for n in range(30):
        if n % 4 == 3:
            log += _case(f"c{n}", ("A", 0, 1))
        elif n % 2:
            log += _case(f"c{n}", ("A", 0, 1), ("B", 1, 3), ("C", 1.5, 2), ("D", 3, 4))
        else:
            log += _case(f"c{n}", ("A", 0, 1), ("C", 1, 2), ("B", 1.2, 3), ("D", 3, 4))
    return log


def _sound(bpmn: str, probabilities: list[dict]) -> list:
    """I problemi di VAL-01 del modello con quelle probabilita'."""
    gateways = [Gateway(element_id=g["gateway_id"], branches=tuple(Branch(flow_id=p["path_id"], probability=p["value"])
                                                                    for p in g["probabilities"])) for g in probabilities]
    return list(check_soundness(SimpleNamespace(gateways=gateways), bpmn).problems)


def test_overlapping_activities_form_a_parallel_block_and_early_ends_stay():
    model = discover(_log())
    assert model.branches == {frozenset({"B", "C"}): (("B",), ("C",))}
    after_a = model.successors("A")
    assert after_a[END] == pytest.approx(7 / 30)
    assert after_a[frozenset({"B", "C"})] == pytest.approx(23 / 30)


def test_the_bpmn_is_sound_with_one_task_per_activity_and_probabilities_summing_to_one():
    bpmn, probabilities = to_bpmn(discover(_log()))
    root = ET.fromstring(bpmn)
    names = [t.get("name") for t in root.iter(f"{{{BPMN_NS}}}task")]
    assert sorted(names) == ["A", "B", "C", "D"]
    assert len(list(root.iter(f"{{{BPMN_NS}}}parallelGateway"))) == 2
    for gateway in probabilities:
        assert sum(p["value"] for p in gateway["probabilities"]) == pytest.approx(1.0)
    assert _sound(bpmn, probabilities) == []


def test_loops_and_optional_branches_stay_sound():
    log = []
    for n in range(20):
        repeats = 1 + n % 3
        spans = [("A", 0, 1)] + [("R", 1 + k, 1.5 + k) for k in range(repeats)]
        spans += [("B", 5, 7), ("C", 5.5, 6)] if n % 5 else [("B", 5, 7)]  # C manca in un caso su cinque
        log += _case(f"c{n}", *spans)
    model = discover(log)
    assert model.successors("R")["R"] > 0  # il ciclo resta, con l'uscita
    assert model.presence(frozenset({"B", "C"}), "C") == pytest.approx(16 / 20)
    bpmn, probabilities = to_bpmn(model)
    assert _sound(bpmn, probabilities) == []


def test_order_counts_only_single_executions_with_a_duration():
    # X e Y in entrambi gli ordini senza sovrapporsi: concorrenti per l'ordine...
    swapped = [e for n in range(20) for e in _case(f"c{n}", *(
        [("X", 0, 1), ("Y", 1, 2)] if n % 2 else [("Y", 0, 1), ("X", 1, 2)]))]
    pairs = concurrency([ordered(evs) for evs in cases(swapped).values()])
    assert pairs[("X", "Y")].once == 20 and pairs[("X", "Y")].first == 10
    assert blocks(pairs, 20, theta=0.3, order=0.1, support=0.01) == [Block((("X",), ("Y",)))]
    # ...ma non se sono istanti, ne' dentro un ciclo.
    instants = [e for n in range(20) for e in _case(f"c{n}", *(
        [("X", 0, 0), ("Y", 1, 1)] if n % 2 else [("Y", 0, 0), ("X", 1, 1)]))]
    looped = [e for n in range(20) for e in _case(f"c{n}", ("X", 0, 1), ("Y", 1, 2), ("X", 2, 3))]
    for log in (instants, looped):
        pairs = concurrency([ordered(evs) for evs in cases(log).values()])
        assert blocks(pairs, 20, theta=0.3, order=0.1, support=0.01) == []


def test_a_branch_can_be_a_sequence_and_steps_collapse_the_block():
    # P1 -> P2 in fila, Q in parallelo a entrambe, in ordini diversi.
    log = []
    for n in range(20):
        q = (0.5, 1.5) if n % 2 else (2.5, 3.5)
        log += _case(f"c{n}", ("P1", 0, 1), ("P2", 2, 3), ("Q", *q))
    pairs = concurrency([ordered(evs) for evs in cases(log).values()])
    found = blocks(pairs, 20, theta=0.3, order=0.1, support=0.01)
    assert found == [Block((("P1", "P2"), ("Q",)))]
    trace = ordered(_case("x", ("P1", 0, 1), ("Q", 0.5, 1.5), ("P2", 2, 3)))
    [(step, done)] = steps(trace, [found[0].activities])
    assert step == found[0].activities and [e.activity for e in done] == ["P1", "Q", "P2"]
    bpmn, probabilities = to_bpmn(discover(log))
    assert _sound(bpmn, probabilities) == []


def test_probabilities_replace_simod_only_on_the_same_gateways():
    scenario = {"gateway_branching_probabilities": [{"gateway_id": "g", "probabilities": [
        {"path_id": "f1", "value": 0.9}, {"path_id": "f2", "value": 0.1}]}], "other": 1}
    ours = [{"gateway_id": "g", "probabilities": [{"path_id": "f1", "value": 0.5}, {"path_id": "f2", "value": 0.5}]}]
    assert with_probabilities(scenario, ours) == {"gateway_branching_probabilities": ours, "other": 1}
    with pytest.raises(RuntimeError):
        with_probabilities(scenario, [{"gateway_id": "g", "probabilities": [{"path_id": "f3", "value": 1.0}]}])
    extra = scenario | {"gateway_branching_probabilities": [*scenario["gateway_branching_probabilities"],
                                                            {"gateway_id": "h", "probabilities": [{"path_id": "f9", "value": 1.0}]}]}
    with pytest.raises(RuntimeError, match="h"):
        with_probabilities(extra, ours)  # una scelta di SIMOD senza probabilita' nostre


def _result(ngd: float, *, status: str = "measured", val01: str = "supera", ci: float = 0.01, seconds: float = 10.0) -> dict:
    metrics = {m: {"mean": 1.0, "ci95": 0.1, "replicas": [1.0] * 10} for m in
               ("cycle_time_w1", "relative_event", "absolute_event", "circadian_event", "case_arrival")}
    metrics["ngram"] = {"mean": ngd, "ci95": ci, "replicas": [ngd] * 10}
    ident = {m: "identificabile" for m in metrics}
    return {"status": status, "metrics": metrics if status == "measured" else {}, "identifiability": ident,
            "cost": {"discovery_seconds": seconds, "simulation_seconds": [1.0], "val01": val01, "discovery_peak_mb": 100.0}}


def test_meta_needs_no_ngd_loss_and_val01_everywhere():
    phase = "validation_complete"
    results = {("L1", phase, "b33_flow"): _result(0.10), ("L1", phase, "simod_extr"): _result(0.30),
               ("L2", phase, "b33_flow"): _result(0.20), ("L2", phase, "simod_extr"): _result(0.205)}
    v = meta(results, phase, ["L1", "L2"])
    assert v["verdict"] == "GO" and v["score"] == {"vince": 1, "pari": 1, "perde": 0}
    results[("L2", phase, "b33_flow")] = _result(0.30)
    assert meta(results, phase, ["L1", "L2"])["verdict"] == "NO-GO"
    results[("L2", phase, "b33_flow")] = _result(0.20, val01="non supera: ...")
    assert meta(results, phase, ["L1", "L2"])["reasons"] == ["VAL-01 non superato su L2"]


def test_meta_needs_the_candidate_within_the_budget_even_under_twice_the_base():
    phase = "validation_complete"
    results = {("L1", phase, "b33_flow"): _result(0.10, seconds=7500.0), ("L1", phase, "simod_extr"): _result(0.30, seconds=7000.0)}
    v = meta(results, phase, ["L1"])
    assert v["verdict"] == "NO-GO" and v["over_budget"] == ["L1"] and v["costlier_than_double"] == []


def test_meta_excludes_a_log_where_neither_runs_and_counts_a_base_out_of_budget_as_a_loss():
    phase = "validation_complete"
    over = _result(0.0, status="out_of_budget")
    results = {("L1", phase, "b33_flow"): _result(0.10), ("L1", phase, "simod_extr"): _result(0.30),
               ("big", phase, "b33_flow"): over, ("big", phase, "simod_extr"): over}
    v = meta(results, phase, ["L1", "big"])
    assert v["verdict"] == "GO" and v["excluded"] == ["big"]
    results[("big", phase, "b33_flow")] = _result(0.10)
    assert meta(results, phase, ["L1", "big"])["ngd"]["big"] == "vince"
    assert meta(results, phase, ["L1", "big", "L3"])["verdict"] == "INCOMPLETO"


def test_meta_counts_identical_deterministic_results_as_a_tie():
    phase = "validation_complete"
    same = _result(0.10, ci=0.0)
    results = {("L1", phase, "b33_flow"): same, ("L1", phase, "simod_extr"): same}
    v = meta(results, phase, ["L1"])
    assert v["verdict"] == "GO" and v["score"]["pari"] == 1 and v["guard_losses"] == {}


def _two_sequences() -> list[Event]:
    """A1 -> A2 in parallelo a B1 -> B2, con A1 sempre prima di B2: nella scheda 1 un ramo solo."""
    log = []
    for n in range(20):
        b = (0.5, 1.5, 1.6, 2.6) if n % 2 else (1.2, 2.0, 2.1, 3.5)
        log += _case(f"c{n}", ("S", -1, 0), ("A1", 0, 1), ("A2", 1.1, 2.4), ("B1", *b[:2]), ("B2", *b[2:]), ("E", 4, 5))
    return log


def test_partition_splits_two_sequences_running_side_by_side():
    log = _two_sequences()
    traces = [ordered(evs) for evs in cases(log).values()]
    pairs = concurrency(traces)
    assert ("A1", "B2") in pairs and not pairs[("A1", "B2")].concurrent(20, 0.3, 0.1, 0.01)
    assert blocks(pairs, 20, 0.3, 0.1, 0.01) == []  # scheda 1: il gruppo resta con un ramo e si scarta
    assert blocks(pairs, 20, 0.3, 0.1, 0.01, partition=True) == [Block((("A1", "A2"), ("B1", "B2")))]
    bpmn, probabilities = to_bpmn(discover(log, partition=True))
    assert _sound(bpmn, probabilities) == []


def _base_with_timer(log: list[Event], activity: str) -> tuple[str, dict, dict[str, str]]:
    """Il modello della base (tutto in sequenza) con un timer davanti ad ``activity``: (BPMN, scenario, nome -> id)."""
    base_bpmn, base_probs = to_bpmn(discover(log, theta=1.1, order=1.0))
    root = ET.fromstring(base_bpmn)
    q = lambda tag: f"{{{BPMN_NS}}}{tag}"  # noqa: E731
    process = next(root.iter(q("process")))
    ids = {t.get("name"): t.get("id") for t in root.iter(q("task"))}
    entering = next(f for f in process.iter(q("sequenceFlow")) if f.get("targetRef") == ids[activity])
    timer = ET.SubElement(process, q("intermediateCatchEvent"), {"id": "Event_1"})
    ET.SubElement(timer, q("outgoing")).text = "Flow_t"
    ET.SubElement(timer, q("timerEventDefinition"))
    ET.SubElement(process, q("sequenceFlow"), {"id": "Flow_t", "sourceRef": "Event_1", "targetRef": ids[activity]})
    entering.set("targetRef", "Event_1")
    base_scenario = {
        "task_resource_distribution": [{"task_id": i, "resources": [{"resource_id": "r"}]} for i in ids.values()],
        "resource_profiles": [{"id": "p", "resource_list": [{"id": "r", "assignedTasks": list(ids.values())}]}],
        "event_distribution": [{"event_id": "Event_1", "distribution_name": "fix"}],
        "gateway_branching_probabilities": base_probs,
        "resource_calendars": ["base"],
    }
    return ET.tostring(root, encoding="unicode"), base_scenario, ids


def test_transplant_keeps_the_base_scenario_and_timers_and_changes_only_the_paths():
    log = _log()
    base, base_scenario, ids = _base_with_timer(log, "D")
    q = lambda tag: f"{{{BPMN_NS}}}{tag}"  # noqa: E731
    ours, probabilities = to_bpmn(discover(log))
    bpmn, scenario = transplant(base, base_scenario, ours, probabilities)
    new = ET.fromstring(bpmn)
    our_ids = {t.get("name"): t.get("id") for t in new.iter(q("task"))}
    flows = {f.get("id"): f for f in new.iter(q("sequenceFlow"))}
    event = next(new.iter(q("intermediateCatchEvent")))
    assert event.get("id") == "Event_1" and flows[event.find(q("outgoing")).text].get("targetRef") == our_ids["D"]
    assert sorted(t["task_id"] for t in scenario["task_resource_distribution"]) == sorted(our_ids.values())
    assert scenario["resource_profiles"][0]["resource_list"][0]["assignedTasks"] == [our_ids[n] for n in ids]
    assert scenario["resource_calendars"] == ["base"] and scenario["event_distribution"] == base_scenario["event_distribution"]
    assert scenario["gateway_branching_probabilities"] == probabilities
    assert _sound(bpmn, probabilities) == []
    with pytest.raises(RuntimeError):
        transplant(base, base_scenario, to_bpmn(discover([e for e in log if e.activity != "C"]))[0], [])


def test_sequences_make_the_block_a_choice_among_the_observed_orders():
    model = discover(_log())
    assert model.orders[frozenset({"B", "C"})] == {("C", "B"): 15, ("B", "C"): 8}
    bpmn, probabilities = to_bpmn(model, sequences=True)
    root = ET.fromstring(bpmn)
    assert sorted(t.get("name") for t in root.iter(f"{{{BPMN_NS}}}task")) == ["A", "B", "B", "C", "C", "D"]
    assert not list(root.iter(f"{{{BPMN_NS}}}parallelGateway"))
    split = next(g for g in probabilities if g["gateway_id"].startswith("order_split"))
    assert [p["value"] for p in split["probabilities"]] == pytest.approx([15 / 23, 8 / 23])
    assert _sound(bpmn, probabilities) == []


def test_transplant_puts_the_timer_and_the_resources_on_every_copy_of_a_task():
    log = _log()
    base, base_scenario, _ = _base_with_timer(log, "B")
    ours, probabilities = to_bpmn(discover(log), sequences=True)
    bpmn, scenario = transplant(base, base_scenario, ours, probabilities)
    q = lambda tag: f"{{{BPMN_NS}}}{tag}"  # noqa: E731
    new = ET.fromstring(bpmn)
    copies = sorted(t.get("id") for t in new.iter(q("task")) if t.get("name") == "B")
    flows = {f.get("id"): f for f in new.iter(q("sequenceFlow"))}
    events = {e.get("id"): flows[e.find(q("outgoing")).text].get("targetRef") for e in new.iter(q("intermediateCatchEvent"))}
    assert sorted(events) == ["Event_1", "Event_1_1"] and sorted(events.values()) == copies
    assert [e["event_id"] for e in scenario["event_distribution"]] == ["Event_1", "Event_1_1"]
    tasks = [t.get("id") for t in new.iter(q("task"))]
    assert sorted(t["task_id"] for t in scenario["task_resource_distribution"]) == sorted(tasks)
    assert sorted(scenario["resource_profiles"][0]["resource_list"][0]["assignedTasks"]) == sorted(tasks)
    assert _sound(bpmn, probabilities) == []


def test_waves_keep_in_parallel_what_overlapped_and_in_line_what_did_not():
    one = _case("x", ("A", 0, 2), ("B", 1, 3), ("C", 3, 4), ("D", 5, 5))
    assert waves(ordered(one)) == (("A", "B"), ("C",), ("D",))
    model = discover(_log())
    assert model.shapes[frozenset({"B", "C"})] == {(("C", "B"),): 15, (("B", "C"),): 8}
    bpmn, probabilities = to_bpmn(model, sequences=True, overlap=True)
    root = ET.fromstring(bpmn)
    assert sorted(t.get("name") for t in root.iter(f"{{{BPMN_NS}}}task")) == ["A", "B", "B", "C", "C", "D"]
    assert len(list(root.iter(f"{{{BPMN_NS}}}parallelGateway"))) == 4
    assert _sound(bpmn, probabilities) == []


def test_memory_two_bounds_a_loop_to_the_repetitions_seen_in_the_log():
    log = []
    for n in range(20):
        repeat = ("B", 2, 3) if n % 2 else ("C", 2, 3)
        log += _case(f"c{n}", ("A", 0, 1), ("B", 1, 2), repeat, *([("C", 3, 4)] if n % 2 else []))
    first = discover(log)
    assert first.successors("B") == pytest.approx({"B": 1 / 3, "C": 2 / 3})  # primo ordine: B ripetuto senza limite
    model = discover(log, memory=2)
    assert model.successors(("B", "B")) == {"C": 1.0}
    assert model.successors(("A", "B")) == pytest.approx({"B": 0.5, "C": 0.5})
    bpmn, probabilities = to_bpmn(model)
    names = sorted(t.get("name") for t in ET.fromstring(bpmn).iter(f"{{{BPMN_NS}}}task"))
    assert names == ["A", "B", "B", "C"]  # stati (inizio, A), (A, B), (B, B), (B, C)
    assert _sound(bpmn, probabilities) == []
    with pytest.raises(ValueError):
        discover(log, memory=3)


def _regime_log() -> list[Event]:
    """120 casi A -> B, poi 120 casi A -> C: le scelte cambiano a meta' log."""
    log = []
    for n in range(240):
        start = n * 2.0
        log += _case(f"c{n:03}", ("A", start, start + 1), ("B" if n < 120 else "C", start + 1, start + 2))
    return log


def test_the_change_point_is_where_the_choices_change_and_absent_without_a_change():
    traces = sorted((ordered(v) for v in cases(_regime_log()).values()), key=lambda t: t[0].start)
    k = change_point([steps(t, []) for t in traces])
    assert k is not None and abs(k - 120) <= 6
    steady = [e for e in _regime_log() if e.case_id < "c120"]
    traces = sorted((ordered(v) for v in cases(steady).values()), key=lambda t: t[0].start)
    assert change_point([steps(t, []) for t in traces]) is None



def test_the_order_in_a_block_and_the_step_after_it_are_separate_choices():
    log = _case("x", ("A", 0, 1), ("B", 1, 3), ("C", 1.5, 2.5), ("D", 3, 4))
    trace = ordered(log)
    found = blocks(concurrency([trace]), 1, 0.3, 0.1, 0.01, partition=True)
    choices = _choices([steps(trace, [b.activities for b in found])])
    block = next(iter(found)).activities
    assert choices[block, "D"] == 1 and choices[("ordine", block), ("B", "C")] == 1

def test_drift_and_recency_weigh_the_old_cases_without_dropping_their_paths():
    model = discover(_regime_log(), drift=True, old=0.01)
    after_a = model.successors("A")
    assert after_a["C"] > 0.95 and after_a["B"] > 0  # il percorso vecchio resta, con poco peso
    assert discover(_regime_log(), recent=0.5, old=0.01).successors("A") == pytest.approx(after_a, abs=0.02)
    assert discover(_regime_log()).successors("A") == {"B": 0.5, "C": 0.5}
    with pytest.raises(ValueError):
        discover(_regime_log(), recent=0)



def test_the_regime_change_needs_enough_cases_after_it():
    assert discover(_regime_log(), drift=True, old=0.01, min_recent=121).successors("A") == {"B": 0.5, "C": 0.5}
    assert discover(_regime_log(), drift=True, old=0.01, min_recent=100).successors("A")["C"] > 0.95


def test_backoff_gives_a_rare_state_the_successors_of_its_last_step():
    log = []
    for n in range(20):
        log += _case(f"c{n}", ("A", 0, 1), ("B", 1, 2), ("C", 2, 3))
    for n in range(2):
        log += _case(f"r{n}", ("X", 0, 1), ("B", 1, 2), ("D", 2, 3))
    model = discover(log, memory=2)
    assert model.successors(("X", "B")) == {"D": 1.0}
    backed = discover(log, memory=2, backoff=5)
    assert backed.successors(("X", "B")) == pytest.approx({"C": 20 / 22, "D": 2 / 22})
    assert backed.successors(("A", "B")) == {"C": 1.0}  # visitato abbastanza: resta com'e'
    bpmn, probabilities = to_bpmn(backed)
    assert _sound(bpmn, probabilities) == []

def test_from_card_3_ced_counts_only_where_the_base_arrivals_hold():
    phase = "validation_complete"
    results = {}
    for log, car in (("far1", 150.0), ("far2", 104.0), ("near", 27.5)):
        base, ours = _result(0.30), _result(0.10)
        base["metrics"]["case_arrival"]["mean"] = car
        ours["metrics"]["circadian_event"] = {"mean": 2.0, "ci95": 0.1, "replicas": [2.0] * 10}  # CED perde
        results |= {(log, phase, "simod_extr"): base, (log, phase, "b33_m2"): ours, (log, phase, "b33_seq"): ours}
    logs = ["far1", "far2", "near"]
    v = meta(results, phase, logs, "b33_m2")
    assert v["verdict"] == "GO" and v["guard_losses"] == {"CED": ["near"]}
    assert meta(results, phase, logs, "b33_seq")["guard_losses"] == {"CED": logs}  # le schede 1 e 2 restano com'erano


def test_cache_names_follow_the_code_and_the_options_and_waiting_cards_are_named():
    prints = {config: fingerprint(config) for config in FLOWS}
    assert len(set(prints.values())) == len(FLOWS) and prints["b33_m2"] == fingerprint("b33_m2")
    assert WAITING <= set(FLOWS)
