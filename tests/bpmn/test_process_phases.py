"""Un processo grande si disegna per fasi: vista d'insieme piccola, niente perso, stesso risultato ogni volta."""

import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest

from backend.agents.plan_coherence import reachable
from backend.bpmn import canvas_layout, build_bpmn_semantic_model, compiler, phases, semantic_model_to_bpmn_xml
from backend.bpmn.canvas_layout import apply_enterprise_layout
from backend.bpmn.soundness import analyze_control_flow
from backend.eventlog.discovery import Block
from backend.eventlog.drawing import plan_of
from backend.process_understanding import (
    ProcessBoundaries,
    ProcessEvent,
    ProcessFlowEdge,
    ProcessPath,
    ProcessPhase,
    ProcessStructure,
    ProcessUnderstanding,
)
from backend.simulation.bpmn_normalizer import normalize_bpmn_for_prosimos
from backend.simulation.bpmn_resources import describe_bpmn_resources
from backend.workspace_services.bpmn_canvas_edit import (
    add_bpmn_element,
    connect_bpmn_elements,
    validate_bpmn_layout,
)
from tests.plan.big_process import interviews, purchase_to_pay

NS = {
    "b": "http://www.omg.org/spec/BPMN/20100524/MODEL",
    "bd": "http://www.omg.org/spec/BPMN/20100524/DI",
}
EXTRACTED = sorted(Path("tests/fixtures/extracted_plans").glob("*.plan.json"))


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
    tasks = {node.id for node in model.flowNodes if node.type in {"task", "userTask"}}
    resources = describe_bpmn_resources(semantic_model_to_bpmn_xml(model), tasks)
    assert len({lane.parentId for lane in model.lanes}) > 1
    assert sorted(resource.name for resource in resources) == [f"Ruolo {role} voce 0" for role in range(5)]
    assert {task for resource in resources for task in resource.task_ids} == tasks


def _phases_of(root: ET.Element) -> list[ET.Element]:
    return [sub for sub in root.iterfind(".//b:subProcess", NS) if sub.find("b:sequenceFlow", NS) is not None]


def _steps_of(phase: ET.Element) -> list[str]:
    return [e.get("id") for e in phase if e.tag.endswith(("Task", "task"))]


def test_a_new_step_joins_the_phase_of_the_step_it_is_connected_to():
    xml = apply_enterprise_layout(semantic_model_to_bpmn_xml(compiled(interviews(6))))
    phase = _phases_of(ET.fromstring(xml))[0]
    neighbour = _steps_of(phase)[-1]
    xml, added = add_bpmn_element(xml, "task", "Avvisare il fornitore")
    xml, _ = connect_bpmn_elements(xml, neighbour, added["id"], flow_id="new_flow")
    inside = next(sub for sub in _phases_of(ET.fromstring(xml)) if sub.get("id") == phase.get("id"))
    assert {added["id"], neighbour, "new_flow"} <= {e.get("id") for e in inside}
    lanes = [{ref.text for ref in lane.iterfind("b:flowNodeRef", NS)} for lane in inside.iter(f"{{{NS['b']}}}lane")]
    assert any({added["id"], neighbour} <= members for members in lanes)
    assert validate_bpmn_layout(xml)["valid"], validate_bpmn_layout(xml)["issues"]
    assert apply_enterprise_layout(xml) == xml


def test_steps_of_two_phases_are_never_joined_directly():
    xml = apply_enterprise_layout(semantic_model_to_bpmn_xml(compiled(interviews(6))))
    first, second = _phases_of(ET.fromstring(xml))[:2]
    with pytest.raises(ValueError, match="fasi diverse"):
        connect_bpmn_elements(xml, _steps_of(first)[0], _steps_of(second)[0])


def _followers(model) -> set[tuple[str, str]]:
    """Quale passaggio segue quale, attraversando gateway, inizi, fini e bordi delle fasi."""
    xml = semantic_model_to_bpmn_xml(model)
    return _paths(normalize_bpmn_for_prosimos(xml))


