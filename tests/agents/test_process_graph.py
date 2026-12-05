from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import START, END, StateGraph
from langgraph.prebuilt import ToolNode

from backend.graphs.process.graph import (
    build_canvas_delegation_node,
    evaluate_process_iteration,
    parse_process_router_json,
    process_state_signature,
)
from backend.graphs.process.subgraphs.discovery import graph as discovery_graph_module
from backend.graphs.process.skills_manifest import required_skills_for
from backend.graphs.process.state import ProcessState
from backend.graphs.process.subgraphs.discovery.tools import assess_discovery_readiness, discovery_tools
from backend.graphs.process.subgraphs.evidence.tools import (
    extract_process_claims,
    evidence_tools,
    manage_process_contradiction,
    prepare_evidence_coverage_matrix,
)
from backend.graphs import routing_contracts
from backend.graphs.routing_contracts import (
    CAPABILITY_REGISTRY,
    ProcessRoutingDecision,
    invalid_process_decision,
    minimum_readiness_score,
    missing_prerequisites,
    resolve_routing_decision,
)
from backend.graphs.process.subgraphs.modeling.tools import (
    modeling_tools,
    validate_process_understanding_readiness,
)
from backend.graphs.process.tools import (
    get_process_semantic_context,
    get_process_workspace_brief,
    prepare_canvas_handoff,
    process_tools,
)
from backend.bpmn import build_bpmn_semantic_model
from backend.process_understanding import ProcessUnderstanding
import backend.graphs.process.tools as process_tools_module
import backend.graphs.process.subgraphs.modeling.tools as modeling_tools_module
from backend.toolsets.process_memory import (
    index_process_evidence_graph,
    manage_process_evidence,
    retrieve_process_graph_context,
)
import backend.toolsets.process_memory as process_memory_module


def canonical_semantic_model_fixture():
    process = ProcessUnderstanding(
        title="Order Review",
        steps=[{"id": "Task_Review", "label": "Rivedi ordine", "type": "user_task"}],
        sequence=["Task_Review"],
    )
    return build_bpmn_semantic_model(
        process_id="Process_Order_Review",
        process_name="Order Review",
        process=process,
    )


def test_parse_process_router_json_returns_structured_state():
    result = parse_process_router_json(
        """
        {
          "route": "evidence",
          "confidence": 0.88,
          "needs_clarification": false,
          "clarification_question": null,
          "entity_hints": {"process": "proc-1", "source": "intervista ops"},
          "process_mode": "evidence",
          "process_objective": "extract process claims",
          "expected_result": "claim synthesis",
          "reason": "The request is about evidence from one source"
        }
        """,
        user_request="estrai i claim da questa intervista",
    )

    assert result["process_route"] == "evidence"
    assert result["process_mode"] == "evidence"
    assert result["process_objective"] == "extract process claims"
    assert result["delegation_target"] == "evidence_subgraph"
    assert result["routing_confidence"] == 0.88
    assert result["entity_hints"] == {"process": "proc-1", "source": "intervista ops"}
    assert result["delegation_payload"]["expected_result"] == "claim synthesis"
    assert result["routing_trace"][0]["route"] == "evidence"
    assert result["delegation_events"][0]["target"] == "evidence_subgraph"


def test_parse_process_router_json_falls_back_to_direct_for_invalid_route():
    result = parse_process_router_json('{"route":"unknown","confidence":5}')

    assert result["process_route"] == "clarification"
    assert result["delegation_target"] is None
    assert result["routing_confidence"] == 0.0
    assert result["needs_clarification"] is True
    assert result["orchestration_status"] == "invalid_structured_decision"


def test_process_modeling_without_understanding_is_refused_with_its_reason():
    result = parse_process_router_json(
        """
        {
          "route": "modeling",
          "confidence": 0.88,
          "goal": "MODEL_AS_IS",
          "intent": "model_as_is",
          "next_action": "BUILD_SEMANTIC_MODEL",
          "suggested_capability": "process.modeling",
          "process_mode": "modeling",
          "workflow_scope": "full_workflow",
          "reason": "User asked to build the AS-IS."
        }
        """,
        state={
            "process_id": "proc-1",
            "process_understanding": None,
            "missing_information": [],
        },
    )

    # The runtime refuses what state cannot support and says which prerequisite is
    # missing. It does not pick the replacement work: `resolve_routing_decision`
    # hands the refusal back to the router, which decides what to do instead.
    assert result["goal"] == "MODEL_AS_IS"
    assert result["process_route"] != "modeling"
    assert result["orchestration_status"] == "missing_prerequisite"
    assert "Missing prerequisite: process_understanding" in result["blocking_conditions"]


def test_process_modeling_allowed_when_understanding_is_available():
    result = parse_process_router_json(
        """
        {
          "route": "modeling",
          "confidence": 0.86,
          "goal": "MODEL_AS_IS",
          "intent": "model_as_is",
          "next_action": "BUILD_SEMANTIC_MODEL",
          "suggested_capability": "process.modeling",
          "process_mode": "modeling",
          "workflow_scope": "single_step",
          "reason": "Understanding is ready."
        }
        """,
        state={
            "process_id": "proc-1",
            "bpmn_semantic_model": canonical_semantic_model_fixture(),
            "missing_information": [],
            "contradictions": [],
        },
    )

    assert result["process_route"] == "modeling"
    assert result["delegation_target"] == "modeling_subgraph"
    assert result["authorized_capability"] == "process.modeling"
    assert result["orchestration_status"] == "authorized"


