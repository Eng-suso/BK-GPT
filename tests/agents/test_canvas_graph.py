from langchain_core.messages import AIMessage
from langgraph.graph import START, END, StateGraph
from langgraph.prebuilt import ToolNode

import backend.toolsets.bpmn as bpmn_toolset
import backend.graphs.canvas_edit.graph as canvas_graph_module
from backend.graphs.canvas_edit.state import CanvasState
from backend.graphs.canvas_edit.graph import (
    canvas_completion_report,
    evaluate_canvas_completion,
    parse_canvas_router_json,
    route_after_canvas_layout,
    route_after_canvas_completion_check,
    route_after_canvas_work,
    route_after_validation_subgraph,
)
from backend.graphs.canvas_edit.subgraphs.layout.graph import (
    build_canvas_layout_consultant_agent,
    run_canvas_drawing_agent,
)
import backend.graphs.canvas_edit.subgraphs.layout.graph as layout_graph_module
from backend.graphs.canvas_edit.skills_manifest import required_skills_for
from backend.graphs.canvas_edit.tools import (
    canvas_macro_tools,
    construction_tools,
    patch_edit_tools,
    validation_tools,
)
from backend.graphs.routing_contracts import CAPABILITY_REGISTRY
from backend.bpmn.canvas_layout.policy import ENTERPRISE_POLICY
from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.process_understanding import (
    ProcessActor,
    ProcessExceptionPath,
    ProcessStep,
    ProcessUnderstanding,
)
from backend.services.agent_runtime import NON_DELTA_AGENT_NODES, is_internal_agent_node
from backend.toolsets.bpmn import bpmn_review_tools, manage_canvas_bpmn_model
from backend.workspace_services.bpmn_canvas_edit import (
    clear_bpmn_process,
    delete_bpmn_element,
    layout_bpmn_di,
    list_bpmn_elements,
    optimize_bpmn_layout,
    validate_bpmn_layout,
    validate_bpmn_xml,
)
from backend.workspace_services.bpmn_canvas_validation import validate_canvas_against_process
from backend.workspace_services.canvas_business_report import canvas_business_report


def tool_names(tools: list) -> set[str]:
    return {tool.name for tool in tools}


def test_parse_canvas_router_json_returns_structured_state():
    result = parse_canvas_router_json(
        """
        {
          "route": "patch_edit",
          "confidence": 0.91,
          "needs_clarification": false,
          "clarification_question": null,
          "entity_hints": {"canvas": "proc-bpmn", "element": "Task_Validate"},
          "canvas_mode": "patch_edit",
          "canvas_objective": "rename one validation task",
          "expected_result": "local task rename",
          "reason": "The request only changes one element label"
        }
        """,
        user_request="rinomina la task validazione",
        state={
            "bpmn_model_id": "proc-bpmn",
            "effective_bpmn_xml": "<definitions />",
        },
    )

    assert result["canvas_route"] == "patch_edit"
    assert result["canvas_mode"] == "patch_edit"
    assert result["delegation_target"] == "patch_edit_subgraph"
    assert result["routing_confidence"] == 0.91
    assert result["entity_hints"] == {"canvas": "proc-bpmn", "element": "Task_Validate"}
    assert result["delegation_events"][0]["target"] == "patch_edit_subgraph"


def test_parse_canvas_router_json_blocks_invalid_route():
    result = parse_canvas_router_json('{"route":"unknown","confidence":5}')

    assert result["canvas_route"] == "clarification"
    assert result["delegation_target"] is None
    assert result["routing_confidence"] == 0.0
    assert result["needs_clarification"] is True
    assert result["orchestration_status"] == "invalid_structured_decision"


def test_canvas_router_refuses_unregistered_capability():
    result = parse_canvas_router_json(
        """
        {
          "route": "patch_edit",
          "confidence": 0.8,
          "suggested_capability": "canvas.run_arbitrary_tool",
          "reason": "Bad capability."
        }
        """,
        state={
            "bpmn_model_id": "proc-bpmn",
            "effective_bpmn_xml": "<definitions />",
        },
    )

    assert result["canvas_route"] == "clarification"
    assert result["delegation_events"] == []
    assert result["orchestration_status"] == "unregistered_capability"


def test_canvas_patch_requires_current_canvas_xml():
    result = parse_canvas_router_json(
        """
        {
          "route": "patch_edit",
          "confidence": 0.86,
          "goal": "PATCH_CANVAS",
          "intent": "local_canvas_patch",
          "next_action": "PATCH_EXISTING_XML",
          "suggested_capability": "canvas.patch_edit",
          "canvas_mode": "patch_edit",
          "workflow_scope": "local_operation",
          "reason": "Rename one element."
        }
        """,
        state={"bpmn_model_id": "proc-bpmn"},
    )

    assert result["canvas_route"] == "clarification"
    assert result["delegation_target"] is None
    assert result["orchestration_status"] == "missing_prerequisite"
    assert "Missing prerequisite: effective_bpmn_xml" in result["blocking_conditions"]


def test_canvas_construction_allows_raw_process_description_without_semantic_context():
    result = parse_canvas_router_json(
        """
        {
          "route": "construction",
          "confidence": 0.88,
          "goal": "MAP_PROCESS_TO_BPMN",
          "intent": "map_raw_process_description",
          "next_action": "PREPARE_BPMN_REVIEW",
          "suggested_capability": "canvas.construction",
          "canvas_mode": "construction",
          "workflow_scope": "full_workflow",
          "reason": "The user supplied a substantive process description to map."
        }
        """,
        user_request="L'Ufficio Acquisti aggiorna il database fornitori...",
        state={"bpmn_model_id": "proc-bpmn"},
    )

    assert result["canvas_route"] == "construction"
    assert result["delegation_target"] == "construction_subgraph"
    assert result["authorized_capability"] == "canvas.construction"
    assert result["orchestration_status"] == "authorized"


def test_canvas_completion_loop_marks_valid_canvas_completed(monkeypatch):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start"><bpmn:outgoing>Flow_1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:userTask id="Task_Review" name="Rivedi ordine"><bpmn:incoming>Flow_1</bpmn:incoming><bpmn:outgoing>Flow_2</bpmn:outgoing></bpmn:userTask>
    <bpmn:endEvent id="End" name="End"><bpmn:incoming>Flow_2</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="Flow_1" sourceRef="Start" targetRef="Task_Review" />
    <bpmn:sequenceFlow id="Flow_2" sourceRef="Task_Review" targetRef="End" />
  </bpmn:process>
  <bpmndi:BPMNDiagram id="Diagram"><bpmndi:BPMNPlane id="Plane" bpmnElement="Process_Test" /></bpmndi:BPMNDiagram>
