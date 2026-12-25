"""Un processo diviso: ogni parte e' un piano intero, e fra tutte non si perde niente."""

import json
from pathlib import Path

import pytest

from backend.agents.process_split import propose_split
from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.bpmn.graph_mode import plan_is_a_graph
from backend.bpmn.parts import EmptyPart, ProcessParts, cut_into_parts
from backend.process_understanding import ProcessPhase, ProcessRelation, ProcessUnderstanding
from backend.workspace_services.bpmn_canvas_validation import validate_bpmn_xml

LIVE = Path(__file__).resolve().parents[1] / "fixtures" / "live_plans" / "ciclo_passivo_dieci_interviste.plan.json"


@pytest.fixture(scope="module")
def whole() -> ProcessUnderstanding:
    return ProcessUnderstanding.model_validate(json.loads(LIVE.read_text()))


def _wanted(plan: ProcessUnderstanding) -> list[ProcessPhase]:
    return [ProcessPhase(id=p.id, label=p.name, step_ids=p.step_ids) for p in propose_split(plan).processes]


@pytest.fixture(scope="module")
def divided(whole) -> ProcessParts:
    return cut_into_parts(whole, _wanted(whole))


def test_every_part_is_a_whole_plan_with_a_valid_drawing(divided):
    assert len(divided.plans) == 6
    for name, plan in divided.plans.items():
        assert plan_is_a_graph(plan), plan.title
        assert sum(event.type == "start" for event in plan.events) == 1
        model = build_bpmn_semantic_model(process_id=name, process_name=plan.title, process=plan)
        report = validate_bpmn_xml(semantic_model_to_bpmn_xml(model))
        assert report["valid"], (plan.title, report["issues"])


def test_no_step_and_no_exception_of_the_process_is_lost_or_doubled(whole, divided):
    placed = [step.id for plan in divided.plans.values() for step in plan.steps]
    assert len(placed) == len(set(placed))
    asked = " ".join(question.question for plan in divided.plans.values() for question in plan.unknowns)
    assert [step.label for step in whole.steps if step.id not in placed and step.label not in asked] == []
    drawn = build_bpmn_semantic_model(process_id="w", process_name="w", process=whole)
    on_borders = {ref.partition(":")[2] for node in drawn.flowNodes if node.type == "boundaryEvent" for ref in node.sourceRefs}
    kept = [item.id for plan in divided.plans.values() for item in plan.exceptions]
    assert len(kept) == len(set(kept))
    assert on_borders <= set(kept)


def test_steps_keep_their_words_performers_and_quotes(whole, divided):
    said = {step.id: step for step in whole.steps}
    kept = [step for plan in divided.plans.values() for step in plan.steps if step.id in said]
    assert len(kept) > 100
    assert all(step == said[step.id] for step in kept)
    for plan in divided.plans.values():
        known = {actor.id for actor in plan.actors}
        assert {actor for step in plan.steps for actor in step.actor_ids} <= known


def test_what_leaves_one_part_arrives_in_the_other(divided):
    names = {part: plan.title for part, plan in divided.plans.items()}
    leaves = {(part, event.label) for part, plan in divided.plans.items() for event in plan.events if event.type == "end"}
    assert divided.handoffs
    for source, target in divided.handoffs:
        assert (source, f"Prosegue in «{names[target]}»") in leaves
        entry = divided.plans[target]
        arrivals = [event.label for event in entry.events] + [edge.label for edge in entry.flow_edges]
        assert any(f"Arriva da «{names[source]}»" in label for label in arrivals)


def test_a_result_reached_by_many_belongs_to_the_last(divided):
    paid = "Pagamento registrato e partita fornitore chiusa."
    owners = [plan.title for plan in divided.plans.values() if any(event.label == paid for event in plan.events)]
    assert owners == [list(divided.plans.values())[-1].title]


def test_what_was_said_of_two_steps_follows_them_into_their_part(whole):
    wanted = _wanted(whole)
    drawn = {step.id for step in cut_into_parts(whole, wanted).plans[wanted[0].id].steps}
    one, other = [ref for ref in wanted[0].step_ids if ref in drawn][:2]
    said = [
        ProcessRelation(id="dentro", source_id=one, target_id=other, kind="response"),
        ProcessRelation(id="fra", source_id=one, target_id=wanted[-1].step_ids[0], kind="response"),
    ]
    plans = cut_into_parts(whole.model_copy(update={"relations": said}), wanted).plans
    assert {part: [item.id for item in plan.relations] for part, plan in plans.items() if plan.relations} == {wanted[0].id: ["dentro"]}


def test_a_compensation_stays_beside_the_step_it_undoes(whole, divided):
    undo = next(step for step in whole.steps if step.compensates_step_id)
    home = next(plan for plan in divided.plans.values() if any(step.id == undo.id for step in plan.steps))
    assert any(step.id == undo.compensates_step_id for step in home.steps)
    model = build_bpmn_semantic_model(process_id="p", process_name="p", process=home)
    assert any(node.isForCompensation for node in model.flowNodes)


def test_the_same_question_gives_the_same_answer_and_leaves_the_plan_alone(whole, divided):
    before = whole.model_copy(deep=True)
    again = cut_into_parts(whole, _wanted(whole))
    assert again == divided
    assert whole == before


def test_all_steps_on_one_sheet_when_the_consultant_wants_them(whole):
    plans = cut_into_parts(whole, _wanted(whole), "steps").plans
    plan = max(plans.values(), key=lambda item: len(item.steps))
    model = build_bpmn_semantic_model(process_id="p", process_name="p", process=plan)
    assert len(model.flowNodes) > 30
    assert not any(node.type == "subProcess" and not node.triggeredByEvent for node in model.flowNodes)


def test_a_part_without_drawn_steps_is_refused_by_name(whole):
    parts = _wanted(whole)
    moved = parts[0].model_copy(update={"step_ids": [*parts[0].step_ids, *parts[1].step_ids]})
    empty = parts[1].model_copy(update={"step_ids": []})
    with pytest.raises(EmptyPart, match=parts[1].label):
        cut_into_parts(whole, [moved, empty, *parts[2:]])