def test_process_canvas_handoff_allowed_when_semantic_model_ready():
    result = parse_process_router_json(
        """
        {
          "route": "delegate_canvas",
          "confidence": 0.9,
          "goal": "BUILD_CANVAS",
          "intent": "canvas_handoff",
          "next_action": "HANDOFF_TO_CANVAS",
          "suggested_capability": "process.canvas_handoff",
          "process_mode": "delegation",
          "workflow_scope": "single_step",
          "reason": "Semantic model and readiness are sufficient."
        }
        """,
        state={
            "process_id": "proc-1",
            "bpmn_semantic_model": canonical_semantic_model_fixture(),
            "readiness_score": 8,
            "missing_information": [],
        },
    )

    assert result["process_route"] == "delegate_canvas"
    assert result["delegation_target"] == "canvas_macro"
    assert result["authorized_capability"] == "process.canvas_handoff"


def test_process_critical_contradiction_blocks_modeling():
    result = parse_process_router_json(
        """
        {
          "route": "modeling",
          "confidence": 0.8,
          "goal": "MODEL_AS_IS",
          "intent": "model_as_is",
          "next_action": "BUILD_SEMANTIC_MODEL",
          "suggested_capability": "process.modeling",
          "process_mode": "modeling",
          "workflow_scope": "full_workflow",
          "reason": "Model after resolving contradiction."
        }
        """,
        state={
            "process_id": "proc-1",
            "bpmn_semantic_model": canonical_semantic_model_fixture(),
            "missing_information": [],
            "contradictions": [{"severity": "critical", "description": "Two actors disagree on approval."}],
        },
    )

    assert result["process_route"] != "modeling"
    assert result["orchestration_status"] == "missing_prerequisite"
    assert "Missing prerequisite: no_critical_contradictions" in result["blocking_conditions"]


def test_process_local_canvas_patch_does_not_force_full_engineering_loop():
    result = parse_process_router_json(
        """
        {
          "route": "delegate_canvas",
          "confidence": 0.92,
          "goal": "PATCH_CANVAS",
          "intent": "local_canvas_patch",
          "next_action": "PATCH_EXISTING_XML",
          "suggested_capability": "process.canvas_handoff",
          "process_mode": "delegation",
          "workflow_scope": "local_operation",
          "reason": "Rename one existing actor."
        }
        """,
        state={
            "process_id": "proc-1",
            "saved_bpmn_xml": "<definitions />",
            "bpmn_semantic_model": None,
            "readiness_score": None,
            "missing_information": ["approval threshold"],
        },
    )

    assert result["process_route"] == "delegate_canvas"
    assert result["workflow_scope"] == "local_operation"
    assert result["authorized_capability"] == "process.canvas_handoff"


def test_process_refuses_unregistered_capability():
    result = parse_process_router_json(
        """
        {
          "route": "evidence",
          "confidence": 0.7,
          "suggested_capability": "process.run_arbitrary_tool",
          "reason": "Bad capability."
        }
        """,
        state={"process_id": "proc-1"},
    )

    assert result["process_route"] == "clarification"
    assert result["delegation_events"] == []
    assert result["orchestration_status"] == "unregistered_capability"


def test_process_registered_capability_not_allowed_by_state_is_not_executed():
    result = parse_process_router_json(
        """
        {
          "route": "delegate_canvas",
          "confidence": 0.85,
          "goal": "BUILD_CANVAS",
          "intent": "canvas_handoff",
          "next_action": "HANDOFF_TO_CANVAS",
          "suggested_capability": "process.canvas_handoff",
          "process_mode": "delegation",
          "workflow_scope": "single_step",
          "reason": "Canvas requested."
        }
        """,
        state={
            "process_id": "proc-1",
            "process_understanding": None,
            "bpmn_semantic_model": None,
            "readiness_score": 3,
            "missing_information": ["actors"],
        },
    )

    assert result["process_route"] != "delegate_canvas"
    assert result["delegation_target"] != "canvas_macro"
    assert result["orchestration_status"] == "missing_prerequisite"
    assert "Missing prerequisite: bpmn_semantic_model" in result["blocking_conditions"]


def _stalled_state(**overrides) -> dict:
    """Uno stato che dichiara di essere identico al giro precedente.

    La firma si calcola invece di scriverla a mano: un campo nuovo che entra nel
    segnale di progresso non deve poter rompere questi test per una stringa
    disallineata, altrimenti smettono di parlare del loop e parlano del formato.
    """
    state = {
        "workflow_scope": "full_workflow",
        "process_route": "evidence",
        "engineering_loop_iteration": 0,
        "engineering_loop_max_iterations": 3,
        "process_no_progress_count": 0,
        "process_understanding": None,
        "bpmn_semantic_model": None,
        "readiness_score": None,
        "missing_information": [],
        "saved_bpmn_xml": None,
        "contradictions": [],
        "process_claims": [],
        "process_gaps": [],
        **overrides,
    }
    state["process_progress_signature"] = process_state_signature(state)
    return state


def test_process_single_no_progress_pass_does_not_terminate_the_loop():
    # One pass without a state change is not proof of a stall - a discovery/evidence
    # pass can legitimately end in a question or an assessment without moving state.
    state = _stalled_state()

    result = evaluate_process_iteration(state)

    assert result["process_continue_loop"] is True
    assert result["process_no_progress_count"] == 1


def test_process_repeated_no_progress_terminates_controlled_loop():
    state = _stalled_state(
        engineering_loop_iteration=1,
        engineering_loop_max_iterations=5,
        process_no_progress_count=1,
    )

    result = evaluate_process_iteration(state)

    assert result["process_continue_loop"] is False
    assert result["termination_reason"] == "BLOCKED_NO_PROGRESS"


