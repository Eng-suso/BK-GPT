"""Product geometry comes from semantics, never agent DI or XML child order."""
import xml.etree.ElementTree as ET
from itertools import pairwise

import pytest

from backend.bpmn.canvas_layout import apply_enterprise_layout, lint_visual_model
from backend.bpmn.canvas_layout.policy import BPMN, BPMNDI, DC, DI

NS = {"b": BPMN, "bd": BPMNDI, "dc": DC, "di": DI}


def semantic(nodes, flows, lanes=()):
    lane_set = '<b:laneSet id="roles">' + "".join(f'<b:lane id="{id}" name="{name}">' + "".join(f'<b:flowNodeRef>{node}</b:flowNodeRef>' for node in members) + '</b:lane>' for id, name, members in lanes) + '</b:laneSet>' if lanes else ""
    return f'<b:definitions xmlns:b="{BPMN}" id="def"><b:process id="process" name="Acquisti indiretti">{lane_set}' + "".join(f'<b:{type} id="{id}" name="{name}"/>' for id, type, name in nodes) + "".join(f'<b:sequenceFlow id="f{i}" sourceRef="{source}" targetRef="{target}"/>' for i, (source, target) in enumerate(flows)) + '</b:process></b:definitions>'


def shapes(xml):
    root = ET.fromstring(xml)
    return {s.get("bpmnElement"): {key: float(s.find("dc:Bounds", NS).get(key)) for key in ("x", "y", "width", "height")} for s in root.findall(".//bd:BPMNShape", NS)}


LINEAR = [("start", "startEvent", ""), ("verify", "userTask", "Verificare dati"), ("record", "userTask", "Registrare esito"), ("end", "endEvent", "")]
LINEAR_FLOWS = [("start", "verify"), ("verify", "record"), ("record", "end")]


def test_roles_are_lanes_inside_the_named_process_boundary_and_compact_width():
    xml = apply_enterprise_layout(semantic(LINEAR, LINEAR_FLOWS, [("buying", "Acquisti", ["verify", "record"])]))
    root, positioned = ET.fromstring(xml), shapes(xml)
    pool = root.find(".//b:participant", NS)
    assert pool.get("name") == "Acquisti indiretti"
    assert pool.get("processRef") == "process"
    assert root.find(".//b:lane", NS).get("name") == "Acquisti"
    assert len(root.findall(".//b:participant", NS)) == 1
    assert positioned[pool.get("id")]["width"] < 1000
    assert positioned["buying"]["height"] < 300
    assert [positioned[id]["x"] for id, _, _ in LINEAR] == sorted(positioned[id]["x"] for id, _, _ in LINEAR)


def test_geometry_is_idempotent_and_discards_arbitrary_agent_di():
    xml = semantic(LINEAR, LINEAR_FLOWS)
    expected = apply_enterprise_layout(xml)
    injected = xml.replace('</b:definitions>', f'<bd:BPMNDiagram xmlns:bd="{BPMNDI}" xmlns:dc="{DC}" id="fake"><bd:BPMNPlane id="fakeplane" bpmnElement="process"><bd:BPMNShape id="fake_shape" bpmnElement="verify"><dc:Bounds x="-9999" y="7000" width="100000" height="2"/></bd:BPMNShape></bd:BPMNPlane></bd:BPMNDiagram></b:definitions>')
    assert apply_enterprise_layout(injected) == expected
    assert apply_enterprise_layout(expected) == expected


def test_xml_order_does_not_choose_visual_order():
    expected = shapes(apply_enterprise_layout(semantic(LINEAR, LINEAR_FLOWS)))
    actual = shapes(apply_enterprise_layout(semantic(list(reversed(LINEAR)), LINEAR_FLOWS)))
    assert actual == expected


