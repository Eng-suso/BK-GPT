"""Serialize semantics; CanvasLayoutPolicy owns all generated geometry."""

from __future__ import annotations

import json
from html import escape

from backend.bpmn._helpers import called_element_ref, documentation_xml, element_documentation
from backend.simulation.unfold import CONTINUES_XML_ATTRIBUTE, PHASES_NAMESPACE, PHASES_PREFIX
from backend.bpmn.models import (
    ACTIVITY_NODE_TYPES as _ACTIVITY_NODE_TYPES,
    BPMNSemanticModel,
)

# Event nodes that may carry an <bpmn:xxxEventDefinition> child.
_EVENT_DEFINITION_HOSTS = frozenset(
    {"startEvent", "endEvent", "intermediateCatchEvent", "intermediateThrowEvent", "boundaryEvent"}
)
# Definitions whose XML tag is not "<kind>EventDefinition".
_EVENT_DEFINITION_TAGS = {"compensation": "compensateEventDefinition", "cancel": "cancelEventDefinition"}
# Gateways whose outgoing branches may name a default flow (OMG BPMN 2.0, 10.5).
_GATEWAYS_WITH_DEFAULT = frozenset({"exclusiveGateway", "inclusiveGateway", "complexGateway"})
# Event definitions that resolve to a reusable definitions-level root element.
# (kind -> (root tag, ref attribute, id prefix))
_REFERENCEABLE_EVENT_DEFINITIONS = {
    "message": ("message", "messageRef", "Message"),
    "signal": ("signal", "signalRef", "Signal"),
    "error": ("error", "errorRef", "Error"),
    "escalation": ("escalation", "escalationRef", "Escalation"),
}


def _serialized_semantic_ids(model: BPMNSemanticModel) -> set[str]:
    """Return every ID emitted for a semantic BPMN element.

    Args:
        model: The BPMNSemanticModel to extract IDs from.

    Returns:
        A set of all semantic element IDs in the model.
    """
    ids = {
        f"Definitions_{model.id}",
        model.id,
        *(lane.id for lane in model.lanes),
        *(participant.id for participant in model.participants),
        *(message_flow.id for message_flow in model.messageFlows),
        *(node.id for node in model.flowNodes),
        *(node.eventSubProcessStart.id for node in model.flowNodes if node.eventSubProcessStart),
        *(flow.id for flow in model.sequenceFlows),
        *(data_object.id for data_object in model.dataObjects),
        *(data_store.id for data_store in model.dataStores),
        *(annotation.id for annotation in model.textAnnotations),
        *(association.id for association in model.associations),
    }
    if model.lanes:
        ids.add(f"{model.id}_LaneSet")
    if model.participants:
        ids.add(model.collaborationId or f"Collaboration_{model.id}")
    return ids


def _event_declarations(model: BPMNSemanticModel) -> tuple[list[str], dict[str, str]]:
    """Build reusable BPMN event declarations and node references.
    
    Events with the same normalized name and definition type share a declaration.
    Generated declaration IDs are unique within the serialized model.
    
    Args:
        model: Input semantic model whose event definitions are treated as untrusted
            serialization data.
    
    Returns:
        A tuple containing XML declaration lines and a mapping from event node IDs
        to their declaration IDs.
    """
    declarations: dict[tuple[str, str], str] = {}
    lines: list[str] = []
    ref_by_node: dict[str, str] = {}
    taken = _serialized_semantic_ids(model)
    nested_starts = [node.eventSubProcessStart for node in model.flowNodes if node.eventSubProcessStart]
    for node in [*model.flowNodes, *nested_starts]:
        spec = _REFERENCEABLE_EVENT_DEFINITIONS.get(node.eventDefinition or "")
        if spec is None or node.type not in _EVENT_DEFINITION_HOSTS:
            continue
        tag, _attr, prefix = spec
        key = (tag, " ".join((node.name or "").split()).casefold() or node.id)
        decl_id = declarations.get(key)
        if decl_id is None:
            ordinal = sum(1 for k in declarations if k[0] == tag) + 1
            decl_id = f"{prefix}_{ordinal}"
            while decl_id in taken:
                ordinal += 1
                decl_id = f"{prefix}_{ordinal}"
            taken.add(decl_id)
            declarations[key] = decl_id
            lines.append(f'  <bpmn:{tag} id="{escape(decl_id)}" name="{escape(node.name or decl_id)}" />')
        ref_by_node[node.id] = decl_id
    return lines, ref_by_node