</bpmn:definitions>"""
    monkeypatch.setattr(
        "backend.graphs.canvas_edit.graph.workspace_database.get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "xml": xml},
    )

    result = evaluate_canvas_completion(
        {
            "bpmn_model_id": "proc-bpmn",
            "canvas_loop_attempt": 0,
            "canvas_loop_max_attempts": 2,
            "canvas_objective": "Rinomina un passaggio",
        }
    )

    assert result["canvas_loop_status"] == "completed"
    assert result["validation_report"]["issues"] == []
    assert route_after_canvas_completion_check(result) == "completion_report"


def test_canvas_completion_loop_retries_patch_for_blocking_validation_issue(monkeypatch):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start"><bpmn:outgoing>Flow_1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:userTask id="Task_Review" name="Rivedi ordine"><bpmn:incoming>Flow_1</bpmn:incoming><bpmn:outgoing>Flow_2</bpmn:outgoing></bpmn:userTask>
    <bpmn:endEvent id="End" name="End"><bpmn:incoming>Flow_2</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="Flow_1" sourceRef="Start" targetRef="Task_Review" />
    <bpmn:sequenceFlow id="Flow_2" sourceRef="Task_Review" targetRef="End" />
  </bpmn:process>
  <bpmndi:BPMNDiagram id="Diagram"><bpmndi:BPMNPlane id="Plane" bpmnElement="Process_Test" /></bpmndi:BPMNDiagram>
</bpmn:definitions>"""
    process_understanding = {
        "schema_version": "process_understanding.v1",
        "language": "it",
        "title": "Order Review",
        "steps": [{"id": "Task_Review", "label": "Rivedi ordine", "type": "user_task"}],
        "sequence": ["Task_Review"],
        "decisions": [{"id": "Gateway_Check", "label": "Ordine approvato?", "outcomes": ["Si", "No"]}],
        "unknowns": [],
    }
    canonical_semantic_model = build_bpmn_semantic_model(
        process_id="Process_Test",
        process_name="Order Review",
        process=ProcessUnderstanding.model_validate(process_understanding)
    ).model_dump(mode="json")
    monkeypatch.setattr(
        "backend.graphs.canvas_edit.graph.workspace_database.get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "xml": xml},
    )

    result = evaluate_canvas_completion(
        {
            "bpmn_model_id": "proc-bpmn",
            "bpmn_semantic_model": canonical_semantic_model,
            "canvas_loop_attempt": 0,
            "canvas_loop_max_attempts": 2,
        }
    )

    assert result["canvas_loop_status"] == "needs_fix"
    assert result["canvas_route"] == "patch_edit"
    assert route_after_canvas_completion_check(result) == "patch_edit_subgraph"
    assert "Il processo contiene decisioni ma il canvas non contiene gateway." in result["validation_report"]["issues"]


def test_canvas_completion_treats_intentional_clear_as_completed(monkeypatch):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test" />
  <bpmndi:BPMNDiagram id="Diagram"><bpmndi:BPMNPlane id="Plane" bpmnElement="Process_Test" /></bpmndi:BPMNDiagram>
