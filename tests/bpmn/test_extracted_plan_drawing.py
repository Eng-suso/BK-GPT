"""I piani che il prodotto ha estratto dalle interviste si disegnano leggibili.

I piani di `tests/fixtures/extracted_plans` sono usciti da modelli veri
(gpt-5.6-terra, gemini flash lite) sulle interviste del golden set: piu'
rumorosi del piano ideale, come quelli che un consulente si trova davanti. Il
disegno deve reggerli:

- un evento di fine ha almeno un flusso in entrata (BPMN 2.0);
- ogni documento disegnato e' collegato a un'attivita';
- dove ci sono corsie, nel processo o in una sua fase, ogni elemento sta in una corsia;
- i documenti non sono piu' dei passi: il disegno mostra il lavoro;
- "Centra" lo mostra almeno al 20% su uno schermo di 1600x860.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.process_understanding import ProcessUnderstanding

BPMN = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
DC = "{http://www.omg.org/spec/DD/20100524/DC}"
PLANS = sorted((Path(__file__).resolve().parents[1] / "fixtures" / "extracted_plans").glob("*.plan.json"))
FLOW_NODE_SUFFIXES = ("Task", "task", "Event", "Gateway", "subProcess", "callActivity")
MIN_FIT_SCALE = 0.2


def _drawing(path: Path) -> ET.Element:
    data = json.loads(path.read_text(encoding="utf-8"))
    plan = ProcessUnderstanding.model_validate(data.get("plan", data))
    model = build_bpmn_semantic_model(process_id="P", process_name=path.stem, process=plan)
    return ET.fromstring(semantic_model_to_bpmn_xml(model))


def _kind(element: ET.Element) -> str:
    return element.tag.split("}")[1]


@pytest.mark.parametrize("path", PLANS, ids=lambda path: path.stem)
def test_an_extracted_plan_draws_readable(path: Path) -> None:
    root = _drawing(path)
    flows = [(flow.get("sourceRef"), flow.get("targetRef")) for flow in root.iter(f"{BPMN}sequenceFlow")]
    reached = {target for _, target in flows}
    # Un processo grande e' diviso in fasi: ogni livello ha i suoi elementi e le sue corsie.
    for scope in (e for e in root.iter() if _kind(e) in {"process", "subProcess"}):
        nodes = [e for e in scope if e.get("id") and _kind(e).endswith(FLOW_NODE_SUFFIXES) and _kind(e) != "boundaryEvent"]
        ends = [e for e in nodes if _kind(e) == "endEvent"]
        assert all(end.get("id") in reached for end in ends), "un evento di fine senza flussi in entrata"
        lanes = [lane for lane_set in scope.findall(f"{BPMN}laneSet") for lane in lane_set.iter(f"{BPMN}lane")]
        if lanes:
            in_lanes = {ref.text for lane in lanes for ref in lane.findall(f"{BPMN}flowNodeRef")}
            outside = [e.get("name") or e.get("id") for e in nodes if e.get("id") not in in_lanes]
            assert not outside, f"elementi fuori da ogni corsia: {outside}"

    linked = {end for association in root.iter(f"{BPMN}association")
              for end in (association.get("sourceRef"), association.get("targetRef"))}
    documents = [e for e in root.iter() if _kind(e) in {"dataObjectReference", "dataStoreReference"}]
    assert all(doc.get("id") in linked for doc in documents), "un documento disegnato senza attivita'"
    activities = [e for e in root.iter() if _kind(e).endswith(("Task", "task"))]
    assert len(documents) <= len(activities), f"{len(documents)} documenti per {len(activities)} attivita'"

    bounds = [tuple(float(b.get(k)) for k in ("x", "y", "width", "height")) for b in root.iter(f"{DC}Bounds")]
    width = max(x + w for x, _, w, _ in bounds) - min(x for x, _, _, _ in bounds)
    height = max(y + h for _, y, _, h in bounds) - min(y for _, y, _, _ in bounds)
    assert min(1600 / width, 860 / height) >= MIN_FIT_SCALE, f"Centra al {min(1600 / width, 860 / height):.0%}"


@pytest.mark.parametrize("path", PLANS, ids=lambda path: path.stem)
def test_the_drawing_is_the_same_every_time_and_redrawing_it_changes_nothing(path: Path) -> None:
    import re

    from backend.bpmn.canvas_layout import apply_enterprise_layout

    def compiled() -> str:
        data = json.loads(path.read_text(encoding="utf-8"))
        plan = ProcessUnderstanding.model_validate(data.get("plan", data))
        return semantic_model_to_bpmn_xml(build_bpmn_semantic_model(process_id="P", process_name=path.stem, process=plan))

    def diagram(xml: str) -> str:
        match = re.search(r"<bpmndi:BPMNDiagram.*</bpmndi:BPMNDiagram>", xml, re.S)
        return match.group(0) if match else ""

    first = compiled()
    assert compiled() == first
    assert diagram(apply_enterprise_layout(first)) == diagram(first)