def _loop_characteristics_xml(kind: str, condition: str | None = None) -> list[str]:
    """Serialize loop characteristics as BPMN XML lines.
    
    Args:
        kind: Loop characteristic kind. ``"standardLoop"`` produces a standard
            loop; ``"multiInstanceSequential"`` produces sequential multi-instance
            characteristics; all other values produce parallel multi-instance
            characteristics.
        condition: Untrusted optional formal loop condition for a standard loop.
            Whitespace is removed and XML-sensitive characters are escaped.
    
    Returns:
        XML lines representing the requested loop characteristics. No lines
        contain unescaped condition content.
    """
    if kind == "standardLoop":
        if condition and condition.strip():
            return [
                "      <bpmn:standardLoopCharacteristics>",
                '        <bpmn:loopCondition xsi:type="bpmn:tFormalExpression">'
                f"{escape(condition.strip())}</bpmn:loopCondition>",
                "      </bpmn:standardLoopCharacteristics>",
            ]
        return ["      <bpmn:standardLoopCharacteristics />"]
    is_sequential = "true" if kind == "multiInstanceSequential" else "false"
    return [f'      <bpmn:multiInstanceLoopCharacteristics isSequential="{is_sequential}" />']


def _event_definition_xml(
    kind: str, ref_id: str | None, condition_expression: str | None, link_name: str | None = None
) -> str:
    """Generate an escaped BPMN event-definition XML fragment.
    
    Args:
        kind: Event definition type, such as ``timer``, ``message``, or
            ``conditional``. Treated as untrusted input.
        ref_id: Optional declaration ID for referenceable event definitions.
            Treated as untrusted input.
        condition_expression: Condition text for conditional events. Surrounding
            whitespace is removed, and the value is treated as untrusted input.
    
    Returns:
        An XML fragment for the specified event definition. Referenceable
        definitions include ``ref_id`` when provided; conditional definitions
        include their required formal condition.
    
    Raises:
        ValueError: If ``kind`` is ``"conditional"`` and the condition is empty
            or contains only whitespace.
    
    The function does not perform persistence or other external side effects.
    """
    if kind == "link":
        # Throw and catch pair up by the link name (OMG BPMN 2.0, 10.4.5).
        return f'      <bpmn:linkEventDefinition name="{escape(link_name or "")}" />'
    if kind in _EVENT_DEFINITION_TAGS:
        return f"      <bpmn:{_EVENT_DEFINITION_TAGS[kind]} />"
    if kind == "conditional":
        condition = (condition_expression or "").strip()
        if not condition:
            raise ValueError("Conditional BPMN events require an explicit condition expression")
        return (
            "      <bpmn:conditionalEventDefinition>\n"
            '        <bpmn:condition xsi:type="bpmn:tFormalExpression">'
            f"{escape(condition)}</bpmn:condition>\n"
            "      </bpmn:conditionalEventDefinition>"
        )
    spec = _REFERENCEABLE_EVENT_DEFINITIONS.get(kind)
    if spec and ref_id:
        return f'      <bpmn:{kind}EventDefinition {spec[1]}="{escape(ref_id)}" />'
    return f"      <bpmn:{kind}EventDefinition />"