@pytest.mark.parametrize("process", [purchase_to_pay(), interviews(4)], ids=["ciclo passivo", "quattro voci"])
def test_a_plan_that_says_every_flow_is_divided_too_and_no_flow_changes(process, monkeypatch):
    """Con decisioni e ritorni, e anche quando il piano si disegna com'e' (graph_mode)."""
    divided = compiled(process)
    assert sum(node.type == "subProcess" for node in divided.flowNodes) >= 3
    assert len(phases.views_of(divided.flowNodes)[None]) <= phases.MAX_ELEMENTS_IN_ONE_VIEW
    monkeypatch.setattr(phases, "MAX_ELEMENTS_IN_ONE_VIEW", 10_000)
    monkeypatch.setattr(compiler, "MAX_ELEMENTS_IN_ONE_VIEW", 10_000)
    assert _followers(divided) == _followers(compiled(process))


def test_the_drawing_the_browser_tests_open_is_the_one_the_compiler_makes():
    xml = apply_enterprise_layout(semantic_model_to_bpmn_xml(build_bpmn_semantic_model(
        process_id="ciclo", process_name="Ciclo passivo", process=purchase_to_pay(),
    )))
    assert xml == Path("e2e/fixtures/phases/purchase.bpmn").read_text(encoding="utf-8")


def test_two_companies_with_their_own_process_are_not_cut_into_phases():
    """Una fase raccoglie lavoro di un processo solo: con due processi disegnati il modello resta com'e'."""
    process = interviews(4)
    pools = process.bpmn_topology.pools
    pools.append(pools[0].model_copy(update={"id": "fornitore", "label": "Fornitore", "rendering": "expanded"}))
    moved = {actor.id for actor in process.actors if actor.id.startswith("v3_")}
    pools[0].actor_ids = [actor_id for actor_id in pools[0].actor_ids if actor_id not in moved]
    pools[1].actor_ids = sorted(moved)
    for lane in process.bpmn_topology.lanes:
        if set(lane.actor_ids) <= moved:
            lane.pool_id = "fornitore"
    # Ognuna ha un inizio e una fine suoi: una freccia di sequenza non esce dal suo pool.
    process.events += [
        ProcessEvent(id="inizio_fornitore", label="Ordine ricevuto", type="start"),
        ProcessEvent(id="fine_azienda", label="Ordine inviato", type="end"),
    ]
    between = next(edge for edge in process.flow_edges if edge.target_id == "v3_s0")
    process.flow_edges.append(ProcessFlowEdge(id="fine_a", source_id=between.source_id, target_id="fine_azienda", label=""))
    between.source_id = "inizio_fornitore"
    model = compiled(process)
    apply_enterprise_layout(semantic_model_to_bpmn_xml(model))
    assert any(node.processId for node in model.flowNodes)
    assert not any(node.type == "subProcess" for node in model.flowNodes)


def _tangled(voices: int = 6) -> ProcessUnderstanding:
    """Un processo in cui da ogni punto il lavoro puo' saltare a molti altri, come nelle interviste vere."""
    process = interviews(voices)
    steps = [step.id for step in process.steps]
    for index in range(0, len(steps), 5):
        for jump in (31, 47, 62):
            process.flow_edges.append(ProcessFlowEdge(
                id=f"jump_{index}_{jump}", source_id=steps[index], target_id=steps[(index + jump) % len(steps)],
                label="", condition=f"caso {index} {jump}",
            ))
    return process