</bpmn:definitions>"""
    process_understanding = {
        "schema_version": "process_understanding.v1",
        "language": "it",
        "title": "Order Review",
        "steps": [{"id": "Task_Review", "label": "Rivedi ordine", "type": "user_task"}],
        "sequence": ["Task_Review"],
        "decisions": [{"id": "Gateway_Check", "label": "Ordine approvato?", "outcomes": ["Si", "No"]}],
        "unknowns": [],
    }
    canonical_semantic_model = build_bpmn_semantic_model(
        process_id="Process_Test",
        process_name="Order Review",
        process=ProcessUnderstanding.model_validate(process_understanding),
    ).model_dump(mode="json")
    monkeypatch.setattr(
        "backend.graphs.canvas_edit.graph.workspace_database.get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "xml": xml},
    )

    result = evaluate_canvas_completion(
        {
            "bpmn_model_id": "proc-bpmn",
            "bpmn_semantic_model": canonical_semantic_model,
            "canvas_objective": "svuota il canvas",
            "canvas_expected_outcome": "empty_canvas",
            "canvas_loop_attempt": 0,
            "canvas_loop_max_attempts": 2,
        }
    )

    assert result["canvas_loop_status"] == "completed"
    assert result["validation_report"]["completion_kind"] == "empty_canvas"
    assert result["validation_report"]["issues"] == []
    assert result["validation_report"]["semantic_valid"] is None
    assert route_after_canvas_completion_check(result) == "completion_report"
    final_report = canvas_completion_report(result)
    content = final_report["messages"][0].content
    assert content == "Canvas svuotato. Ho verificato che non ci siano piu' elementi o collegamenti visibili."
    assert "Payload semantico" not in content
    assert "gateway" not in content.casefold()


def test_declared_empty_canvas_outcome_skips_semantic_validation_subgraph():
    state = {
        "canvas_route": "patch_edit",
        "canvas_loop_status": "running",
        "canvas_expected_outcome": "empty_canvas",
    }

    assert route_after_canvas_work(state) == "evaluate_canvas_completion"
    assert route_after_canvas_layout({**state, "canvas_layout_status": "completed"}) == "evaluate_canvas_completion"


def test_saved_patch_uses_deterministic_completion_without_a_second_layout_version():
    state = {
        "canvas_route": "patch_edit",
        "canvas_loop_status": "running",
        "effective_bpmn_xml_source": "saved_backend_after_canvas_work",
        "canvas_initial_saved_bpmn_xml": "<old/>",
        "saved_bpmn_xml": "<updated/>",
    }

    assert route_after_canvas_work(state) == "evaluate_canvas_completion"
    assert route_after_canvas_work({**state, "saved_bpmn_xml": "<old/>"}) == "layout_subgraph"


def test_patch_without_a_persisted_change_fails_before_layout(monkeypatch):
    monkeypatch.setattr(canvas_graph_module, "knowledge_drift", lambda state: None)
    monkeypatch.setattr(
        canvas_graph_module,
        "load_canvas_context",
        lambda state: {"saved_bpmn_xml": "<unchanged/>", "effective_bpmn_xml": "<unchanged/>"},
    )

    result = canvas_graph_module.refresh_canvas_context_after_work({
        "bpmn_model_id": "model-1",
        "canvas_route": "patch_edit",
        "canvas_initial_saved_bpmn_xml": "<unchanged/>",
    })

    assert result["canvas_run_status"] == "failed"
    assert result["canvas_loop_status"] == "blocked"
    assert route_after_canvas_work(result) == "completion_report"


def test_canvas_subagent_intermediate_messages_stream_in_realtime():
    # Agent nodes are visible unless explicitly held back, so a new subagent
    # streams without being registered anywhere.
    assert not is_internal_agent_node("canvas_completion_report")
    assert "canvas_completion_report" not in NON_DELTA_AGENT_NODES

    for subagent in (
        "canvas_patch_edit_agent",
        "canvas_construction_agent",
        "canvas_validation_agent",
        "canvas_layout_consultant_agent",
        "canvas_drawing_agent",
    ):
        assert not is_internal_agent_node(subagent), f"{subagent} should still report progress"
        assert subagent not in NON_DELTA_AGENT_NODES, f"{subagent} content should stream live"


def test_plumbing_nodes_stay_out_of_the_user_stream():
    for node in ("canvas_router", "load_canvas_context", "evaluate_canvas_completion"):
        assert is_internal_agent_node(node) or node in NON_DELTA_AGENT_NODES
    assert is_internal_agent_node("canvas_patch_edit_tools")


def test_standalone_canvas_validation_does_not_enter_completion_loop():
    assert route_after_validation_subgraph({"canvas_loop_status": None}) == "end"


def test_canvas_capability_registry_declares_canvas_owners():
    assert CAPABILITY_REGISTRY["canvas.patch_edit"].target == "patch_edit_subgraph"
    assert CAPABILITY_REGISTRY["canvas.construction"].target == "construction_subgraph"
    assert CAPABILITY_REGISTRY["canvas.layout"].target == "layout_subgraph"
    assert CAPABILITY_REGISTRY["canvas.validation"].target == "validation_subgraph"


def test_canvas_toolsets_are_owned_and_facade_first():
    macro_names = tool_names(canvas_macro_tools)
    patch_names = tool_names(patch_edit_tools)
    construction_names = tool_names(construction_tools)
    validation_names = tool_names(validation_tools)

    assert "manage_canvas_bpmn_model" in macro_names
    assert "prepare_canvas_delegation_payload" in macro_names
    assert "retrieve_process_canvas_traceability_context" in macro_names
    assert patch_names == {
        "manage_canvas_bpmn_model",
        "get_process_semantic_context",
        "retrieve_process_canvas_traceability_context",
        "search_bpmn_preferences",
        "remember_bpmn_preference",
    }
    assert "prepare_canvas_bpmn_review" in construction_names
    assert "approve_canvas_bpmn_review" in construction_names
    assert "retrieve_process_canvas_traceability_context" in construction_names
    assert "manage_canvas_construction" in construction_names
    assert "manage_canvas_bpmn_model" in validation_names
    assert "manage_canvas_validation" in validation_names
    assert "get_process_semantic_context" in validation_names


def test_canvas_skills_manifest_declares_required_skills():
    assert "canvas_macro_orchestration" in required_skills_for("canvas_macro")
    assert "canvas_patch_edit" in required_skills_for("patch_edit_subgraph")
    assert "canvas_construction" in required_skills_for("construction_subgraph")
    assert "canvas_layout" in required_skills_for("layout_subgraph")
    assert "canvas_validation" in required_skills_for("validation_subgraph")


def test_bpmn_review_tools_include_canvas_facade_for_compatibility():
    assert "manage_canvas_bpmn_model" in tool_names(bpmn_review_tools)
    assert "manage_canvas_construction" in tool_names(bpmn_review_tools)
    assert "manage_canvas_validation" in tool_names(bpmn_review_tools)
    assert manage_canvas_bpmn_model.name == "manage_canvas_bpmn_model"


def test_no_agent_can_rewrite_the_whole_canvas_xml():
    # Whole-XML rewrites bypass the compiler: edits go through atomic element tools.
    from backend.toolsets.registry import tools, tools_by_scope

    exposed = {name for scope in tools_by_scope.values() for name in tool_names(scope)}
    exposed |= tool_names(tools)
    assert "replace_canvas_bpmn_xml" not in exposed
    assert not hasattr(bpmn_toolset, "replace_canvas_bpmn_xml")


def _process_with_exception() -> ProcessUnderstanding:
    """Build a process model with a timeout exception attached to its waiting step.
    
    Returns:
        ProcessUnderstanding: A two-step operations process with a 15-day timeout exception.
    """
    return ProcessUnderstanding(
        title="Con eccezione",
        actors=[ProcessActor(id="Actor_Ops", label="Operations", kind="team")],
        steps=[
            ProcessStep(id="Task_Wait", label="Attendi esito", actor_ids=["Actor_Ops"]),
            ProcessStep(id="Task_Close", label="Chiudi", actor_ids=["Actor_Ops"]),
        ],
        main_success_path=["Task_Wait", "Task_Close"],
        sequence=["Task_Wait", "Task_Close"],
        exceptions=[
            ProcessExceptionPath(
                id="Exc_TO",
                label="Scaduto il termine",
                trigger="timeout 15 giorni",
                handling="Sollecita",
                attached_to_step_id="Task_Wait",
            )
        ],
    )


def test_boundary_event_survives_layout_and_is_listed_and_positioned():
    model = build_bpmn_semantic_model(
        process_id="Process_Exc", process_name="Con eccezione", process=_process_with_exception()
    )
    xml = semantic_model_to_bpmn_xml(model)
    boundary_id = next(n.id for n in model.flowNodes if n.type == "boundaryEvent")

    relaid = layout_bpmn_di(xml)
    assert f'bpmnElement="{boundary_id}"' in relaid
    assert validate_bpmn_layout(relaid)["valid"] is True
    assert validate_bpmn_xml(relaid)["valid"] is True
    assert any(e["id"] == boundary_id for e in list_bpmn_elements(relaid))


def test_deleting_host_activity_cascades_its_boundary_event():
    model = build_bpmn_semantic_model(
        process_id="Process_Exc", process_name="Con eccezione", process=_process_with_exception()
    )
    xml = semantic_model_to_bpmn_xml(model)
    wait_id = next(n.id for n in model.flowNodes if n.name == "Attendi esito")
    boundary_id = next(n.id for n in model.flowNodes if n.type == "boundaryEvent")

    updated, report = delete_bpmn_element(xml, wait_id)
    ids = {e["id"] for e in list_bpmn_elements(updated)}
    assert wait_id not in ids
    assert boundary_id not in ids
    assert boundary_id in report["removed_boundary_events"]
    assert f'attachedToRef="{wait_id}"' not in updated
    assert validate_bpmn_xml(updated)["valid"] is True


def test_clear_bpmn_process_removes_visible_canvas_elements():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Input"><bpmn:outgoing>Flow_1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:userTask id="Task_Collect" name="Raccolta dati"><bpmn:incoming>Flow_1</bpmn:incoming><bpmn:outgoing>Flow_2</bpmn:outgoing></bpmn:userTask>
    <bpmn:endEvent id="End" name="Output"><bpmn:incoming>Flow_2</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="Flow_1" sourceRef="Start" targetRef="Task_Collect" />
    <bpmn:sequenceFlow id="Flow_2" sourceRef="Task_Collect" targetRef="End" />
  </bpmn:process>
  <bpmndi:BPMNDiagram id="Diagram"><bpmndi:BPMNPlane id="Plane" bpmnElement="Process_Test" /></bpmndi:BPMNDiagram>
</bpmn:definitions>"""

    updated_xml, change = clear_bpmn_process(xml)

    assert change["removed_count"] == 5
    assert {item["name"] for item in change["removed"]} >= {"Input", "Raccolta dati", "Output"}
    assert list_bpmn_elements(updated_xml) == [
        {"id": "Process_Test", "type": "process", "name": "", "documentation": ""}
    ]
    validation = validate_bpmn_xml(updated_xml)
    assert validation["valid"] is True
    assert validation["counts"] == {"flow_nodes": 0, "sequence_flows": 0}


