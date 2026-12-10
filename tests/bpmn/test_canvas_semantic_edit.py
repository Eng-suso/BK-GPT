"""The canvas agent changes any BPMN construct through one generic edit list."""

from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from backend.bpmn.edit_integrity import assert_local_edit_integrity
from backend.bpmn.omg_conformance import omg_xsd_issues
from backend.workspace_services.bpmn_canvas_edit import add_bpmn_element
from backend.workspace_services.bpmn_semantic_edit import edit_bpmn_semantics

BPMN = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
DI = "{http://www.omg.org/spec/BPMN/20100524/DI}"
XML = (Path(__file__).resolve().parents[1] / "fixtures/omg_valid_minimal.bpmn").read_text(
    encoding="utf-8"
)


def _root(xml: str) -> ET.Element:
    return ET.fromstring(xml)


def _shapes(xml: str) -> set[str]:
    return {s.get("bpmnElement") for s in _root(xml).iter(f"{DI}BPMNShape")}


def test_a_partner_pool_that_exchanges_messages_with_the_process():
    after, change = edit_bpmn_semantics(XML, [
        {"op": "add", "type": "participant", "id": "Pool_Barilla", "name": "Barilla",
         "attributes": {"processRef": "Process_Valid"}},
        {"op": "add", "type": "participant", "id": "Pool_UnipolSai", "name": "UnipolSai"},
        {"op": "add", "type": "messageFlow", "name": "Richiesta di copertura",
         "attributes": {"sourceRef": "Review", "targetRef": "Pool_UnipolSai"}},
    ])

    assert omg_xsd_issues(after) == []
    pools = {p.get("name"): p for p in _root(after).iter(f"{BPMN}participant")}
    assert pools["Barilla"].get("processRef") == "Process_Valid"
    assert pools["UnipolSai"].get("processRef") is None
    [message] = _root(after).iter(f"{BPMN}messageFlow")
    assert (message.get("sourceRef"), message.get("targetRef")) == ("Review", "Pool_UnipolSai")
    assert {"Pool_Barilla", "Pool_UnipolSai", "Start", "Review", "End"} <= _shapes(after)
    assert [e["op"] for e in change["edits"]] == ["add", "add", "add"]


def test_constructs_no_dedicated_operation_knew():
    after, _ = edit_bpmn_semantics(XML, [
        {"op": "add", "type": "subProcess", "id": "Sub_Check", "name": "Controllo ordine"},
        {"op": "move", "id": "Review", "parent": "Sub_Check"},
        {"op": "update", "id": "Flow_1", "attributes": {"targetRef": "Sub_Check"}},
        {"op": "update", "id": "Flow_2", "attributes": {"sourceRef": "Sub_Check"}},
        {"op": "add", "type": "boundaryEvent", "id": "Timer_Late", "name": "Oltre 2 giorni",
         "attributes": {"attachedToRef": "Sub_Check", "cancelActivity": "false"}},
        {"op": "add", "type": "timerEventDefinition", "parent": "Timer_Late"},
        {"op": "add", "type": "dataStoreReference", "name": "Anagrafica fornitori"},
        {"op": "update", "id": "Review", "name": "Verifica richiesta",
         "documentation": "Il buyer verifica importo e fornitore."},
    ])
    assert omg_xsd_issues(after) == []
    root = _root(after)
    sub = next(e for e in root.iter(f"{BPMN}subProcess"))
    assert sub.find(f"{BPMN}task").get("name") == "Verifica richiesta"
    assert next(root.iter(f"{BPMN}boundaryEvent")).find(f"{BPMN}timerEventDefinition") is not None


def test_a_flow_left_across_a_boundary_is_refused():
    with pytest.raises(ValueError, match="Flow_1"):
        edit_bpmn_semantics(XML, [
            {"op": "add", "type": "subProcess", "id": "Sub_Check"},
            {"op": "move", "id": "Review", "parent": "Sub_Check"},
        ])


def test_a_step_changes_role_and_a_removal_takes_its_flows():
    with_lanes, _ = add_bpmn_element(XML, "lane", "Buyer")
    after, change = edit_bpmn_semantics(with_lanes, [
        {"op": "add", "type": "lane", "id": "Lane_Finance", "name": "Finanza"},
        {"op": "set_lane", "id": "Review", "lane": "Lane_Finance"},
    ])
    assert omg_xsd_issues(after) == []
    refs = {r.text for lane in _root(after).iter(f"{BPMN}lane") if lane.get("id") == "Lane_Finance"
            for r in lane.iter(f"{BPMN}flowNodeRef")}
    assert refs == {"Review"}
    assert sum(1 for r in _root(after).iter(f"{BPMN}flowNodeRef") if r.text == "Review") == 1

    removed, change = edit_bpmn_semantics(after, [{"op": "remove", "id": "Review"}])
    assert omg_xsd_issues(removed) == []
    assert {"Flow_1", "Flow_2"} <= set(change["edits"][0]["also_removed"])
    assert "Review" not in _shapes(removed)


