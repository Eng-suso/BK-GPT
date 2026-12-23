"""Un processo grande si disegna per fasi: vista d'insieme piccola, niente perso, stesso risultato ogni volta."""

import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest

from backend.bpmn import build_bpmn_semantic_model, phases, semantic_model_to_bpmn_xml
from backend.bpmn.canvas_layout import apply_enterprise_layout
from backend.bpmn.soundness import analyze_control_flow
from backend.process_understanding import (
    ProcessFlowEdge,
    ProcessPath,
    ProcessPhase,
    ProcessStructure,
    ProcessUnderstanding,
)
from backend.simulation.bpmn_normalizer import normalize_bpmn_for_prosimos
from backend.simulation.bpmn_resources import describe_bpmn_resources

NS = {
    "b": "http://www.omg.org/spec/BPMN/20100524/MODEL",
    "bd": "http://www.omg.org/spec/BPMN/20100524/DI",
}
EXTRACTED = sorted(Path("tests/fixtures/extracted_plans").glob("*.plan.json"))


def interviews(voices: int, steps_each: int = 15, roles_each: int = 5) -> ProcessUnderstanding:
    """Un P2P raccontato da `voices` persone, ognuna con i suoi ruoli e i suoi passaggi."""
    actors, lanes, steps, path, decisions = [], [], [], [], []
    for voice in range(voices):
        for role in range(roles_each):
            actor = f"v{voice}_r{role}"
            actors.append({"id": actor, "label": f"Ruolo {role} voce {voice}", "kind": "role"})
            lanes.append({"id": f"l_{actor}", "label": f"Ruolo {role} voce {voice}", "pool_id": "azienda", "actor_ids": [actor]})
        ids = [f"v{voice}_s{index}" for index in range(steps_each)]
        steps += [
            {"id": step, "label": f"Registrare la pratica {index} di {voice}", "actor_ids": [f"v{voice}_r{index % roles_each}"]}
            for index, step in enumerate(ids)
        ]
        decision = f"v{voice}_d"
        decisions.append({
            "id": decision, "label": f"Importo {voice} sopra soglia?", "outcomes": ["Sì", "No"],
            "outcome_details": [
                {"id": f"{decision}a", "label": "Sì", "target_ref": ids[-1]},
                {"id": f"{decision}b", "label": "No, da rivedere", "target_ref": ids[2]},
            ],
        })
        path += [*ids[:-1], decision, ids[-1]]
    return ProcessUnderstanding.model_validate({
        "title": "P2P", "actors": actors, "steps": steps, "decisions": decisions, "main_success_path": path,
        "bpmn_topology": {
            "pools": [{"id": "azienda", "label": "Mecnova", "actor_ids": [actor["id"] for actor in actors]}],
            "lanes": lanes,
        },
    })


def compiled(process: ProcessUnderstanding):
    return build_bpmn_semantic_model(process_id="p", process_name="Processo", process=process)


def step_refs(model) -> Counter:
    return Counter(ref for node in model.flowNodes for ref in node.sourceRefs if ref.startswith("steps:"))


@pytest.mark.parametrize("voices", [4, 10, 20])
def test_the_overview_does_not_grow_with_the_interviews(voices):
    process = interviews(voices)
    model = compiled(process)
    views = phases.views_of(model.flowNodes)

    assert len(views[None]) <= phases.MAX_ELEMENTS_IN_ONE_VIEW
    assert 3 <= sum(node.type == "subProcess" for node in views[None]) <= 9
    assert step_refs(model) == Counter(f"steps:{step.id}" for step in process.steps)
    lanes = Counter(lane.parentId for lane in model.lanes)
    assert None not in lanes and max(lanes.values()) <= phases.MAX_LANES_IN_ONE_VIEW


@pytest.mark.parametrize("path", EXTRACTED, ids=lambda path: path.stem)
def test_folding_a_real_plan_loses_nothing_and_breaks_no_flow(path, monkeypatch):
    data = json.loads(path.read_text())
    process = ProcessUnderstanding.model_validate(data.get("plan", data))
    flat = compiled(process)
    monkeypatch.setattr(phases, "MAX_ELEMENTS_IN_ONE_VIEW", 12)
    folded = compiled(process)

    named = {ref for node in flat.flowNodes for ref in node.sourceRefs}
    assert {ref for node in folded.flowNodes for ref in node.sourceRefs} == named
    assert step_refs(folded) == step_refs(flat)
    assert {issue.message for issue in analyze_control_flow(folded).errors} <= {
        issue.message for issue in analyze_control_flow(flat).errors
    }
    by_id = {node.id: node for node in folded.flowNodes}
    assert all(by_id[flow.sourceRef].parentId == by_id[flow.targetRef].parentId for flow in folded.sequenceFlows)

    root = ET.fromstring(semantic_model_to_bpmn_xml(folded))
    drawn = Counter(shape.get("bpmnElement") for shape in root.iter(f"{{{NS['bd']}}}BPMNShape"))
    assert all(drawn[node.id] == 1 for node in folded.flowNodes)
    boxes = [node.id for node in folded.flowNodes if node.type == "subProcess" and not node.triggeredByEvent]
    planes = [plane.get("bpmnElement") for plane in root.iter(f"{{{NS['bd']}}}BPMNPlane")]
    assert set(boxes) <= set(planes) and len(planes) == len(set(planes))