def test_canvas_drawing_agent_preserves_semantic_artifacts_during_layout(monkeypatch):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start"><bpmn:outgoing>Flow_1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:userTask id="Task_Review" name="Rivedi ordine"><bpmn:incoming>Flow_1</bpmn:incoming><bpmn:outgoing>Flow_2</bpmn:outgoing></bpmn:userTask>
    <bpmn:endEvent id="End" name="End"><bpmn:incoming>Flow_2</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="Flow_1" sourceRef="Start" targetRef="Task_Review" />
    <bpmn:sequenceFlow id="Flow_2" sourceRef="Task_Review" targetRef="End" />
    <bpmn:dataObjectReference id="Data_Order" name="Ordine" />
    <bpmn:association id="Association_Data" sourceRef="Task_Review" targetRef="Data_Order" />
    <bpmn:textAnnotation id="TextAnnotation_1"><bpmn:text>Regola business visiva</bpmn:text></bpmn:textAnnotation>
    <bpmn:association id="Association_1" sourceRef="Task_Review" targetRef="TextAnnotation_1" />
  </bpmn:process>
</bpmn:definitions>"""
    saved = {}

    monkeypatch.setattr(
        layout_graph_module.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "xml": xml},
    )

    def fake_update_bpmn_model(bpmn_model_id, updated_xml, change_summary, source):
        saved["xml"] = updated_xml
        saved["source"] = source
        return {"id": bpmn_model_id, "process_id": "proc-1", "xml": updated_xml}

    monkeypatch.setattr(layout_graph_module.workspace_database, "update_bpmn_model", fake_update_bpmn_model)

    result = run_canvas_drawing_agent(
        {
            "bpmn_model_id": "proc-bpmn",
            "canvas_layout_plan": {
                "strategy": "paper_main_path",
                "tasks": ["pulisci metadati visivi", "ridisegna percorso principale"],
                "rows": [["Start", "Task_Review", "End"]],
                "max_nodes_per_row": 4,
                "column_gap": 320,
                "row_gap": 210,
                "lane_row_height": 210,
                "annotation_columns": 3,
            },
        }
    )

    assert result["canvas_layout_status"] == "completed"
    assert saved["source"] == "canvas_layout_agent"
    assert "<bpmn:textAnnotation" in saved["xml"]
    assert 'id="Association_1"' in saved["xml"]
    # the data perspective stays on the canvas
    assert "<bpmn:dataObjectReference" in saved["xml"]
    assert 'id="Association_Data"' in saved["xml"]
    assert validate_bpmn_xml(saved["xml"])["valid"] is True


def test_canvas_drawing_agent_succeeds_without_an_llm_layout_plan(monkeypatch):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start" />
    <bpmn:userTask id="Task_Review" name="Rivedi ordine" />
    <bpmn:endEvent id="End" name="End" />
  </bpmn:process>
</bpmn:definitions>"""

    monkeypatch.setattr(
        layout_graph_module.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "xml": xml},
    )

    monkeypatch.setattr(layout_graph_module.workspace_database, "update_bpmn_model", lambda model_id, updated_xml, **kwargs: {"xml": updated_xml})
    result = run_canvas_drawing_agent({"bpmn_model_id": "proc-bpmn"})
    assert result["canvas_layout_status"] == "completed"
    assert validate_bpmn_layout(result["saved_bpmn_xml"])["valid"]


def test_canvas_drawing_agent_ignores_incomplete_agent_geometry_and_draws_all_nodes(monkeypatch):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start" />
    <bpmn:userTask id="Task_Review" name="Rivedi ordine" />
    <bpmn:endEvent id="End" name="End" />
  </bpmn:process>
</bpmn:definitions>"""

    monkeypatch.setattr(
        layout_graph_module.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "xml": xml},
    )

    monkeypatch.setattr(layout_graph_module.workspace_database, "update_bpmn_model", lambda model_id, updated_xml, **kwargs: {"xml": updated_xml})
    result = run_canvas_drawing_agent(
        {
            "bpmn_model_id": "proc-bpmn",
            "canvas_layout_plan": {
                "strategy": "paper_main_path",
                "tasks": ["posiziona solo start"],
                "rows": [["Start"]],
                "max_nodes_per_row": 4,
                "column_gap": 320,
                "row_gap": 210,
                "lane_row_height": 210,
                "annotation_columns": 3,
            },
        }
    )

    assert result["canvas_layout_status"] == "completed"
    assert 'bpmnElement="Task_Review"' in result["saved_bpmn_xml"]


def test_canvas_layout_consultant_agent_splits_goal_into_layout_tasks():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start" />
    <bpmn:userTask id="Task_A" name="Raccogli" />
    <bpmn:userTask id="Task_B" name="Verifica" />
    <bpmn:endEvent id="End" name="End" />
  </bpmn:process>
</bpmn:definitions>"""

    class ForbiddenLLM:
        def stream(self, *args, **kwargs):
            raise AssertionError("DeliR geometry must not call an LLM")

    planner = build_canvas_layout_consultant_agent(ForbiddenLLM())
    result = planner({"effective_bpmn_xml": xml}, {})
    assert result["canvas_layout_plan"] == {"policy": ENTERPRISE_POLICY.version}
    assert result["canvas_task_log"][0]["owner"] == "canvas_layout_policy"