def test_process_engineering_loop_stops_at_safety_ceiling_not_low_default():
    state = {
        "workflow_scope": "full_workflow",
        "process_route": "modeling",
        "engineering_loop_iteration": 1,
        "engineering_loop_max_iterations": 6,
        "process_no_progress_count": 0,
        "process_progress_signature": "sig-0",
        "process_understanding": None,
        "bpmn_semantic_model": None,
        "readiness_score": 4,
        "missing_information": [],
        "saved_bpmn_xml": None,
        "contradictions": [],
        "process_claims": [],
        "process_gaps": [{"title": "gap"}],
    }

    result = evaluate_process_iteration(state)

    # Progress was made (signature changed via process_gaps) and the loop is well
    # under the 6-pass default ceiling, so the agent's full_workflow request stands.
    assert result["process_continue_loop"] is True
    assert result["engineering_loop_iteration"] == 2


def test_process_engineering_loop_actually_stops_at_iteration_six():
    state = {
        "workflow_scope": "full_workflow",
        "process_route": "modeling",
        "engineering_loop_iteration": 5,
        "engineering_loop_max_iterations": 6,
        "process_no_progress_count": 0,
        "process_progress_signature": "sig-4",
        "process_gaps": [{"title": "gap-5"}],
    }

    result = evaluate_process_iteration(state)

    assert result["engineering_loop_iteration"] == 6
    assert result["process_continue_loop"] is False
    assert result["termination_reason"] == "SAFE_LIMIT_REACHED"


def test_process_engineering_loop_defaults_to_six_when_unset():
    # engineering_loop_max_iterations is omitted entirely - the router hasn't run
    # yet, or returned no explicit budget - so the loop must fall back to the
    # documented default of 6, not stop earlier or run unbounded.
    state = {
        "workflow_scope": "full_workflow",
        "process_route": "modeling",
        "engineering_loop_iteration": 5,
        "process_no_progress_count": 0,
        "process_progress_signature": "sig-4",
        "process_gaps": [{"title": "gap-5"}],
    }

    result = evaluate_process_iteration(state)

    assert result["engineering_loop_iteration"] == 6
    assert result["process_continue_loop"] is False
    assert result["termination_reason"] == "SAFE_LIMIT_REACHED"


def test_process_states_define_orchestration_fields():
    assert "process_route" in ProcessState.__annotations__
    assert "routing_trace" in ProcessState.__annotations__
    assert "process_claims" in ProcessState.__annotations__
    assert "process_understanding" in ProcessState.__annotations__
    assert "bpmn_semantic_model" in ProcessState.__annotations__
    assert "process_understanding_json" not in ProcessState.__annotations__
    assert "bpmn_semantic_model_json" not in ProcessState.__annotations__
    assert "process_understanding_diagnostics" in ProcessState.__annotations__
    assert "process_quality_report" in ProcessState.__annotations__
    # Specialist subgraphs run on the parent state: what a pass produces has to
    # reach the gates, and a private per-subgraph schema only ever held fields
    # nothing wrote or read.
    assert discovery_graph_module.ProcessState is ProcessState


def test_process_toolsets_are_small_and_owned():
    # 9 e non 8: la simulazione (S0) e' entrata come UN facade a quattro viste,
    # `read_simulation`, non come quattro tool.
    assert len(process_tools) <= 9
    assert len(discovery_tools) <= 8
    assert len(evidence_tools) <= 8
    assert len(modeling_tools) <= 8

    assert {tool.name for tool in process_tools} == {
        "get_process_workspace_brief",
        "get_process_semantic_context",
        "update_workspace_process",
        "prepare_process_delegation_payload",
        "manage_process_evidence",
        "retrieve_process_graph_context",
        "retrieve_process_gap_context",
        "prepare_canvas_handoff",
        "read_simulation",
    }
    assert "assess_discovery_readiness" in {tool.name for tool in discovery_tools}
    assert "manage_process_evidence" in {tool.name for tool in evidence_tools}
    assert "extract_process_claims" in {tool.name for tool in evidence_tools}
    assert "prepare_process_understanding_review" in {tool.name for tool in modeling_tools}


def test_process_skills_manifest_declares_required_skills():
    assert "process_macro_orchestration" in required_skills_for("process_macro")
    assert "evidence_synthesis" in required_skills_for("evidence_subgraph")
    assert "process_modeling" in required_skills_for("modeling_subgraph")