@pytest.mark.parametrize("voices", [2, 10])
def test_the_same_plan_always_gives_the_same_drawing(voices):
    process = interviews(voices)
    once = semantic_model_to_bpmn_xml(compiled(process))

    assert semantic_model_to_bpmn_xml(compiled(ProcessUnderstanding.model_validate_json(process.model_dump_json()))) == once
    assert apply_enterprise_layout(once) == once


def test_the_phases_of_the_plan_are_the_ones_drawn_and_a_new_step_joins_its_neighbours():
    process = interviews(5)
    ids = [step.id for step in process.steps]
    process.structure = ProcessStructure(phases=[
        ProcessPhase(id="richiesta", label="Richiesta di acquisto", step_ids=ids[:30]),
        # `v2_s5` non e' in nessuna fase: e' arrivato dopo.
        ProcessPhase(id="ordine", label="Ordine", step_ids=[i for i in ids[30:60] if i != "v2_s5"]),
        ProcessPhase(id="fattura", label="Fattura e pagamento", step_ids=ids[60:]),
    ])
    model = compiled(process)
    boxes = {node.id: node.name for node in model.flowNodes if node.type == "subProcess"}
    assert list(boxes.values()) == ["Richiesta di acquisto", "Ordine", "Fattura e pagamento"]
    late = next(node for node in model.flowNodes if "steps:v2_s5" in node.sourceRefs)
    assert boxes[late.parentId] == "Ordine"


def test_work_that_runs_in_parallel_stays_in_one_phase():
    process = interviews(5)
    ids = [step.id for step in process.steps]
    # Il confine fra le fasi cade in mezzo a due rami che procedono insieme.
    first, left, right, after = ids[20], ids[21], ids[22], ids[23]
    process.decisions.append(type(process.decisions[0]).model_validate({
        "id": "insieme", "label": "In parallelo", "gateway_type": "parallel",
        "outcome_details": [
            {"id": "a", "label": "Magazzino", "target_ref": left},
            {"id": "b", "label": "Amministrazione", "target_path_id": "amministrazione"},
        ],
    }))
    process.main_success_path.remove(right)
    process.alternative_paths = [ProcessPath(id="amministrazione", label="Amministrazione", sequence=[right], rejoins_at=after)]
    process.flow_edges = [ProcessFlowEdge(id="e", source_id=first, target_id="insieme", label="Pronto")]
    process.structure = ProcessStructure(phases=[
        ProcessPhase(id="prima", label="Prima", step_ids=ids[:22]),
        ProcessPhase(id="dopo", label="Dopo", step_ids=ids[22:]),
    ])
    model = compiled(process)
    split = next(node for node in model.flowNodes if node.type == "parallelGateway")
    where = {node.id: node.parentId for node in model.flowNodes}
    assert split.parentId
    for flow in model.sequenceFlows:
        if flow.sourceRef == split.id:
            assert where[flow.targetRef] == split.parentId


def _paths(xml: str) -> set[tuple[str, str]]:
    """Le coppie di passaggi che il processo mette uno dopo l'altro, saltando eventi e gateway."""
    process = ET.fromstring(xml).find("b:process", NS)
    names = {node.get("id"): node.get("name") for node in process if node.tag == f"{{{NS['b']}}}task"}
    onward: dict[str, list[str]] = {}
    for flow in process.findall("b:sequenceFlow", NS):
        onward.setdefault(flow.get("sourceRef"), []).append(flow.get("targetRef"))
    found = set()
    for start, name in names.items():
        seen, queue = set(), list(onward.get(start, []))
        while queue:
            node = queue.pop()
            if node in seen:
                continue
            seen.add(node)
            if node in names:
                found.add((name, names[node]))
            else:
                queue += onward.get(node, [])
    return found


@pytest.mark.parametrize("path", EXTRACTED, ids=lambda path: path.stem)
def test_the_simulation_sees_the_same_process_with_or_without_phases(path, monkeypatch):
    data = json.loads(path.read_text())
    process = ProcessUnderstanding.model_validate(data.get("plan", data))
    flat = normalize_bpmn_for_prosimos(semantic_model_to_bpmn_xml(compiled(process)))
    monkeypatch.setattr(phases, "MAX_ELEMENTS_IN_ONE_VIEW", 12)
    folded = semantic_model_to_bpmn_xml(compiled(process))

    assert _paths(normalize_bpmn_for_prosimos(folded)) == _paths(flat)
    # Anche dopo un passaggio dal layout, che riscrive il documento.
    assert _paths(normalize_bpmn_for_prosimos(apply_enterprise_layout(folded))) == _paths(flat)


def test_a_large_process_simulates_every_step_one_by_one():
    process = interviews(4)
    folded = semantic_model_to_bpmn_xml(compiled(process))
    assert "phase:continues" in folded
    simulated = normalize_bpmn_for_prosimos(folded)
    assert ET.fromstring(simulated).find(".//b:subProcess", NS) is None
    tasks = {e.get("name") for e in ET.fromstring(simulated).iter(f"{{{NS['b']}}}task")}
    assert tasks == {step.label for step in process.steps}


def test_a_role_that_works_in_several_phases_is_one_resource():
    process = interviews(4)
    for step in process.steps:
        step.actor_ids = ["v0_" + step.actor_ids[0].split("_")[1]]
    model = compiled(process)
    tasks = {node.id for node in model.flowNodes if node.type == "task"}
    resources = describe_bpmn_resources(semantic_model_to_bpmn_xml(model), tasks)
    assert len({lane.parentId for lane in model.lanes}) > 1
    assert sorted(resource.name for resource in resources) == [f"Ruolo {role} voce 0" for role in range(5)]
    assert {task for resource in resources for task in resource.task_ids} == tasks