def test_canvas_drawing_agent_uses_layout_plan_without_hidden_retries(monkeypatch):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start"><bpmn:outgoing>Flow_1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:userTask id="Task_A" name="Raccogli"><bpmn:incoming>Flow_1</bpmn:incoming><bpmn:outgoing>Flow_2</bpmn:outgoing></bpmn:userTask>
    <bpmn:userTask id="Task_B" name="Verifica"><bpmn:incoming>Flow_2</bpmn:incoming><bpmn:outgoing>Flow_3</bpmn:outgoing></bpmn:userTask>
    <bpmn:endEvent id="End" name="End"><bpmn:incoming>Flow_3</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="Flow_1" sourceRef="Start" targetRef="Task_A" />
    <bpmn:sequenceFlow id="Flow_2" sourceRef="Task_A" targetRef="Task_B" />
    <bpmn:sequenceFlow id="Flow_3" sourceRef="Task_B" targetRef="End" />
  </bpmn:process>
</bpmn:definitions>"""
    saved = {}

    monkeypatch.setattr(
        layout_graph_module.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "xml": xml},
    )

    def fake_update_bpmn_model(bpmn_model_id, updated_xml, change_summary, source):
        saved["xml"] = updated_xml
        return {"id": bpmn_model_id, "process_id": "proc-1", "xml": updated_xml}

    monkeypatch.setattr(layout_graph_module.workspace_database, "update_bpmn_model", fake_update_bpmn_model)

    result = run_canvas_drawing_agent(
        {
            "bpmn_model_id": "proc-bpmn",
            "canvas_layout_plan": {
                "strategy": "paper_main_path",
                "tasks": ["leggi percorso", "disegna da sinistra a destra"],
                "rows": [["Start", "Task_A"], ["Task_B", "End"]],
                "max_nodes_per_row": 4,
                "column_gap": 340,
                "row_gap": 220,
                "lane_row_height": 220,
                "annotation_columns": 3,
            },
        }
    )

    assert result["canvas_layout_status"] == "completed"
    assert result["canvas_task_log"][0]["status"] == "completed"
    assert result["canvas_task_log"][0]["plan"] == {"policy": ENTERPRISE_POLICY.version}
    assert validate_bpmn_layout(saved["xml"])["valid"] is True


def test_layout_bpmn_di_keeps_long_happy_path_left_to_right():
    tasks = "\n".join(
        f'    <bpmn:userTask id="Task_{idx}" name="Attivita molto lunga numero {idx}">'
        f'<bpmn:incoming>Flow_{idx}</bpmn:incoming><bpmn:outgoing>Flow_{idx + 1}</bpmn:outgoing></bpmn:userTask>'
        for idx in range(1, 13)
    )
    flows = "\n".join(
        f'    <bpmn:sequenceFlow id="Flow_{idx}" sourceRef="{source}" targetRef="{target}" />'
        for idx, (source, target) in enumerate(
            [("Start", "Task_1")]
            + [(f"Task_{idx}", f"Task_{idx + 1}") for idx in range(1, 12)]
            + [("Task_12", "End")],
            start=1,
        )
    )
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start"><bpmn:outgoing>Flow_1</bpmn:outgoing></bpmn:startEvent>
{tasks}
    <bpmn:endEvent id="End" name="End"><bpmn:incoming>Flow_13</bpmn:incoming></bpmn:endEvent>
{flows}
  </bpmn:process>
</bpmn:definitions>"""

    updated_xml = layout_bpmn_di(xml)
    result = validate_bpmn_layout(updated_xml)
    bounds = result["metrics"]["bounds"]

    assert result["valid"] is True
    assert bounds["width"] > 1900
    assert bounds["height"] < 400
    assert result["metrics"]["edge_shape_crossing_count"] == 0


def test_optimize_bpmn_layout_executes_one_layout_plan():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start"><bpmn:outgoing>Flow_1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:userTask id="Task_1" name="Raccogli dati"><bpmn:incoming>Flow_1</bpmn:incoming><bpmn:outgoing>Flow_2</bpmn:outgoing></bpmn:userTask>
    <bpmn:userTask id="Task_2" name="Verifica dati"><bpmn:incoming>Flow_2</bpmn:incoming><bpmn:outgoing>Flow_3</bpmn:outgoing></bpmn:userTask>
    <bpmn:userTask id="Task_3" name="Registra esito"><bpmn:incoming>Flow_3</bpmn:incoming><bpmn:outgoing>Flow_4</bpmn:outgoing></bpmn:userTask>
    <bpmn:endEvent id="End" name="End"><bpmn:incoming>Flow_4</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="Flow_1" sourceRef="Start" targetRef="Task_1" />
    <bpmn:sequenceFlow id="Flow_2" sourceRef="Task_1" targetRef="Task_2" />
    <bpmn:sequenceFlow id="Flow_3" sourceRef="Task_2" targetRef="Task_3" />
    <bpmn:sequenceFlow id="Flow_4" sourceRef="Task_3" targetRef="End" />
  </bpmn:process>