def test_process_facade_tools_return_standard_payloads(monkeypatch):
    process = {
        "id": "proc-1",
        "project_id": "project-1",
        "bpmn_model_id": "proc-1-bpmn",
        "name": "Order to Cash",
        "stage": "AS-IS",
        "status": "Bozza",
        "owner": "Ops",
        "readiness": 35,
    }
    process_understanding = {
        "schema_version": "process_understanding.v1",
        "language": "it",
        "title": "Order to Cash",
        "steps": [
            {"id": "Task_1", "label": "Ricevi ordine", "type": "user_task"},
            {"id": "Task_2", "label": "Verifica ordine", "type": "user_task"},
        ],
        "sequence": ["Task_1", "Task_2"],
        "unknowns": [],
    }
    canonical_understanding = ProcessUnderstanding.model_validate(process_understanding)
    canonical_semantic_model = build_bpmn_semantic_model(
        process_id="Process_proc_1",
        process_name="Order to Cash",
        process=canonical_understanding,
    ).model_dump(mode="json")
    review = {
        "bpmn_model_id": "proc-1-bpmn",
        "process_id": "proc-1",
        "source_text": "Cliente invia ordine. Ops verifica. Fattura emessa.",
        "process_understanding": canonical_semantic_model["sourceProcessUnderstanding"],
        "bpmn_semantic_model": canonical_semantic_model,
        "bpmn_brief": "## Order to Cash",
        "readiness_score": 8,
        "missing_information": [],
        "status": "pending",
    }
    saved_sources = []

    monkeypatch.setattr(process_tools_module.workspace_database, "get_process", lambda process_id: process)
    monkeypatch.setattr(
        process_tools_module.workspace_database,
        "get_project",
        lambda project_id: {"id": project_id, "name": "ERP Assessment", "client": "Cliente Test"},
    )
    monkeypatch.setattr(
        process_tools_module.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {
            "id": bpmn_model_id,
            "process_id": "proc-1",
            "name": "Order to Cash BPMN",
            "xml": None,
        },
    )
    monkeypatch.setattr(
        process_tools_module.workspace_database,
        "get_bpmn_review",
        lambda bpmn_model_id, include_approved=False: review,
    )
    monkeypatch.setattr(
        process_tools_module.workspace_database,
        "list_project_sources",
        lambda project_id, **_: [
            {"id": "src-1", "project_id": project_id, "process_id": "proc-1", "name": "Interview Ops"}
        ],
    )
    monkeypatch.setattr(
        process_tools_module.workspace_database,
        "list_project_decisions",
        lambda project_id: [
            {"id": "dec-1", "project_id": project_id, "process_id": "proc-1", "title": "Soglia ordine"}
        ],
    )

    def fake_create_project_source(**kwargs):
        saved_sources.append(kwargs)
        return {
            "id": "src-2",
            "project_id": kwargs["project_id"],
            "process_id": kwargs["process_id"],
            "name": kwargs["name"],
            "type": kwargs["type"],
            "meta": kwargs["meta"],
        }

    monkeypatch.setattr(process_tools_module.workspace_database, "create_project_source", fake_create_project_source)

    brief = get_process_workspace_brief.invoke({"process_id": "proc-1"})
    assert '"action": "get_process_workspace_brief"' in brief
    assert '"source_count": 1' in brief

    semantic = get_process_semantic_context.invoke({"process_id": "proc-1"})
    assert '"action": "get_process_semantic_context"' in semantic
    assert '"readiness_score": 8' in semantic

    monkeypatch.setattr(process_memory_module.workspace_database, "get_process", lambda process_id: process)
    interview = manage_process_evidence.invoke(
        {
            "operation": "save_interview",
            "project_id": "project-1",
            "process_id": "proc-1",
            "title": "Interview Finance",
            "raw_content": "Finance confirms invoice emission after order validation.",
            "summary": "Finance confirms invoice emission after order validation.",
            "participants": ["Finance Manager"],
            "entities": ["Finance", "Invoice", "Order validation"],
            "claims": [
                {
                    "claim": "Finance emits invoice after order validation.",
                    "process_area": "activity",
                    "source_name": "Interview Finance",
                    "confidence": "high",
                    "status": "confirmed",
                    "linked_element_hint": "Emit invoice",
                }
            ],
            "relationships": [
                {
                    "source": "source:Interview Finance",
                    "relation": "CLAIM_SUPPORTS_ACTIVITY",
                    "target": "activity:Emit invoice",
                    "evidence": "Finance confirms invoice emission after order validation.",
                    "confidence": 0.9,
                    "confirmed": True,
                }
            ],
        }
    )
    assert '"action": "manage_process_evidence"' in interview
    assert '"entity_type": "process_interview"' in interview
    # cutover: la scrittura KG passa da canonical.write_evidence (via mirror),
    # e il suo esito e' sempre nel payload sotto "canonical_write".
    assert '"canonical_write":' in interview

    indexed = index_process_evidence_graph.invoke(
        {
            "project_id": "project-1",
            "process_id": "proc-1",
            "source_title": "Interview Ops",
            "reason": "Evidence supports order validation.",
            "entities": ["Order to Cash", "Ops", "Verifica ordine"],
            "relationships": [
                {
                    "source": "source:Interview Ops",
                    "relation": "CLAIM_SUPPORTS_ACTIVITY",
                    "target": "activity:Verifica ordine",
                    "evidence": "Ops validates the order before invoicing.",
                    "confidence": 0.9,
                    "confirmed": True,
                }
            ],
        }
    )
    assert '"action": "index_process_evidence_graph"' in indexed

    graph_context = retrieve_process_graph_context.invoke(
        {
            "project_id": "project-1",
            "process_id": "proc-1",
            "query": "quali claim supportano la verifica ordine?",
            "reason": "Need evidence lineage for modeling.",
            "relation_focus": "claim-to-activity",
            "entities": ["Verifica ordine"],
        }
    )
    assert '"action": "retrieve_process_graph_context"' in graph_context
    # cutover: la lettura KG passa dal gateway (INV-9); il payload porta sempre
    # il blocco "knowledge_graph" con il suo status (ok/empty/not_configured).
    assert '"knowledge_graph":' in graph_context
    assert '"status":' in graph_context

    handoff = prepare_canvas_handoff.invoke(
        {
            "process_id": "proc-1",
            "objective": "Generate canvas from semantic model.",
            "readiness_summary": "Review is ready.",
            "requested_canvas_action": "generate_from_semantic_model",
        }
    )
    assert '"target_owner": "canvas_macro"' in handoff


def test_process_subagent_tools_prepare_gate_payloads():
    discovery = tool_result_text(
        assess_discovery_readiness,
        {
            "process_id": "proc-1",
            "readiness": "ready_for_modeling",
            "confidence": 0.8,
            "rationale": "Scope, actors, activities and decisions are evidence-backed.",
            "material_unknowns": ["exception path for rejected orders"],
        }
    )
    assert '"action": "assess_discovery_readiness"' in discovery
    assert '"status": "ready_for_modeling"' in discovery


def test_discovery_readiness_cannot_claim_ready_with_open_blockers():
    # The runtime verifies internal consistency of the judgment; it does not score it.
    discovery = tool_result_text(
        assess_discovery_readiness,
        {
            "process_id": "proc-1",
            "readiness": "ready_for_modeling",
            "confidence": 0.7,
            "rationale": "Most of the process is known.",
            "blockers": ["approval threshold for the second escalation tier is unknown"],
        }
    )
    assert '"status": "partially_ready"' in discovery
    assert "readiness_downgraded" in discovery


