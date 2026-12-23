"""Il piano da quattro fonti con le risposte vere del modello, registrate una volta.

I piani parziali di `four_sources.py` li ha scritti chi ha scritto la regola: ogni
freccia porta il nome del suo esito, ogni ruolo ha un nome solo. La prima prova con
il modello vero (2026-12-23) ha mostrato cio' che li' mancava: "Buyer" e "Acquisti"
come due ruoli, due voci che portano il lavoro nello stesso punto, la fine di una
voce lasciata in mezzo al processo, frecce che non ripetono l'esito.
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from backend.agents.plan_consolidation import PlanUnificationVerdict
from backend.agents.process_synthesis import extract_plan_from_sources
from backend.bpmn import build_bpmn_semantic_model
from backend.bpmn.graph_mode import plan_is_a_graph
from backend.bpmn.models import BPMNSemanticModel
from backend.process_understanding import (
    ProcessRole,
    ProcessStructure,
    ProcessUnderstanding,
    ProcessUnderstandingResult,
)
from tests.plan.four_sources import PROCESS_NAME

HERE = Path(__file__).parent
SOURCES = HERE.parent / "golden" / "acquisti_quattro_fonti" / "sources"
RECORDED = json.loads((HERE / "recorded" / "acquisti_quattro_fonti.json").read_text(encoding="utf-8"))
NAMES = tuple(RECORDED["sources"])
STARTS = ("Ricambio non disponibile in magazzino", "Richieste dei colleghi da raccogliere")


@pytest.fixture()
def extract(monkeypatch):
    texts = {name: (SOURCES / name).read_text(encoding="utf-8") for name in NAMES}

    def _recorded(title: str, source_text: str, *, with_quality_report: bool = True):
        name = next(name for name, text in texts.items() if text.strip() in source_text)
        process = ProcessUnderstanding.model_validate(RECORDED["sources"][name])
        return ProcessUnderstandingResult(status="success", process=process)

    monkeypatch.setattr("backend.agents.process_synthesis.build_process_understanding", _recorded)
    verdict = PlanUnificationVerdict.model_validate(RECORDED["verdict"])

    def _extract(order: tuple[str, ...] = NAMES):
        sources = [{"id": name, "name": name, "content": texts[name]} for name in order]
        return extract_plan_from_sources(PROCESS_NAME, sources, unifier=lambda _: verdict)

    return _extract


def _arrows(plan: ProcessUnderstanding) -> list[tuple[str, str]]:
    """Il percorso del piano, prima che il disegno lo divida in fasi."""
    names = {item.id: item.label for group in (plan.steps, plan.events, plan.decisions) for item in group}
    return [(names[edge.source_id], names[edge.target_id]) for edge in plan.flow_edges if edge.kind == "sequence"]


def _drawing(plan: ProcessUnderstanding) -> BPMNSemanticModel:
    return build_bpmn_semantic_model(process_id="P", process_name=PROCESS_NAME, process=plan)


def _reached(arrows: list[tuple[str, str]], start: str) -> set[str]:
    seen, frontier = {start}, [start]
    while frontier:
        node = frontier.pop()
        for target in {b for a, b in arrows if a == node} - seen:
            seen.add(target)
            frontier.append(target)
    return seen


@pytest.mark.parametrize("trigger", STARTS)
def test_both_requests_run_through_to_the_piece_and_the_payment(extract, trigger):
    plan = extract().process
    assert plan_is_a_graph(plan)

    reached = _reached(_arrows(plan), trigger)

    assert {"Pezzo ritirato", "Fattura messa in pagamento alla scadenza"} <= reached
    assert not [item.question for item in plan.unknowns if "Come si collega" in item.question]


def test_the_check_is_done_once_by_one_role(extract):
    plan = extract().process

    assert [step.label for step in plan.steps].count("Controllare la completezza della richiesta") == 1
    lanes = [lane.label for lane in plan.bpmn_topology.lanes]
    assert not {"Acquisti", "Buyer"} <= set(lanes)
    assert len(lanes) == len(set(lanes))


def test_every_outcome_has_one_way_out(extract):
    plan = extract().process

    for decision in plan.decisions:
        labels = [item.label for item in decision.outcome_details]
        leaving = [edge for edge in plan.flow_edges if edge.source_id == decision.id and edge.kind == "sequence"]
        assert len(labels) == len(set(labels)) == len(leaving) == 2, (decision.label, labels)


def test_who_sends_it_back_and_who_completes_it_are_one_path(extract):
    arrows = _arrows(extract().process)

    assert ("Rimandare la richiesta al reparto", "Integrare la richiesta") in arrows
    assert ("Integrare la richiesta", "Controllare la completezza della richiesta") in arrows


def test_a_rejected_request_ends_and_starting_over_stays_a_rule(extract):
    plan = extract().process

    assert ("Avvisare il reparto del rigetto", "Richiesta respinta e chiusa") in _arrows(plan)
    assert any("caso nuovo" in rule for rule in plan.business_rules)


def test_two_approvals_at_two_moments_are_not_one(extract):
    result = extract()

    assert any("momenti diversi" in item.reason for item in result.consolidation.discarded)
    assert "Approvare la richiesta" not in _reached(_arrows(result.process), "Arriva una richiesta")


def test_a_piece_of_work_is_not_followed_by_a_voice_that_stops(extract):
    plan = extract().process
    kinds = {event.id: event.type for event in plan.events}
    following: dict[str, set[str | None]] = {}
    for edge in plan.flow_edges:
        if edge.kind == "sequence":
            following.setdefault(edge.source_id, set()).add(kinds.get(edge.target_id))

    assert all(targets == {"end"} for targets in following.values() if "end" in targets)


def test_the_order_of_reading_does_not_change_the_path(extract):
    # Si confrontano gli id: il nome di un evento che due voci chiamano in modo
    # diverso ("Arriva la merce", "Merce arrivata in magazzino") e' quello
    # dell'ultima letta, il percorso no.
    def _path(order: tuple[str, ...]) -> frozenset[tuple[str, str]]:
        edges = extract(order).process.flow_edges
        return frozenset((edge.source_id, edge.target_id) for edge in edges if edge.kind == "sequence")

    assert len({_path(order) for order in itertools.permutations(NAMES)}) == 1


def test_roles_decide_the_lanes_and_not_the_path(extract):
    # Un processo di queste dimensioni riceve i suoi ruoli: il disegno perdeva un
    # inizio, il ramo a catalogo e la scelta sull'urgenza.
    plan = extract().process
    shaped = plan.model_copy(deep=True)
    shaped.structure = ProcessStructure(
        roles=[
            ProcessRole(
                id=f"ruolo_{actor.id}", label=actor.label, actor_ids=[actor.id], external=actor.kind == "external_party"
            )
            for actor in plan.actors
            if actor.kind != "system"
        ]
    )

    as_told, by_role = _drawing(plan), _drawing(shaped)

    assert {node.name for node in as_told.flowNodes} == {node.name for node in by_role.flowNodes}
    assert {(flow.sourceRef, flow.targetRef) for flow in as_told.sequenceFlows} == {
        (flow.sourceRef, flow.targetRef) for flow in by_role.sequenceFlows
    }
    assert sum(node.type == "startEvent" and node.name in STARTS for node in by_role.flowNodes) == 2
    assert all(node.laneId for node in by_role.flowNodes if node.type.endswith("Task"))


def test_the_sentence_that_explains_an_arrow_is_not_written_on_the_drawing(extract):
    drawing = _drawing(extract().process)
    types = {node.id: node.type for node in drawing.flowNodes}

    shown = [flow for flow in drawing.sequenceFlows if flow.visibleName]

    assert shown
    assert all(types[flow.sourceRef].endswith("Gateway") for flow in shown)
