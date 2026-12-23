"""Quattro fonti, un processo: cio' che il consulente deve poter leggere.

Il piano del 2026-12-23 aveva il titolo dell'ultima fonte, quattro organizzazioni,
frecce che nessuno aveva raccontato e difetti di disegno presentati come domande.
"""

from __future__ import annotations

import itertools

import pytest

from backend.agents.plan_coherence import STAYS_APART, link_answered_piece
from backend.agents.process_synthesis import CorpusExtraction, extract_plan_from_sources
from backend.bpmn import build_bpmn_semantic_model
from backend.bpmn.graph_mode import plan_is_a_graph
from backend.process_understanding import ProcessUnderstanding, ProcessUnderstandingResult, render_process_review
from tests.plan.four_sources import PARTIAL_PLANS, PROCESS_NAME, verdict


@pytest.fixture(autouse=True)
def _extractor(monkeypatch):
    def _fake(title: str, source_text: str, *, with_quality_report: bool = True):
        marker = next(marker for marker in PARTIAL_PLANS if marker in source_text)
        return ProcessUnderstandingResult(status="success", process=PARTIAL_PLANS[marker]())

    monkeypatch.setattr("backend.agents.process_synthesis.build_process_understanding", _fake)


def _extract(*, handoffs: bool, order: tuple[str, ...] = tuple(PARTIAL_PLANS)) -> CorpusExtraction:
    sources = [{"id": marker, "name": marker, "content": marker} for marker in order]
    return extract_plan_from_sources(PROCESS_NAME, sources, unifier=lambda _: verdict(handoffs=handoffs))


def _drawn(plan: ProcessUnderstanding) -> tuple[dict[str, str], set[tuple[str, str]]]:
    model = build_bpmn_semantic_model(process_id="P", process_name=PROCESS_NAME, process=plan)
    names = {node.id: node.name for node in model.flowNodes}
    return names, {(names[flow.sourceRef], names[flow.targetRef]) for flow in model.sequenceFlows}


def _declared(plan: ProcessUnderstanding) -> set[tuple[str, str]]:
    labels = {item.id: item.label for item in [*plan.events, *plan.steps, *plan.decisions]}
    arrows = {(labels[e.source_id], labels[e.target_id]) for e in plan.flow_edges if e.kind == "sequence"}
    return arrows | {
        (decision.label, labels[outcome.target_ref])
        for decision in plan.decisions
        for outcome in decision.outcome_details
        if outcome.target_ref in labels
    }


@pytest.mark.parametrize("handoffs", [True, False])
def test_the_plan_speaks_of_the_whole_process(handoffs):
    plan = _extract(handoffs=handoffs).process

    assert plan.title == PROCESS_NAME
    assert plan.scope.startswith("Da «Ricambio non disponibile»")
    assert "4 fonti" in plan.scope


@pytest.mark.parametrize("handoffs", [True, False])
def test_the_drawing_says_only_what_the_sources_say(handoffs):
    plan = _extract(handoffs=handoffs).process

    assert plan_is_a_graph(plan)
    _, arrows = _drawn(plan)
    assert arrows <= _declared(plan)


@pytest.mark.parametrize("handoffs", [True, False])
def test_nothing_leaves_an_end_and_every_decision_has_two_ways_out(handoffs):
    plan = _extract(handoffs=handoffs).process
    _, arrows = _drawn(plan)
    ends = {event.label for event in plan.events if event.type == "end"}

    assert not [arrow for arrow in arrows if arrow[0] in ends]
    for decision in plan.decisions:
        assert len({target for source, target in arrows if source == decision.label}) >= 2, decision.label


@pytest.mark.parametrize("handoffs", [True, False])
def test_the_company_is_one_pool_with_one_lane_per_role(handoffs):
    topology = _extract(handoffs=handoffs).process.bpmn_topology

    assert [pool.label for pool in topology.pools] == ["Azienda richiedente", "Fornitore"]
    labels = [lane.label for lane in topology.lanes]
    assert len(labels) == len(set(labels)) == 6
    assert not {"Buyer", "Acquisti"} <= set(labels), "la buyer e' l'ufficio Acquisti"
    assert "Buyer" not in {item.label for item in _extract(handoffs=handoffs).process.participants}
    assert not set(topology.out_of_scope_participant_ids) & {"buyer", "acquisti"}