def test_discovery_readiness_rejects_whitespace_only_rationale():
    # A claim of ready_for_modeling with nothing to check it against must not
    # stand just because no blockers were listed either.
    discovery = tool_result_text(
        assess_discovery_readiness,
        {
            "process_id": "proc-1",
            "readiness": "ready_for_modeling",
            "confidence": 0.6,
            "rationale": "   ",
        }
    )
    assert '"status": "partially_ready"' in discovery
    assert "rationale_missing" in discovery


def test_discovery_readiness_with_rationale_and_no_blockers_stands():
    discovery = tool_result_text(
        assess_discovery_readiness,
        {
            "process_id": "proc-1",
            "readiness": "ready_for_modeling",
            "confidence": 0.8,
            "rationale": "Scope, actors and activities are evidence-backed.",
        }
    )
    assert '"status": "ready_for_modeling"' in discovery


def test_evidence_claim_and_coverage_tools_prepare_gate_payloads():
    claims = tool_result_text(
        extract_process_claims,
        {
            "process_id": "proc-1",
            "source_name": "Interview Ops",
            "claims": [
                {
                    "claim": "Ops validates the order before invoicing.",
                    "process_area": "activity",
                    "source_name": "Interview Ops",
                    "confidence": "high",
                    "status": "confirmed",
                    "linked_element_hint": "Verifica ordine",
                }
            ],
        }
    )
    assert '"entity_type": "process_claims"' in claims
    assert '"graph_rag_ready": true' in claims

    coverage = tool_result_text(
        prepare_evidence_coverage_matrix,
        {
            "process_id": "proc-1",
            "coverage_items": [
                {
                    "process_area": "activity",
                    "coverage": "good",
                    "supporting_sources": ["Interview Ops"],
                    "gaps": [],
                }
            ],
            "modeling_blockers": [],
        }
    )
    assert '"action": "prepare_evidence_coverage_matrix"' in coverage


def test_modeling_readiness_reports_missing_review(monkeypatch):
    process = {
        "id": "proc-1",
        "project_id": "project-1",
        "bpmn_model_id": "proc-1-bpmn",
        "name": "Order to Cash",
        "stage": "AS-IS",
        "status": "Bozza",
        "owner": "Ops",
        "readiness": 35,
    }
    monkeypatch.setattr(process_tools_module.workspace_database, "get_process", lambda process_id: process)
    monkeypatch.setattr(process_tools_module.workspace_database, "get_project", lambda project_id: None)
    monkeypatch.setattr(
        process_tools_module.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "name": "BPMN", "xml": None},
    )
    monkeypatch.setattr(
        process_tools_module.workspace_database,
        "get_bpmn_review",
        lambda bpmn_model_id, include_approved=False: None,
    )
    monkeypatch.setattr(process_tools_module.workspace_database, "list_project_sources", lambda project_id, **_: [])
    monkeypatch.setattr(process_tools_module.workspace_database, "list_project_decisions", lambda project_id: [])

    result = tool_result_text(
        validate_process_understanding_readiness,
        {
            "process_id": "proc-1",
            "objective": "Check if canvas handoff is possible.",
        }
    )

    assert '"status": "review_required"' in result
    # Senza piano ci sono due stati, e questo e' quello povero: nessuna fonte da
    # cui costruirlo. Il messaggio lo dice, invece di dire soltanto che la review
    # manca - "manca la review" non distingue un processo con tre interviste da
    # uno di cui non si sa niente, e la prima va sintetizzata, la seconda
    # intervistata.
    assert '"status": "not_modelable"' in result
    assert "Non ci sono ne' fonti ne' claim da cui costruire un piano." in result


def test_modeling_readiness_separates_a_missing_plan_from_a_missing_process(monkeypatch):
    """Tre interviste e nessun piano non e' "non posso modellarlo".

    E' la soglia che il difetto schiacciava: `review_required` restava, ma la
    ragione diventava "non modellabile" e il gate del canvas chiudeva su un
    processo di cui sapevamo gia' abbastanza per una bozza.
    """
    process = {
        "id": "proc-1",
        "project_id": "project-1",
        "bpmn_model_id": "proc-1-bpmn",
        "name": "Order to Cash",
        "stage": "AS-IS",
        "status": "Bozza",
        "owner": "Ops",
        "readiness": 35,
    }
    monkeypatch.setattr(process_tools_module.workspace_database, "get_process", lambda process_id: process)
    monkeypatch.setattr(process_tools_module.workspace_database, "get_project", lambda project_id: None)
    monkeypatch.setattr(
        process_tools_module.workspace_database,
        "get_bpmn_model",
        lambda bpmn_model_id: {"id": bpmn_model_id, "process_id": "proc-1", "name": "BPMN", "xml": None},
    )
    monkeypatch.setattr(
        process_tools_module.workspace_database,
        "get_bpmn_review",
        lambda bpmn_model_id, include_approved=False: None,
    )
    monkeypatch.setattr(process_tools_module.workspace_database, "list_project_decisions", lambda project_id: [])
    monkeypatch.setattr(
        modeling_tools_module,
        "load_evidence_ledger",
        lambda project_id, process_id, previous=None: {
            "sources": [{"id": "src-1", "name": "Intervista Laura"}],
            "source_count": 1,
            "source_set_id": "set-1",
            "source_status": "ok",
            "claim_status": "empty",
            "claims": [],
        },
    )

    result = tool_result_text(
        validate_process_understanding_readiness,
        {
            "process_id": "proc-1",
            "objective": "Check if canvas handoff is possible.",
        },
    )

    assert '"status": "synthesizable"' in result
    assert '"status": "ready_for_modeling"' in result


