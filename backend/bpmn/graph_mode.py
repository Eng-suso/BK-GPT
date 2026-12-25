"""Il piano che descrive il grafo intero si disegna com'e'.

Il compilatore nasce per i piani estratti dalle interviste: un percorso
principale, dei rami, delle decisioni ancorate a un passaggio, e regole che
ricuciono cio' che manca. Un piano che dice gia' tutto - ogni passaggio,
evento e decisione collegato dai suoi flussi, con la sua corsia - non ha
bisogno di essere ricucito, e ricucirlo lo cambia: rami persi, gateway
aggiunti, un evento d'inizio al posto di tre.

Qui ogni elemento del piano diventa il suo nodo BPMN e ogni flusso il suo
flusso, e non si aggiunge niente: i gateway che uniscono sono nel piano
(`role="join"`). Dove i rami di un parallelo arrivano a un'attivita' senza
passare da un join (OMG BPMN 2.0, 10.5.4: quell'attivita' partirebbe una volta
per ramo) il disegno resta com'e' e lo dice un avviso: correggerlo sarebbe
decidere al posto di chi ha disegnato il modello.
"""

from __future__ import annotations

from backend.bpmn._helpers import source_ref_id, xml_id
from backend.bpmn.collaboration import lane_for_step
from backend.bpmn.flow_registry import FlowRegistry
from backend.bpmn.models import BPMNFlowNode
from backend.process_understanding import ProcessStep, ProcessUnderstanding


def started_by_event(step: ProcessStep) -> bool:
    """Un passaggio che parte da un evento e non dal flusso: un sotto-processo a evento o una compensazione."""
    return step.type == "event_subprocess" or bool(step.compensates_step_id)


def _off_the_flow(step: ProcessStep, passed: set[str]) -> bool:
    """Un passaggio che nessun flusso del piano attraversa, perche' parte da un evento.

    Una compensazione sta fuori dal flusso (OMG BPMN 2.0, 10.6). Se pero' un flusso ci passa («se disdice si
    rimborsa, poi si chiude») chi racconta la svolge li': e' un passaggio come gli altri, e metterla a fianco
    perderebbe la strada che la raggiunge e quella che ne esce.
    """
    return started_by_event(step) and (step.type == "event_subprocess" or step.id not in passed)


def passed_through(process: ProcessUnderstanding) -> set[str]:
    """Gli elementi in cui un flusso entra e da cui un flusso esce."""
    drawn = [edge for edge in process.flow_edges if edge.kind == "sequence"]
    return {edge.source_id for edge in drawn} & {edge.target_id for edge in drawn}


def plan_is_a_graph(process: ProcessUnderstanding) -> bool:
    """Il piano collega ogni suo elemento con i flussi, e ha un inizio e una fine.

    E' la condizione per disegnarlo com'e'. Un piano che lascia anche un solo
    passaggio fuori dai flussi passa dal compilatore dei percorsi, che sa
    ricucire.
    """
    if not process.flow_edges or not process.steps:
        return False
    if not any(event.type == "start" for event in process.events) and not any(
        decision.gateway_type == "event_based" and decision.instantiate for decision in process.decisions
    ):
        return False
    known = (
        {step.id for step in process.steps}
        | {event.id for event in process.events}
        | {decision.id for decision in process.decisions}
        | {exception.id for exception in process.exceptions}
    )
    touched = {edge.source_id for edge in process.flow_edges if edge.kind == "sequence"} | {
        edge.target_id for edge in process.flow_edges if edge.kind == "sequence"
    }
    if not touched <= known:
        return False
    if not any(event.type == "end" for event in process.events):
        return False
    passed = passed_through(process)
    on_flow = [step.id for step in process.steps if not _off_the_flow(step, passed)]
    nodes = set(on_flow) | {event.id for event in process.events} | {
        decision.id for decision in process.decisions
    }
    if not nodes <= touched:
        return False
    # Ogni passaggio ha da dove arrivare e dove andare: un passaggio appeso e'
    # un piano da ricucire, non un grafo da copiare.
    return passed.issuperset(on_flow)


