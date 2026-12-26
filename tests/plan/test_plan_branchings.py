"""Dove partono piu' strade e nessuno dice come si dividono, si chiede; la risposta diventa il disegno."""

from __future__ import annotations

import json

import pytest

from backend.agents.branching_judge import AnswerReading, BranchingJudge, BranchingOption, BranchingReading, BranchingsReading, llm_branching_judge
from backend.agents.plan_branchings import apply_branching_answer, branching_questions, read_branchings
from backend.agents.plan_branchings import settle_branching as settle
from backend.agents.plan_provenance import verify_plan_provenance
from backend.behaviour.described import described
from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml, validate_bpmn_semantic_model
from backend.llm import LlmTask
from backend.process_understanding import ProcessUnderstanding, ProcessUnknown


def _event_type(name: str) -> str | None:
    return "start" if name == "i" else "end" if name.isupper() else "intermediate" if name.startswith("w") else None


def _plan(arrows: str, **changes) -> ProcessUnderstanding:
    """`arrows`: «a>b» una freccia. «i» e' l'inizio, le maiuscole sono fini, «w1» e «w2» attese."""
    pairs = [arrow.split(">") for arrow in arrows.split()]
    names = dict.fromkeys(name for pair in pairs for name in pair)
    events = [{"id": name, "label": f"Evento {name}", "type": _event_type(name)} for name in names if _event_type(name)]
    steps = [name for name in names if not _event_type(name)]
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


ONLY_ONE, TOGETHER, SOME = "Se ne fa una sola", "Si fanno tutte, nello stesso periodo", "Una o più, secondo il caso"


def settle_branching(plan: ProcessUnderstanding, question: str, answer: str) -> ProcessUnderstanding | None:
    """Il consulente legge la domanda e sceglie quella risposta."""
    meaning = {ONLY_ONE: "one_only", TOGETHER: "together", SOME: "some"}.get(answer, "always")
    return settle(plan, question.removeprefix("«").split("»: ")[0], meaning)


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

    split, *joins = settled.decisions
    assert {one.gateway_type for one in settled.decisions} == {gateway}
    # Chi parte insieme si aspetta prima di proseguire; una scelta no.
    meeting = "riunione_a" if joins else "d"
    assert bool(joins) == (answer != ONLY_ONE)
    assert {("a", split.id), (split.id, "b"), (split.id, "c"), ("b", meeting), ("c", meeting)} <= _flow(settled)
    if joins:
        assert not validate_bpmn_semantic_model(build_bpmn_semantic_model(process_id="P", process_name="Acquisti", process=settled))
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


def test_free_words_and_other_questions_change_nothing_without_the_model():
    plan = _plan(TWO_WAYS)
    [asked] = branching_questions(plan)
    assert apply_branching_answer(plan, asked.model_copy(update={"answer": "Dipende dal fornitore"}), None) is None
    assert apply_branching_answer(plan, ProcessUnknown(question="Chi approva?", affects="", answer=ONLY_ONE), None) is None


@pytest.mark.parametrize("arrows", ["i>a a>b a>c b>c c>b c>F", "i>a a>b a>c a>d b>c c>b c>F d>F", "i>a a>F a>b b>c b>d c>b d>F"])
def test_ways_that_lead_to_each_other_are_entered_from_the_first(arrows):
    plan = _plan(arrows)
    for asked in branching_questions(plan):
        for option in asked.options:
            settled = settle_branching(plan, asked.question, option.label)
            assert {step.id for step in settled.steps} == {step.id for step in plan.steps}


@pytest.mark.parametrize("first", [ONLY_ONE, TOGETHER, SOME])
@pytest.mark.parametrize("then", [ONLY_ONE, TOGETHER, SOME])
def test_a_corrected_answer_draws_what_it_would_have_drawn_at_once(first, then):
    plan = _plan("i>a a>F a>b a>c b>G c>G")
    corrected = settle_branching(settle_branching(plan, ASKED, first), ASKED, then)
    if first == then:
        assert corrected is None
        return
    at_once = settle_branching(plan, ASKED, then)
    assert _flow(corrected) == _flow(at_once)
    assert {event.id for event in corrected.events} == {event.id for event in at_once.events}
    assert [(one.id, one.gateway_type) for one in corrected.decisions] == [(one.id, one.gateway_type) for one in at_once.decisions]


