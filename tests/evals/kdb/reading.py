"""Un BPMN letto fino in fondo: il lavoro dentro i sottoprocessi conta come l'altro.

BEF4LLM legge un sottoprocesso come un'attivita' sola. DeliR ne disegna quando il
processo e' lungo, quindi con quella lettura meta' del suo lavoro sparirebbe e
raggruppare i passi sembrerebbe un errore. Qui il sottoprocesso si apre: chi ci
entrava entra nel suo inizio, e si esce quando tutto cio' che e' partito dentro
ha finito (`SYNTHETIC`: un join inclusivo che non e' nel disegno e non si conta).

Limiti: le ripetizioni segnate sul nodo (loop, istanze multiple) non diventano
cicli; un sottoprocesso senza lavoro dentro (vuoto, o con il solo evento che lo
avvia) resta un'attivita': aprirlo farebbe sparire il passo che rappresenta.
"""

from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy

from lxml import etree

from tests.evals.bef4llm import ACTIVITY_TAGS, BPMN_NS, EVENT_TAGS, GATEWAY_KIND, Model, parse, read_xml

SYNTHETIC = "~uscita~"
_CONTAINERS = ("subProcess", "transaction", "adHocSubProcess")
_FLOW_NODES = ACTIVITY_TAGS | EVENT_TAGS | frozenset(GATEWAY_KIND)


def _bpmn(name: str) -> str:
    return f"{{{BPMN_NS}}}{name}"


def _inside(element: etree._Element) -> list[etree._Element]:
    return [child for child in element.iterchildren(etree.Element) if etree.QName(child).localname in _FLOW_NODES]


def _containers(root: etree._Element) -> list[etree._Element]:
    """I sottoprocessi con del lavoro dentro, dal piu' interno."""
    found = [
        element for name in _CONTAINERS for element in root.iter(_bpmn(name))
        if any(etree.QName(child).localname in ACTIVITY_TAGS for child in _inside(element))
    ]
    return sorted(found, key=lambda element: -sum(1 for _ in element.iterancestors()))


def _flow(parent: etree._Element, key: str, source: str, target: str) -> None:
    etree.SubElement(parent, _bpmn("sequenceFlow"), id=key, sourceRef=source, targetRef=target)


def _open(box: etree._Element, root: etree._Element) -> None:
    parent = box.getparent()
    assert parent is not None
    name = str(box.get("id"))
    inner = _inside(box)
    keys = [str(node.get("id")) for node in inner]
    flows = box.findall(_bpmn("sequenceFlow"))
    entered = {flow.get("targetRef") for flow in flows}
    left = {flow.get("sourceRef") for flow in flows}
    entries = [str(n.get("id")) for n in inner if n.get("id") not in entered and not n.get("attachedToRef")]
    exits = [str(n.get("id")) for n in inner if n.get("id") not in left]
    for number, event in enumerate(inner):
        tag = etree.QName(event).localname
        if tag in {"startEvent", "endEvent"}:
            stops = event.find(_bpmn("terminateEventDefinition"))
            if stops is not None:
                event.remove(stops)  # ferma il sottoprocesso, non il processo che lo contiene
            event.tag = _bpmn("intermediateThrowEvent" if tag == "endEvent" else "intermediateCatchEvent")
        parent.insert(parent.index(box) + number, event)
    for flow in flows:
        parent.append(flow)

    outside = [flow for flow in parent.findall(_bpmn("sequenceFlow")) if flow not in flows]
    leaving = [flow for flow in outside if flow.get("sourceRef") == name]
    door = exits[0] if len(exits) == 1 else f"{SYNTHETIC}{name}"
    if len(exits) != 1:
        etree.SubElement(parent, _bpmn("inclusiveGateway"), id=door)
        for number, key in enumerate(exits):
            _flow(parent, f"{door}{number}", key, door)
    for flow in leaving:
        flow.set("sourceRef", door)
    for flow in [flow for flow in outside if flow.get("targetRef") == name]:
        flow.set("targetRef", entries[0] if entries else keys[0])
        for number, entry in enumerate(entries[1:]):
            _flow(parent, f"{flow.get('id')}~{number}", str(flow.get("sourceRef")), entry)

    work = [str(n.get("id")) for n in inner if etree.QName(n).localname in ACTIVITY_TAGS] or keys
    for event in [e for e in parent.findall(_bpmn("boundaryEvent")) if e.get("attachedToRef") == name]:
        # Un evento sul bordo del sottoprocesso puo' interrompere ognuno dei suoi passi.
        event.set("attachedToRef", work[0])
        after = [f for f in parent.findall(_bpmn("sequenceFlow")) if f.get("sourceRef") == event.get("id")]
        for number, host in enumerate(work[1:]):
            twin = deepcopy(event)
            twin.set("id", f"{event.get('id')}~{number}")
            twin.set("attachedToRef", host)
            parent.append(twin)
            for flow in after:
                _flow(parent, f"{flow.get('id')}~{number}", str(twin.get("id")), str(flow.get("targetRef")))

    placed = {str(ref.text).strip() for ref in root.iter(_bpmn("flowNodeRef"))}
    for lane in root.iter(_bpmn("lane")):
        if name in {str(ref.text).strip() for ref in lane.findall(_bpmn("flowNodeRef"))}:
            for key in keys:
                if key not in placed:
                    etree.SubElement(lane, _bpmn("flowNodeRef")).text = key
    for flow in root.iter(_bpmn("messageFlow")):
        for end, key in (("sourceRef", door), ("targetRef", entries[0] if entries else keys[0])):
            if flow.get(end) == name:
                flow.set(end, key)
    for lanes in box.findall(_bpmn("laneSet")):
        parent.append(lanes)
    parent.remove(box)


def read_model(xml: str) -> Model:
    """Il `Model` con i sottoprocessi aperti."""
    root = read_xml(xml)
    for box in _containers(root):
        _open(box, root)
    return parse(etree.tostring(root, encoding="unicode"))


def levels(xml: str) -> Iterator[str]:
    """Il diagramma e, uno per uno, i sottoprocessi come diagrammi a se': per i controlli che li credono atomici."""
    yield xml
    for box in _containers(read_xml(xml)):
        root = etree.Element(_bpmn("definitions"), nsmap={None: BPMN_NS})
        process = etree.SubElement(root, _bpmn("process"), id=str(box.get("id")))
        for child in box.iterchildren(etree.Element):
            process.append(deepcopy(child))
        yield etree.tostring(root, encoding="unicode")