def semantic_model_to_bpmn_xml(model: BPMNSemanticModel, *, include_di: bool = True) -> str:
    """
    Serialize a semantic BPMN model into a BPMN 2.0 XML document with deterministic diagram interchange layout.
    
    Args:
        model (BPMNSemanticModel): Untrusted semantic model to serialize. Its identifiers, names, and textual content are XML-escaped, and the resulting document preserves BPMN references and supported event and loop declarations.
    
    Returns:
        str: Complete BPMN 2.0 XML document, including semantic elements and diagram interchange data.
    
    Side Effects:
        None. The function does not persist or modify external state.
    """
    incoming, outgoing = _flow_refs(model)
    gateway_ids = {node.id for node in model.flowNodes if node.type.endswith("Gateway")}
    xml_parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
        'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
        'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
        'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        + (f'xmlns:{PHASES_PREFIX}="{PHASES_NAMESPACE}" ' if any(node.parentId for node in model.flowNodes) else "")
        + f'id="Definitions_{escape(model.id)}" targetNamespace="https://workspace.local/bpmn">',
    ]
    root_event_decls, event_ref_by_node = _event_declarations(model)
    xml_parts.extend(root_event_decls)
    xml_parts.extend(_collaboration_semantic_xml(model))
    for process_ref, process_id, process_name in _processes(model):
        xml_parts.extend(
            _process_xml(model, process_ref, process_id, process_name, incoming, outgoing, gateway_ids, event_ref_by_node)
        )
    xml_parts.append("</bpmn:definitions>")
    semantic_xml = "\n".join(xml_parts)
    if not include_di:
        return semantic_xml
    from backend.bpmn.canvas_layout import apply_enterprise_layout
    return apply_enterprise_layout(semantic_xml, preserve=model.preserveNotation)


def _processes(model: BPMNSemanticModel) -> list[tuple[str | None, str, str]]:
    """I processi del modello: il principale, poi uno per ogni pool espanso che ne ha uno suo."""
    found: list[tuple[str | None, str, str]] = [(None, model.id, model.name)]
    for participant in model.participants:
        ref = participant.processRef
        if ref and ref != model.id and any(node.processId == ref for node in model.flowNodes):
            found.append((ref, ref, participant.name))
    return found


def _process_xml(
    model: BPMNSemanticModel,
    process_ref: str | None,
    process_id: str,
    process_name: str,
    incoming: dict[str, list[str]],
    outgoing: dict[str, list[str]],
    gateway_ids: set[str],
    event_ref_by_node: dict[str, str],
) -> list[str]:
    """Un <bpmn:process> con i suoi nodi, corsie e flussi."""
    xml_parts: list[str] = []
    main = process_ref is None
    xml_parts.append(
        f'  <bpmn:process id="{escape(process_id)}" name="{escape(process_name)}" isExecutable="false">'
    )
    process_documentation = _process_documentation(model) if main else None
    if process_documentation:
        xml_parts.extend(documentation_xml(process_documentation, indent="    "))
    xml_parts.extend(
        _flow_elements_xml(model, process_ref, None, process_id, incoming, outgoing, gateway_ids, event_ref_by_node)
    )
    xml_parts.append("  </bpmn:process>")
    return xml_parts