def test_when_the_sources_connect_the_process_runs_from_the_need_to_the_payment():
    result = _extract(handoffs=True)

    assert result.consolidation.unordered == []
    assert result.process.unknowns == []
    assert result.process.main_success_path[0] == "start_ricambio"
    assert result.process.main_success_path[-1] == "end_pagamento"
    assert result.process.boundaries.success_end == "Fattura in pagamento"


def test_the_same_outcome_told_by_two_voices_is_one_way_out():
    plan = _extract(handoffs=True).process
    _, arrows = _drawn(plan)
    complete = next(decision.label for decision in plan.decisions if decision.id == "dec_completa")

    assert {target for source, target in arrows if source == complete} == {
        "Approvare la richiesta di acquisto",
        "Rimandare la richiesta al reparto",
    }
    assert ("Rimandare la richiesta al reparto", "Integrare la richiesta") in arrows


def test_what_no_source_connects_becomes_a_question_in_work_language():
    plan = _extract(handoffs=False).process
    questions = plan.unknowns

    assert plan.consultant_findings == [], "la domanda basta: il rilievo la ripeterebbe"
    assert len(questions) == 2
    for question in questions:
        assert question.question.startswith("Come si collega al resto del processo")
        assert question.options[-1].label == STAYS_APART
        assert "_" not in question.question + "".join(option.label for option in question.options)


def test_the_answer_connects_the_piece():
    plan = _extract(handoffs=False).process
    invoice = next(item for item in plan.unknowns if "Fattura ricevuta" in item.question)
    after = next(option.label for option in invoice.options if "Ordine inviato" in option.label)

    linked = link_answered_piece(plan, invoice.question, after)

    assert linked is not None
    _, arrows = _drawn(linked)
    assert ("Emettere l'ordine nel gestionale", "Fattura ricevuta") in arrows
    assert linked.boundaries.success_end == "Fattura in pagamento"
    assert arrows <= _declared(linked)


@pytest.mark.parametrize("answer", ["dipende dal reparto", STAYS_APART, ""])
def test_an_answer_that_names_no_place_changes_nothing(answer):
    plan = _extract(handoffs=False).process

    assert link_answered_piece(plan, plan.unknowns[0].question, answer) is None


def test_the_order_in_which_sources_are_read_does_not_change_the_process():
    drawings = {
        frozenset(_drawn(_extract(handoffs=True, order=order).process)[1])
        for order in itertools.permutations(PARTIAL_PLANS)
    }

    assert len(drawings) == 1


def test_steps_told_in_a_row_without_arrows_are_not_broken_into_pieces(monkeypatch):
    # Seen on the Esaote case: the source told the order as a list, and closing
    # each step on its own drew four "start not stated" events.
    def _told_in_a_row(title: str, source_text: str, *, with_quality_report: bool = True):
        plan = PARTIAL_PLANS["MECNOVA"]().model_copy(update={"flow_edges": []}, deep=True)
        plan.main_success_path = ["confrontare_fattura", "registrare_fattura"]
        return ProcessUnderstandingResult(status="success", process=plan)

    monkeypatch.setattr("backend.agents.process_synthesis.build_process_understanding", _told_in_a_row)

    plan = _extract(handoffs=False).process

    assert not [event for event in plan.events if "non indicat" in event.label]


def test_the_department_request_connects_where_the_buyer_receives_it():
    plan = _extract(handoffs=False).process
    request = next(item for item in plan.unknowns if "Esigenza del reparto" in item.question)
    into = next(option.label for option in request.options if option.label.startswith("Porta a"))

    assert into == "Porta a «Richiesta ricevuta»"
    linked = link_answered_piece(plan, request.question, into)
    assert linked is not None
    assert ("Raccogliere le richieste del reparto", "Richiesta ricevuta") in _drawn(linked)[1]


def test_the_summary_counts_the_activities_and_leaves_no_empty_heading():
    text = render_process_review(_extract(handoffs=True).process)
    numbers = [int(line.split(".")[0]) for line in text.splitlines() if line[:1].isdigit()]

    assert numbers == list(range(1, len(numbers) + 1))
    assert "?." not in text
    assert "Avvio da «Esigenza del reparto»" in text