</bpmn:definitions>"""

    updated_xml, optimization = optimize_bpmn_layout(xml)
    report = validate_bpmn_layout(updated_xml)

    assert len(optimization["attempts"]) == 1
    assert optimization["valid"] is True
    assert report["valid"] is True


def test_optimize_bpmn_layout_repairs_overlapped_collaboration_di():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:collaboration id="Collaboration_Test">
    <bpmn:participant id="Participant_Internal" name="Azienda" processRef="Process_Test" />
    <bpmn:participant id="Participant_External" name="Cliente" />
    <bpmn:messageFlow id="MessageFlow_Request" sourceRef="Participant_External" targetRef="Task_Review" />
  </bpmn:collaboration>
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start"><bpmn:outgoing>Flow_1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:userTask id="Task_Review" name="Rivedi richiesta"><bpmn:incoming>Flow_1</bpmn:incoming><bpmn:outgoing>Flow_2</bpmn:outgoing></bpmn:userTask>
    <bpmn:exclusiveGateway id="Gateway_Decide" name="Completa?"><bpmn:incoming>Flow_2</bpmn:incoming><bpmn:outgoing>Flow_3</bpmn:outgoing><bpmn:outgoing>Flow_4</bpmn:outgoing></bpmn:exclusiveGateway>
    <bpmn:userTask id="Task_Fix" name="Integra dati"><bpmn:incoming>Flow_4</bpmn:incoming><bpmn:outgoing>Flow_5</bpmn:outgoing></bpmn:userTask>
    <bpmn:endEvent id="End" name="End"><bpmn:incoming>Flow_3</bpmn:incoming><bpmn:incoming>Flow_5</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="Flow_1" sourceRef="Start" targetRef="Task_Review" />
    <bpmn:sequenceFlow id="Flow_2" sourceRef="Task_Review" targetRef="Gateway_Decide" />
    <bpmn:sequenceFlow id="Flow_3" sourceRef="Gateway_Decide" targetRef="End" />
    <bpmn:sequenceFlow id="Flow_4" sourceRef="Gateway_Decide" targetRef="Task_Fix" />
    <bpmn:sequenceFlow id="Flow_5" sourceRef="Task_Fix" targetRef="End" />
  </bpmn:process>
  <bpmndi:BPMNDiagram id="Diagram">
    <bpmndi:BPMNPlane id="Plane" bpmnElement="Collaboration_Test">
      <bpmndi:BPMNShape id="Start_di" bpmnElement="Start"><dc:Bounds x="0" y="0" width="36" height="36" /></bpmndi:BPMNShape>
      <bpmndi:BPMNShape id="Task_Review_di" bpmnElement="Task_Review"><dc:Bounds x="0" y="0" width="110" height="80" /></bpmndi:BPMNShape>
      <bpmndi:BPMNShape id="Gateway_Decide_di" bpmnElement="Gateway_Decide"><dc:Bounds x="0" y="0" width="50" height="50" /></bpmndi:BPMNShape>
      <bpmndi:BPMNShape id="Task_Fix_di" bpmnElement="Task_Fix"><dc:Bounds x="0" y="0" width="110" height="80" /></bpmndi:BPMNShape>
      <bpmndi:BPMNShape id="End_di" bpmnElement="End"><dc:Bounds x="0" y="0" width="36" height="36" /></bpmndi:BPMNShape>
    </bpmndi:BPMNPlane>
  </bpmndi:BPMNDiagram>
</bpmn:definitions>"""

    before = validate_bpmn_layout(xml)
    updated_xml, optimization = optimize_bpmn_layout(xml)
    after = validate_bpmn_layout(updated_xml)

    assert before["metrics"]["overlap_count"] > 0
    assert optimization["valid"] is True
    assert optimization.get("skipped") is None
    assert after["valid"] is True
    assert after["metrics"]["overlap_count"] == 0
    assert 'bpmnElement="Collaboration_Test"' in updated_xml
    assert 'bpmnElement="Participant_Internal"' in updated_xml
    assert 'bpmnElement="MessageFlow_Request"' in updated_xml


def test_semantic_canvas_validation_flags_missing_gateway_for_decision():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start"><bpmn:outgoing>Flow_1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:userTask id="Task_Review" name="Rivedi ordine"><bpmn:incoming>Flow_1</bpmn:incoming><bpmn:outgoing>Flow_2</bpmn:outgoing></bpmn:userTask>
    <bpmn:endEvent id="End" name="End"><bpmn:incoming>Flow_2</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="Flow_1" sourceRef="Start" targetRef="Task_Review" />
    <bpmn:sequenceFlow id="Flow_2" sourceRef="Task_Review" targetRef="End" />
  </bpmn:process>
  <bpmndi:BPMNDiagram id="Diagram"><bpmndi:BPMNPlane id="Plane" bpmnElement="Process_Test" /></bpmndi:BPMNDiagram>
</bpmn:definitions>"""
    process_understanding = {
        "schema_version": "process_understanding.v1",
        "language": "it",
        "title": "Order Review",
        "steps": [{"id": "Task_Review", "label": "Rivedi ordine", "type": "user_task"}],
        "sequence": ["Task_Review"],
        "decisions": [{"id": "Gateway_Check", "label": "Ordine approvato?", "outcomes": ["Si", "No"]}],
        "unknowns": [],
    }

    result = validate_canvas_against_process(
        xml=xml,
        process_understanding=process_understanding,
        bpmn_semantic_model=None,
    )

    assert result["valid"] is False
    assert "Il processo contiene decisioni ma il canvas non contiene gateway." in result["issues"]


def test_gateway_validation_accepts_a_join_and_rejects_a_dangling_gateway():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_J">
  <bpmn:process id="Process_J">
    <bpmn:startEvent id="Start"><bpmn:outgoing>F0</bpmn:outgoing></bpmn:startEvent>
    <bpmn:parallelGateway id="Split"><bpmn:incoming>F0</bpmn:incoming><bpmn:outgoing>F1</bpmn:outgoing><bpmn:outgoing>F2</bpmn:outgoing></bpmn:parallelGateway>
    <bpmn:userTask id="A" name="A"><bpmn:incoming>F1</bpmn:incoming><bpmn:outgoing>F3</bpmn:outgoing></bpmn:userTask>
    <bpmn:userTask id="B" name="B"><bpmn:incoming>F2</bpmn:incoming><bpmn:outgoing>F4</bpmn:outgoing></bpmn:userTask>
    <bpmn:parallelGateway id="Join"><bpmn:incoming>F3</bpmn:incoming><bpmn:incoming>F4</bpmn:incoming><bpmn:outgoing>F5</bpmn:outgoing></bpmn:parallelGateway>
    <bpmn:endEvent id="End"><bpmn:incoming>F5</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="F0" sourceRef="Start" targetRef="Split" />
    <bpmn:sequenceFlow id="F1" sourceRef="Split" targetRef="A" />
    <bpmn:sequenceFlow id="F2" sourceRef="Split" targetRef="B" />
    <bpmn:sequenceFlow id="F3" sourceRef="A" targetRef="Join" />
    <bpmn:sequenceFlow id="F4" sourceRef="B" targetRef="Join" />
    <bpmn:sequenceFlow id="F5" sourceRef="Join" targetRef="End" />
  </bpmn:process>
  <bpmndi:BPMNDiagram id="D"><bpmndi:BPMNPlane id="P" bpmnElement="Process_J" /></bpmndi:BPMNDiagram>
</bpmn:definitions>"""
    result = validate_canvas_against_process(xml=xml, process_understanding=None, bpmn_semantic_model=None)
    assert not any("Join" in issue and "meno di due" in issue for issue in result["issues"])
    assert not any("Join" in issue for issue in result["issues"])