def test_many_jumps_between_phases_share_one_road_and_the_simulation_still_finds_each(monkeypatch):
    process = _tangled()
    divided = compiled(process)
    top = {node.id: node for node in divided.flowNodes if not node.parentId}
    boxes = [node for node in top.values() if node.type == "subProcess"]
    shown = [flow for flow in divided.sequenceFlows if flow.sourceRef in top]
    assert any(node.name == "Quale fase riprende il lavoro?" for node in top.values())
    assert len(shown) <= 7 * len(boxes)
    xml = semantic_model_to_bpmn_xml(divided)
    assert ET.fromstring(normalize_bpmn_for_prosimos(xml)).find(".//b:subProcess", NS) is None

    monkeypatch.setattr(phases, "MAX_ELEMENTS_IN_ONE_VIEW", 10_000)
    monkeypatch.setattr(compiler, "MAX_ELEMENTS_IN_ONE_VIEW", 10_000)
    assert _followers(divided) == _followers(compiled(process))


def test_the_start_carries_the_name_of_the_event_not_its_id():
    process = purchase_to_pay()
    process.events.append(ProcessEvent(id="avvio_x", label="Fabbisogno d'acquisto", type="start"))
    process.boundaries = ProcessBoundaries(start_event="avvio_x")
    assert next(node for node in compiled(process).flowNodes if node.id == "StartEvent_1").name == "Fabbisogno d'acquisto"


def test_a_name_with_no_free_spot_does_not_cost_the_sheet(monkeypatch):
    def nowhere(*_args):
        raise ValueError("nessuno spazio")

    monkeypatch.setattr(canvas_layout, "branch_label", nowhere)
    process = purchase_to_pay()
    root = ET.fromstring(apply_enterprise_layout(semantic_model_to_bpmn_xml(compiled(process))))
    drawn = {plane.get("bpmnElement") for plane in root.iter("{http://www.omg.org/spec/BPMN/20100524/DI}BPMNPlane")}
    assert {phase.get("id") for phase in _phases_of(root)} <= drawn
    assert any(flow.get("name") for flow in root.iter(f"{{{NS['b']}}}sequenceFlow"))


def _step(name: str) -> Block:
    return Block("step", 1, name)


def _maybe(*blocks: Block) -> Block:
    return Block("choice", 1, children=(*blocks, Block("nothing", 1)))


@pytest.mark.parametrize(("first", "second", "ways"), [(2, 9, 2), (3, 6, 3), (4, 5, 2), (4, 7, 4), (6, 6, 3), (8, 9, 4)])
def test_a_decision_left_between_two_phases_is_still_a_decision(first, second, ways, monkeypatch):
    # Un parallelo grande si prende i passaggi della fase seguente, che resta con la sola decisione.
    def together(area: str, branches: int) -> Block:
        return Block("parallel", 1, children=tuple(_maybe(_step(f"{area} {n}")) for n in range(branches)))

    process = plan_of(Block("sequence", 1, children=(
        _step("Apri"), together("Controllo", first), together("Verifica", second),
        _maybe(*(_step(f"Esito {n}") for n in range(ways))), _maybe(_step("Archivia")),
    )), title="Pratiche")
    folded = _paths(normalize_bpmn_for_prosimos(semantic_model_to_bpmn_xml(compiled(process))))
    monkeypatch.setattr(phases, "MAX_ELEMENTS_IN_ONE_VIEW", 10_000)
    flat = _paths(normalize_bpmn_for_prosimos(semantic_model_to_bpmn_xml(compiled(process))))

    assert folded == flat


def test_a_way_out_of_the_first_phase_does_not_look_like_a_round():
    # Chi si ferma subito e chi arriva in fondo si incontrano solo alla fine.
    process = plan_of(Block("sequence", 1, children=(
        _step("Apri"),
        Block("choice", 1, children=(_step("Rifiuta"), Block("sequence", 1, children=tuple(_step(f"Passo {n}") for n in range(30))))),
    )), title="Pratiche")
    model = compiled(process)

    assert any(node.type == "subProcess" for node in model.flowNodes)
    overview = {node.id for node in phases.views_of(model.flowNodes)[None]}
    ways = {node: {flow.targetRef for flow in model.sequenceFlows if flow.sourceRef == node} for node in overview}
    assert all(node not in reachable(ways, after) for node in overview for after in ways[node])
