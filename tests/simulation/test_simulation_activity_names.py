"""Due attivita' con lo stesso nome restano due nel log, nei KPI e nel replay.

Il motore scrive nel log il nome, non l'id: due «Approva» diventavano una riga
sola. Le copie che DeliR crea di un'attivita' (durate per categoria) invece
sono la stessa attivita' e devono restare insieme.
"""

import json
from collections import Counter

from backend.eventlog.bpmn_match import ModelElement, suggest_matches
from backend.schemas.simulation import CreateSimulationRunRequest
from backend.simulation.bpmn_normalizer import normalize_bpmn_for_prosimos
from backend.simulation.ir.activity_names import distinct_activity_names
from backend.simulation.log_processor import activity_name_to_element_id, process_prosimos_log
from backend.simulation.scenario_builder import (
    build_prosimos_scenario,
    describe_scenario_template,
    parse_bpmn_for_simulation,
)


def _bpmn(*names: str) -> str:
    ids = [f"T{i}" for i in range(1, len(names) + 1)]
    tasks = "".join(f'<bpmn:userTask id="{i}" name="{n}" />' for i, n in zip(ids, names, strict=True))
    path = ["S", *ids, "E"]
    flows = "".join(
        f'<bpmn:sequenceFlow id="f{i}" sourceRef="{a}" targetRef="{b}" />'
        for i, (a, b) in enumerate(zip(path, path[1:], strict=False))
    )
    return normalize_bpmn_for_prosimos(
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="D"><bpmn:process id="P">'
        f'<bpmn:startEvent id="S" />{tasks}<bpmn:endEvent id="E" />{flows}</bpmn:process></bpmn:definitions>'
    )


def _names(xml: str) -> list[str]:
    return [task.name for task in parse_bpmn_for_simulation(xml)[0]]


def _request(count: int, **first) -> CreateSimulationRunRequest:
    tasks = [{"element_id": f"T{i}", "mean_seconds": 600} for i in range(1, count + 1)]
    tasks[0].update(first)
    patch = {"case_attributes": [{"name": "tipo", "options": [
        {"value": "premium", "probability": 0.5}, {"value": "standard", "probability": 0.5}]}]}
    return CreateSimulationRunRequest(total_cases=10, tasks=tasks, model_patch=patch if first else None)


def test_the_engine_gets_distinct_names_and_the_consultant_keeps_theirs():
    xml = _bpmn("Approva", "Ordina", "Approva")

    scenario = build_prosimos_scenario(bpmn_xml=xml, request=_request(3))

    assert _names(scenario.bpmn_xml) == ["Approva", "Ordina", "Approva (2)"]
    assert activity_name_to_element_id(scenario.bpmn_xml) == {"Approva": "T1", "Ordina": "T2", "Approva (2)": "T3"}
    assert [a["name"] for a in scenario.model["activities"]] == ["Approva", "Ordina", "Approva"]


def test_a_number_already_in_use_is_skipped_and_edge_spaces_do_not_hide_a_twin():
    assert _names(distinct_activity_names(_bpmn("Approva", "Approva (2)", "Approva ", "Approva"))) == [
        "Approva", "Approva (2)", "Approva (3)", "Approva (4)"]


def test_without_twins_nothing_is_rewritten():
    xml = _bpmn("Approva", "Ordina")
    assert distinct_activity_names(xml) is xml
    assert build_prosimos_scenario(bpmn_xml=xml, request=_request(2)).bpmn_xml is None


def test_the_copies_of_one_activity_keep_its_name():
    by_type = {"attribute": "tipo", "variants": [{"value": "premium", "mean_seconds": 60, "distribution": "fixed"}]}

    scenario = build_prosimos_scenario(bpmn_xml=_bpmn("Approva", "Approva"), request=_request(2, duration_by=by_type))

    names = {task.id: task.name for task in parse_bpmn_for_simulation(scenario.bpmn_xml)[0]}
    assert names == {"T1": "Approva", "T1__dur_1": "Approva", "T2": "Approva (2)"}


def test_each_twin_has_its_own_kpis_and_its_own_place_on_the_canvas():
    scenario = build_prosimos_scenario(bpmn_xml=_bpmn("Approva", "Approva"), request=_request(2))
    log = "case_id,activity,enable_time,start_time,end_time,resource\n" + "".join(
        f"{case},{name},2026-01-05 {a}+00:00,2026-01-05 {b}+00:00,2026-01-05 {c}+00:00,R_0\n"
        for case, name, a, b, c in [
            (0, "Approva", "09:00:00.000000", "09:00:00.000000", "09:10:00.000000"),
            (0, "Approva (2)", "09:10:00.000000", "10:10:00.000000", "10:15:00.000000"),
        ]
    )

    summary, replay = process_prosimos_log(
        log, normalized_bpmn_xml=scenario.bpmn_xml, scenario_payload=scenario.payload, prosimos_stats={},
        name_to_element_id=activity_name_to_element_id(scenario.bpmn_xml),
    )

    rows = {row["el"]: (row["count"], row["wait"]["avg"], row["processing"]["avg"]) for row in summary["byActivity"]}
    assert rows == {"T1": (1, 0.0, 600.0), "T2": (1, 3600.0, 300.0)}
    assert summary["sameNameActivities"] == [{"name": "Approva", "els": ["T1", "T2"]}]
    assert '"T2"' in json.dumps(replay)


def test_a_real_log_with_that_name_stays_ambiguous():
    template = describe_scenario_template(_bpmn("Approva", "Approva"))
    elements = [ModelElement(task.element_id, task.name) for task in template.tasks]

    report = suggest_matches(Counter({"Approva": 3}), elements)

    assert (report.matches[0].element_id, report.matches[0].reason) == (None, "ambiguous")


def test_names_a_real_log_would_match_alike_are_the_same_group():
    scenario = build_prosimos_scenario(bpmn_xml=_bpmn("Approva", "approva"), request=_request(2))
    xml = scenario.bpmn_xml or _bpmn("Approva", "approva")
    log = "case_id,activity,enable_time,start_time,end_time,resource\n0,Approva,2026-01-05 09:00:00+00:00,2026-01-05 09:00:00+00:00,2026-01-05 09:10:00+00:00,R_0\n"

    summary, _ = process_prosimos_log(
        log, normalized_bpmn_xml=xml, scenario_payload=scenario.payload, prosimos_stats={},
        name_to_element_id=activity_name_to_element_id(xml),
    )

    assert summary["sameNameActivities"] == [{"name": "Approva", "els": ["T1", "T2"]}]