def test_handoffs_change_lane_without_restarting_x_or_inventing_owners():
    lanes = [("finance", "Amministrazione", ["record"]), ("buying", "Acquisti", ["verify"])]
    xml = apply_enterprise_layout(semantic(LINEAR, LINEAR_FLOWS, lanes))
    positioned = shapes(xml)
    assert positioned["buying"]["y"] < positioned["finance"]["y"]
    assert positioned["record"]["x"] > positioned["verify"]["x"]
    root = ET.fromstring(xml)
    assert {lane.get("id"): [ref.text for ref in lane.findall("b:flowNodeRef", NS)] for lane in root.findall(".//b:lane", NS)} == {id: members for id, _, members in lanes}


def test_split_branches_share_rank_and_the_main_one_stays_on_the_split_line():
    nodes = [("s", "startEvent", ""), ("split", "parallelGateway", ""), ("a", "userTask", "Controllare"), ("b", "userTask", "Confrontare"), ("join", "parallelGateway", ""), ("e", "endEvent", "")]
    flows = [("s", "split"), ("split", "a"), ("split", "b"), ("a", "join"), ("b", "join"), ("join", "e")]
    xml = apply_enterprise_layout(semantic(nodes, flows, [("role", "Acquisti", [id for id, _, _ in nodes])]))
    positioned = shapes(xml)
    assert positioned["a"]["x"] == positioned["b"]["x"]
    center = lambda id: positioned[id]["y"] + positioned[id]["height"] / 2
    assert center("s") == center("split") == center("a") == center("join") == center("e")
    assert center("b") > center("a")
    assert positioned["join"]["x"] > positioned["a"]["x"]
    assert lint_visual_model(ET.fromstring(xml))["valid"]


def test_feedback_uses_orthogonal_routes_without_crossing_tasks():
    flows = LINEAR_FLOWS + [("record", "verify")]
    xml = apply_enterprise_layout(semantic(LINEAR, flows))
    root = ET.fromstring(xml)
    report = lint_visual_model(root)
    assert report["valid"], report
    assert len(root.findall(".//bd:BPMNEdge", NS)) == 4
    for edge in root.findall(".//bd:BPMNEdge", NS):
        points = [(float(e.get("x")), float(e.get("y"))) for e in edge.findall("di:waypoint", NS)]
        assert all(a[0] == b[0] or a[1] == b[1] for a, b in pairwise(points))


@pytest.mark.parametrize("mutation", ["duplicate_id", "foreign_flow", "unknown_owner", "two_owners"])
def test_invalid_semantics_are_rejected_before_di_generation(mutation):
    xml = semantic(LINEAR, LINEAR_FLOWS, [("role", "Acquisti", ["verify"])] )
    if mutation == "duplicate_id":
        xml = xml.replace('id="record"', 'id="verify"')
    elif mutation == "foreign_flow":
        xml = xml.replace('targetRef="record"', 'targetRef="unknown"')
    elif mutation == "unknown_owner":
        xml = xml.replace('<b:flowNodeRef>verify</b:flowNodeRef>', '<b:flowNodeRef>unknown</b:flowNodeRef>')
    else:
        xml = xml.replace('</b:laneSet>', '<b:lane id="other" name="Operations"><b:flowNodeRef>verify</b:flowNodeRef></b:lane></b:laneSet>')
    with pytest.raises(ValueError):
        apply_enterprise_layout(xml)


def test_product_three_lane_artifact_matches_the_policy_and_contains_visible_branch_labels():
    from pathlib import Path
    xml = apply_enterprise_layout(Path("tests/fixtures/purchase_layout.bpmn").read_text())
    assert xml == Path("e2e/fixtures/canvas-layout/purchase.bpmn").read_text()
    root = ET.fromstring(xml)
    assert len(root.findall(".//b:lane", NS)) == 3
    for flow_id in ("F4", "F5"):
        label = root.find(f".//bd:BPMNEdge[@bpmnElement='{flow_id}']/bd:BPMNLabel/dc:Bounds", NS)
        assert label is not None
        y, bottom = float(label.get("y")), float(label.get("y")) + float(label.get("height"))
        lanes = [shapes(xml)[id] for id in ("Technical", "Purchasing", "Maintenance")]
        assert any(lane["y"] + 4 <= y and bottom <= lane["y"] + lane["height"] - 4 for lane in lanes)
    assert lint_visual_model(root)["valid"]


