"""Every BPMN 2.0 activity the plan can name (OMG BPMN 2.0, 10.3 and 10.6).

Call activity, transaction with its cancel boundary, ad-hoc sub-process, event
sub-process and compensation, on a travel booking.
"""

import pytest

from backend.agents.plan_element_removal import remove_plan_element
from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.bpmn._helpers import called_element_ref
from backend.bpmn.graph_mode import plan_is_a_graph
from backend.bpmn.omg_conformance import omg_xsd_issues
from backend.bpmn.plan_import import plan_from_bpmn
from backend.bpmn.soundness import analyze_control_flow
from backend.bpmn.validation import validate_bpmn_semantic_model
from backend.process_understanding import (
    ProcessActor,
    ProcessBoundaries,
    ProcessDecision,
    ProcessDecisionOutcome,
    ProcessEvent,
    ProcessExceptionPath,
    ProcessFlowEdge,
    ProcessPath,
    ProcessStep,
    ProcessUnderstanding,
)


def _booking(**overrides) -> ProcessUnderstanding:
    base = dict(
        title="Prenotazione viaggio",
        actors=[ProcessActor(id="agenzia", label="Agenzia", kind="team")],
        boundaries=ProcessBoundaries(start_event="Richiesta ricevuta", success_end="Viaggio confermato"),
        steps=[
            ProcessStep(id="prenota", label="Prenota volo e hotel", type="transaction", actor_ids=["agenzia"]),
            ProcessStep(id="paga", label="Incassa il pagamento", type="call_activity",
                        called_process="Processo incassi", actor_ids=["agenzia"]),
            ProcessStep(id="documenti", label="Raccogli i documenti", type="ad_hoc_subprocess", actor_ids=["agenzia"]),
            ProcessStep(id="conferma", label="Invia la conferma", type="send_task", actor_ids=["agenzia"]),
            ProcessStep(id="storno", label="Storna il pagamento", type="service_task",
                        compensates_step_id="paga", actor_ids=["agenzia"]),
            ProcessStep(id="reclamo", label="Gestisci il reclamo", type="event_subprocess",
                        event_trigger="message", interrupting=False, actor_ids=["agenzia"]),
        ],
        main_success_path=["prenota", "paga", "documenti", "conferma"],
        exceptions=[
            ProcessExceptionPath(id="annullo", label="Prenotazione annullata", kind="cancel",
                                 attached_to_step_id="prenota", handling="Avvisa il cliente"),
        ],
    )
    base.update(overrides)
    return ProcessUnderstanding(**base)


def _compile(process: ProcessUnderstanding):
    return build_bpmn_semantic_model(process_id="Viaggio", process_name=process.title, process=process)


def _node(model, name: str):
    return next(node for node in model.flowNodes if node.name == name)


def test_each_activity_takes_the_bpmn_type_the_plan_names():
    model = _compile(_booking())

    assert _node(model, "Prenota volo e hotel").type == "transaction"
    call = _node(model, "Incassa il pagamento")
    assert (call.type, call.calledElement) == ("callActivity", "Processo incassi")
    assert _node(model, "Raccogli i documenti").type == "adHocSubProcess"
    xml = semantic_model_to_bpmn_xml(model, include_di=False)
    assert '<bpmn:callActivity id="paga" name="Incassa il pagamento" calledElement="Process_Processo_incassi_44b88736">' in xml
    assert "<bpmn:transaction " in xml and "<bpmn:adHocSubProcess " in xml


@pytest.mark.parametrize(("called", "written"), [
    ("Processo incassi", "Process_Processo_incassi_44b88736"),
    ("Verifica qualità", "Process_Verifica_qualità_e79dc866"),
    ("3 - Pagamenti & incassi", "Process_3_-_Pagamenti_incassi_267837d5"),
    ("Vendite:Incassi", "Process_Vendite_Incassi_a2e3b340"),
    ("Process-1.a", "Process-1.a"),
    ("審査", "審査"),
])
def test_a_called_process_is_a_valid_reference_and_keeps_its_name(called, written):
    process = _simple_booking()
    next(step for step in process.steps if step.type == "call_activity").called_process = called

    model = _compile(process)
    xml = semantic_model_to_bpmn_xml(model, include_di=True)

    assert f'calledElement="{written}"' in xml
    assert omg_xsd_issues(xml) == []
    assert _called_by(plan_from_bpmn(xml)) == [called]