def test_a_way_told_later_joins_the_ones_already_divided():
    settled = settle_branching(_plan(TWO_WAYS), ASKED, ONLY_ONE)
    data = settled.model_dump(mode="json")
    data["steps"].append({**data["steps"][0], "id": "e", "label": "Passo e"})
    data["flow_edges"] += [{"id": "ae", "source_id": "a", "target_id": "e", "label": ""}, {"id": "ed", "source_id": "e", "target_id": "d", "label": ""}]
    again = settle_branching(ProcessUnderstanding.model_validate(data), ASKED, ONLY_ONE)
    [decision] = again.decisions
    assert {way for source, way in _flow(again) if source == decision.id} == {"b", "c", "e"}


def test_the_conditions_told_by_the_sources_are_quoted_and_come_back():
    plan = _plan(TWO_WAYS)
    urgent = next(edge for edge in plan.flow_edges if edge.id == "ab")
    urgent.condition, urgent.source_evidence = "Se urgente", ["Se e' urgente si va da b"]
    assert "«Passo b» (Se urgente)" in branching_questions(plan)[0].grounded_in
    chosen = settle_branching(settle_branching(plan, ASKED, TOGETHER), ASKED, ONLY_ONE)
    assert {edge.condition for edge in chosen.flow_edges if edge.target_id == "b"} == {"Se urgente"}
    assert chosen.decisions[0].source_evidence == ["Se e' urgente si va da b"]


def test_going_back_is_a_choice_of_its_own_before_the_ways_start_together():
    settled = settle_branching(_plan("i>a a>b b>c b>d b>a c>F d>F"), "«Passo b»: che cosa succede dopo?", TOGETHER)
    assert {way for source, way in _flow(settled) if source == "b"} == {"rifare_b"}
    assert {way for source, way in _flow(settled) if source == "rifare_b"} == {"a", "dopo_b"}


def test_between_two_waits_the_first_to_arrive_decides():
    settled = settle_branching(_plan("i>a a>w1 a>w2 w1>F w2>F"), ASKED, ONLY_ONE)
    assert settled.decisions[0].gateway_type == "event_based"


def test_two_steps_with_the_same_name_are_not_asked():
    plan = _plan("i>a a>b a>c b>F c>d d>F d>G")
    plan.steps[-1].label = "Passo a"
    assert branching_questions(plan) == []


def test_an_end_that_goes_away_is_said_before_the_answer():
    [asked] = branching_questions(_plan("i>a a>F a>b a>c b>G c>G"))
    said = {option.label: option.implication for option in asked.options}
    assert "non si chiude con «Evento F»" in said[TOGETHER]
    settled = settle_branching(_plan("i>a a>F a>b a>c b>G c>G"), ASKED, SOME)
    assert "F" in {event.id for event in settled.events}


def test_a_question_the_plan_has_answered_by_itself_goes_away():
    asked = read_branchings(_plan(TWO_WAYS), "", None)
    assert [one.question for one in asked.unknowns] == [ASKED]
    assert read_branchings(settle_branching(asked, ASKED, ONLY_ONE), "", None).unknowns == []


def test_what_the_consultant_chose_is_not_asked_again_for_confirmation():
    report = verify_plan_provenance(settle_branching(_plan(TWO_WAYS), ASKED, TOGETHER), [])
    chosen = [item for item in report.with_decisions({"steps:b": {}}).elements if item.kind == "decision"]
    assert len(chosen) == 2
    assert not any(item.awaiting_confirmation for item in chosen)


# --- il modello legge le fonti, chiede e capisce la risposta ----------------------

SOURCE = "La responsabile dice: dopo il passo a avvisiamo il reparto e intanto aspettiamo la conferma."
WORDS = {"one_only": "O si avvisa o si aspetta", "together": "Si avvisa e intanto si aspetta", "some": "Dipende dall'ordine"}


def _judge(reading: dict | None = None, answer: str | None = None) -> tuple[BranchingJudge, list[dict]]:
    asked: list[dict] = []

    def points(question: dict) -> BranchingsReading:
        asked.append(question)
        return BranchingsReading(readings=[BranchingReading(point=point["id"], **(reading or {})) for point in question["punti"]])

    def said(question: dict) -> AnswerReading:
        asked.append(question)
        return AnswerReading(dividing=answer)

    return BranchingJudge(points=points, answer=said), asked


def _in_words(**changes) -> dict:
    return {
        "question": "Dopo il passo a si avvisa e si aspetta insieme?", "grounded_in": "La responsabile nomina tutti e due.",
        "options": [BranchingOption(dividing=meaning, label=label) for meaning, label in WORDS.items()], **changes,
    }


