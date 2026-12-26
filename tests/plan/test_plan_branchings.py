"""Dove partono piu' strade e nessuno dice come si dividono, si chiede; la risposta diventa il disegno."""

from __future__ import annotations

import pytest

from backend.agents.plan_branchings import ONLY_ONE, SOME, TOGETHER, branching_questions, settle_branching
from backend.agents.plan_provenance import verify_plan_provenance
from backend.behaviour.described import described
from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.process_understanding import ProcessUnderstanding


def _plan(arrows: str, **changes) -> ProcessUnderstanding:
    """`arrows`: «a>b» una freccia. «i» e' l'inizio, le maiuscole sono fini."""
    pairs = [arrow.split(">") for arrow in arrows.split()]
    names = dict.fromkeys(name for pair in pairs for name in pair)
    events = [{"id": name, "label": f"Evento {name}", "type": "start" if name == "i" else "end"} for name in names if name == "i" or name.isupper()]
    steps = [name for name in names if name != "i" and name.islower()]
    return ProcessUnderstanding.model_validate({
        "title": "Acquisti", "unknowns": [], "events": events,
        "actors": [{"id": "ufficio", "label": "Acquisti", "kind": "team"}],
        "steps": [{"id": name, "label": f"Passo {name}", "actor_ids": ["ufficio"]} for name in steps],
        "flow_edges": [{"id": f"{one}{then}", "source_id": one, "target_id": then, "label": ""} for one, then in pairs],
        "main_success_path": list(names),
        **changes,
    })


def _flow(plan: ProcessUnderstanding) -> set[tuple[str, str]]:
    return {(edge.source_id, edge.target_id) for edge in plan.flow_edges}


TWO_WAYS = "i>a a>b a>c b>d c>d d>F"
ASKED = "«Passo a»: che cosa succede dopo?"


@pytest.mark.parametrize(("answer", "gateway"), [(ONLY_ONE, "exclusive"), (TOGETHER, "parallel"), (SOME, "inclusive")])
def test_the_answer_becomes_the_way_the_work_divides(answer, gateway):
    plan = _plan(TWO_WAYS)
    [asked] = branching_questions(plan)
    assert asked.question == ASKED
    assert "«Passo b» e «Passo c»" in asked.grounded_in
    assert [option.label for option in asked.options] == [ONLY_ONE, TOGETHER, SOME]

    settled = settle_branching(plan, asked.question, answer)

    [decision] = settled.decisions
    assert decision.gateway_type == gateway
    assert _flow(settled) == {("i", "a"), ("a", decision.id), (decision.id, "b"), (decision.id, "c"), ("b", "d"), ("c", "d"), ("d", "F")}
    assert branching_questions(settled) == []
    xml = semantic_model_to_bpmn_xml(build_bpmn_semantic_model(process_id="P", process_name="Acquisti", process=settled))
    assert f"{gateway}Gateway" in xml


@pytest.mark.parametrize(("answer", "kind"), [(ONLY_ONE, "exclusive"), (TOGETHER, "parallel")])
def test_the_answer_is_the_evidence_the_miner_was_missing(answer, kind):
    settled = settle_branching(_plan(TWO_WAYS), ASKED, answer)
    found = described(settled, [], verify_plan_provenance(settled, []))
    assert [one.kind for one in found.relations if {one.source, one.target} == {"b", "c"}] == [kind]


def test_a_way_that_leads_to_the_other_may_simply_come_first():
    plan = _plan("i>a a>b a>c b>c c>F")
    [asked] = branching_questions(plan)
    assert [option.label for option in asked.options] == [ONLY_ONE, "Si passa sempre a «Passo b»"]

    settled = settle_branching(plan, asked.question, "Si passa sempre a «Passo b»")

    assert settled.decisions == []
    assert _flow(settled) == {("i", "a"), ("a", "b"), ("b", "c"), ("c", "F")}


def test_an_end_told_by_a_voice_that_stopped_earlier_goes_away():
    plan = _plan("i>a a>F a>b b>G")
    settled = settle_branching(plan, ASKED, "Si passa sempre a «Passo b»")
    assert {event.id for event in settled.events} == {"i", "G"}
    assert _flow(settled) == {("i", "a"), ("a", "b"), ("b", "G")}


@pytest.mark.parametrize("arrows", ["i>a a>b b>F", "i>a a>b b>a b>F", "i>a a>b a>sparito b>F"])
def test_what_needs_no_question_is_not_asked(arrows):
    plan = _plan(arrows)
    plan.steps = [step for step in plan.steps if step.id != "sparito"]
    assert branching_questions(plan) == []


def test_a_declared_decision_is_not_asked():
    decision = {"id": "come", "label": "Come?", "outcome_details": [{"id": "x", "label": "x", "target_ref": "b"}, {"id": "y", "label": "y", "target_ref": "c"}]}
    plan = _plan("i>come come>b come>c b>F c>F", decisions=[decision])
    plan.steps = [step for step in plan.steps if step.id != "come"]
    assert branching_questions(plan) == []


def test_free_words_and_other_questions_change_nothing():
    plan = _plan(TWO_WAYS)
    assert settle_branching(plan, ASKED, "Dipende dal fornitore") is None
    assert settle_branching(plan, "Chi approva?", ONLY_ONE) is None