def _simple_booking(**overrides) -> ProcessUnderstanding:
    """Senza la compensazione, che ``plan_from_bpmn`` non sa rileggere."""
    return _booking(steps=[step for step in _booking().steps if step.id != "storno"], **overrides)


def _called_by(process: ProcessUnderstanding) -> list[str | None]:
    return [step.called_process for step in process.steps if step.type == "call_activity"]


def test_two_called_processes_never_share_a_reference():
    titles = ["審査", "支払", "Vendite:Incassi", "Acquisti:Incassi", "3 pagamenti", "Process 3 pagamenti", "A B", "A_B", "A & B", "A / B", "x" * 80 + "1", "x" * 80 + "2", "&", "/"]
    assert len({called_element_ref(title) for title in titles}) == len(titles)


def test_a_reference_changed_by_hand_wins_over_the_old_title():
    xml = semantic_model_to_bpmn_xml(_compile(_simple_booking()), include_di=True)

    assert _called_by(plan_from_bpmn(xml.replace(called_element_ref("Processo incassi"), "Process_7"))) == ["Process_7"]
    assert _called_by(plan_from_bpmn(xml.replace(called_element_ref("Processo incassi"), "ns:Process_7"))) == ["Process_7"]


def test_a_process_called_on_an_alternative_path_keeps_its_name():
    process = _simple_booking(
        decisions=[ProcessDecision(id="d", label="Pagamento anticipato?", outcome_details=[
            ProcessDecisionOutcome(id="si", label="Sì", target_path_id="anticipo"),
            ProcessDecisionOutcome(id="no", label="No", target_ref="documenti", is_default=True)])],
        alternative_paths=[ProcessPath(id="anticipo", label="Con anticipo", sequence=["paga"], rejoins_at="documenti")],
        flow_edges=[ProcessFlowEdge(id="e", source_id="prenota", target_id="d", label="")],
        main_success_path=["prenota", "documenti", "conferma"],
    )

    xml = semantic_model_to_bpmn_xml(_compile(process), include_di=True)

    assert _called_by(plan_from_bpmn(xml)) == ["Processo incassi"]


def test_an_event_sub_process_runs_on_its_trigger_outside_the_flow():
    model = _compile(_booking())

    sub = _node(model, "Gestisci il reclamo")
    assert sub.triggeredByEvent and sub.type == "subProcess"
    assert (sub.eventSubProcessStart.eventDefinition, sub.eventSubProcessStart.isInterrupting) == ("message", False)
    assert not [flow for flow in model.sequenceFlows if sub.id in {flow.sourceRef, flow.targetRef}]
    xml = semantic_model_to_bpmn_xml(model, include_di=False)
    assert 'triggeredByEvent="true"' in xml and 'isInterrupting="false"' in xml


def test_a_compensation_activity_is_reached_by_association_from_the_step_it_undoes():
    model = _compile(_booking())

    refund = _node(model, "Storna il pagamento")
    payment = _node(model, "Incassa il pagamento")
    boundary = next(node for node in model.flowNodes if node.eventDefinition == "compensation")
    assert refund.isForCompensation and boundary.attachedToRef == payment.id
    assert any(a.sourceRef == boundary.id and a.targetRef == refund.id and a.direction == "one" for a in model.associations)
    assert not [flow for flow in model.sequenceFlows if refund.id in {flow.sourceRef, flow.targetRef}]