def test_what_a_source_says_is_drawn_and_not_asked():
    judge, _ = _judge({"dividing": "together", "quotes": ["avvisiamo il reparto e intanto aspettiamo la conferma"]})
    read = read_branchings(_plan(TWO_WAYS), SOURCE, judge)
    assert read.unknowns == []
    assert read.decisions[0].gateway_type == "parallel"
    assert read.decisions[0].source_evidence == ["avvisiamo il reparto e intanto aspettiamo la conferma"]
    # L'ha detto una fonte, non il consulente.
    report = verify_plan_provenance(read, [{"id": "f", "name": "Intervista", "content": SOURCE}])
    split = next(item for item in report.elements if item.element_id == "dopo_a")
    assert (split.status, split.consultant_decision) == ("verified", None)


@pytest.mark.parametrize("quotes", [[], ["si fanno sempre tutte e due insieme"], ["intanto aspettiamo la conferma", "si fanno sempre tutte e due"]])
def test_a_quote_nobody_said_proves_nothing(quotes):
    judge, _ = _judge({"dividing": "together", "quotes": quotes})
    read = read_branchings(_plan(TWO_WAYS), SOURCE, judge)
    assert read.decisions == []
    assert [one.question for one in read.unknowns] == [ASKED]


def test_the_model_asks_in_the_words_of_that_work_and_any_option_draws():
    judge, _ = _judge(_in_words())
    read = read_branchings(_plan(TWO_WAYS), SOURCE, judge)
    [asked] = read.unknowns
    assert asked.question == "Dopo il passo a si avvisa e si aspetta insieme?"
    assert [option.label for option in asked.options] == list(WORDS.values())
    settled = apply_branching_answer(read, asked.model_copy(update={"answer": WORDS["together"]}), None)
    assert settled.decisions[0].gateway_type == "parallel"


@pytest.mark.parametrize("changes", [{"question": " "}, {"options": []}, {"options": [BranchingOption(dividing="one_only", label="Una")]}])
def test_a_question_that_leaves_out_an_answer_is_asked_with_fixed_words(changes):
    judge, _ = _judge(_in_words(**changes))
    [asked] = read_branchings(_plan(TWO_WAYS), SOURCE, judge).unknowns
    assert asked.question == ASKED


def test_an_answer_in_free_words_is_understood():
    plan = _plan(TWO_WAYS)
    [asked] = branching_questions(plan)
    judge, _ = _judge(answer="together")
    settled = apply_branching_answer(plan, asked.model_copy(update={"answer": "Mentre uno avvisa l'altro aspetta"}), judge)
    assert settled.decisions[0].gateway_type == "parallel"
    unsure, _ = _judge(answer=None)
    assert apply_branching_answer(plan, asked.model_copy(update={"answer": "Non lo so"}), unsure) is None


def test_a_question_already_written_is_not_read_and_paid_again():
    judge, asked = _judge(_in_words())
    read = read_branchings(_plan(TWO_WAYS), SOURCE, judge)
    again = read_branchings(read, SOURCE, judge)
    assert len(asked) == 1
    assert again.unknowns == read.unknowns


def test_a_model_that_does_not_answer_leaves_the_fixed_question():
    def broken(_question: dict) -> BranchingsReading:
        raise RuntimeError("non risponde")

    judge = BranchingJudge(points=broken, answer=broken)
    assert [one.question for one in read_branchings(_plan(TWO_WAYS), SOURCE, judge).unknowns] == [ASKED]


def test_a_drawing_made_elsewhere_is_not_read():
    judge, asked = _judge(_in_words())
    assert read_branchings(_plan(TWO_WAYS, drawn_elsewhere=True), SOURCE, judge).unknowns == []
    assert asked == []


def test_the_model_receives_the_sources_and_the_answers_it_may_give(monkeypatch):
    calls: list[dict] = []

    def run(**call):
        calls.append(call)
        return call["output"]()

    monkeypatch.setattr("backend.settings.settings.openai_api_key", "finta")
    monkeypatch.setattr("backend.llm.run", run)
    monkeypatch.setattr("backend.agents.verdicts.VerdictMemory.recall", lambda _self, *, ask, **_rest: ask())

    [asked] = read_branchings(_plan(TWO_WAYS), SOURCE, llm_branching_judge()).unknowns

    assert asked.question == ASKED
    [call] = calls
    assert call["task"] is LlmTask.PLAN_BRANCHINGS
    sent = json.loads(call["messages"][1].content)
    assert sent["fonti"] == SOURCE
    assert [one["dividing"] for one in sent["punti"][0]["ammesse"]] == ["one_only", "together", "some"]
