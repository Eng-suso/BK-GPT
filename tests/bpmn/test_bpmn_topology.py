from backend.bpmn import resolve_pool_topology
from backend.process_understanding import (
    BpmnLaneCandidate,
    BpmnMessageFlowCandidate,
    BpmnParticipantTopology,
    BpmnPoolCandidate,
    ProcessActor,
    ProcessParticipant,
)


def _actor(actor_id: str, kind: str = "role") -> ProcessActor:
    return ProcessActor(id=actor_id, label=actor_id.replace("Actor_", ""), kind=kind)


def test_explicit_topology_resolves_primary_pool_and_message_flow():
    actors = [
        _actor("Actor_Richiedente", "person"),
        _actor("Actor_Patronato", "organization"),
        _actor("Actor_INPS", "organization"),
    ]
    topology = BpmnParticipantTopology(
        pools=[
            BpmnPoolCandidate(
                id="Pool_Patronato",
                label="Canale patronato",
                participant_id="Participant_Patronato",
                actor_ids=["Actor_Richiedente", "Actor_Patronato"],
            ),
            BpmnPoolCandidate(
                id="Pool_INPS",
                label="INPS",
                participant_id="Participant_INPS",
                actor_ids=["Actor_INPS"],
                is_external=True,
                rendering_intent="black_box",
            ),
        ],
        lanes=[
            BpmnLaneCandidate(
                id="Lane_Richiedente",
                label="Richiedente",
                pool_id="Pool_Patronato",
                actor_ids=["Actor_Richiedente"],
            ),
            BpmnLaneCandidate(
                id="Lane_Patronato",
                label="Patronato",
                pool_id="Pool_Patronato",
                actor_ids=["Actor_Patronato"],
            ),
        ],
        message_flows=[
            BpmnMessageFlowCandidate(
                id="MessageFlow_Domanda",
                label="Domanda a INPS",
                from_participant_id="Participant_Patronato",
                to_participant_id="Participant_INPS",
                source_ref="Task_InoltraDomanda",
                artifact="Domanda pensione",
            )
        ],
        black_box_participant_ids=["Participant_INPS"],
    )

    resolved = resolve_pool_topology(topology=topology, participants=[], actors=actors)

    assert resolved.is_collaboration is True
    primary = resolved.primary_pool
    assert primary is not None and primary.key == "Pool_Patronato"
    assert primary.rendering == "expanded"
    external = [pool for pool in resolved.pools if not pool.is_primary]
    assert [pool.key for pool in external] == ["Pool_INPS"]
    assert external[0].is_external is True
    assert external[0].rendering == "black_box"
    assert resolved.pool_for_actor("Actor_Richiedente") == "Pool_Patronato"
    assert resolved.pool_for_actor("Actor_INPS") == "Pool_INPS"
    assert {lane.key for lane in resolved.lanes} == {"Lane_Richiedente", "Lane_Patronato"}
    flow = resolved.message_flows[0]
    assert flow.from_pool_key == "Pool_Patronato"
    assert flow.to_pool_key == "Pool_INPS"
    assert flow.from_node_ref == "Task_InoltraDomanda"


def test_topology_flags_unknown_actor_and_lane_pool():
    topology = BpmnParticipantTopology(
        pools=[
            BpmnPoolCandidate(id="Pool_A", label="A", actor_ids=["Actor_Known", "Actor_Ghost"]),
            BpmnPoolCandidate(id="Pool_B", label="B", actor_ids=["Actor_Other"], is_external=True),
        ],
        lanes=[BpmnLaneCandidate(id="Lane_X", label="X", pool_id="Pool_Missing")],
    )
    resolved = resolve_pool_topology(
        topology=topology,
        participants=[],
        actors=[_actor("Actor_Known"), _actor("Actor_Other")],
    )

    assert any("Actor_Ghost" in warning for warning in resolved.warnings)
    assert any("Pool_Missing" in warning for warning in resolved.warnings)
    assert resolved.lanes == ()


def test_participant_classification_builds_pools_without_explicit_topology():
    participants = [
        ProcessParticipant(
            id="Participant_Ufficio",
            label="Ufficio interno",
            actor_id="Actor_Ufficio",
            kind="role",
            bpmn_container="lane",
            parent_pool_id="Participant_Azienda",
        ),
        ProcessParticipant(
            id="Participant_Azienda",
            label="Azienda",
            actor_id="Actor_Ufficio",
            kind="organization",
            bpmn_container="pool",
        ),
        ProcessParticipant(
            id="Participant_Cliente",
            label="Cliente",
            actor_id="Actor_Cliente",
            kind="individual",
            bpmn_container="black_box",
        ),
    ]
    resolved = resolve_pool_topology(
        topology=None,
        participants=participants,
        actors=[_actor("Actor_Ufficio"), _actor("Actor_Cliente", "external_party")],
    )

    assert resolved.is_collaboration is True
    primary = resolved.primary_pool
    assert primary is not None and primary.key == "Participant_Azienda"
    assert resolved.pool_for_actor("Actor_Ufficio") == "Participant_Azienda"
    assert resolved.pool_for_actor("Actor_Cliente") == "Participant_Cliente"
    black_box = next(pool for pool in resolved.pools if pool.key == "Participant_Cliente")
    assert black_box.is_external is True
    assert black_box.rendering == "black_box"