def _flow_elements_xml(
    model: BPMNSemanticModel,
    process_ref: str | None,
    parent_id: str | None,
    container_id: str,
    incoming: dict[str, list[str]],
    outgoing: dict[str, list[str]],
    gateway_ids: set[str],
    event_ref_by_node: dict[str, str],
) -> list[str]:
    """Corsie, nodi, flussi e documenti di un contenitore: il processo, o un suo sottoprocesso."""
    xml_parts: list[str] = []
    main = process_ref is None
    process_lanes = [lane for lane in model.lanes if (lane.processId, lane.parentId) == (process_ref, parent_id)]
    process_nodes = [node for node in model.flowNodes if (node.processId, node.parentId) == (process_ref, parent_id)]
    node_ids = {node.id for node in process_nodes}
    process_flows = [flow for flow in model.sequenceFlows if flow.sourceRef in node_ids]
    data_objects = [item for item in model.dataObjects if main and item.parentId == parent_id]
    data_stores = [item for item in model.dataStores if main and item.parentId == parent_id]
    annotations = model.textAnnotations if main and parent_id is None else []
    here = node_ids | {item.id for item in data_objects} | {item.id for item in data_stores} | {item.id for item in annotations}
    associations = [item for item in model.associations if main and item.sourceRef in here]

    if process_lanes:
        xml_parts.append(f'    <bpmn:laneSet id="{escape(container_id)}_LaneSet">')
        for lane in process_lanes:
            xml_parts.append(f'      <bpmn:lane id="{escape(lane.id)}" name="{escape(lane.name)}">')
            for ref in lane.flowNodeRefs:
                xml_parts.append(f"        <bpmn:flowNodeRef>{escape(ref)}</bpmn:flowNodeRef>")
            xml_parts.append("      </bpmn:lane>")
        xml_parts.append("    </bpmn:laneSet>")

    containers = {node.parentId for node in model.flowNodes if node.parentId}
    for node in process_nodes:
        attrs = f' id="{escape(node.id)}" name="{escape(node.name)}"'
        if node.type == "boundaryEvent" and node.attachedToRef:
            attrs += f' attachedToRef="{escape(node.attachedToRef)}"'
            if not node.cancelActivity:
                attrs += ' cancelActivity="false"'
        if node.defaultFlowId and node.type in _GATEWAYS_WITH_DEFAULT:
            attrs += f' default="{escape(node.defaultFlowId)}"'
        if node.parallelMultiple:
            attrs += ' parallelMultiple="true"'
        if node.isForCompensation:
            attrs += ' isForCompensation="true"'
        if node.calledElement:
            attrs += f' calledElement="{called_element_ref(node.calledElement)}"'
        if node.triggeredByEvent:
            attrs += ' triggeredByEvent="true"'
        if node.type == "eventBasedGateway" and node.instantiate:
            attrs += f' instantiate="true" eventGatewayType="{node.eventGatewayType}"'
        if node.continues:
            attrs += f' {CONTINUES_XML_ATTRIBUTE}="{escape(" ".join(node.continues))}"'
        xml_parts.append(f"    <bpmn:{node.type}{attrs}>")
        if node.documentation or node.sourceRefs:
            xml_parts.extend(
                documentation_xml(element_documentation(node.documentation, node.sourceRefs), indent="      ")
            )
        if node.type != "boundaryEvent":
            for flow_id in incoming[node.id]:
                xml_parts.append(f"      <bpmn:incoming>{escape(flow_id)}</bpmn:incoming>")
        for flow_id in outgoing[node.id]:
            xml_parts.append(f"      <bpmn:outgoing>{escape(flow_id)}</bpmn:outgoing>")
        if node.loopCharacteristics != "none" and node.type in _ACTIVITY_NODE_TYPES:
            xml_parts.extend(
                _loop_characteristics_xml(node.loopCharacteristics, node.loopConditionExpression)
            )
        if node.eventSubProcessStart is not None:
            xml_parts.extend(_event_sub_process_start_xml(node.eventSubProcessStart, event_ref_by_node))
        if node.id in containers:
            xml_parts.extend(
                _flow_elements_xml(
                    model, process_ref, node.id, node.id, incoming, outgoing, gateway_ids, event_ref_by_node
                )
            )
        if node.type == "complexGateway" and node.activationCondition and node.activationCondition.strip():
            xml_parts.append(
                '      <bpmn:activationCondition xsi:type="bpmn:tFormalExpression">'
                f"{escape(node.activationCondition.strip())}</bpmn:activationCondition>"
            )
        if node.eventDefinition and node.type in _EVENT_DEFINITION_HOSTS:
            # A multiple event lists every trigger it reacts to (OMG BPMN 2.0, 10.4.5).
            for kind in node.triggers if node.eventDefinition == "multiple" else [node.eventDefinition]:
                xml_parts.append(
                    _event_definition_xml(
                        kind,
                        event_ref_by_node.get(node.id),
                        node.eventConditionExpression,
                        link_name=node.name,
                    )
                )
        xml_parts.append(f"    </bpmn:{node.type}>")

    for flow in process_flows:
        visible_name = flow.name if flow.sourceRef in gateway_ids or flow.visibleName else None
        name = f' name="{escape(visible_name)}"' if visible_name else ""
        body: list[str] = []
        if flow.documentation or flow.sourceRefs:
            body.extend(
                documentation_xml(element_documentation(flow.documentation, flow.sourceRefs), indent="      ")
            )
        if flow.name and not visible_name:
            body.extend(documentation_xml(flow.name, indent="      "))
        if flow.conditionExpression:
            body.append(
                '      <bpmn:conditionExpression xsi:type="bpmn:tFormalExpression">'
                f"{escape(flow.conditionExpression)}</bpmn:conditionExpression>"
            )
        open_tag = (
            f'    <bpmn:sequenceFlow id="{escape(flow.id)}" '
            f'sourceRef="{escape(flow.sourceRef)}" targetRef="{escape(flow.targetRef)}"{name}'
        )
        if flow.continues:
            open_tag += f' {CONTINUES_XML_ATTRIBUTE}="{escape(" ".join(flow.continues))}"'
        if body:
            xml_parts.append(open_tag + ">")
            xml_parts.extend(body)
            xml_parts.append("    </bpmn:sequenceFlow>")
        else:
            xml_parts.append(open_tag + " />")

    # Dati, annotazioni e associazioni stanno nel processo principale; il
    # documento (dataObject) al suo livello, i riferimenti dove lo si usa.
    shared = {
        item.dataObjectRef: item.name
        for item in (model.dataObjects if main and parent_id is None else [])
        if item.dataObjectRef
    }
    for object_id, name in shared.items():
        xml_parts.append(f'    <bpmn:dataObject id="{escape(object_id)}" name="{escape(name)}" />')
    for data_object in data_objects:
        xml_parts.extend(_artifact_xml("dataObjectReference", data_object.id, data_object.name,
                                       data_object.documentation, data_object.sourceRefs,
                                       {"dataObjectRef": data_object.dataObjectRef} if data_object.dataObjectRef else None))
    for data_store in data_stores:
        xml_parts.extend(_artifact_xml("dataStoreReference", data_store.id, data_store.name,
                                       data_store.documentation, data_store.sourceRefs))
    for annotation in annotations:
        body = documentation_xml(
            element_documentation("", annotation.sourceRefs), indent="      "
        ) if annotation.sourceRefs else []
        xml_parts.append(f'    <bpmn:textAnnotation id="{escape(annotation.id)}">')
        xml_parts.extend(body)  # <bpmn:documentation> must precede <bpmn:text> per XSD
        xml_parts.append(f"      <bpmn:text>{escape(annotation.text)}</bpmn:text>")
        xml_parts.append("    </bpmn:textAnnotation>")
    for association in associations:
        direction = (
            f' associationDirection="{_ASSOCIATION_DIRECTION[association.direction]}"'
            if association.direction != "none"
            else ""
        )
        xml_parts.append(
            f'    <bpmn:association id="{escape(association.id)}" '
            f'sourceRef="{escape(association.sourceRef)}" targetRef="{escape(association.targetRef)}"{direction} />'
        )
    return xml_parts


