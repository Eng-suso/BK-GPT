"""Un elemento generato ha la stessa misura di quello trascinato a mano dalla barra del canvas."""

import re
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from backend.bpmn.canvas_layout import apply_enterprise_layout
from backend.bpmn.canvas_layout.policy import BPMNDI, DC

CANVAS = Path(__file__).parents[2] / "frontend/src/features/process/canvas-engine/DeliRCanvas.ts"
ELEMENTS = {
    "task": "Passo", "userTask": "Passo", "exclusiveGateway": "Scelta", "parallelGateway": "Parallelo",
    "dataObjectReference": "Documento", "dataStoreReference": "Archivio",
}


def _dropped_by_hand(kind: str) -> tuple[float, float]:
    """La misura che il canvas da' al tipo: la prima regola che gli corrisponde, o l'ultima."""
    source = next(line for line in CANVAS.read_text(encoding="utf-8").splitlines() if line.startswith("function size("))
    rules = re.findall(r"/([^/]+)/\.test\(type\) \? \{ width: (\d+), height: (\d+) \}", source)
    width, height = re.findall(r"\{ width: (\d+), height: (\d+) \}", source)[-1]
    for pattern, rule_width, rule_height in rules:
        if re.search(pattern, "bpmn:" + kind[0].upper() + kind[1:]):
            return float(rule_width), float(rule_height)
    return float(width), float(height)


@pytest.fixture(scope="module")
def generated() -> dict[str, tuple[float, float]]:
    nodes = "".join(
        f'<bpmn:{kind} id="{kind}" name="{name}"/>' for kind, name in ELEMENTS.items() if not kind.startswith("data")
    )
    chain = ["startEvent", *(kind for kind in ELEMENTS if not kind.startswith("data")), "endEvent"]
    flows = "".join(f'<bpmn:sequenceFlow id="f{i}" sourceRef="{a}" targetRef="{b}"/>'
                    for i, (a, b) in enumerate(zip(chain, chain[1:], strict=False)))
    long_name = "Verifica la corrispondenza fra ordine, bolla e fattura del fornitore"
    xml = (
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="D" targetNamespace="x">'
        f'<bpmn:process id="P"><bpmn:startEvent id="startEvent"/>{nodes}<bpmn:endEvent id="endEvent"/>{flows}'
        '<bpmn:dataObjectReference id="dataObjectReference" name="Documento"/>'
        '<bpmn:dataStoreReference id="dataStoreReference" name="Archivio"/><bpmn:textAnnotation id="textAnnotation"/>'
        '<bpmn:association id="a1" sourceRef="task" targetRef="dataObjectReference"/>'
        '<bpmn:association id="a2" sourceRef="userTask" targetRef="dataStoreReference"/>'
        '<bpmn:association id="a3" sourceRef="task" targetRef="textAnnotation"/>'
        "</bpmn:process></bpmn:definitions>"
    ).replace('id="userTask" name="Passo"', f'id="userTask" name="{long_name}"')
    root = ET.fromstring(apply_enterprise_layout(xml))
    sizes = {}
    for shape in root.iter(f"{{{BPMNDI}}}BPMNShape"):
        bounds = shape.find(f"{{{DC}}}Bounds")
        assert bounds is not None
        sizes[shape.attrib["bpmnElement"]] = (float(bounds.attrib["width"]), float(bounds.attrib["height"]))
    return sizes


@pytest.mark.parametrize("kind", ["startEvent", *ELEMENTS, "endEvent", "textAnnotation"])
def test_a_generated_element_is_as_big_as_one_dropped_by_hand(kind: str, generated) -> None:
    assert generated[kind] == _dropped_by_hand(kind)