def compile_graph(
    process: ProcessUnderstanding,
    *,
    used_ids: set[str],
    registry: FlowRegistry,
    actor_lane_map: dict[str, str],
    gateway_by_decision_id: dict[str, BPMNFlowNode],
    process_by_element: dict[str, str],
) -> tuple[list[BPMNFlowNode], dict[str, str]]:
    """I nodi e i flussi del piano, uno per uno.

    Returns:
        I nodi, e per ogni id del piano il nodo compilato.
    """
    from backend.bpmn import compiler as c

    nodes: list[BPMNFlowNode] = []
    compiled: dict[str, str] = {}

    def lane_of(actor_ids: list[str]) -> str | None:
        return next((actor_lane_map[actor] for actor in actor_ids if actor in actor_lane_map), None)

    for event in process.events:
        node_type = {"start": "startEvent", "end": "endEvent"}.get(event.type)
        if node_type is None:
            node = c._event_node(event, used_ids)
        else:
            node = BPMNFlowNode(
                id=xml_id(event.id, node_type[0].upper() + node_type[1:], used_ids),
                type=node_type,
                name=event.label,
                **c._event_definition_fields(event, node_type, event.definition),
                sourceRefs=[source_ref_id("events", event.id)],
            )
        node.laneId = lane_of(event.actor_ids)
        node.processId = process_by_element.get(event.id)
        nodes.append(node)
        compiled[event.id] = node.id
        registry.map(event.id, node.id)

    # Un ciclo su un solo passaggio e' il marcatore di loop dell'attivita'
    # (OMG BPMN 2.0, 10.3.8: standardLoopCharacteristics).
    looping = {loop.repeated_steps[0] for loop in process.loops if len(loop.repeated_steps) == 1}
    # Un piano a cui DeliR ha dato ruoli o fasi viene dalle fonti, non da un
    # modello gia' disegnato: chi svolge il passaggio ne dice il tipo, e ogni
    # freccia dice da dove viene.
    shaped = process.has_structure
    performers = process.actors if shaped else []
    decisions = {decision.id for decision in process.decisions}
    passed = passed_through(process)
    for step in process.steps:
        if _off_the_flow(step, passed):
            continue
        node = BPMNFlowNode(
            id=xml_id(step.id, "Task", used_ids),
            type=c._task_type(step, performers),
            calledElement=step.called_process if step.type == "call_activity" else None,
            name=step.label,
            laneId=lane_for_step(step, process.actors, actor_lane_map),
            owner=c.actor_label(process.actors, step.actor_ids),
            loopCharacteristics="standardLoop" if step.id in looping else c._loop_characteristics(step),
            documentation=c.step_documentation(step, process.actors),
            sourceRefs=[source_ref_id("steps", step.id)],
            processId=process_by_element.get(step.id),
        )
        nodes.append(node)
        compiled[step.id] = node.id
        registry.map(step.id, node.id)

    for decision in process.decisions:
        gateway = c._place_gateway(
            decision,
            anchor_id=decision.id,
            lane_id=lane_of(decision.actor_ids),
            used_ids=used_ids,
            nodes=nodes,
            registry=registry,
            gateway_by_decision_id=gateway_by_decision_id,
            gateway_by_step_id={},
        )
        gateway.processId = process_by_element.get(decision.id)
        compiled[decision.id] = gateway.id

    for exception in process.exceptions:
        host = compiled.get(exception.attached_to_step_id or "")
        if host is None:
            continue
        definition, interrupting = c._exception_event_definition(exception)
        boundary = BPMNFlowNode(
            id=xml_id(exception.id, "BoundaryEvent", used_ids),
            type="boundaryEvent",
            name=exception.label,
            laneId=next((node.laneId for node in nodes if node.id == host), None),
            attachedToRef=host,
            processId=next((node.processId for node in nodes if node.id == host), None),
            cancelActivity=interrupting,
            eventDefinition=definition,
            eventConditionExpression=(exception.trigger or None) if definition == "conditional" else None,
            sourceRefs=[source_ref_id("exceptions", exception.id)],
        )
        nodes.append(boundary)
        compiled[exception.id] = boundary.id
        registry.map(exception.id, boundary.id)

    outcome_by_pair = {
        (decision.id, outcome.target_ref): outcome
        for decision in process.decisions
        for outcome in decision.outcome_details
        if outcome.target_ref
    }
    for edge in process.flow_edges:
        if edge.kind != "sequence":
            continue
        source, target = compiled.get(edge.source_id), compiled.get(edge.target_id)
        if not source or not target:
            continue
        origin = [source_ref_id("flow_edges", edge.id)] if shaped and edge.id else None
        flow = registry.add(source, target, name=edge.label or None, source_refs=origin)
        if flow is None:
            continue
        # Il nome che un modello gia' disegnato da' al flusso si vede, da qualunque nodo
        # parta. In un piano nato dalle fonti e' una frase che spiega la freccia: si
        # legge sulle uscite di una decisione, altrove riempirebbe il foglio di testo.
        flow.visibleName = bool(edge.label) and (process.drawn_elsewhere or edge.source_id in decisions)
        outcome = outcome_by_pair.get((edge.source_id, edge.target_id))
        if edge.condition and not (outcome and outcome.is_default):
            flow.conditionExpression = edge.condition
    return nodes, compiled


def unsynchronized_parallel_meetings(nodes: list[BPMNFlowNode], flows: list) -> list[str]:
    """Le attivita' raggiunte direttamente da piu' rami di uno stesso parallelo."""
    by_id = {node.id: node for node in nodes}
    successors: dict[str, list[str]] = {}
    for flow in flows:
        successors.setdefault(flow.sourceRef, []).append(flow.targetRef)

    def first_nodes_after(start: str) -> set[str]:
        """Dove arriva un ramo, attraversando cio' che non e' un gateway che sincronizza."""
        seen, stack, reached = set(), [start], set()
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            node = by_id.get(current)
            if node is None:
                continue
            if node.type in {"parallelGateway", "inclusiveGateway", "complexGateway"} and current != start:
                continue
            reached.add(current)
            stack.extend(successors.get(current, []))
        return reached

    warnings: list[str] = []
    for split in nodes:
        branches = successors.get(split.id, [])
        if split.type != "parallelGateway" or len(branches) < 2:
            continue
        reached = [first_nodes_after(branch) for branch in branches]
        shared = set.intersection(*reached) if reached else set()
        for node_id in shared:
            node = by_id.get(node_id)
            if node is not None and not node.type.endswith("Gateway"):
                warnings.append(
                    f"I rami del parallelo '{split.name or split.id}' arrivano a '{node.name or node.id}' "
                    "senza un join: l'attivita' partirebbe una volta per ramo."
                )
                break
    return warnings
