"""Deterministic resolution of BPMN collaboration topology.

`ProcessUnderstanding` carries three overlapping descriptions of "who takes
part": `actors`, `participants` (with a `bpmn_container` classification) and an
optional `bpmn_topology` (explicit pool / lane / message-flow candidates from the
modelling LLM). The BPMN compiler needs a single normalised view of that:

- which pools exist,
- which one is the modelled ("primary") process,
- which actors sit in which pool,
- which lanes partition the primary pool,
- which message flows cross pool boundaries.

This module owns that reconciliation as pure functions over the source model.
No id allocation, no XML, no side effects: the compiler turns the result into
`BPMNParticipant` / `BPMNMessageFlow` / `BPMNLane` records.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Literal

from backend.process_understanding import (
    BpmnParticipantTopology,
    ProcessActor,
    ProcessDecision,
    ProcessEvent,
    ProcessParticipant,
    ProcessRole,
    ProcessStep,
    ProcessUnderstanding,
)

PoolRendering = Literal["expanded", "black_box", "out_of_scope"]

_EXTERNAL_ACTOR_KINDS = {"external_party"}


@dataclass(frozen=True)
class ResolvedLane:
    key: str
    label: str
    pool_key: str
    actor_ids: tuple[str, ...]


@dataclass(frozen=True)
class ResolvedPool:
    key: str
    label: str
    actor_ids: tuple[str, ...]
    is_primary: bool
    is_external: bool
    rendering: PoolRendering
    participant_id: str | None = None


@dataclass(frozen=True)
class ResolvedMessageFlow:
    key: str
    label: str
    from_pool_key: str | None
    to_pool_key: str | None
    from_node_ref: str | None
    to_node_ref: str | None
    artifact: str | None


@dataclass
class PoolTopology:
    pools: tuple[ResolvedPool, ...]
    lanes: tuple[ResolvedLane, ...]
    message_flows: tuple[ResolvedMessageFlow, ...]
    actor_to_pool: dict[str, str]
    warnings: list[str] = field(default_factory=list)
    # The plan states its pools as a model would (an imported BPMN, a plan that
    # describes the whole graph): they are drawn as declared, even a single one.
    authoritative: bool = False

    @property
    def is_collaboration(self) -> bool:
        return len(self.pools) >= 2 or (self.authoritative and len(self.pools) == 1)

    @property
    def primary_pool(self) -> ResolvedPool | None:
        return next((pool for pool in self.pools if pool.is_primary), None)

    def pool_for_actor(self, actor_id: str) -> str | None:
        """Look up which pool an actor belongs to.

        Args:
            actor_id: The actor ID to look up.

        Returns:
            The pool key for the actor, or None if not found.
        """
        return self.actor_to_pool.get(actor_id)


def resolve_pool_topology(
    *,
    topology: BpmnParticipantTopology | None,
    participants: list[ProcessParticipant],
    actors: list[ProcessActor],
    authoritative: bool = False,
    working_actor_ids: frozenset[str] = frozenset(),
) -> PoolTopology:
    """Reconcile pool/lane/message-flow intent into one normalised topology.

    `working_actor_ids` are the actors that carry out steps of the process: a
    black-box pool whose actors do some of the work is part of the company.

    `authoritative` keeps the pools and lanes exactly as declared: no folding of
    internal pools, no merging of lanes. It is for plans that state their
    topology as a model does, not for plans extracted voice by voice.

    Precedence: an explicit `bpmn_topology.pools` wins; otherwise pools are
    derived from `participants` whose `bpmn_container` is pool-like; otherwise
    from `actors` classified as external parties. When fewer than two pools can
    be identified the result still carries lanes/message-flows but
    `is_collaboration` is False and the compiler keeps single-process rendering.
    """
    actor_ids = {actor.id for actor in actors if actor.id}
    if topology is not None and topology.pools:
        return _resolve_from_topology(topology, actor_ids, authoritative=authoritative, working_actor_ids=working_actor_ids)
    if any(_participant_is_pool(item) for item in participants):
        return _resolve_from_participants(participants, actors, actor_ids)
    return _resolve_from_actors(actors, actor_ids)


def by_role(resolved: PoolTopology, roles: list[ProcessRole], actors: list[ProcessActor]) -> PoolTopology:
    """The same topology read by role: one lane per internal role, one pool per outside party.

    The roles are decided once on the whole plan (`agents/plan_structure.py`);
    the pools and lanes each voice described only say how that voice names them.
    A system is never a role, so it never becomes a lane.
    """
    known = {actor.id for actor in actors}
    internal = {role.id: tuple(a for a in role.actor_ids if a in known) for role in roles if not role.external}
    outside = {role.id: tuple(a for a in role.actor_ids if a in known) for role in roles if role.external}
    label = {role.id: role.label for role in roles}
    primary = resolved.primary_pool or ResolvedPool(
        key="__primary__", label="Processo interno", actor_ids=(), is_primary=True, is_external=False, rendering="expanded",
    )
    primary = replace(primary, actor_ids=tuple(actor for members in internal.values() for actor in members))
    lanes = tuple(
        ResolvedLane(key=role, label=label[role], pool_key=primary.key, actor_ids=members)
        for role, members in internal.items() if members
    )
    placed = set(primary.actor_ids) | {actor for members in outside.values() for actor in members}
    pools = [primary]
    pools += [
        ResolvedPool(
            key=role, label=label[role], actor_ids=members, is_primary=False, is_external=True, rendering="black_box",
        )
        for role, members in outside.items() if members
    ]
    # A pool that names no actor of any role (an outside system, a company the
    # roles do not cover) stays as declared.
    pools += [
        pool for pool in resolved.pools
        if not pool.is_primary and pool.is_external and not placed & set(pool.actor_ids)
    ]
    actor_to_pool = _actor_pool_index(pools)
    kept = {pool.key for pool in pools}
    moved = {
        pool.key: next((actor_to_pool[actor] for actor in pool.actor_ids if actor in actor_to_pool), primary.key)
        for pool in resolved.pools if pool.key not in kept
    }

    def new_key(key: str | None) -> str | None:
        return moved.get(key, key) if key is not None else None

    return replace(
        resolved,
        pools=tuple(pools),
        lanes=lanes,
        actor_to_pool=actor_to_pool,
        message_flows=tuple(
            replace(flow, from_pool_key=new_key(flow.from_pool_key), to_pool_key=new_key(flow.to_pool_key))
            for flow in resolved.message_flows
        ),
    )


def pool_of_elements(process: ProcessUnderstanding, resolved: PoolTopology) -> dict[str, str]:
    """The pool whose process draws each step, event, decision and exception.

    An element belongs where its performer works: the pool of their lane, which
    is where the element is placed, or else the pool that lists them. One that
    names nobody drawn (a gateway, an end event, the work of a black box) belongs
    where the flow reaches it from, or else where it leads: left in the primary
    pool it would break the flow of another.
    """
    primary = resolved.primary_pool
    if primary is None:
        return {}
    drawn = {pool.key for pool in resolved.pools if pool.is_primary or pool.rendering == "expanded"}
    by_lane: dict[str, str] = {}
    for lane in resolved.lanes:
        for actor_id in lane.actor_ids:
            by_lane.setdefault(actor_id, lane.pool_key if lane.pool_key in drawn else primary.key)
    by_pool = {actor_id: pool for actor_id, pool in resolved.actor_to_pool.items() if pool in drawn}
    owner: dict[str, str] = {}
    elements: list[ProcessStep | ProcessEvent | ProcessDecision] = [*process.steps, *process.events, *process.decisions]
    for element in elements:
        homes = [home[actor_id] for home in (by_lane, by_pool) for actor_id in element.actor_ids if actor_id in home]
        if homes:
            owner[element.id] = homes[0]
    sequences = [(edge.source_id, edge.target_id) for edge in process.flow_edges if edge.kind == "sequence"]
    hosts = [(item.attached_to_step_id, item.id) for item in process.exceptions if item.attached_to_step_id]
    links = [*hosts, *sequences, *((target, source) for source, target in sequences)]
    found = True
    while found:
        found = False
        for known, unowned in links:
            if known in owner and unowned not in owner:
                owner[unowned], found = owner[known], True
    return owner


def joined_by_sequence(resolved: PoolTopology, process: ProcessUnderstanding) -> PoolTopology:
    """Pools the work passes through directly become lanes of one pool.

    A sequence flow cannot leave its pool (OMG BPMN 2.0, 7.6.1). When the sources
    tell a single thread that goes from the customer to the company and back,
    separate processes would need starts, waits and ends nobody told: one process
    with a lane for each party keeps every told step and adds nothing. Pools that
    only exchange messages stay pools.
    """
    owner = pool_of_elements(process, resolved)
    group = {pool.key: pool.key for pool in resolved.pools}
    for edge in process.flow_edges:
        ends = owner.get(edge.source_id), owner.get(edge.target_id)
        if edge.kind != "sequence" or None in ends:
            continue
        kept, merged = (group[end] for end in ends if end is not None)
        group = {key: kept if value == merged else value for key, value in group.items()}
    members = {pool.key: [other for other in resolved.pools if group[other.key] == group[pool.key]] for pool in resolved.pools}
    if all(len(together) == 1 for together in members.values()):
        return resolved

    head = {key: next((p for p in together if p.is_primary), together[0]).key for key, together in members.items()}
    pools: list[ResolvedPool] = []
    lanes: list[ResolvedLane] = []
    warnings = list(resolved.warnings)
    placed = {actor for lane in resolved.lanes for actor in lane.actor_ids}
    for pool in resolved.pools:
        together = members[pool.key]
        own_lanes = [lane for lane in resolved.lanes if lane.pool_key == pool.key]
        lanes += [replace(lane, pool_key=head[pool.key]) for lane in own_lanes]
        if len(together) == 1:
            pools.append(pool)
            continue
        others = tuple(actor for actor in pool.actor_ids if actor not in placed)
        if others:
            lanes.append(ResolvedLane(key=pool.key, label=pool.label, pool_key=head[pool.key], actor_ids=others))
        if head[pool.key] == pool.key:
            pools.append(replace(
                pool, label=process.title or pool.label, participant_id=None,
                actor_ids=tuple(actor for one in together for actor in one.actor_ids),
            ))
            names = ", ".join(one.label for one in together)
            warnings.append(f"Il lavoro passa direttamente fra {names}: sono corsie dello stesso processo.")
    return replace(
        resolved,
        pools=tuple(pools),
        lanes=tuple(lanes),
        actor_to_pool=_actor_pool_index(pools),
        # What two parties of the same process pass each other is already the flow between their lanes.
        message_flows=tuple(
            replace(flow, from_pool_key=head.get(flow.from_pool_key or ""), to_pool_key=head.get(flow.to_pool_key or ""))
            for flow in resolved.message_flows
            if not (flow.from_pool_key and flow.to_pool_key and head.get(flow.from_pool_key) == head.get(flow.to_pool_key))
        ),
        warnings=warnings,
    )


# --- topology-driven -------------------------------------------------------


def _resolve_from_topology(
    topology: BpmnParticipantTopology,
    actor_ids: set[str],
    *,
    authoritative: bool = False,
    working_actor_ids: frozenset[str] = frozenset(),
) -> PoolTopology:
    warnings: list[str] = []
    external_participant_ids = set(topology.black_box_participant_ids) | set(
        topology.out_of_scope_participant_ids
    )

    raw_pools: list[ResolvedPool] = []
    for pool in topology.pools:
        known_actor_ids = tuple(
            actor_id for actor_id in pool.actor_ids if actor_id in actor_ids
        )
        unknown = [actor_id for actor_id in pool.actor_ids if actor_id not in actor_ids]
        if unknown:
            warnings.append(
                f"Pool '{pool.label}' cita attori non definiti: {', '.join(sorted(unknown))}."
            )
        # Black box says how a pool is drawn, not whose it is. A black-box
        # participant is outside the company unless its people carry out steps
        # of the process: then it is an office whose work is being mapped.
        is_external = bool(pool.is_external) or (
            pool.participant_id in external_participant_ids
            and not any(actor_id in working_actor_ids for actor_id in pool.actor_ids)
        )
        rendering: PoolRendering = pool.rendering_intent
        if pool.participant_id in topology.out_of_scope_participant_ids:
            rendering = "out_of_scope"
        elif pool.participant_id in topology.black_box_participant_ids:
            rendering = "black_box"
        raw_pools.append(
            ResolvedPool(
                key=pool.id,
                label=pool.label or pool.id,
                actor_ids=known_actor_ids,
                is_primary=False,
                is_external=is_external,
                rendering=rendering,
                participant_id=pool.participant_id,
            )
        )

    pools, folded = (
        (_mark_primary(raw_pools), {}) if authoritative else _fold_internal_pools(_mark_primary(raw_pools))
    )
    actor_to_pool = _actor_pool_index(pools)

    lanes: list[ResolvedLane] = []
    pool_keys = {pool.key for pool in pools}
    seen_lanes: set[tuple[str, frozenset[str]]] = set()
    for lane in topology.lanes:
        pool_key = folded.get(lane.pool_id, lane.pool_id)
        if pool_key not in pool_keys:
            warnings.append(
                f"Lane '{lane.label}' collegata a pool non definito: {lane.pool_id}."
            )
            continue
        lane_actor_ids = tuple(actor_id for actor_id in lane.actor_ids if actor_id in actor_ids)
        # Due voci che descrivono lo stesso ruolo danno due corsie con gli
        # stessi attori: e' una corsia sola.
        signature = (pool_key, frozenset(lane_actor_ids))
        if lane_actor_ids and signature in seen_lanes and not authoritative:
            continue
        seen_lanes.add(signature)
        lanes.append(
            ResolvedLane(
                key=lane.id,
                label=lane.label if authoritative else (lane.label or lane.id),
                pool_key=pool_key,
                actor_ids=lane_actor_ids,
            )
        )

    message_flows = _resolve_message_flows(
        topology,
        pool_by_participant={
            **folded_participants(raw_pools, folded),
            **{pool.participant_id: pool.key for pool in pools if pool.participant_id},
        },
        pool_by_actor=actor_to_pool,
        warnings=warnings,
        authoritative=authoritative,
    )
    return PoolTopology(
        pools=tuple(pools),
        lanes=tuple(lanes),
        message_flows=message_flows,
        actor_to_pool=actor_to_pool,
        warnings=warnings,
        authoritative=authoritative,
    )


def _resolve_message_flows(
    topology: BpmnParticipantTopology,
    *,
    pool_by_participant: dict[str, str],
    pool_by_actor: dict[str, str],
    warnings: list[str],
    authoritative: bool = False,
) -> tuple[ResolvedMessageFlow, ...]:
    resolved: list[ResolvedMessageFlow] = []
    for flow in topology.message_flows:
        from_pool = _pool_for_message_end(
            flow.from_participant_id, flow.from_actor_id, pool_by_participant, pool_by_actor
        )
        to_pool = _pool_for_message_end(
            flow.to_participant_id, flow.to_actor_id, pool_by_participant, pool_by_actor
        )
        if from_pool is None and to_pool is None:
            warnings.append(
                f"Message flow '{flow.label}' senza pool sorgente o destinazione risolvibile."
            )
        resolved.append(
            ResolvedMessageFlow(
                key=flow.id,
                # A message the model leaves unnamed stays unnamed: its id is no name.
                label=flow.label if authoritative else (flow.label or flow.id),
                from_pool_key=from_pool,
                to_pool_key=to_pool,
                from_node_ref=flow.source_ref,
                to_node_ref=flow.target_ref,
                artifact=flow.artifact,
            )
        )
    return tuple(resolved)


def _pool_for_message_end(
    participant_id: str | None,
    actor_id: str | None,
    pool_by_participant: dict[str, str],
    pool_by_actor: dict[str, str],
) -> str | None:
    if participant_id and participant_id in pool_by_participant:
        return pool_by_participant[participant_id]
    if actor_id and actor_id in pool_by_actor:
        return pool_by_actor[actor_id]
    return None


# --- participant-driven --------------------------------------------------


def _participant_is_pool(participant: ProcessParticipant) -> bool:
    return participant.bpmn_container in {"pool", "black_box"}


def _resolve_from_participants(
    participants: list[ProcessParticipant],
    actors: list[ProcessActor],
    actor_ids: set[str],
) -> PoolTopology:
    warnings: list[str] = []
    actor_by_id = {actor.id: actor for actor in actors}
    lane_participants = [
        item for item in participants if item.bpmn_container == "lane"
    ]

    raw_pools: list[ResolvedPool] = []
    for participant in participants:
        if not _participant_is_pool(participant):
            continue
        pool_actor_ids = tuple(
            actor_id
            for actor_id in ([participant.actor_id] if participant.actor_id else [])
            if actor_id in actor_ids
        )
        rendering: PoolRendering = (
            "black_box"
            if participant.bpmn_container == "black_box"
            else "expanded"
        )
        actor = actor_by_id.get(participant.actor_id or "")
        is_external = participant.bpmn_container == "black_box" or (
            actor is not None and actor.kind in _EXTERNAL_ACTOR_KINDS
        )
        raw_pools.append(
            ResolvedPool(
                key=participant.id,
                label=participant.label or participant.id,
                actor_ids=pool_actor_ids,
                is_primary=False,
                is_external=is_external,
                rendering=rendering,
                participant_id=participant.id,
            )
        )

    # A plan may classify the external party correctly while omitting the
    # obvious internal pool. Never promote that black box to the process pool:
    # synthesize the enclosing pool for the internal actors and their lanes.
    if raw_pools and not any(not pool.is_external for pool in raw_pools):
        external_actor_ids = {actor_id for pool in raw_pools for actor_id in pool.actor_ids}
        internal_actors = [
            actor for actor in actors
            if actor.id not in external_actor_ids and actor.kind not in _EXTERNAL_ACTOR_KINDS
        ]
        if internal_actors:
            organization = next((actor for actor in internal_actors if actor.kind == "organization"), None)
            raw_pools.insert(0, ResolvedPool(
                key="__primary__",
                label=organization.label if organization else "Processo interno",
                actor_ids=tuple(actor.id for actor in internal_actors),
                is_primary=False,
                is_external=False,
                rendering="expanded",
            ))

    # Lane participants that name a parent pool attach their actor to that pool.
    for lane_participant in lane_participants:
        parent = lane_participant.parent_pool_id
        if not parent or not lane_participant.actor_id:
            continue
        for index, pool in enumerate(raw_pools):
            if pool.key == parent and lane_participant.actor_id in actor_ids:
                raw_pools[index] = ResolvedPool(
                    key=pool.key,
                    label=pool.label,
                    actor_ids=tuple(
                        dict.fromkeys((*pool.actor_ids, lane_participant.actor_id))
                    ),
                    is_primary=pool.is_primary,
                    is_external=pool.is_external,
                    rendering=pool.rendering,
                    participant_id=pool.participant_id,
                )

    pools = _mark_primary(raw_pools)
    actor_to_pool = _actor_pool_index(pools)

    primary_key = _primary_key(pools)
    pool_keys = {pool.key for pool in pools}
    resolved_lanes: list[ResolvedLane] = []
    for lane_participant in lane_participants:
        parent = lane_participant.parent_pool_id
        if parent and parent not in pool_keys:
            warnings.append(
                f"Lane '{lane_participant.label or lane_participant.id}' collegata a pool non definito: {parent}."
            )
            parent = None
        resolved_lanes.append(
            ResolvedLane(
                key=lane_participant.id,
                label=lane_participant.label or lane_participant.id,
                pool_key=parent or primary_key,
                actor_ids=(lane_participant.actor_id,)
                if lane_participant.actor_id in actor_ids
                else (),
            )
        )
    lanes = tuple(resolved_lanes)
    return PoolTopology(
        pools=tuple(pools),
        lanes=lanes,
        message_flows=(),
        actor_to_pool=actor_to_pool,
        warnings=warnings,
    )


# --- actor-driven -------------------------------------------------------


def _resolve_from_actors(
    actors: list[ProcessActor],
    actor_ids: set[str],
) -> PoolTopology:
    external = [actor for actor in actors if actor.kind in _EXTERNAL_ACTOR_KINDS]
    internal = [actor for actor in actors if actor.kind not in _EXTERNAL_ACTOR_KINDS]
    if not external or not internal:
        return PoolTopology(
            pools=(), lanes=(), message_flows=(), actor_to_pool={}, warnings=[]
        )

    primary = ResolvedPool(
        key="__primary__",
        label="Processo interno",
        actor_ids=tuple(actor.id for actor in internal),
        is_primary=True,
        is_external=False,
        rendering="expanded",
    )
    pools = [primary]
    for actor in external:
        pools.append(
            ResolvedPool(
                key=actor.id,
                label=actor.label or actor.id,
                actor_ids=(actor.id,),
                is_primary=False,
                is_external=True,
                rendering="black_box",
            )
        )
    return PoolTopology(
        pools=tuple(pools),
        lanes=(),
        message_flows=(),
        actor_to_pool=_actor_pool_index(pools),
        warnings=[],
    )


# --- shared helpers ----------------------------------------------------


def _mark_primary(pools: list[ResolvedPool]) -> list[ResolvedPool]:
    """Pick the pool that hosts the modelled process and normalise the rest.

    Preference order: an expanded non-external pool, then the pool with the most
    internal actors, then declaration order.
    """
    if not pools:
        return []

    def internal_actor_count(pool: ResolvedPool) -> int:
        return len(pool.actor_ids) if not pool.is_external else 0

    ranked = sorted(
        range(len(pools)),
        key=lambda index: (
            pools[index].rendering == "expanded" and not pools[index].is_external,
            internal_actor_count(pools[index]),
            -index,
        ),
        reverse=True,
    )
    primary_index = ranked[0]
    result: list[ResolvedPool] = []
    for index, pool in enumerate(pools):
        is_primary = index == primary_index
        result.append(
            ResolvedPool(
                key=pool.key,
                label=pool.label,
                actor_ids=pool.actor_ids,
                is_primary=is_primary,
                is_external=pool.is_external and not is_primary,
                rendering="expanded" if is_primary else pool.rendering,
                participant_id=pool.participant_id,
            )
        )
    return result


def _fold_internal_pools(pools: list[ResolvedPool]) -> tuple[list[ResolvedPool], dict[str, str]]:
    """Every internal pool joins the primary one: an organisation is one pool.

    The plan is extracted voice by voice and each voice may draw its own pool
    for its own office ("Direzione" beside "Sede"). In an AS-IS of one company
    those are lanes of the same process; a separate pool would cut every
    handoff into a message flow and leave its tasks outside any lane.

    Returns:
        The remaining pools, and the primary key for each folded pool key.
    """
    primary = next((pool for pool in pools if pool.is_primary), None)
    if primary is None:
        return pools, {}
    # Un ufficio interno resta parte del processo anche quando il modello lo ha
    # chiamato black box: i suoi passaggi sono lavoro dell'azienda. Fuori restano
    # solo gli esterni e cio' che e' dichiarato fuori perimetro.
    folded = {
        pool.key: primary.key
        for pool in pools
        if not pool.is_primary and not pool.is_external and pool.rendering != "out_of_scope"
    }
    if not folded:
        return pools, {}
    merged_actor_ids = tuple(
        dict.fromkeys(
            actor_id
            for pool in pools
            if pool.is_primary or pool.key in folded
            for actor_id in pool.actor_ids
        )
    )
    result = [
        ResolvedPool(
            key=pool.key,
            label=pool.label,
            actor_ids=merged_actor_ids,
            is_primary=True,
            is_external=False,
            rendering=pool.rendering,
            participant_id=pool.participant_id,
        )
        if pool.is_primary
        else pool
        for pool in pools
        if pool.key not in folded
    ]
    return result, folded


def folded_participants(pools: list[ResolvedPool], folded: dict[str, str]) -> dict[str, str]:
    """The participant of each folded pool, mapped to the pool that absorbed it."""
    return {pool.participant_id: folded[pool.key] for pool in pools if pool.key in folded and pool.participant_id}


def _actor_pool_index(pools: list[ResolvedPool]) -> dict[str, str]:
    index: dict[str, str] = {}
    for pool in pools:
        for actor_id in pool.actor_ids:
            index.setdefault(actor_id, pool.key)
    return index


def _primary_key(pools: list[ResolvedPool]) -> str:
    primary = next((pool for pool in pools if pool.is_primary), None)
    return primary.key if primary else (pools[0].key if pools else "__primary__")
