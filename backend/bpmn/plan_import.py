"""Un BPMN 2.0 esistente letto come piano di processo.

Serve a due cose. Al consulente, che arriva con la mappa che il cliente ha gia'
disegnato in un altro strumento e vuole lavorarci in DeliR. E al compilatore,
che si misura su modelli reali: un modello letto qui e ricompilato deve tornare
lo stesso modello (`scripts/bpmn_round_trip.py`). Se non torna, la parte che
manca e' una parte della notazione che DeliR non sa ancora esprimere.

La lettura e' fedele e non interpreta: ogni attivita' e' un passaggio, ogni
evento un evento, ogni gateway una decisione (`role="join"` quando riunisce e
basta) con un esito per flusso uscente, ogni flusso un arco del piano, ogni
nodo con la sua corsia.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from backend.bpmn._helpers import called_element_ref
from backend.process_understanding import (
    BpmnLaneCandidate,
    BpmnMessageFlowCandidate,
    BpmnParticipantTopology,
    BpmnPoolCandidate,
    ProcessActor,
    ProcessDataObject,
    ProcessDecision,
    ProcessDecisionOutcome,
    ProcessEvent,
    ProcessExceptionPath,
    ProcessFlowEdge,
    ProcessLoop,
    ProcessStep,
    ProcessUnderstanding,
)

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"

STEP_TYPES = {
    "task": "task",
    "userTask": "user_task",
    "manualTask": "manual_task",
    "serviceTask": "service_task",
    "sendTask": "send_task",
    "receiveTask": "receive_task",
    "businessRuleTask": "business_rule_task",
    "scriptTask": "script_task",
    "subProcess": "subprocess",
    "callActivity": "call_activity",
    "transaction": "transaction",
    "adHocSubProcess": "ad_hoc_subprocess",
}
GATEWAY_TYPES = {
    "exclusiveGateway": "exclusive",
    "inclusiveGateway": "inclusive",
    "parallelGateway": "parallel",
    "complexGateway": "complex",
    "eventBasedGateway": "event_based",
}
EVENT_DEFINITIONS = {
    "messageEventDefinition": "message",
    "timerEventDefinition": "timer",
    "conditionalEventDefinition": "conditional",
    "signalEventDefinition": "signal",
    "errorEventDefinition": "error",
    "escalationEventDefinition": "escalation",
    "compensateEventDefinition": "compensation",
    "cancelEventDefinition": "cancel",
    "terminateEventDefinition": "terminate",
    "linkEventDefinition": "link",
}
EXCEPTION_KINDS = {"timer", "message", "error", "conditional", "escalation", "signal", "cancel", "compensation"}


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1]


def _bpmn(element: ET.Element, name: str) -> list[ET.Element]:
    return element.findall(f"{{{BPMN}}}{name}")


@dataclass
class _Node:
    id: str
    kind: str
    name: str
    element: ET.Element
    incoming: list[str] = field(default_factory=list)
    outgoing: list[str] = field(default_factory=list)


@dataclass
class _Flow:
    id: str
    source: str
    target: str
    name: str
    condition: str | None


def _definition(element: ET.Element) -> str:
    kinds = [EVENT_DEFINITIONS[_local(child.tag)] for child in element if _local(child.tag) in EVENT_DEFINITIONS]
    if len(kinds) > 1:
        return "multiple"
    return kinds[0] if kinds else "none"


def _called_process(element: ET.Element) -> str | None:
    """Il processo richiamato: il suo titolo, se e' un disegno di DeliR, o il riferimento scritto.

    Il titolo sta nella documentazione del passo (``step_documentation``); vale
    solo finche' corrisponde al riferimento, che un'altra mano puo' aver cambiato.
    """
    reference = element.get("calledElement")
    for documentation in _bpmn(element, "documentation"):
        _, _, payload = (documentation.text or "").partition("\n{")
        try:
            title = json.JSONDecoder().raw_decode("{" + payload)[0].get("called_process")
        except ValueError:
            continue
        if isinstance(title, str) and called_element_ref(title) == reference:
            return title
    if reference and not re.search(r"\s", reference):
        # Un QName di un altro file: il prefisso e' dichiarato la', non nei nostri disegni.
        return reference.rpartition(":")[2]
    return reference


def _lanes(process: ET.Element) -> list[tuple[str, str, list[str]]]:
    """Le corsie foglia di un processo, con i nodi che contengono."""
    found: list[tuple[str, str, list[str]]] = []

    def walk(lane_set: ET.Element) -> None:
        for lane in _bpmn(lane_set, "lane"):
            children = _bpmn(lane, "childLaneSet")
            if children:
                for child in children:
                    walk(child)
                continue
            refs = [(ref.text or "").strip() for ref in _bpmn(lane, "flowNodeRef")]
            found.append((lane.get("id") or "", lane.get("name") or "", [ref for ref in refs if ref]))

    for lane_set in _bpmn(process, "laneSet"):
        walk(lane_set)
    return found


def plan_from_bpmn(xml: str, *, title: str | None = None) -> ProcessUnderstanding:
    """Legge un BPMN 2.0 come piano di processo, senza interpretarlo."""
    root = ET.fromstring(xml.strip())
    participants = [item for item in root.iter(f"{{{BPMN}}}participant")]
    process_owner = {item.get("processRef", ""): item for item in participants if item.get("processRef")}

    nodes: dict[str, _Node] = {}
    flows: dict[str, _Flow] = {}
    node_process: dict[str, str] = {}
    actors: list[ProcessActor] = []
    actor_of_node: dict[str, str] = {}
    pools: list[BpmnPoolCandidate] = []
    lanes: list[BpmnLaneCandidate] = []
    data_objects: list[ProcessDataObject] = []

    for process in root.iter(f"{{{BPMN}}}process"):
        process_id = process.get("id") or ""
        for element in process:
            kind = _local(element.tag)
            element_id = element.get("id")
            if not element_id:
                continue
            if kind == "sequenceFlow":
                condition = element.find(f"{{{BPMN}}}conditionExpression")
                flows[element_id] = _Flow(
                    id=element_id,
                    source=element.get("sourceRef") or "",
                    target=element.get("targetRef") or "",
                    name=(element.get("name") or "").strip(),
                    condition=((condition.text or "").strip() or None) if condition is not None else None,
                )
            elif kind in {"dataObjectReference", "dataStoreReference"}:
                data_objects.append(
                    ProcessDataObject(id=element_id, label=(element.get("name") or "").strip() or element_id)
                )
            elif kind in STEP_TYPES or kind in GATEWAY_TYPES or kind.endswith("Event"):
                nodes[element_id] = _Node(element_id, kind, (element.get("name") or "").strip(), element)
                node_process[element_id] = process_id

        participant = process_owner.get(process_id)
        process_lanes = _lanes(process)
        pool_id = participant.get("id") if participant is not None else f"pool_{process_id}"
        pool_label = (participant.get("name") if participant is not None else "") or (process.get("name") or "")
        pool_actor_ids: list[str] = []
        for lane_id, lane_name, refs in process_lanes:
            actor_id = f"actor_{lane_id}"
            actors.append(ProcessActor(id=actor_id, label=lane_name or lane_id, kind="role"))
            # Una corsia senza nome resta senza nome: darle l'id sarebbe inventarlo.
            lanes.append(BpmnLaneCandidate(id=lane_id, label=lane_name, pool_id=pool_id, actor_ids=[actor_id]))
            pool_actor_ids.append(actor_id)
            for ref in refs:
                actor_of_node[ref] = actor_id
        # Un pool senza corsie, se e' l'unico processo, non ha attori da
        # disegnare: inventarne uno darebbe una corsia che il modello non ha.
        expanded_processes = sum(1 for item in root.iter(f"{{{BPMN}}}process") if any(True for _ in item))
        if not process_lanes and participant is not None and expanded_processes > 1:
            actor_id = f"actor_{pool_id}"
            actors.append(ProcessActor(id=actor_id, label=pool_label or pool_id, kind="organization"))
            pool_actor_ids.append(actor_id)
            for node_id, owner in node_process.items():
                if owner == process_id:
                    actor_of_node.setdefault(node_id, actor_id)
        if participant is not None:
            pools.append(
                BpmnPoolCandidate(
                    id=pool_id, label=pool_label or pool_id, participant_id=pool_id, actor_ids=pool_actor_ids
                )
            )

    # I partecipanti senza processo sono scatole nere: un fornitore, un cliente.
    for participant in participants:
        if participant.get("processRef"):
            continue
        pool_id = participant.get("id") or ""
        actor_id = f"actor_{pool_id}"
        actors.append(ProcessActor(id=actor_id, label=participant.get("name") or pool_id, kind="external_party"))
        pools.append(
            BpmnPoolCandidate(
                id=pool_id,
                label=participant.get("name") or pool_id,
                participant_id=pool_id,
                actor_ids=[actor_id],
                is_external=True,
                rendering_intent="black_box",
            )
        )

    for flow in flows.values():
        if flow.source in nodes:
            nodes[flow.source].outgoing.append(flow.id)
        if flow.target in nodes:
            nodes[flow.target].incoming.append(flow.id)

    def is_join(node: _Node) -> bool:
        return node.kind in GATEWAY_TYPES and len(node.outgoing) <= 1 and len(node.incoming) > 1

    def owners(node_id: str) -> list[str]:
        return [actor_of_node[node_id]] if node_id in actor_of_node else []

    steps: list[ProcessStep] = []
    events: list[ProcessEvent] = []
    decisions: list[ProcessDecision] = []
    exceptions: list[ProcessExceptionPath] = []
    loops: list[ProcessLoop] = []

    for node in nodes.values():
        element, kind = node.element, node.kind
        if kind in STEP_TYPES:
            loop = element.find(f"{{{BPMN}}}multiInstanceLoopCharacteristics")
            multiplicity = "single"
            if loop is not None:
                multiplicity = "per_item_sequential" if loop.get("isSequential") == "true" else "per_item"
            steps.append(
                ProcessStep(
                    id=node.id,
                    label=node.name or node.id,
                    type=STEP_TYPES[kind],
                    actor_ids=[actor_of_node[node.id]] if node.id in actor_of_node else [],
                    multiplicity=multiplicity,
                    called_process=_called_process(element) if kind == "callActivity" else None,
                )
            )
            if element.find(f"{{{BPMN}}}standardLoopCharacteristics") is not None:
                loops.append(ProcessLoop(id=f"loop_{node.id}", label=node.name or node.id, repeated_steps=[node.id]))
        elif kind == "boundaryEvent":
            definition = _definition(element)
            exceptions.append(  # il gestore e' il flusso che parte dall'evento, fra i flow_edges
                ProcessExceptionPath(
                    id=node.id,
                    label=node.name or node.id,
                    kind=definition if definition in EXCEPTION_KINDS else "auto",
                    attached_to_step_id=element.get("attachedToRef"),
                    interrupting=element.get("cancelActivity", "true") != "false",
                    trigger=node.name or None,
                )
            )
        elif kind.endswith("Event"):
            event_type = {"startEvent": "start", "endEvent": "end"}.get(kind, "intermediate")
            condition = element.find(f"{{{BPMN}}}conditionalEventDefinition/{{{BPMN}}}condition")
            definition = _definition(element)
            events.append(
                ProcessEvent(
                    id=node.id,
                    label=node.name or "",
                    type=event_type,
                    direction="throw" if kind in {"endEvent", "intermediateThrowEvent"} else "catch",
                    definition=definition,
                    # Un evento condizionale senza la condizione scritta ha come
                    # condizione il suo nome: e' cio' che il modello dice.
                    condition=((condition.text or "").strip() if condition is not None else "") or (node.name or None)
                    if definition == "conditional"
                    else None,
                    actor_ids=owners(node.id),
                )
            )
        elif kind in GATEWAY_TYPES:
            default = element.get("default")
            outcomes = [
                ProcessDecisionOutcome(
                    id=flow_id,
                    label=flows[flow_id].name,
                    condition=flows[flow_id].condition,
                    target_ref=flows[flow_id].target,
                    is_default=flow_id == default,
                )
                for flow_id in node.outgoing
            ]
            decisions.append(
                ProcessDecision(
                    id=node.id,
                    label=node.name,
                    gateway_type=GATEWAY_TYPES[kind],
                    role="join" if is_join(node) else "split",
                    actor_ids=owners(node.id),
                    activation_condition=(
                        (element.findtext(f"{{{BPMN}}}activationCondition") or "").strip() or None
                        if kind == "complexGateway"
                        else None
                    ),
                    instantiate=element.get("instantiate") == "true",
                    event_gateway_type="parallel" if element.get("eventGatewayType") == "Parallel" else "exclusive",
                    outcomes=[item.label for item in outcomes],
                    outcome_details=outcomes,
                )
            )

    flow_edges = [
        ProcessFlowEdge(
            id=flow.id,
            source_id=flow.source,
            target_id=flow.target,
            label=flow.name,
            condition=flow.condition,
        )
        for flow in flows.values()
        if flow.source in nodes and flow.target in nodes
    ]

    message_flows = []
    for message in root.iter(f"{{{BPMN}}}messageFlow"):
        source, target = message.get("sourceRef") or "", message.get("targetRef") or ""
        message_flows.append(
            BpmnMessageFlowCandidate(
                id=message.get("id") or f"mf_{source}_{target}",
                label=message.get("name") or "",
                from_participant_id=source if source not in nodes else _pool_of(source, node_process, process_owner),
                to_participant_id=target if target not in nodes else _pool_of(target, node_process, process_owner),
                source_ref=source if source in nodes else None,
                target_ref=target if target in nodes else None,
            )
        )

    return ProcessUnderstanding(
        drawn_elsewhere=True,
        title=title or _process_title(root, participants, process_owner),
        actors=actors,
        events=events,
        steps=steps,
        decisions=decisions,
        exceptions=exceptions,
        loops=loops,
        data_objects=data_objects,
        flow_edges=flow_edges,
        main_success_path=_main_path(nodes, flows),
        bpmn_topology=BpmnParticipantTopology(pools=pools, lanes=lanes, message_flows=message_flows) if pools else None,
    )


def _process_title(root: ET.Element, participants: list[ET.Element], process_owner: dict) -> str:
    """Il nome del processo: quello del pool che lo contiene, o del processo stesso."""
    for process in root.iter(f"{{{BPMN}}}process"):
        owner = process_owner.get(process.get("id"))
        name = (owner.get("name") if owner is not None else "") or process.get("name") or ""
        if name.strip():
            return name.strip()
    return "Processo importato"


def _pool_of(node_id: str, node_process: dict[str, str], process_owner: dict[str, ET.Element]) -> str | None:
    participant = process_owner.get(node_process.get(node_id, ""))
    return participant.get("id") if participant is not None else None


def _main_path(nodes: dict[str, _Node], flows: dict[str, _Flow]) -> list[str]:
    """Il percorso principale: dall'inizio, seguendo a ogni decisione il default o il primo esito."""
    starts = [node for node in nodes.values() if node.kind == "startEvent" and not node.incoming]
    if not starts:
        return []
    path: list[str] = []
    seen: set[str] = set()
    current: str | None = starts[0].id
    while current and current not in seen and current in nodes:
        seen.add(current)
        node = nodes[current]
        if node.kind not in GATEWAY_TYPES and node.kind != "boundaryEvent":
            path.append(current)
        if not node.outgoing:
            break
        default = node.element.get("default")
        chosen = default if default in node.outgoing else node.outgoing[0]
        current = flows[chosen].target
    return path


__all__ = ["plan_from_bpmn"]