def test_layout_never_changes_what_the_edit_declared():
    edited, _ = edit_bpmn_semantics(XML, [
        {"op": "add", "type": "participant", "name": "UnipolSai"},
    ])
    assert_local_edit_integrity(before_xml=edited, after_xml=edited, operation="layout")


@pytest.mark.parametrize(("edits", "message"), [
    ([{"op": "update", "id": "Review", "attributes": {"id": "X"}}], "non modificabile"),
    ([{"op": "add", "type": "messageFlow", "attributes": {"sourceRef": "Nope", "targetRef": "End"}}],
     "non esiste"),
    ([{"op": "move", "id": "Process_Valid", "parent": "Review"}], "Modifica 1"),
    ([{"op": "explode"}], "operazione sconosciuta"),
    ([{"op": "add", "type": "definitions"}], "non ammesso"),
    ([], "Nessuna modifica"),
])
def test_an_edit_that_cannot_be_applied_is_refused_whole(edits, message):
    with pytest.raises(ValueError, match=message):
        edit_bpmn_semantics(XML, edits)


def _two_pools() -> str:
    xml, _ = edit_bpmn_semantics(XML, [
        {"op": "add", "type": "participant", "id": "Pool_Barilla", "name": "Barilla",
         "attributes": {"processRef": "Process_Valid"}},
        {"op": "add", "type": "participant", "id": "Pool_UnipolSai", "name": "UnipolSai"},
    ])
    return xml


def test_connecting_two_pools_draws_a_message_not_a_sequence_flow():
    from backend.workspace_services.bpmn_canvas_edit import connect_bpmn_elements

    before = _two_pools()
    after, change = connect_bpmn_elements(before, "Review", "Pool_UnipolSai", name="Polizza")
    assert change["type"] == "messageFlow"
    assert omg_xsd_issues(after) == []
    assert_local_edit_integrity(before_xml=before, after_xml=after,
                                operation="connect_elements", change=change)
    _, inside = connect_bpmn_elements(before, "Start", "End")
    assert "type" not in inside


def test_a_pool_is_listed_and_renamed_like_any_element():
    from backend.workspace_services.bpmn_canvas_edit import list_bpmn_elements, update_bpmn_element

    xml = _two_pools()
    assert any(e["id"] == "Pool_UnipolSai" and e["type"] == "participant"
               for e in list_bpmn_elements(xml))
    renamed, _ = update_bpmn_element(xml, "Pool_UnipolSai", name="Unipol Assicurazioni")
    assert any(p.get("name") == "Unipol Assicurazioni" for p in _root(renamed).iter(f"{BPMN}participant"))


def test_the_canvas_tool_saves_an_edit_model_change(monkeypatch):
    from backend.toolsets import bpmn as canvas_tools

    saved = {}

    def update_bpmn_model(model_id, xml, **kwargs):
        saved.update(model_id=model_id, xml=xml, **kwargs)
        return {"xml": xml}

    monkeypatch.setattr(canvas_tools, "_state_or_saved_canvas_xml", lambda *_args: (XML, "saved"))
    monkeypatch.setattr(canvas_tools.workspace_database, "update_bpmn_model", update_bpmn_model)

    canvas_tools.manage_canvas_bpmn_model.func(
        bpmn_model_id="model-1", operation="edit_model", state={}, tool_call_id="call-1",
        edits=[{"op": "add", "type": "participant", "name": "UnipolSai"}],
    )
    assert saved["source"] == "canvas_facade_edit"
    assert any(p.get("name") == "UnipolSai" for p in _root(saved["xml"]).iter(f"{BPMN}participant"))


def test_removing_a_pool_takes_its_messages_and_other_elements_go_generically():
    from backend.workspace_services.bpmn_canvas_edit import connect_bpmn_elements

    with_message, _ = connect_bpmn_elements(_two_pools(), "Review", "Pool_UnipolSai")
    after, change = edit_bpmn_semantics(with_message, [{"op": "remove", "id": "Pool_UnipolSai"}])
    assert omg_xsd_issues(after) == []
    assert not list(_root(after).iter(f"{BPMN}messageFlow"))
    assert "Pool_UnipolSai" not in _shapes(after)

    timer, _ = edit_bpmn_semantics(XML, [
        {"op": "add", "type": "boundaryEvent", "id": "Late", "attributes": {"attachedToRef": "Review"}},
        {"op": "add", "type": "timerEventDefinition", "id": "Late_Timer", "parent": "Late"},
    ])
    plain, _ = edit_bpmn_semantics(timer, [{"op": "remove", "id": "Late_Timer"}])
    assert next(_root(plain).iter(f"{BPMN}boundaryEvent")).find(f"{BPMN}timerEventDefinition") is None