def tool_result_text(state_writing_tool, args: dict) -> str:
    """
    Extract the reader-facing message content from a state-writing tool invocation.
    
    Parameters:
    	args (dict): Arguments passed to the tool.
    
    Returns:
    	str: The content of the tool's reader-facing message.
    """
    command = state_writing_tool.invoke(
        {"name": state_writing_tool.name, "args": args, "id": "call-1", "type": "tool_call"}
    )
    return command.update["messages"][0].content


def run_tool_call(tools, name: str, args: dict, state: dict | None = None) -> dict:
    """
    Execute a tool call through a state graph and return the resulting process state.
    
    Parameters:
    	tools: Tools available to the graph.
    	name (str): Name of the tool to invoke.
    	args (dict): Arguments passed to the tool.
    	state (dict | None): Initial process state, if any.
    
    Returns:
    	dict: Process state after the tool call completes.
    """
    call = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "call-1"}])

    workflow = StateGraph(ProcessState)
    workflow.add_node("emit", lambda _state: {"messages": [call]})
    workflow.add_node("tools", ToolNode(tools))
    workflow.add_edge(START, "emit")
    workflow.add_edge("emit", "tools")
    workflow.add_edge("tools", END)

    return workflow.compile().invoke({"messages": [], **(state or {})})


def test_specialist_tool_results_reach_typed_state():
    # ToolNode appends a ToolMessage and nothing else, so these fields used to stay
    # empty for the whole run and the gates reading them could never fire. The tools
    # now write the judgment they carry directly into typed state.
    result = run_tool_call(
        evidence_tools,
        "manage_process_contradiction",
        {
            "process_id": "proc-1",
            "operation": "identify",
            "title": "Chi approva oltre 10k",
            "severity": "high",
        },
    )
    assert [item["title"] for item in result["contradictions"]] == ["Chi approva oltre 10k"]

    result = run_tool_call(
        discovery_tools,
        "record_process_gap",
        {
            "process_id": "proc-1",
            "title": "Soglia",
            "missing_information": "Soglia di approvazione",
            "affects": "decision",
            "severity": "non_blocking",
        },
    )
    assert [item["title"] for item in result["process_gaps"]] == ["Soglia"]

    result = run_tool_call(
        evidence_tools,
        "extract_process_claims",
        {
            "process_id": "proc-1",
            "source_name": "Intervista Ops",
            "claims": [
                {
                    "claim": "Ops valida",
                    "process_area": "activity",
                    "source_name": "Intervista Ops",
                    "confidence": "high",
                    "status": "confirmed",
                },
                {
                    "claim": "Finance fattura",
                    "process_area": "activity",
                    "source_name": "Intervista Ops",
                    "confidence": "medium",
                    "status": "partial",
                },
            ],
        },
    )
    assert len(result["process_claims"]) == 2

    result = run_tool_call(
        discovery_tools,
        "assess_discovery_readiness",
        {
            "process_id": "proc-1",
            "readiness": "partially_ready",
            "rationale": "Manca la soglia di approvazione.",
            "confidence": 0.6,
        },
    )
    assert result["discovery_readiness"]["readiness"] == "partially_ready"


def test_tool_state_writes_carry_the_reader_facing_result_too():
    # The typed write must not cost the agent its own tool result: the transcript
    # still carries the enterprise result envelope, paired to its tool call.
    result = run_tool_call(
        evidence_tools,
        "manage_process_contradiction",
        {
            "process_id": "proc-1",
            "operation": "identify",
            "title": "Chi approva oltre 10k",
            "severity": "high",
        },
    )

    tool_message = result["messages"][-1]
    assert tool_message.tool_call_id == "call-1"
    assert '"entity_type": "process_contradiction"' in tool_message.content


def test_state_writing_tools_do_not_expose_tool_call_id_to_the_model():
    for tools, name in (
        (evidence_tools, "manage_process_contradiction"),
        (evidence_tools, "extract_process_claims"),
        (evidence_tools, "prepare_evidence_coverage_matrix"),
        (discovery_tools, "assess_discovery_readiness"),
        (discovery_tools, "record_process_gap"),
        (modeling_tools, "validate_process_understanding_readiness"),
    ):
        tool_obj = next(item for item in tools if item.name == name)
        # tool_call_schema is the model-facing view: injected arguments are filtered
        # out of it, which is exactly what must stay true.
        properties = tool_obj.tool_call_schema.model_json_schema()["properties"]
        assert "tool_call_id" not in properties, f"{name} leaks the injected id into its schema"


def modeling_prerequisites(state: dict) -> list[str]:
    """Return the missing prerequisites for process modeling.
    
    Parameters:
    	state (dict): Process state used to evaluate modeling readiness.
    
    Returns:
    	list[str]: Names of prerequisites that are not satisfied.
    """
    return missing_prerequisites(CAPABILITY_REGISTRY["process.modeling"], state)


def test_open_critical_contradiction_blocks_modeling():
    state = {
        "process_id": "proc-1",
        "bpmn_semantic_model": canonical_semantic_model_fixture(),
        "contradictions": [{"title": "Chi approva", "severity": "high"}],
    }

    assert "no_critical_contradictions" in modeling_prerequisites(state)


def test_resolved_contradiction_stops_blocking_modeling():
    # The gate used to have no exit at all: contradictions are appended and never
    # removed, so anything recorded at high severity would have closed modeling
    # for the rest of the run once the state was actually populated.
    state = {
        "process_id": "proc-1",
        "bpmn_semantic_model": canonical_semantic_model_fixture(),
        "contradictions": [
            {"title": "Chi approva", "severity": "high"},
            {"title": "Chi approva", "resolution": "resolved"},
        ],
    }

    assert modeling_prerequisites(state) == []


def test_contradiction_judged_immaterial_stops_blocking_modeling():
    state = {
        "process_id": "proc-1",
        "bpmn_semantic_model": canonical_semantic_model_fixture(),
        "contradictions": [
            {"title": "Chi approva", "severity": "blocking"},
            {"title": "Chi approva", "resolution": "not_material"},
        ],
    }

    assert modeling_prerequisites(state) == []