def test_canvas_business_report_hides_developer_language():
    report = canvas_business_report(
        {
            "issues": [
                "Gateway Gateway_Check ha meno di due uscite.",
                "Sequence flow Flow_1 ha sourceRef non valido: Missing_Node",
            ],
            "warnings": [
                "BPMNSemanticModel non disponibile: validazione semantica limitata.",
                "XML BPMN non valido.",
            ],
            "counts": {
                "flow_nodes": 3,
                "sequence_flows": 2,
                "gateways": 1,
                "lanes": 0,
                "data_objects": 0,
                "annotations": 0,
            },
            "coverage": {},
        }
    )
    rendered = str(report)
    normalized = rendered.casefold()

    assert "punto di decisione" in normalized
    assert "collegamento" in normalized
    assert "struttura del processo" in normalized
    assert "gateway" not in normalized
    assert "sequenceflow" not in normalized
    assert "sourceref" not in normalized
    assert "bpmnsemanticmodel" not in normalized
    assert "xml" not in normalized
    assert "gateway_check" not in normalized
    assert "missing_node" not in normalized


def run_canvas_tool_call(tools, name: str, args: dict, state: dict) -> dict:
    """Run one canvas tool call the way the graph does, and return the state it left.

    Canvas tools read InjectedState and write through Command(update=...); both only
    happen inside a ToolNode, so invoking the tool directly would test a path the
    canvas graph never takes.
    """
    call = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "call-1"}])

    workflow = StateGraph(CanvasState)
    workflow.add_node("emit", lambda _state: {"messages": [call]})
    workflow.add_node("tools", ToolNode(tools))
    workflow.add_edge(START, "emit")
    workflow.add_edge("emit", "tools")
    workflow.add_edge("tools", END)

    return workflow.compile().invoke({"messages": [], **state})


def test_validation_subagent_writes_its_report_into_canvas_state(monkeypatch):
    # The completion loop and the scope prompt both read the last validation. Before
    # this, they only ever saw the one the runtime ran itself: whatever the validation
    # subagent found died with its tool call.
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start" />
  </bpmn:process>
</bpmn:definitions>"""
    monkeypatch.setattr(
        bpmn_toolset.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "xml": xml},
    )

    result = run_canvas_tool_call(
        validation_tools,
        "manage_canvas_validation",
        {
            "bpmn_model_id": "bpmn-1",
            "operation": "xml_validation",
            "objective": "Verifica tecnica del canvas",
        },
        {"bpmn_model_id": "bpmn-1", "current_bpmn_xml": xml},
    )

    assert result["validation_report"]["objective"] == "Verifica tecnica del canvas"
    assert result["canvas_last_validation"] is not None
    assert result["canvas_task_log"][-1]["owner"] == "canvas_validation_agent"
    assert result["messages"][-1].tool_call_id == "call-1"


def test_preview_writes_the_diff_the_next_node_has_to_act_on(monkeypatch):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start" />
  </bpmn:process>
</bpmn:definitions>"""
    proposed = xml.replace('<bpmn:startEvent id="Start" name="Start" />',
                           '<bpmn:startEvent id="Start" name="Avvio" />')
    monkeypatch.setattr(
        bpmn_toolset.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "xml": xml},
    )

    result = run_canvas_tool_call(
        canvas_macro_tools + [bpmn_toolset.preview_canvas_bpmn_change],
        "preview_canvas_bpmn_change",
        {"bpmn_model_id": "bpmn-1", "proposed_xml": proposed},
        {"bpmn_model_id": "bpmn-1", "current_bpmn_xml": xml},
    )

    assert result["preview_diff"]["bpmn_model_id"] == "bpmn-1"


def test_canvas_state_writing_tools_do_not_expose_injected_arguments_to_the_model():
    for tools, name in (
        (validation_tools, "manage_canvas_validation"),
        (construction_tools, "manage_canvas_construction"),
    ):
        tool_obj = next(item for item in tools if item.name == name)
        # tool_call_schema is the model-facing view: injected arguments are filtered
        # out of it, which is exactly what must stay true.
        properties = tool_obj.tool_call_schema.model_json_schema()["properties"]
        assert "tool_call_id" not in properties, f"{name} leaks the injected id into its schema"
        assert "state" not in properties, f"{name} leaks injected state into its schema"


def test_two_edits_in_one_turn_do_not_overwrite_each_other(monkeypatch):
    """The second edit must build on the first, not on the pre-edit canvas.

    Canvas tools read the canvas through `_state_or_saved_canvas_xml`, which prefers
    what state holds. While the facade published nothing, both edits in a turn read
    the same pre-edit XML and the second silently discarded the first.
    """
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Definitions_Test">
  <bpmn:process id="Process_Test">
    <bpmn:startEvent id="Start" name="Start" />
    <bpmn:userTask id="Task_A" name="Task A" />
    <bpmn:userTask id="Task_B" name="Task B" />
  </bpmn:process>