def test_external_actor_fallback_creates_black_box_pool():
    resolved = resolve_pool_topology(
        topology=None,
        participants=[],
        actors=[
            _actor("Actor_Ops", "team"),
            _actor("Actor_Finance", "team"),
            _actor("Actor_Supplier", "external_party"),
        ],
    )

    assert resolved.is_collaboration is True
    primary = resolved.primary_pool
    assert primary is not None and primary.is_primary
    assert set(primary.actor_ids) == {"Actor_Ops", "Actor_Finance"}
    supplier = next(pool for pool in resolved.pools if pool.key == "Actor_Supplier")
    assert supplier.is_external and supplier.rendering == "black_box"


def test_external_black_box_without_declared_company_pool_keeps_lanes_internal():
    actors = [
        _actor("Actor_Technical", "team"),
        _actor("Actor_Purchasing", "team"),
        _actor("Actor_Supplier", "external_party"),
    ]
    participants = [ProcessParticipant(
        id="Supplier",
        label="Fornitore",
        actor_id="Actor_Supplier",
        kind="organization",
        bpmn_container="black_box",
    )]
    resolved = resolve_pool_topology(topology=None, participants=participants, actors=actors)

    assert resolved.is_collaboration is True
    assert resolved.primary_pool is not None
    assert set(resolved.primary_pool.actor_ids) == {"Actor_Technical", "Actor_Purchasing"}
    assert resolved.primary_pool.rendering == "expanded"
    assert resolved.pool_for_actor("Actor_Supplier") == "Supplier"
    assert next(pool for pool in resolved.pools if pool.key == "Supplier").rendering == "black_box"


def test_single_party_process_is_not_a_collaboration():
    resolved = resolve_pool_topology(
        topology=None,
        participants=[],
        actors=[_actor("Actor_Ops", "team"), _actor("Actor_Finance", "team")],
    )

    assert resolved.pools == ()
    assert resolved.is_collaboration is False
    assert resolved.primary_pool is None


def test_an_internal_office_drawn_as_its_own_pool_becomes_a_lane_of_the_company_pool():
    # Seen on the facility golden case: the board's interview drew a "Direzione"
    # pool beside "Sede", with its own "Tecnico di sede" lane again. One company
    # is one pool; its offices are lanes, once each.
    actors = [_actor("facility"), _actor("tecnico"), _actor("direzione", "team"), _actor("fornitore", "organization")]
    topology = BpmnParticipantTopology(
        pools=[
            BpmnPoolCandidate(id="pool_sede", label="Sede", participant_id="p_sede", actor_ids=["facility", "tecnico"]),
            # Un ufficio interno chiamato black box resta un ufficio dell'azienda.
            BpmnPoolCandidate(
                id="pool_direzione", label="Direzione", participant_id="p_dir", actor_ids=["direzione"],
                rendering_intent="black_box",
            ),
            BpmnPoolCandidate(
                id="pool_fornitore", label="Fornitore", participant_id="p_forn", actor_ids=["fornitore"],
                is_external=True, rendering_intent="black_box",
            ),
        ],
        lanes=[
            BpmnLaneCandidate(id="lane_facility", label="Facility", pool_id="pool_sede", actor_ids=["facility"]),
            BpmnLaneCandidate(id="lane_tecnico", label="Tecnico", pool_id="pool_sede", actor_ids=["tecnico"]),
            BpmnLaneCandidate(id="lane_direzione", label="Direzione", pool_id="pool_direzione", actor_ids=["direzione"]),
            BpmnLaneCandidate(id="lane_tecnico_bis", label="Tecnico di sede", pool_id="pool_sede", actor_ids=["tecnico"]),
        ],
    )

    resolved = resolve_pool_topology(topology=topology, participants=[], actors=actors)

    assert [pool.key for pool in resolved.pools] == ["pool_sede", "pool_fornitore"]
    assert resolved.primary_pool.actor_ids == ("facility", "tecnico", "direzione")
    assert [(lane.key, lane.pool_key) for lane in resolved.lanes] == [
        ("lane_facility", "pool_sede"),
        ("lane_tecnico", "pool_sede"),
        ("lane_direzione", "pool_sede"),
    ]
    assert resolved.pool_for_actor("direzione") == "pool_sede"


def _black_box_topology() -> BpmnParticipantTopology:
    return BpmnParticipantTopology(
        pools=[
            BpmnPoolCandidate(id="Pool_Company", label="Azienda", participant_id="P_Company", actor_ids=["Ops"]),
            BpmnPoolCandidate(id="Pool_Ward", label="Reparto", participant_id="P_Ward", actor_ids=["Ward"]),
            BpmnPoolCandidate(id="Pool_Customer", label="Cliente", participant_id="P_Customer", actor_ids=["Customer"]),
        ],
        black_box_participant_ids=["P_Ward", "P_Customer"],
    )


def test_a_black_box_whose_people_do_steps_joins_the_company_and_one_that_does_none_stays_outside():
    actors = [
        ProcessActor(id="Ops", label="Operazioni", kind="team"),
        ProcessActor(id="Ward", label="Reparto", kind="team"),
        ProcessActor(id="Customer", label="Cliente", kind="organization"),
    ]
    resolved = resolve_pool_topology(
        topology=_black_box_topology(), participants=[], actors=actors,
        working_actor_ids=frozenset({"Ops", "Ward"}),
    )
    pool_of = {actor: resolved.pool_for_actor(actor) for actor in ("Ops", "Ward", "Customer")}
    assert pool_of["Ward"] == pool_of["Ops"]
    assert pool_of["Customer"] != pool_of["Ops"]