def test_reraised_contradiction_blocks_modeling_again():
    state = {
        "process_id": "proc-1",
        "bpmn_semantic_model": canonical_semantic_model_fixture(),
        "contradictions": [
            {"title": "Chi approva", "severity": "high"},
            {"title": "Chi approva", "resolution": "resolved"},
            {"title": "Chi approva", "severity": "high"},
        ],
    }

    assert "no_critical_contradictions" in modeling_prerequisites(state)


def test_resolution_matches_on_contradiction_id_not_wording():
    # The agent reworded the human-readable title but passed the id identify
    # returned, so the resolution still pairs with its contradiction.
    state = {
        "process_id": "proc-1",
        "bpmn_semantic_model": canonical_semantic_model_fixture(),
        "contradictions": [
            {"contradiction_id": "chi-approva", "title": "Chi approva oltre 10k", "severity": "high"},
            {"contradiction_id": "chi-approva", "title": "Approvazione sopra soglia", "resolution": "resolved"},
        ],
    }

    assert modeling_prerequisites(state) == []


def test_untitled_contradiction_cannot_be_cleared_by_another_resolution():
    state = {
        "process_id": "proc-1",
        "bpmn_semantic_model": canonical_semantic_model_fixture(),
        "contradictions": [{"severity": "high"}, {"title": "Altro", "resolution": "resolved"}],
    }

    assert "no_critical_contradictions" in modeling_prerequisites(state)


def test_contradiction_resolution_requires_a_supporting_source():
    resolution = tool_result_text(
        manage_process_contradiction,
        {
            "process_id": "proc-1",
            "operation": "resolve",
            "title": "Chi approva oltre 10k",
            "resolution": "resolved",
            "rationale": "Il responsabile ha confermato la soglia.",
        }
    )

    # Clearing on no cited evidence falls back to the safe reading rather than
    # silently unblocking modeling.
    assert '"resolution": "still_blocking"' in resolution
    assert "unsupported_resolution" in resolution


def test_contradiction_resolution_with_evidence_stands():
    resolution = tool_result_text(
        manage_process_contradiction,
        {
            "process_id": "proc-1",
            "operation": "resolve",
            "title": "Chi approva oltre 10k",
            "resolution": "resolved",
            "rationale": "La procedura firmata indica il CFO sopra 10k.",
            "supporting_sources": ["Procedura acquisti v4"],
        }
    )

    assert '"resolution": "resolved"' in resolution
    assert '"invariant_violations": []' in resolution


def canvas_prerequisites(state: dict) -> list[str]:
    return missing_prerequisites(CAPABILITY_REGISTRY["process.canvas_handoff"], state)


def canvas_ready_state(**overrides) -> dict:
    state = {
        "process_id": "proc-1",
        "bpmn_semantic_model": canonical_semantic_model_fixture(),
        "readiness_score": 8,
        "missing_information": [],
        "process_gaps": [],
    }
    state.update(overrides)
    return state


def test_gaps_the_agent_called_non_blocking_do_not_hold_the_canvas():
    # missing_information is a flat list of strings with no severity: any single
    # entry used to block, including one the agent had already classified as an
    # optional extension in process_gaps.
    state = canvas_ready_state(
        missing_information=["naming del report"],
        process_gaps=[
            {
                "title": "naming del report",
                "missing_information": "naming del report",
                "severity": "non_blocking",
            }
        ],
    )

    assert canvas_prerequisites(state) == []


def test_unrelated_non_blocking_gap_does_not_excuse_an_open_item():
    # A cosmetic gap must not vouch for an unresolved approval authority nobody
    # classified: coverage is per item, not "any classification at all".
    state = canvas_ready_state(
        missing_information=["chi approva sopra soglia"],
        process_gaps=[
            {"title": "naming del report", "missing_information": "naming del report", "severity": "non_blocking"}
        ],
    )

    assert "readiness_for_canvas" in canvas_prerequisites(state)


def test_gap_the_agent_called_blocking_blocks_the_canvas():
    state = canvas_ready_state(process_gaps=[{"title": "chi approva", "severity": "blocking"}])

    assert "readiness_for_canvas" in canvas_prerequisites(state)


def test_unclassified_open_item_still_blocks_the_canvas():
    state = canvas_ready_state(missing_information=["chi approva sopra soglia"])

    assert "readiness_for_canvas" in canvas_prerequisites(state)


def test_explicit_draft_readiness_allows_a_preliminary_canvas_with_open_gaps():
    state = canvas_ready_state(
        readiness_score=5,
        missing_information=["chi regolarizza l'ordine urgente"],
        draft_readiness={
            "status": "modelable",
            "blockers": [],
            "gaps": ["chi regolarizza l'ordine urgente"],
        },
        validation_readiness={
            "status": "needs_validation",
            "blockers": ["chi regolarizza l'ordine urgente"],
        },
    )

    assert canvas_prerequisites(state) == []


def test_readiness_bar_set_by_the_agent_is_honoured():
    assert "readiness_for_canvas" in canvas_prerequisites(canvas_ready_state(readiness_score=6))
    assert canvas_prerequisites(canvas_ready_state(readiness_score=6, minimum_readiness_score=5)) == []


def test_minimum_readiness_score_falls_back_to_the_documented_default():
    assert minimum_readiness_score({}) == 7
    assert minimum_readiness_score({"minimum_readiness_score": 5}) == 5
    assert minimum_readiness_score({"minimum_readiness_score": 99}) == 7