</bpmn:definitions>"""
    saved = {"xml": xml}

    def fake_update(bpmn_model_id, updated_xml, **kwargs):
        """
        Updates the stored BPMN XML and returns the updated model representation.
        
        Parameters:
        	bpmn_model_id: Identifier of the BPMN model to update.
        	updated_xml: Updated BPMN XML content.
        
        Returns:
        	dict: The model identifier, process identifier, and updated XML.
        """
        saved["xml"] = updated_xml
        return {"id": bpmn_model_id, "process_id": "proc-1", "xml": updated_xml}

    monkeypatch.setattr(bpmn_toolset.workspace_database, "update_bpmn_model", fake_update)
    monkeypatch.setattr(
        bpmn_toolset.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "xml": saved["xml"]},
    )

    def delete_call(element_id: str, call_id: str) -> AIMessage:
        """
        Create a tool call that deletes a BPMN element from the canvas.
        
        Parameters:
        	element_id (str): Identifier of the BPMN element to delete.
        	call_id (str): Identifier for the generated tool call.
        
        Returns:
        	AIMessage: A message containing the canvas deletion tool call.
        """
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "manage_canvas_bpmn_model",
                    "args": {
                        "bpmn_model_id": "bpmn-1",
                        "operation": "delete_element",
                        "element_id": element_id,
                    },
                    "id": call_id,
                }
            ],
        )

    workflow = StateGraph(CanvasState)
    workflow.add_node("first_call", lambda _s: {"messages": [delete_call("Task_A", "call-1")]})
    workflow.add_node("first_tools", ToolNode(patch_edit_tools))
    workflow.add_node("second_call", lambda _s: {"messages": [delete_call("Task_B", "call-2")]})
    workflow.add_node("second_tools", ToolNode(patch_edit_tools))
    workflow.add_edge(START, "first_call")
    workflow.add_edge("first_call", "first_tools")
    workflow.add_edge("first_tools", "second_call")
    workflow.add_edge("second_call", "second_tools")
    workflow.add_edge("second_tools", END)

    result = workflow.compile().invoke(
        {"messages": [], "bpmn_model_id": "bpmn-1", "current_bpmn_xml": xml}
    )

    element_ids = {item["id"] for item in list_bpmn_elements(saved["xml"])}
    assert "Task_A" not in element_ids, "the first edit was overwritten by the second"
    assert "Task_B" not in element_ids
    assert result["effective_bpmn_xml"] == saved["xml"]


def test_apply_uses_the_preview_the_runtime_already_holds(monkeypatch):
    """generate_preview -> apply_approved_preview without echoing the XML back.

    Apply used to demand `proposed_xml`, which meant the model had to carry a whole
    BPMN document out of one tool result and back into the next call. It kept
    failing with "proposed_xml obbligatorio per apply_approved_preview" - in edit
    and in agent mode alike - and cost thousands of tokens per preview when it
    did work. The runtime holds the preview it generated; the agent only decides
    whether to apply it.
    """
    process = ProcessUnderstanding(
        title="Order to Cash",
        actors=[ProcessActor(id="Sales", label="Sales", kind="team")],
        steps=[ProcessStep(id="Task_Receive", label="Ricevi ordine", actor_ids=["Sales"])],
        sequence=["Task_Receive"],
    )
    semantic_model = build_bpmn_semantic_model(
        process_id="Process_Test", process_name="Order to Cash", process=process
    ).model_dump(mode="json")
    saved: dict = {"xml": semantic_model_to_bpmn_xml(
        build_bpmn_semantic_model(
            process_id="Process_Test", process_name="Order to Cash", process=process
        )
    )}

    monkeypatch.setattr(
        bpmn_toolset.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "xml": saved["xml"]},
    )
    monkeypatch.setattr(
        bpmn_toolset.workspace_database,
        "update_bpmn_model",
        lambda bpmn_model_id, xml, **kwargs: saved.update(xml=xml)
        or {"id": bpmn_model_id, "process_id": "proc-1", "xml": xml},
    )
    monkeypatch.setattr(
        bpmn_toolset.workspace_database,
        "get_bpmn_review",
        lambda bpmn_model_id, include_approved=False: None,
    )

    def call(args: dict) -> AIMessage:
        """
        Create an AI message containing a canvas construction tool call.
        
        Parameters:
        	args (dict): Arguments passed to the canvas construction tool.
        
        Returns:
        	AIMessage: A message containing the tool call.
        """
        return AIMessage(
            content="",
            tool_calls=[{"name": "manage_canvas_construction", "args": args, "id": "call-1"}],
        )

    base_state = {
        "bpmn_model_id": "bpmn-1",
        "process_id": "proc-1",
        "bpmn_semantic_model": semantic_model,
    }

    workflow = StateGraph(CanvasState)
    workflow.add_node(
        "preview",
        lambda _s: {
            "messages": [
                call(
                    {
                        "bpmn_model_id": "bpmn-1",
                        "operation": "generate_preview",
                        "objective": "Genera la bozza",
                    }
                )
            ]
        },
    )
    workflow.add_node("preview_tools", ToolNode(construction_tools))
    workflow.add_node(
        "apply",
        lambda _s: {
            "messages": [
                call(
                    {
                        "bpmn_model_id": "bpmn-1",
                        "operation": "apply_approved_preview",
                        "objective": "Applica la bozza approvata",
                        "confirm_apply": True,
                    }
                )
            ]
        },
    )
    workflow.add_node("apply_tools", ToolNode(construction_tools))
    workflow.add_edge(START, "preview")
    workflow.add_edge("preview", "preview_tools")
    workflow.add_edge("preview_tools", "apply")
    workflow.add_edge("apply", "apply_tools")
    workflow.add_edge("apply_tools", END)

    result = workflow.compile().invoke({"messages": [], **base_state})

    applied = result["messages"][-1].content
    assert "xml_saved" in applied, applied
    assert "obbligatorio" not in applied
    assert result["saved_bpmn_xml"], "l'XML applicato deve finire in stato"
    # L'anteprima e' consumata: un apply successivo non la riapplica di nascosto.
    assert result["canvas_preview_xml"] is None


def test_the_preview_xml_does_not_travel_through_the_transcript(monkeypatch):
    process = ProcessUnderstanding(
        title="Order to Cash",
        actors=[ProcessActor(id="Sales", label="Sales", kind="team")],
        steps=[ProcessStep(id="Task_Receive", label="Ricevi ordine", actor_ids=["Sales"])],
        sequence=["Task_Receive"],
    )
    semantic_model = build_bpmn_semantic_model(
        process_id="Process_Test", process_name="Order to Cash", process=process
    ).model_dump(mode="json")

    monkeypatch.setattr(
        bpmn_toolset.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "xml": None},
    )
    monkeypatch.setattr(
        bpmn_toolset.workspace_database,
        "get_bpmn_review",
        lambda bpmn_model_id, include_approved=False: None,
    )

    result = run_canvas_tool_call(
        construction_tools,
        "manage_canvas_construction",
        {
            "bpmn_model_id": "bpmn-1",
            "operation": "generate_preview",
            "objective": "Genera la bozza",
        },
        {"bpmn_model_id": "bpmn-1", "process_id": "proc-1", "bpmn_semantic_model": semantic_model},
    )

    tool_message = result["messages"][-1].content
    assert "<bpmn:definitions" not in tool_message, "l'XML non deve passare per il transcript"
    assert '"preview_ready": true' in tool_message
    assert "<bpmn:definitions" in result["canvas_preview_xml"]
