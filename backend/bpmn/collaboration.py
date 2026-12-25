"""Pools, lanes and message flows: turning the resolved topology into
`BPMNParticipant` / `BPMNLane` / `BPMNMessageFlow` records.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.bpmn._helpers import json_documentation, source_ref_id, xml_id
from backend.bpmn.models import BPMNFlowNode, BPMNLane, BPMNMessageFlow, BPMNParticipant
from backend.bpmn.topology import (
    PoolTopology,
    ResolvedPool,
    by_role,
    joined_by_sequence,
    pool_of_elements,
    resolve_pool_topology,
)
from backend.process_understanding import ProcessActor, ProcessStep, ProcessUnderstanding

@dataclass
class MessageFlowSpec:
    key: str
    label: str
    from_pool_key: str | None
    to_pool_key: str | None
    from_node_ref: str | None
    to_node_ref: str | None
    artifact: str | None


@dataclass
class CollaborationLayer:
    collaboration_id: str | None
    participants: list[BPMNParticipant]
    lanes: list[BPMNLane]
    lane_by_actor_id: dict[str, str]
    message_flow_specs: list[MessageFlowSpec]
    pool_id_by_key: dict[str, str]
    external_actor_ids: set[str]
    warnings: list[str] = field(default_factory=list)
    # The process of each plan element drawn in an expanded pool other than the
    # primary one. Empty unless the plan's topology is authoritative.
    process_by_element: dict[str, str] = field(default_factory=dict)


def build_collaboration_layer(
    process: ProcessUnderstanding,
    safe_process_id: str,
    used_ids: set[str],
    *,
    authoritative: bool = False,
) -> CollaborationLayer:
    """Build the BPMN collaboration structure from ProcessUnderstanding.

    Args:
        process: The source process model.
        safe_process_id: XML-safe identifier for the process.
        used_ids: Set of already-allocated IDs.

    Returns:
        A CollaborationLayer containing participants, lanes, and message flows.
    """
    resolved = resolve_pool_topology(
        topology=process.bpmn_topology,
        participants=process.participants,
        actors=process.actors,
        authoritative=authoritative,
        working_actor_ids=frozenset(actor_id for step in process.steps for actor_id in step.actor_ids),
    )
    if authoritative:
        resolved = joined_by_sequence(resolved, process)
    roles = process.structure.roles if process.structure and not authoritative else []
    if roles:
        resolved = by_role(resolved, roles, process.actors)
    if roles and resolved.primary_pool is not None and not resolved.is_collaboration:
        role_lanes, lane_of_actor = _lanes_for_primary_pool(resolved, resolved.primary_pool, process.actors, used_ids)
        return CollaborationLayer(
            collaboration_id=None,
            participants=[],
            lanes=role_lanes,
            lane_by_actor_id=lane_of_actor,
            message_flow_specs=[],
            pool_id_by_key={},
            external_actor_ids=set(),
            warnings=list(resolved.warnings),
        )
    if not resolved.is_collaboration or resolved.primary_pool is None:
        lanes = build_lanes(process.actors, used_ids)
        return CollaborationLayer(
            collaboration_id=None,
            participants=[],
            lanes=lanes,
            lane_by_actor_id=lane_by_actor_id(process.actors, lanes),
            message_flow_specs=[],
            pool_id_by_key={},
            external_actor_ids=set(),
            warnings=list(resolved.warnings),
        )

    primary = resolved.primary_pool
    pool_id_by_key: dict[str, str] = {}
    participants: list[BPMNParticipant] = []
    process_by_pool: dict[str, str] = {}
    for pool in resolved.pools:
        participant_id = xml_id(pool.participant_id or pool.label or pool.key, "Participant", used_ids)
        pool_id_by_key[pool.key] = participant_id
        process_ref = safe_process_id if pool.is_primary else None
        if authoritative and not pool.is_primary and pool.rendering == "expanded":
            # Another participant whose own process the model draws.
            process_ref = xml_id(f"{safe_process_id}_{pool.key}", "Process", used_ids)
            process_by_pool[pool.key] = process_ref
        participants.append(
            BPMNParticipant(
                id=participant_id,
                name=pool.label,
                processRef=process_ref,
                isExternal=pool.is_external and not pool.is_primary,
                rendering=pool.rendering,
                sourceRefs=[source_ref_id("bpmn_topology", pool.key)],
            )
        )

    if authoritative:
        # Exactly the declared lanes, each in its own pool's process.
        lanes = []
        actor_lane_map: dict[str, str] = {}
        for lane in resolved.lanes:
            lane_id = xml_id(lane.key or lane.label, "Lane", used_ids)
            lanes.append(
                BPMNLane(
                    id=lane_id,
                    name=lane.label,
                    processId=process_by_pool.get(lane.pool_key),
                    sourceRefs=[source_ref_id("bpmn_topology", lane.key)],
                )
            )
            for actor_id in lane.actor_ids:
                actor_lane_map.setdefault(actor_id, lane_id)
    else:
        lanes, actor_lane_map = _lanes_for_primary_pool(resolved, primary, process.actors, used_ids)
        _add_lanes_for_unplaced_performers(process, resolved, primary, lanes, actor_lane_map, used_ids)
    process_by_element = {
        element_id: process_by_pool[pool_key]
        for element_id, pool_key in (pool_of_elements(process, resolved).items() if process_by_pool else ())
        if pool_key in process_by_pool
    }
    external_actor_ids = {
        actor_id
        for actor_id, pool_key in resolved.actor_to_pool.items()
        if pool_key != primary.key and pool_key not in process_by_pool
    }
    specs = [
        MessageFlowSpec(
            key=flow.key,
            label=flow.label,
            from_pool_key=flow.from_pool_key,
            to_pool_key=flow.to_pool_key,
            from_node_ref=flow.from_node_ref,
            to_node_ref=flow.to_node_ref,
            artifact=flow.artifact,
        )
        for flow in resolved.message_flows
    ]
    return CollaborationLayer(
        collaboration_id=xml_id(f"Collaboration_{safe_process_id}", "Collaboration", used_ids),
        participants=participants,
        lanes=lanes,
        lane_by_actor_id=actor_lane_map,
        message_flow_specs=specs,
        pool_id_by_key=pool_id_by_key,
        external_actor_ids=external_actor_ids,
        warnings=list(resolved.warnings),
        process_by_element=process_by_element,
    )


def _lanes_for_primary_pool(
    resolved: PoolTopology,
    primary: ResolvedPool,
    actors: list[ProcessActor],
    used_ids: set[str],
) -> tuple[list[BPMNLane], dict[str, str]]:
    """Generate BPMN lanes for the primary pool.

    Args:
        resolved: The resolved pool topology.
        primary: The primary (modeled) pool.
        actors: List of all process actors.
        used_ids: Set of already-allocated IDs.

    Returns:
        A tuple of (lanes list, actor-to-lane-id mapping).
    """
    actor_lane_map: dict[str, str] = {}
    lanes: list[BPMNLane] = []
    primary_lanes = [lane for lane in resolved.lanes if lane.pool_key == primary.key]
    if primary_lanes:
        for lane in primary_lanes:
            lane_id = xml_id(lane.key or lane.label, "Lane", used_ids)
            lanes.append(
                BPMNLane(
                    id=lane_id,
                    name=lane.label,
                    sourceRefs=[source_ref_id("bpmn_topology", lane.key)],
                )
            )
            for actor_id in lane.actor_ids:
                actor_lane_map.setdefault(actor_id, lane_id)
        return lanes, actor_lane_map

    actor_labels = {actor.id: actor.label for actor in actors}
    for actor_id in primary.actor_ids:
        label = actor_labels.get(actor_id, actor_id)
        if not label.strip():
            continue
        lane_id = xml_id(actor_id or label, "Lane", used_ids)
        lanes.append(BPMNLane(id=lane_id, name=label, sourceRefs=[source_ref_id("actors", actor_id)]))
        actor_lane_map[actor_id] = lane_id
    return lanes, actor_lane_map


def _add_lanes_for_unplaced_performers(
    process: ProcessUnderstanding,
    resolved: PoolTopology,
    primary: ResolvedPool,
    lanes: list[BPMNLane],
    actor_lane_map: dict[str, str],
    used_ids: set[str],
) -> None:
    """Give a lane in the primary pool to every internal role that does work but has none.

    The topology is drawn voice by voice, and a role only one voice names (the
    employee who fills in the report form) can end up in no lane at all. Its
    tasks then float outside every lane, and the handoff from it is invisible.
    Systems and outside parties are not lanes of the company's process.
    """
    actors = {actor.id: actor for actor in process.actors if actor.id}

    def can_have_a_lane(actor_id: str) -> bool:
        actor = actors.get(actor_id)
        return (
            actor is not None
            and bool(actor.label.strip())
            and actor.kind not in {"system", "external_party"}
            and resolved.actor_to_pool.get(actor_id, primary.key) == primary.key
        )

    # Per ogni passaggio fuori da ogni corsia, il primo dei suoi attori che puo'
    # averne una: "registro, tecnico" e' lavoro del tecnico, non del registro.
    unplaced = [
        next((actor_id for actor_id in step.actor_ids if can_have_a_lane(actor_id)), None)
        for step in process.steps
        if step.actor_ids and not any(actor_id in actor_lane_map for actor_id in step.actor_ids)
    ]
    for actor_id in dict.fromkeys(item for item in unplaced if item):
        actor = actors[actor_id]
        if actor_id in actor_lane_map:
            continue
        lane_id = xml_id(actor_id, "Lane", used_ids)
        lanes.append(BPMNLane(id=lane_id, name=actor.label, sourceRefs=[source_ref_id("actors", actor_id)]))
        actor_lane_map[actor_id] = lane_id


def build_lanes(actors: list[ProcessActor], used_ids: set[str]) -> list[BPMNLane]:
    """Build BPMN lanes from a list of process actors.

    Args:
        actors: List of ProcessActor instances.
        used_ids: Set of already-allocated IDs.

    Returns:
        A list of BPMNLane instances, one per named actor (`bound_lanes` in
        `phases.py` keeps each drawing readable).
    """
    return [
        BPMNLane(
            id=xml_id(actor.id or actor.label, "Lane", used_ids),
            name=actor.label,
            sourceRefs=[source_ref_id("actors", actor.id)],
        )
        for actor in actors
        if actor.label.strip()
    ]


def lane_by_actor_id(actors: list[ProcessActor], lanes: list[BPMNLane]) -> dict[str, str]:
    """Build a mapping from actor IDs to their assigned lane IDs.

    Args:
        actors: List of ProcessActor instances.
        lanes: List of BPMNLane instances with traceability references.

    Returns:
        A dictionary mapping actor IDs to lane IDs.
    """
    lane_by_source_ref: dict[str, str] = {}
    for lane in lanes:
        for ref in lane.sourceRefs:
            lane_by_source_ref[ref] = lane.id
    return {
        actor.id: lane_by_source_ref[source_ref_id("actors", actor.id)]
        for actor in actors
        if source_ref_id("actors", actor.id) in lane_by_source_ref
    }


def lane_for_step(
    step: ProcessStep,
    actors: list[ProcessActor],
    actor_lane_map: dict[str, str],
) -> str | None:
    """Determine which lane a process step belongs to.

    Args:
        step: The ProcessStep to place.
        actors: List of all process actors.
        actor_lane_map: Mapping from actor IDs to lane IDs.

    Returns:
        The lane ID for the step, or None if no actor match is found.
    """
    for actor_id in step.actor_ids:
        if actor_id in actor_lane_map:
            return actor_lane_map[actor_id]
    return None


def populate_lane_refs(lanes: list[BPMNLane], nodes: list[BPMNFlowNode]) -> None:
    """Populate each lane's flowNodeRefs list with nodes assigned to it.

    Args:
        lanes: List of BPMNLane instances to update.
        nodes: List of BPMNFlowNode instances with laneId assignments.
    """
    lane_by_id = {lane.id: lane for lane in lanes}
    for node in nodes:
        if node.laneId and node.laneId in lane_by_id and node.id not in lane_by_id[node.laneId].flowNodeRefs:
            lane_by_id[node.laneId].flowNodeRefs.append(node.id)


def step_is_external_only(step: ProcessStep, external_actor_ids: set[str]) -> bool:
    """Check if a step is performed exclusively by external actors.

    Args:
        step: The ProcessStep to check.
        external_actor_ids: Set of actor IDs considered external.

    Returns:
        True if all step actors are external, False otherwise.
    """
    if not external_actor_ids or not step.actor_ids:
        return False
    return all(actor_id in external_actor_ids for actor_id in step.actor_ids)


def finalize_message_flows(
    *,
    collaboration: CollaborationLayer,
    step_node_by_original_id: dict[str, str],
    node_ids: set[str],
    used_ids: set[str],
    warnings: list[str],
    process_of_node: dict[str, str] | None = None,
) -> list[BPMNMessageFlow]:
    """Resolve message flow specifications into concrete BPMN message flows.

    Args:
        collaboration: The collaboration layer with message flow specs.
        step_node_by_original_id: Mapping from original step IDs to compiled node IDs.
        node_ids: Set of all valid node IDs in the model.
        used_ids: Set of already-allocated IDs.
        warnings: List to append warnings to.

    Returns:
        A list of resolved BPMNMessageFlow instances.
    """
    result: list[BPMNMessageFlow] = []
    # Every flow node lives in the one process, owned by the primary pool; a
    # participant endpoint is its own pool. BPMN allows message flows only
    # between different pools: one from a step to the pool that contains it
    # cannot be drawn either, and the layout failed on it ("Nessun percorso
    # ortogonale") with a plan Gemini extracted for the Facility golden case.
    participant_ids = {participant.id for participant in collaboration.participants}
    primary_id = next(
        (participant.id for participant in collaboration.participants if participant.processRef), None
    )
    participant_by_process = {
        participant.processRef: participant.id for participant in collaboration.participants if participant.processRef
    }
    process_of_node = process_of_node or {}

    def pool_of(ref: str) -> str | None:
        if ref in participant_ids:
            return ref
        owner = participant_by_process.get(process_of_node.get(ref, ""))
        return owner if owner is not None else primary_id

    for spec in collaboration.message_flow_specs:
        source_ref = _message_endpoint(
            spec.from_node_ref, spec.from_pool_key, collaboration, step_node_by_original_id, node_ids
        )
        target_ref = _message_endpoint(
            spec.to_node_ref, spec.to_pool_key, collaboration, step_node_by_original_id, node_ids
        )
        if not source_ref or not target_ref or source_ref == target_ref:
            warnings.append(
                f"Message flow '{spec.label}' non collegato: estremi non risolti nel modello BPMN."
            )
            continue
        if pool_of(source_ref) == pool_of(target_ref):
            warnings.append(
                f"Message flow '{spec.label}' scartato: collega due elementi dello stesso pool, "
                "e in BPMN un messaggio passa solo fra pool diversi."
            )
            continue
        result.append(
            BPMNMessageFlow(
                id=xml_id(spec.key or f"MessageFlow_{len(result) + 1}", "MessageFlow", used_ids),
                sourceRef=source_ref,
                targetRef=target_ref,
                name=spec.label,
                documentation=json_documentation(
                    "message_flow", {"artifact": spec.artifact, "label": spec.label}
                ),
                sourceRefs=[source_ref_id("bpmn_topology", spec.key)],
            )
        )
    return result


def _message_endpoint(
    node_ref: str | None,
    pool_key: str | None,
    collaboration: CollaborationLayer,
    step_node_by_original_id: dict[str, str],
    node_ids: set[str],
) -> str | None:
    """Resolve a message flow endpoint to a concrete node or pool ID.

    Args:
        node_ref: Optional reference to a specific node.
        pool_key: Optional key of a pool participant.
        collaboration: The collaboration layer with pool mappings.
        step_node_by_original_id: Mapping from original step IDs to compiled node IDs.
        node_ids: Set of all valid node IDs.

    Returns:
        The resolved endpoint ID, or None if unresolvable.
    """
    if node_ref:
        if node_ref in node_ids:
            return node_ref
        mapped = step_node_by_original_id.get(node_ref)
        if mapped:
            return mapped
    if pool_key and pool_key in collaboration.pool_id_by_key:
        return collaboration.pool_id_by_key[pool_key]
    return None