def test_refused_route_is_handed_back_to_the_router_not_replaced_by_a_fallback(monkeypatch):
    """A blocked capability re-enters the model with the reason it was blocked.

    The runtime used to substitute its own recovery route (modeling -> evidence,
    and so on), which is a judgment call the agent is better placed to make with
    the process in front of it. Here the runtime only reports the refusal.
    """
    proposals = [
        ProcessRoutingDecision(
            route="modeling",
            confidence=0.9,
            suggested_capability="process.modeling",
            reason="User asked for the AS-IS.",
        ),
        ProcessRoutingDecision(
            route="discovery",
            confidence=0.8,
            suggested_capability="process.discovery",
            reason="No understanding yet: run discovery first.",
        ),
    ]
    seen_messages = []

    def fake_invoke(llm, model, messages, config, invalid_factory):
        """
        Simulate a structured language-model invocation for tests.
        
        Returns:
            tuple: The next proposal, the string "structured", and None.
        """
        seen_messages.append(messages)
        return proposals[len(seen_messages) - 1], "structured", None

    monkeypatch.setattr(routing_contracts, "invoke_structured_router", fake_invoke)

    decision, parse_source, parse_error = resolve_routing_decision(
        owner="process",
        llm=object(),
        model=ProcessRoutingDecision,
        messages=[],
        config={},
        invalid_factory=invalid_process_decision,
        state={"process_id": "proc-1", "process_understanding": None},
    )

    assert len(seen_messages) == 2, "the router should be asked again after a refusal"
    refusal = seen_messages[1][-1].content
    assert "process_understanding" in refusal
    assert "process.modeling" in refusal
    assert decision.route == "discovery"
    assert parse_source == "structured"
    assert parse_error is None


def test_authorized_route_is_not_re_asked(monkeypatch):
    calls = []

    def fake_invoke(llm, model, messages, config, invalid_factory):
        calls.append(messages)
        return (
            ProcessRoutingDecision(
                route="discovery",
                confidence=0.9,
                suggested_capability="process.discovery",
                reason="Discovery is the next step.",
            ),
            "structured",
            None,
        )

    monkeypatch.setattr(routing_contracts, "invoke_structured_router", fake_invoke)

    resolve_routing_decision(
        owner="process",
        llm=object(),
        model=ProcessRoutingDecision,
        messages=[],
        config={},
        invalid_factory=invalid_process_decision,
        state={"process_id": "proc-1"},
    )

    assert len(calls) == 1


def test_canvas_handoff_runs_the_canvas_agent_instead_of_redirecting_the_user():
    """An authorized handoff is work, not advice.

    The process graph used to answer "this belongs to the Canvas Macro Agent, open
    the canvas chat", which threw away a decision the router had just authorized
    against the readiness prerequisites.
    """
    captured = {}

    class FakeCanvasGraph:
        def invoke(self, state, config=None):
            """
            Simulate a completed Canvas construction handoff.
            
            Parameters:
                state: Process state supplied to the Canvas graph.
            
            Returns:
                dict: Canvas completion messages, BPMN XML, routing status, and trace.
            """
            captured["state"] = state
            return {
                "messages": [AIMessage(content="Canvas aggiornato.")],
                "saved_bpmn_xml": "<bpmn />",
                "canvas_loop_status": "completed",
                "canvas_route": "construction",
                "routing_trace": [{"owner": "canvas", "route": "construction"}],
            }

    node = build_canvas_delegation_node(FakeCanvasGraph())
    result = node(
        {
            "messages": [HumanMessage(content="disegna il processo")],
            "scope_key": "process:proj-1:proc-1",
            "project_id": "proj-1",
            "process_id": "proc-1",
            "bpmn_model_id": "bpmn-1",
            "process_name": "Ordini",
            "delegation_payload": {"goal": "BUILD_CANVAS", "workflow_scope": "single_step"},
        },
        config={},
    )

    assert captured["state"]["scope_type"] == "canvas"
    assert captured["state"]["bpmn_model_id"] == "bpmn-1"
    assert captured["state"]["goal"] == "BUILD_CANVAS"
    assert result["messages"][0].content == "Canvas aggiornato."
    assert result["saved_bpmn_xml"] == "<bpmn />"
    assert result["delegation_events"][0]["status"] == "completed"


def test_canvas_handoff_spends_the_same_turn_budget():
    """Il tetto del runtime vale sul turno, non per sottografo.

    Senza i contatori nell'input, il Canvas ripartiva da zero: passi, tool e
    scadenza tutti nuovi dopo che il processo li aveva gia' consumati.
    """
    captured = {}

    class FakeCanvasGraph:
        def invoke(self, state, config=None):
            captured["state"] = state
            return {
                "messages": [AIMessage(content="Canvas aggiornato.")],
                "canvas_loop_status": "completed",
                "agent_decision_steps": 7,
                "agent_tool_calls": 11,
                "agent_run_started_at": state["agent_run_started_at"],
                "agent_budget_exhausted": None,
            }

    node = build_canvas_delegation_node(FakeCanvasGraph())
    result = node(
        {
            "messages": [HumanMessage(content="disegna il processo")],
            "process_id": "proc-1",
            "bpmn_model_id": "bpmn-1",
            "delegation_payload": {"goal": "BUILD_CANVAS"},
            "agent_decision_steps": 5,
            "agent_tool_calls": 9,
            "agent_run_started_at": 123.0,
        },
        config={},
    )

    assert captured["state"]["agent_decision_steps"] == 5
    assert captured["state"]["agent_tool_calls"] == 9
    assert captured["state"]["agent_run_started_at"] == 123.0
    assert result["agent_decision_steps"] == 7
    assert result["agent_tool_calls"] == 11


def test_canvas_handoff_without_a_bpmn_model_reports_the_block():
    node = build_canvas_delegation_node(object())
    result = node({"messages": [], "process_id": "proc-1"}, config={})

    assert result["delegation_events"][0]["status"] == "blocked"
    assert "modello BPMN" in result["messages"][0].content