def _refund_after_a_decision(*missing: str) -> ProcessUnderstanding:
    """«Se il cliente disdice si rimborsa, poi si chiude», con ogni passaggio sul flusso tranne quelli in ``missing``."""
    edges = [
        ("inizio", "prenota"), ("prenota", "paga"), ("paga", "disdice"), ("disdice", "storno"), ("disdice", "conferma"),
        ("storno", "fine"), ("conferma", "fine"),
    ]
    return _booking(
        steps=[step for step in _booking().steps if step.id in ("prenota", "paga", "conferma", "storno")],
        events=[ProcessEvent(id="inizio", label="Richiesta", type="start"), ProcessEvent(id="fine", label="Fine", type="end")],
        decisions=[ProcessDecision(id="disdice", label="Il cliente disdice?", outcome_details=[
            ProcessDecisionOutcome(id="si", label="Sì", target_ref="storno"),
            ProcessDecisionOutcome(id="no", label="No", target_ref="conferma"),
        ])],
        exceptions=[],
        flow_edges=[
            ProcessFlowEdge(
                id=f"{source}_{target}", source_id=source, target_id=target,
                label={("disdice", "storno"): "Sì", ("disdice", "conferma"): "No"}.get((source, target), "poi"),
            )
            for source, target in edges if not {source, target} & set(missing)
        ],
    )


def test_a_refund_the_flow_passes_through_is_a_step_like_the_others():
    model = _compile(_refund_after_a_decision())

    refund = _node(model, "Storna il pagamento")
    names = {node.id: node.name for node in model.flowNodes}
    assert not refund.isForCompensation
    assert [names[flow.sourceRef] for flow in model.sequenceFlows if flow.targetRef == refund.id] == ["Il cliente disdice?"]
    assert [names[flow.targetRef] for flow in model.sequenceFlows if flow.sourceRef == refund.id] == ["Fine"]
    assert not [node for node in model.flowNodes if node.eventDefinition == "compensation"]
    assert omg_xsd_issues(semantic_model_to_bpmn_xml(model)) == []


def test_a_refund_no_flow_passes_through_stays_a_compensation():
    model = _compile(_refund_after_a_decision("storno"))
    assert _node(model, "Storna il pagamento").isForCompensation


def test_removing_the_undone_step_keeps_the_rest_of_the_drawing():
    beside = remove_plan_element(_refund_after_a_decision("storno"), kind="step", element_id="paga")
    model = _compile(beside)
    assert plan_is_a_graph(beside)
    assert {node.name for node in model.flowNodes if node.name} == {
        "Richiesta", "Prenota volo e hotel", "Invia la conferma", "Il cliente disdice?", "Fine",
    }
    assert any("Storna il pagamento" in warning for warning in model.model_warnings)

    on_the_way = remove_plan_element(_refund_after_a_decision(), kind="step", element_id="paga")
    assert not any(step.compensates_step_id for step in on_the_way.steps)
    assert not _node(_compile(on_the_way), "Storna il pagamento").isForCompensation


def test_a_cancel_boundary_sits_only_on_a_transaction():
    on_transaction = _compile(_booking())
    elsewhere = _compile(_booking(exceptions=[
        ProcessExceptionPath(id="annullo", label="Pagamento annullato", kind="cancel",
                             attached_to_step_id="paga", handling="Avvisa il cliente"),
    ]))

    cancel = next(node for node in on_transaction.flowNodes if node.eventDefinition == "cancel")
    assert _node(on_transaction, "Prenota volo e hotel").id == cancel.attachedToRef
    assert not any(node.eventDefinition == "cancel" for node in elsewhere.flowNodes)
    assert any("annullamento vale solo su una transazione" in warning for warning in elsewhere.model_warnings)


def test_the_booking_is_sound_and_laid_out():
    model = _compile(_booking())

    structural = [issue for issue in validate_bpmn_semantic_model(model) if not issue.startswith("Soundness:")]
    assert structural == []
    assert not analyze_control_flow(model).errors
    xml = semantic_model_to_bpmn_xml(model)
    for element_id in ("prenota", "paga", "documenti", "storno", "reclamo"):
        assert f'bpmnElement="{element_id}"' in xml