def _event_sub_process_start_xml(start, event_ref_by_node: dict[str, str]) -> list[str]:
    """The start event inside an event sub-process: the trigger that runs it."""
    interrupting = "" if start.isInterrupting else ' isInterrupting="false"'
    if start.parallelMultiple:
        interrupting += ' parallelMultiple="true"'
    lines = [f'      <bpmn:startEvent id="{escape(start.id)}" name="{escape(start.name)}"{interrupting}>']
    for kind in start.triggers if start.eventDefinition == "multiple" else [start.eventDefinition]:
        definition = _event_definition_xml(kind, event_ref_by_node.get(start.id), start.eventConditionExpression, start.name)
        lines.append("  " + definition)
    lines.append("      </bpmn:startEvent>")
    return lines


def _collaboration_semantic_xml(model: BPMNSemanticModel) -> list[str]:
    """Generate the <bpmn:collaboration> semantic XML for participants and message flows.

    Args:
        model: The BPMNSemanticModel with participants and message flows.

    Returns:
        A list of XML lines for the collaboration element, or empty list if no participants.
    """
    if not model.participants:
        return []

    collaboration_id = model.collaborationId or f"Collaboration_{model.id}"
    lines = [f'  <bpmn:collaboration id="{escape(collaboration_id)}">']
    for participant in model.participants:
        process_ref = (
            f' processRef="{escape(participant.processRef)}"' if participant.processRef else ""
        )
        lines.append(
            f'    <bpmn:participant id="{escape(participant.id)}" '
            f'name="{escape(participant.name)}"{process_ref} />'
        )
    for message_flow in model.messageFlows:
        name = f' name="{escape(message_flow.name)}"' if message_flow.name else ""
        header = (
            f'    <bpmn:messageFlow id="{escape(message_flow.id)}"{name} '
            f'sourceRef="{escape(message_flow.sourceRef)}" '
            f'targetRef="{escape(message_flow.targetRef)}"'
        )
        if message_flow.documentation or message_flow.sourceRefs:
            lines.append(header + ">")
            if message_flow.documentation or message_flow.sourceRefs:
                lines.extend(
                    documentation_xml(
                        element_documentation(message_flow.documentation, message_flow.sourceRefs),
                        indent="      ",
                    )
                )
            lines.append("    </bpmn:messageFlow>")
        else:
            lines.append(header + " />")
    lines.append("  </bpmn:collaboration>")
    return lines


