"""Le frecce che scavalcano una riga: ognuna alla sua altezza, con l'etichetta sulla propria linea."""

from collections import Counter
from xml.etree import ElementTree as ET

import pytest

from backend.bpmn.canvas_layout import apply_enterprise_layout, lint_visual_model
from backend.bpmn.canvas_layout.policy import BPMNDI, DC, DI
from backend.eventlog.discovery import discover
from backend.eventlog.drawing import draw
from tests.bpmn.test_canvas_layout_policy import semantic

NODES = [("s", "startEvent", ""), ("x1", "exclusiveGateway", ""), ("x2", "exclusiveGateway", ""), ("a", "task", "Passo"),
         ("j2", "exclusiveGateway", ""), ("j1", "exclusiveGateway", ""), ("e", "endEvent", "")]
STRAIGHT = [("s", "x1"), ("x1", "x2"), ("x2", "a"), ("a", "j2"), ("j2", "j1"), ("j1", "e")]
LANE = [("role", "Acquisti", [node_id for node_id, _, _ in NODES])]


def _arches(xml: str, names: dict[str, str]) -> dict[str, tuple[float, float, float]]:
    """Nome dell'etichetta -> altezza della linea, cima e fondo dell'etichetta."""
    found = {}
    for edge in ET.fromstring(xml).iter(f"{{{BPMNDI}}}BPMNEdge"):
        if edge.attrib["bpmnElement"] in names:
            label = edge.find(f"{{{BPMNDI}}}BPMNLabel/{{{DC}}}Bounds")
            assert label is not None
            line = min(float(point.attrib["y"]) for point in edge.iter(f"{{{DI}}}waypoint"))
            top = float(label.attrib["y"])
            found[names[edge.attrib["bpmnElement"]]] = (line, top, top + float(label.attrib["height"]))
    return found


@pytest.mark.parametrize("inner", [("x2", "j2"), ("j2", "x2")], ids=["salto", "ritorno"])
@pytest.mark.parametrize("lanes", [(), LANE], ids=["senza corsie", "con corsie"])
def test_nested_arches_keep_their_label_on_their_own_line(inner, lanes) -> None:
    flows = [*STRAIGHT, ("x1", "j1"), inner]
    xml = semantic(NODES, flows, lanes)
    root = ET.fromstring(xml)
    names = {}
    for flow in root.iter("{http://www.omg.org/spec/BPMN/20100524/MODEL}sequenceFlow"):
        ends = (flow.attrib["sourceRef"], flow.attrib["targetRef"])
        if ends in (inner, ("x1", "j1")):
            names[flow.attrib["id"]] = "interna" if ends == inner else "esterna"
            flow.set("name", "20%" if ends == inner else "80%")
    laid_out = apply_enterprise_layout(ET.tostring(root, encoding="unicode"))
    arches = _arches(laid_out, names)
    (inner_line, inner_top, inner_bottom), (outer_line, _, outer_bottom) = arches["interna"], arches["esterna"]
    # Dall'alto: etichetta esterna, linea esterna, etichetta interna, linea interna.
    assert outer_bottom < outer_line < inner_top < inner_bottom < inner_line
    assert outer_line - outer_bottom <= 8 and inner_line - inner_bottom <= 8
    report = lint_visual_model(ET.fromstring(laid_out))
    assert report["valid"] and report["metrics"]["edge_crossings"] == 0


def test_a_step_drawn_from_data_has_the_size_of_any_other() -> None:
    drawing = draw(discover(Counter({("Ordina", "Approva la richiesta di acquisto del reparto", "Paga"): 3})), name="Prova")
    sizes = set()
    for shape in ET.fromstring(drawing.xml).iter(f"{{{BPMNDI}}}BPMNShape"):
        bounds = shape.find(f"{{{DC}}}Bounds")
        if shape.attrib["bpmnElement"] in drawing.elements.values() and bounds is not None:
            sizes.add((bounds.attrib["width"], bounds.attrib["height"]))
    assert sizes == {("160", "88")}