def test_normalizer_preserves_event_declarations_conditions_and_provenance_in_schema_order():
    xml = semantic(LINEAR, LINEAR_FLOWS).replace('<b:startEvent id="start" name=""/>', '<b:startEvent id="start"><b:documentation>Evidence A</b:documentation><b:timerEventDefinition><b:timeDuration>PT1H</b:timeDuration></b:timerEventDefinition></b:startEvent>')
    root = ET.fromstring(apply_enterprise_layout(xml))
    event = root.find(".//b:startEvent", NS)
    assert [e.tag.rsplit("}", 1)[-1] for e in event] == ["documentation", "outgoing", "timerEventDefinition"]
    assert event.findtext("b:timerEventDefinition/b:timeDuration", namespaces=NS) == "PT1H"
    assert event.findtext("b:documentation", namespaces=NS) == "Evidence A"


def test_qname_only_namespace_aliases_survive_di_regeneration():
    xml = semantic(LINEAR, LINEAR_FLOWS).replace('id="def"', 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" id="def"')
    xml = xml.replace('<b:process', '<b:itemDefinition id="item" structureRef="xsd:string"/><b:process', 1)
    xml = xml.replace('targetRef="record"/>', 'targetRef="record"><b:conditionExpression xsi:type="b:tFormalExpression">ready</b:conditionExpression></b:sequenceFlow>')
    laid_out = apply_enterprise_layout(xml)
    assert 'xmlns:xsd="http://www.w3.org/2001/XMLSchema"' in laid_out
    assert f'xmlns:b="{BPMN}"' in laid_out
    assert 'xsi:type="b:tFormalExpression"' in laid_out
    assert apply_enterprise_layout(laid_out) == laid_out


def test_multiple_participants_cannot_claim_the_same_process():
    xml = semantic(LINEAR, LINEAR_FLOWS).replace('</b:definitions>', '<b:collaboration id="collab"><b:participant id="one" processRef="process"/><b:participant id="two" processRef="process"/></b:collaboration></b:definitions>')
    with pytest.raises(ValueError, match="participant"):
        apply_enterprise_layout(xml)


def test_collapsed_subprocess_keeps_its_work_in_a_diagram_of_its_own():
    xml = semantic(LINEAR, LINEAR_FLOWS).replace('<b:userTask id="verify" name="Verificare dati"/>', '<b:subProcess id="verify" name="Verificare dati"><b:startEvent id="innerStart"/><b:userTask id="innerCheck"/><b:endEvent id="innerEnd"/><b:sequenceFlow id="inner1" sourceRef="innerStart" targetRef="innerCheck"/><b:sequenceFlow id="inner2" sourceRef="innerCheck" targetRef="innerEnd"/></b:subProcess>')
    laid_out = apply_enterprise_layout(xml)
    root = ET.fromstring(laid_out)
    assert root.find(".//b:sequenceFlow[@id='inner2']", NS).get("targetRef") == "innerEnd"
    assert root.find(".//bd:BPMNShape[@bpmnElement='verify']", NS).get("isExpanded") == "false"
    process, inside = root.findall(".//bd:BPMNPlane", NS)
    assert process.find("bd:BPMNShape[@bpmnElement='innerCheck']", NS) is None
    assert process.find("bd:BPMNEdge[@bpmnElement='inner1']", NS) is None
    assert inside.get("bpmnElement") == "verify"
    assert {shape.get("bpmnElement") for shape in inside.findall("bd:BPMNShape", NS)} == {"innerStart", "innerCheck", "innerEnd"}
    from backend.workspace_services.bpmn_canvas_edit import validate_bpmn_layout
    report = validate_bpmn_layout(laid_out)
    assert report["valid"], report
    assert apply_enterprise_layout(laid_out) == laid_out
    with pytest.raises(ValueError, match="inner2"):
        apply_enterprise_layout(xml.replace('targetRef="innerEnd"', 'targetRef="missing"'))


@pytest.mark.parametrize("kind", ["association", "messageFlow"])
def test_non_sequence_connectors_cannot_disappear_when_their_endpoint_is_invalid(kind):
    xml = semantic(LINEAR, LINEAR_FLOWS).replace('</b:process>', f'<b:{kind} id="dangling" sourceRef="verify" targetRef="missing"/></b:process>')
    with pytest.raises(ValueError, match="dangling"):
        apply_enterprise_layout(xml)


def test_visual_lint_requires_document_and_participant_connections_not_only_sequence_flows():
    from pathlib import Path
    root = ET.fromstring(Path("e2e/fixtures/canvas-layout/purchase.bpmn").read_text())
    plane = root.find(".//bd:BPMNPlane", NS)
    for ref in ("Request_Data", "Supplier_Message"):
        edge = plane.find(f"bd:BPMNEdge[@bpmnElement='{ref}']", NS)
        plane.remove(edge)
    report = lint_visual_model(root)
    assert not report["valid"]
    assert any("Request_Data" in issue for issue in report["issues"])
    assert any("Supplier_Message" in issue for issue in report["issues"])


def test_lane_separator_text_blocks_agent_geometry_and_only_warns_for_manual_geometry():
    from pathlib import Path
    root = ET.fromstring(Path("e2e/fixtures/canvas-layout/purchase.bpmn").read_text())
    boundary = root.find(".//bd:BPMNShape[@bpmnElement='Purchasing']/dc:Bounds", NS)
    label = root.find(".//bd:BPMNEdge[@bpmnElement='F5']/bd:BPMNLabel/dc:Bounds", NS)
    label.set("y", str(float(boundary.get("y")) - 20))
    report = lint_visual_model(root)
    assert not report["valid"]
    assert any("F5 sul separatore" in issue for issue in report["issues"])
    assert any("F5 sul separatore" in issue for issue in lint_visual_model(root, manual=True)["warnings"])


def test_a_boundary_label_on_a_host_with_a_branch_below_stays_clear_of_the_branch():
    # Seen on live golden runs: an exception on "send the request" and an
    # urgent branch drawn on the row right below it. The label hung onto the
    # urgent task and the whole diagram was refused.
    nodes = [("s", "startEvent", ""), ("split", "exclusiveGateway", "Urgente?"), ("a", "userTask", "Inviare richiesta"),
             ("b", "userTask", "Ordinare urgentemente"), ("join", "exclusiveGateway", ""), ("e", "endEvent", ""),
             ("h", "userTask", "Completare richiesta"), ("e2", "endEvent", "Richiesta chiusa")]
    flows = [("s", "split"), ("split", "a"), ("split", "b"), ("a", "join"), ("b", "join"), ("join", "e"), ("x", "h"), ("h", "e2")]
    boundary = '<b:boundaryEvent id="x" name="Richiesta incompleta" attachedToRef="a"/>'
    xml = semantic(nodes, flows, [("role", "Acquisti", [id for id, _, _ in nodes] + ["x"])]).replace("</b:process>", boundary + "</b:process>")

    laid_out = apply_enterprise_layout(xml)

    root = ET.fromstring(laid_out)
    label = root.find(".//bd:BPMNShape[@bpmnElement='x']/bd:BPMNLabel/dc:Bounds", NS)
    label_bottom = float(label.get("y")) + float(label.get("height"))
    assert shapes(laid_out)["b"]["y"] > label_bottom
    assert lint_visual_model(root)["valid"]