def _process_documentation(model: BPMNSemanticModel) -> str:
    """Build the process-level documentation embedding the semantic payload.

    Args:
        model: The BPMNSemanticModel with source ProcessUnderstanding and compilation plan.

    Returns:
        A JSON-encoded documentation string with the full semantic payload.
    """
    payload = {
        "schema": "delir.semantic_payload.v1",
        "process_understanding": model.sourceProcessUnderstanding,
        "bpmn_compilation_plan": model.compilationPlan.model_dump(mode="json") if model.compilationPlan else None,
    }
    return "DeliR semantic payload:\n" + json.dumps(payload, ensure_ascii=False, sort_keys=True)


_ASSOCIATION_DIRECTION = {"none": "None", "one": "One", "both": "Both"}


def _artifact_xml(
    tag: str, artifact_id: str, name: str, documentation: str | None, source_refs: list[str],
    attributes: dict[str, str] | None = None,
) -> list[str]:
    """Generate XML lines for a data artifact (dataObjectReference or dataStoreReference).

    Args:
        tag: The BPMN tag name (e.g., "dataObjectReference", "dataStoreReference").
        artifact_id: The ID of the artifact.
        name: The name of the artifact.
        documentation: Optional documentation string.
        source_refs: List of source reference IDs for traceability.

    Returns:
        A list of XML lines for the artifact element.
    """
    extra = "".join(f' {key}="{escape(value)}"' for key, value in (attributes or {}).items())
    open_tag = f'    <bpmn:{tag} id="{escape(artifact_id)}" name="{escape(name)}"{extra}'
    if documentation or source_refs:
        return [
            open_tag + ">",
            *documentation_xml(element_documentation(documentation, source_refs), indent="      "),
            f"    </bpmn:{tag}>",
        ]
    return [open_tag + " />"]


def _flow_refs(model: BPMNSemanticModel) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Build incoming and outgoing flow reference maps for each node.

    Args:
        model: The BPMNSemanticModel with flow nodes and sequence flows.

    Returns:
        A tuple of (incoming_flows_by_node_id, outgoing_flows_by_node_id) dictionaries.
    """
    incoming: dict[str, list[str]] = {node.id: [] for node in model.flowNodes}
    outgoing: dict[str, list[str]] = {node.id: [] for node in model.flowNodes}
    for flow in model.sequenceFlows:
        outgoing.setdefault(flow.sourceRef, []).append(flow.id)
        incoming.setdefault(flow.targetRef, []).append(flow.id)
    return incoming, outgoing
















