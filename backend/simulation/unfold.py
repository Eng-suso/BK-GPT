"""Rimette su un piano solo un processo disegnato per fasi.

La divisione in fasi (`bpmn/phases.py`) serve a chi legge. Chi esegue - la
simulazione - ha bisogno dei passaggi uno dopo l'altro, con i loro rami. Ogni
fine e ogni inizio di fase dicono quale collegamento della vista d'insieme
continuano (`continues`): seguendoli si torna al processo di partenza, senza
decisioni in piu'.

Se il consulente ha cambiato i confini di una fase e i riferimenti non tornano
piu', la fase resta chiusa: e' un sottoprocesso come un altro.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
PHASES_NAMESPACE = "https://delir.app/schema/bpmn/phases"
PHASES_PREFIX = "phase"
CONTINUES_XML_ATTRIBUTE = f"{PHASES_PREFIX}:continues"
_CONTINUES = f"{{{PHASES_NAMESPACE}}}continues"

ET.register_namespace(PHASES_PREFIX, PHASES_NAMESPACE)


def _tag(name: str) -> str:
    return f"{{{BPMN}}}{name}"


def _flows(container: ET.Element) -> list[ET.Element]:
    return container.findall(_tag("sequenceFlow"))


def _continues(element: ET.Element) -> list[str]:
    return element.get(_CONTINUES, "").split()


def unfold_phases(process: ET.Element) -> bool:
    """Toglie i confini delle fasi dal processo, quando si possono seguire tutti.

    Args:
        process: L'elemento `process`. Viene modificato.

    Returns:
        Se almeno una fase e' tornata al livello del processo.
    """
    _separate_gathered_flows(process)
    unfolded = [sub for sub in process.findall(_tag("subProcess")) if _unfold(process, sub)]
    if unfolded:
        _meet_before_shared_targets(process)
        _rewrite_flow_references(process)
    return bool(unfolded)


def _separate_gathered_flows(process: ET.Element) -> None:
    """Ogni collegamento riunito nella vista d'insieme torna i collegamenti che sostituisce.

    Un collegamento fra due fasi puo' riunirne diversi, e i salti possono passare
    da una strada comune: chi li sostituisce e' scritto in `continues`. Se uno non
    ha piu' una partenza e un arrivo soli, la vista resta com'e'.
    """
    gathered = [flow for flow in _flows(process) if _continues(flow)]
    carriers: dict[str, list[ET.Element]] = {}
    for flow in gathered:
        for flow_id in _continues(flow):
            carriers.setdefault(flow_id, []).append(flow)
    ends: dict[str, tuple[str, str]] = {}
    junctions: set[str] = set()
    for flow_id, flows in carriers.items():
        sources = {flow.get("sourceRef", "") for flow in flows}
        targets = {flow.get("targetRef", "") for flow in flows}
        first, last = sources - targets, targets - sources
        if len(first) != 1 or len(last) != 1:
            return
        ends[flow_id] = (first.pop(), last.pop())
        junctions |= sources & targets
    for flow in gathered:
        process.remove(flow)
    for flow_id, (source, target) in ends.items():
        ET.SubElement(process, _tag("sequenceFlow"), {"id": flow_id, "sourceRef": source, "targetRef": target})
    in_use = {flow.get(end) for flow in _flows(process) for end in ("sourceRef", "targetRef")}
    for node in [item for item in process if item.get("id") in junctions - in_use]:
        process.remove(node)


def _unfold(process: ET.Element, sub: ET.Element) -> bool:
    inside = {child.get("id"): child for child in sub if child.get("id")}
    inner = _flows(sub)
    # --- da dove si entra: ogni collegamento in arrivo ha il suo punto dentro
    arrivals = {flow_id: flow for flow in inner for flow_id in _continues(flow)}
    if not arrivals:
        return False
    found = _door(process, sub, set(arrivals))
    if found is None:
        return False
    door, entering = found
    # --- dove si esce: ogni fine continua un collegamento in uscita
    endings = [child for child in sub.findall(_tag("endEvent")) if _continues(child)]
    found = _fork(process, sub, {flow_id for end in endings for flow_id in _continues(end)})
    if found is None:
        return False
    fork, leaving = found

    for flow in entering:
        flow.set("targetRef", arrivals[flow.get("id", "")].get("targetRef", ""))
    gone = [item for item in (door, fork) if item is not None]
    if door is not None:
        gone += [flow for flow in _flows(process) if flow.get("sourceRef") == door.get("id")]
    if fork is not None:
        gone += [flow for flow in _flows(process) if flow.get("targetRef") == fork.get("id")]

    # L'inizio, e la scelta del punto di ingresso quando c'e'.
    opening = {flow.get("sourceRef") for flow in arrivals.values()}
    opening |= {child.get("id") for child in sub.findall(_tag("startEvent"))}
    left_out = {id(inside[item]) for item in opening if item in inside}
    left_out |= {id(flow) for flow in inner if flow.get("sourceRef") in opening}
    outgoing = {flow.get("id", ""): flow for flow in leaving}
    taken: set[str] = set()
    for end in endings:
        left_out.add(id(end))
        onward = outgoing[_continues(end)[0]]
        target = onward.get("targetRef", "")
        for flow in (item for item in inner if item.get("targetRef") == end.get("id")):
            if onward.get("id") in taken:
                flow.set("targetRef", target)
                continue
            # Il collegamento della vista d'insieme tiene il suo id: la fase che
            # segue lo riconosce da quello.
            taken.add(onward.get("id", ""))
            left_out.add(id(flow))
            onward.set("sourceRef", flow.get("sourceRef", ""))
            _take_branch(onward, flow)
            for gateway in sub:
                if gateway.get("default") == flow.get("id"):
                    gateway.set("default", onward.get("id", ""))

    position = list(process).index(sub)
    for child in list(sub):
        if child.tag in _OF_THE_PHASE_ITSELF or id(child) in left_out:
            continue
        process.insert(position, child)
        position += 1
    for element in [sub, *gone]:
        process.remove(element)
    return True


# Cio' che descrive la fase, non il lavoro dentro.
_OF_THE_PHASE_ITSELF = {_tag(name) for name in ("incoming", "outgoing", "documentation", "extensionElements", "laneSet")}


_Border = tuple[ET.Element | None, list[ET.Element]]


def _door(process: ET.Element, sub: ET.Element, expected: set[str]) -> _Border | None:
    """I collegamenti che arrivano alla fase, e il punto di incontro davanti quando ce n'e' uno."""
    return _border(process, sub, expected, near="targetRef", far="sourceRef")


def _fork(process: ET.Element, sub: ET.Element, expected: set[str]) -> _Border | None:
    """I collegamenti che lasciano la fase, e la decisione che distingue i modi di uscirne quando c'e'."""
    return _border(process, sub, expected, near="sourceRef", far="targetRef")


def _border(process: ET.Element, sub: ET.Element, expected: set[str], *, near: str, far: str) -> _Border | None:
    """I collegamenti attesi su un lato della fase: diretti, o attraverso un gateway. ``None`` se non sono quelli."""
    def touching(element: ET.Element, end: str) -> list[ET.Element]:
        return [flow for flow in _flows(process) if flow.get(end) == element.get("id")]

    direct = touching(sub, near)
    if {flow.get("id") for flow in direct} == expected:
        return None, direct
    gateway = _gateway(process, direct[0].get(far)) if len(direct) == 1 else None
    if gateway is None or len(touching(gateway, far)) != 1:
        return None
    beyond = touching(gateway, near)
    return (gateway, beyond) if {flow.get("id") for flow in beyond} == expected else None


def _gateway(process: ET.Element, element_id: str | None) -> ET.Element | None:
    return next((item for item in process.findall(_tag("exclusiveGateway")) if item.get("id") == element_id), None)


def _take_branch(onward: ET.Element, flow: ET.Element) -> None:
    """Il collegamento che esce dalla decisione dentro la fase porta il nome e la condizione di quel ramo."""
    onward.attrib.pop("name", None)
    if flow.get("name"):
        onward.set("name", flow.get("name", ""))
    for old in onward.findall(_tag("conditionExpression")):
        onward.remove(old)
    onward.extend(flow.findall(_tag("conditionExpression")))


def _meet_before_shared_targets(process: ET.Element) -> None:
    """Un passaggio a cui arrivano piu' collegamenti li riceve da un punto di incontro."""
    ids = {element.get("id") for element in process.iter()}
    arriving: dict[str, list[ET.Element]] = {}
    for flow in _flows(process):
        arriving.setdefault(flow.get("targetRef", ""), []).append(flow)
    for node in list(process):
        flows = arriving.get(node.get("id", ""), [])
        if len(flows) < 2 or node.tag.endswith("Gateway"):
            continue
        merge_id = f"{node.get('id')}_unfolded"
        while merge_id in ids or f"{merge_id}_flow" in ids:
            merge_id += "_1"
        ids |= {merge_id, f"{merge_id}_flow"}
        process.insert(list(process).index(node), ET.Element(_tag("exclusiveGateway"), {"id": merge_id}))
        for flow in flows:
            flow.set("targetRef", merge_id)
        ET.SubElement(process, _tag("sequenceFlow"), {
            "id": f"{merge_id}_flow", "sourceRef": merge_id, "targetRef": node.get("id", ""),
        })


def _rewrite_flow_references(process: ET.Element) -> None:
    flows = _flows(process)
    for node in process:
        if node.tag == _tag("sequenceFlow"):
            continue
        refs = [child for child in node if child.tag in {_tag("incoming"), _tag("outgoing")}]
        if not refs and not any(node.get("id") in (flow.get("sourceRef"), flow.get("targetRef")) for flow in flows):
            continue
        for child in refs:
            node.remove(child)
        position = sum(child.tag in {_tag("documentation"), _tag("extensionElements")} for child in node)
        for direction, end in (("outgoing", "sourceRef"), ("incoming", "targetRef")):
            for flow in reversed([item for item in flows if item.get(end) == node.get("id")]):
                ref = ET.Element(_tag(direction))
                ref.text = flow.get("id")
                node.insert(position, ref)
