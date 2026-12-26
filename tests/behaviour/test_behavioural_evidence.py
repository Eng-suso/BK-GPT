"""Le prove di comportamento: che cosa e' detto, che cosa e' dedotto, che cosa manca. Nessun modello, nessun database."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from pydantic import ValidationError

from backend.agents.plan_consolidation import rewrite_references
from backend.agents.plan_element_removal import remove_plan_element
from backend.agents.plan_provenance import verify_plan_provenance
from backend.agents.process_plan import merge_actions, merge_process_understanding
from backend.behaviour.described import described
from backend.behaviour.evidence import Loop, Relation, weighed
from backend.behaviour.objects import cardinality, described_links, observed_links
from backend.behaviour.observed import observed
from backend.concepts.model import build
from backend.eventlog.seen_objects import SeenObjects, SeenSide
from backend.process_understanding import ProcessFrequency, ProcessRelation, ProcessUnderstanding
from tests.concepts.test_object_model import chosen, link, said

TOLD = (
    "Laura riceve la richiesta. Dopo aver ricevuto la richiesta controlla il budget. "
    "Il magazzino prepara la merce. Se il budget basta emette l'ordine, altrimenti rifiuta la richiesta."
)
AGAIN = "Confermo: dopo aver ricevuto la richiesta controlla il budget."


def _plan(**more) -> ProcessUnderstanding:
    data = {
        "title": "Acquisti",
        "events": [{"id": "via", "label": "Via", "type": "start"}, {"id": "fine", "label": "Fine", "type": "end"}],
        "steps": [
            {"id": "ricevere", "label": "Ricevere la richiesta", "source_evidence": ["ricevuto la richiesta"], "outputs": ["Richiesta"]},
            {"id": "controllare", "label": "Controllare il budget", "source_evidence": ["controlla il budget"], "inputs": ["Richiesta"]},
            {"id": "preparare", "label": "Preparare la merce", "source_evidence": ["Il magazzino prepara la merce."]},
            {"id": "ordinare", "label": "Emettere l'ordine", "source_evidence": ["emette l'ordine"]},
            {"id": "rifiutare", "label": "Rifiutare la richiesta", "source_evidence": ["rifiuta la richiesta"]},
        ],
        "decisions": [
            {
                "id": "basta", "label": "Il budget basta?", "gateway_type": "exclusive",
                "source_evidence": ["Se il budget basta emette l'ordine, altrimenti rifiuta la richiesta."],
                "outcome_details": [
                    {"id": "si", "label": "Sì", "target_ref": "ordinare"},
                    {"id": "no", "label": "No", "target_ref": "rifiutare"},
                ],
            }
        ],
        "flow_edges": [
            {"id": "f1", "source_id": "ricevere", "target_id": "controllare", "label": "poi",
             "source_evidence": ["Dopo aver ricevuto la richiesta controlla il budget."]},
            {"id": "f2", "source_id": "controllare", "target_id": "preparare", "label": "poi",
             "source_evidence": ["Il magazzino prepara la merce."]},
        ],
        "main_success_path": ["via", "ricevere", "controllare", "preparare", "basta", "ordinare", "fine"],
    }
    return ProcessUnderstanding.model_validate(data | more)


def _read(plan: ProcessUnderstanding, *texts: str, decisions: dict | None = None):
    sources = [{"id": f"s{n}", "name": f"s{n}", "content": text} for n, text in enumerate(texts or (TOLD,))]
    report = verify_plan_provenance(plan, sources)
    return described(plan, sources, report.with_decisions(decisions) if decisions else report)


def _one(found, source: str, target: str) -> Relation:
    [relation] = [one for one in found.relations if (one.source, one.target) == (source, target)]
    return relation


def test_an_order_is_declared_only_when_one_passage_speaks_of_both_steps():
    found = _read(_plan())
    assert _one(found, "ricevere", "controllare").standing == "declared"
    # La frase parla solo della merce: che venga dopo il controllo lo dice l'ordine del racconto.
    assert _one(found, "controllare", "preparare").standing == "inferred"


def test_an_arrow_never_claims_that_nothing_happens_in_between():
    found = _read(_plan())
    assert "next" not in {one.kind for one in found.relations}


def test_two_sources_confirm_and_a_quote_nobody_said_does_not():
    assert _one(_read(_plan(), TOLD, AGAIN), "ricevere", "controllare").standing == "confirmed"
    invented = _plan(relations=[
        {"id": "r", "source_id": "ricevere", "target_id": "ordinare", "kind": "response", "source_evidence": ["ogni richiesta diventa un ordine"]}
    ])
    found = _one(_read(invented), "ricevere", "ordinare")
    assert (found.kind, found.standing, found.passages) == ("response", "inferred", ())


@pytest.mark.parametrize(("decision", "standing"), [("confirmed", "confirmed"), ("rejected", "contradicted")])
def test_the_choice_of_the_consultant_is_worth_more_than_the_sources(decision, standing):
    found = _read(_plan(), decisions={
        "flow_edges:f2": {"decision": decision, "label": "poi"}, "steps:ricevere": {"decision": decision, "label": "Ricevere la richiesta"},
    })
    assert _one(found, "controllare", "preparare").standing == standing
    assert found.activities[0].standing == standing


def test_the_outcomes_of_a_choice_exclude_each_other_unless_one_leads_to_the_other():
    found = _one(_read(_plan()), "ordinare", "rifiutare")
    assert (found.kind, found.standing) == ("exclusive", "declared")
    skipping = _plan(flow_edges=[{"id": "f", "source_id": "ordinare", "target_id": "rifiutare", "label": "poi"}])
    assert "exclusive" not in {one.kind for one in _read(skipping).relations}


def test_the_outcomes_exclude_each_other_also_after_an_event():
    """«Se non paga, dopo tre giorni si annulla»: l'esito porta a un'attesa, la scelta riguarda cio' che viene dopo."""
    plan = _plan(flow_edges=[{"id": "f", "source_id": "attesa", "target_id": "rifiutare", "label": ""}])
    [choice] = plan.decisions
    waits = choice.outcome_details[1].model_copy(update={"target_ref": "attesa"})
    choice = choice.model_copy(update={"outcome_details": [choice.outcome_details[0], waits]})
    waiting = plan.events[0].model_copy(update={"id": "attesa", "label": "Tre giorni", "type": "intermediate"})
    found = _read(plan.model_copy(update={"events": [*plan.events, waiting], "decisions": [choice]}))
    assert _one(found, "ordinare", "rifiutare").kind == "exclusive"


def test_what_nobody_said_stays_unknown():
    found = _read(_plan())
    assert {one.presence for one in found.activities} == {None}
    assert {(one.frequency.basis, one.frequency.share) for one in (*found.activities, *found.relations, *found.traces)} == {("unknown", None)}


@pytest.mark.parametrize("wrong", [
    {"basis": "unknown", "share": 0}, {"basis": "unknown", "wording": "spesso"}, {"basis": "observed"},
    {"basis": "estimated", "wording": "quasi mai"}, {"basis": "declared"}, {"basis": "declared", "share": 1.2},
])
def test_a_frequency_says_where_it_comes_from(wrong):
    with pytest.raises(ValidationError):
        ProcessFrequency.model_validate(wrong)


def test_a_told_frequency_keeps_the_words_of_the_source():
    plan = _plan(relations=[{
        "id": "r", "source_id": "ricevere", "target_id": "preparare", "kind": "unordered",
        "frequency": {"basis": "declared", "wording": "di solito"}, "source_evidence": ["Il magazzino prepara la merce."],
    }])
    found = _one(_read(plan), "ricevere", "preparare")
    assert (found.kind, found.standing, found.frequency.share, found.frequency.wording) == ("unordered", "declared", None, "di solito")


def test_missing_knowledge_is_a_question_and_not_a_relation():
    plan = _plan(
        unknowns=[{"question": "Chi approva sopra soglia?", "affects": "bpmn", "grounded_in": "Laura non lo dice"}, {"question": "Entro quando?", "affects": "bpmn", "answer": "Due giorni"}],
        exceptions=[{"id": "x", "label": "Fornitore fallito", "attached_to_step_id": "ordinare", "is_defined": False, "handling": "Forse un altro"}],
    )
    found = _read(plan)
    assert [one.question for one in found.gaps] == ["Chi approva sopra soglia?", "Come si gestisce «Fornitore fallito»?"]
    assert (found.exceptions[0].during, found.exceptions[0].handling) == ("ordinare", None)


def test_paths_loops_and_objects_are_read_as_told():
    plan = _plan(
        loops=[{"id": "l", "label": "Ricontrollo", "repeated_steps": ["ricevere", "controllare"], "exit_condition": "budget corretto"}],
        alternative_paths=[{"id": "p", "label": "Urgente", "trigger_or_condition": "se urgente", "sequence": ["ricevere", "ordinare"]}],
    )
    found = _read(plan)
    assert [(one.complete, one.condition) for one in found.traces] == [(True, None), (False, "se urgente")]
    assert found.loops[0].steps == ("ricevere", "controllare")
    assert {(one.activity, one.object, one.role) for one in found.touches} == {
        ("ricevere", "Richiesta", "output"), ("controllare", "Richiesta", "input"),
    }


def test_an_arrow_back_to_a_step_already_done_opens_a_round_and_is_not_an_order():
    plan = _plan()
    back = plan.flow_edges[0].model_copy(update={"id": "f3", "source_id": "ordinare", "target_id": "controllare", "condition": "manca un preventivo"})
    decided = plan.flow_edges[0].model_copy(update={"id": "f4", "source_id": "preparare", "target_id": "basta"})
    found = _read(plan.model_copy(update={"flow_edges": [*plan.flow_edges, decided, back]}))
    assert {(one.source, one.target) for one in found.relations if one.returns} == {("ordinare", "controllare")}
    assert not found.contradicted


def test_an_outcome_that_goes_back_opens_a_round():
    plan = _plan()
    decided = plan.flow_edges[0].model_copy(update={"id": "f4", "source_id": "preparare", "target_id": "basta"})
    [choice] = plan.decisions
    again = choice.outcome_details[1].model_copy(update={"target_ref": "controllare"})
    choice = choice.model_copy(update={"outcome_details": [choice.outcome_details[0], again]})
    found = _read(plan.model_copy(update={"flow_edges": [*plan.flow_edges, decided], "decisions": [choice]}))
    assert _one(found, "basta", "controllare").returns
    assert not _one(found, "basta", "ordinare").returns


def test_two_opposite_accounts_are_a_contradiction_and_not_a_round():
    plan = _plan()
    opposite = plan.flow_edges[0].model_copy(update={"id": "f3", "source_id": "controllare", "target_id": "ricevere"})
    found = _read(plan.model_copy(update={"flow_edges": [*plan.flow_edges, opposite]}))
    assert not any(one.returns for one in found.relations)
    assert {(one.source, one.target) for one in found.contradicted} == {("ricevere", "controllare"), ("controllare", "ricevere")}


COUNTED = [
    {"label": "Fare il giro", "source_evidence": ["fa il giro del magazzino"]},
    {"label": "Annotare cosa serve", "source_evidence": ["annota cosa serve"]},
]


def _with_actions(actions: list[dict]) -> ProcessUnderstanding:
    return _plan(steps=[{"id": "giro", "label": "Rilevare le scorte", "actions": actions}], decisions=[], flow_edges=[], main_success_path=[])


def test_the_single_actions_of_a_step_are_evidence_with_their_own_words():
    found = _read(_with_actions(COUNTED), "Marco fa il giro del magazzino e annota cosa serve.")
    assert [(one.label, one.part_of, one.standing) for one in found.activities] == [
        ("Rilevare le scorte", None, "declared"),
        ("Fare il giro", "giro", "declared"),
        ("Annotare cosa serve", "giro", "declared"),
    ]
    order = _one(found, "giro/1", "giro/2")
    assert (order.kind, order.standing) == ("precedes", "inferred")


def test_an_action_nobody_told_is_not_declared():
    invented = _read(_with_actions([*COUNTED, {"label": "Firmare il foglio", "source_evidence": ["firma il foglio"]}]), "Marco fa il giro del magazzino e annota cosa serve.")
    assert invented.activities[-1].standing == "inferred"


def test_an_action_told_again_stays_one_with_all_its_words():
    again = [{"label": "annotare cosa serve", "source_evidence": ["segna i pezzi mancanti"]}]
    merged, _ = merge_process_understanding(_with_actions(COUNTED), _with_actions(again))
    assert [(one.label, len(one.source_evidence)) for one in merged.steps[0].actions] == [("Fare il giro", 1), ("annotare cosa serve", 2)]


def test_undoing_a_step_comes_after_that_step():
    plan = _plan(steps=[
        {"id": "pagare", "label": "Pagare"}, {"id": "stornare", "label": "Stornare", "compensates_step_id": "pagare"}
    ], decisions=[], flow_edges=[], main_success_path=[])
    assert _one(_read(plan), "pagare", "stornare").kind == "precedes"


def test_a_step_undone_and_done_again_is_not_a_contradiction():
    plan = _plan(steps=[
        {"id": "pagare", "label": "Pagare"}, {"id": "stornare", "label": "Stornare", "compensates_step_id": "pagare"}
    ], decisions=[], flow_edges=[{"id": "f1", "source_id": "stornare", "target_id": "pagare", "label": "poi"}], main_success_path=[])
    assert _read(plan).contradicted == ()


def _with_a_return(gateway: str) -> ProcessUnderstanding:
    """L'esito dice quando si torna indietro, la freccia no."""
    plan = _plan(flow_edges=[
        {"id": "f1", "source_id": "controllare", "target_id": "basta", "label": "poi"},
        {"id": "f2", "source_id": "basta", "target_id": "controllare", "label": "poi"},
    ])
    plan.decisions[0].gateway_type = gateway
    plan.decisions[0].outcome_details[1].target_ref = "controllare"
    return plan


def test_a_branch_that_goes_back_takes_its_case_from_the_outcome():
    found = _read(_with_a_return("exclusive"))
    assert _one(found, "basta", "controllare").condition == "No"
    assert found.contradicted == ()


def test_the_name_of_a_parallel_branch_is_not_a_condition():
    assert _one(_read(_with_a_return("parallel")), "basta", "controllare").condition is None


def _relation(source: str, target: str, kind, standing="declared", condition=None) -> Relation:
    return Relation(source, target, kind, "described", standing, condition)


def _standings(*relations: Relation, loops=()) -> list[str]:
    return [one.standing for one in weighed(relations, loops)]


def test_two_statements_that_cannot_both_hold_are_both_contradicted():
    assert _standings(_relation("a", "b", "precedes"), _relation("b", "a", "precedes")) == ["contradicted"] * 2
    assert _standings(_relation("a", "b", "exclusive"), _relation("b", "a", "together")) == ["contradicted"] * 2


def test_a_deduction_does_not_contradict_a_source():
    assert _standings(_relation("a", "b", "precedes"), _relation("b", "a", "precedes", "inferred")) == ["declared", "contradicted"]


def test_a_return_a_loop_and_two_different_cases_do_not_contradict():
    back = _relation("b", "a", "precedes", condition="se manca qualcosa")
    assert "contradicted" not in _standings(_relation("a", "b", "precedes"), back)
    assert "contradicted" not in _standings(_relation("a", "b", "precedes"), _relation("b", "a", "precedes"), loops=[Loop(("a", "b"), None, None)])
    assert "contradicted" not in _standings(
        _relation("a", "b", "exclusive", condition="cliente nuovo"), _relation("a", "b", "together", condition="cliente storico")
    )


def test_a_log_gives_shares_and_says_nothing_about_what_it_never_saw():
    found = observed({("a", "b", "c"): 3, ("a", "c"): 1})
    assert {(one.source, one.target): one.frequency.share for one in found.relations} == {("a", "b"): 0.75, ("b", "c"): 0.75, ("a", "c"): 0.25}
    assert {one.ref: one.frequency.share for one in found.activities} == {"a": 1, "b": 0.75, "c": 1}
    assert {one.presence for one in found.activities} == {None}
    assert all(one.complete and one.frequency.basis == "observed" for one in found.traces)


def test_an_empty_log_is_no_evidence():
    assert observed({}) == observed({(): 4})


@pytest.mark.parametrize(("each", "back", "expected"), [
    ("one", "at_most_one", "1:1"), ("many", "one", "1:N"), ("one", "at_least_one", "N:1"), ("many", "many", "N:M"),
    ("many", None, None), (None, "one", None),
])
def test_a_ratio_needs_both_directions(each, back, expected):
    assert cardinality(each, back) == expected


def _links(*sources, decisions=()):
    found = described_links(build([said(n, "x", *facts) for n, facts in enumerate(sources)], decisions))
    return [(one.object, one.other, one.cardinality, one.standing) for one in found]


def test_the_links_between_objects_come_from_the_object_model_with_who_supports_them():
    one_way, back = link("ordine", "consegna", "many"), link("consegna", "ordine", "one")
    assert _links([one_way]) == [("consegna", "ordine", None, "declared")]
    assert _links([one_way, back]) == [("consegna", "ordine", "N:1", "declared")]
    assert _links([one_way, back], [one_way, back]) == [("consegna", "ordine", "N:1", "confirmed")]
    assert _links([one_way, back], decisions=[chosen(1, one_way)]) == [("consegna", "ordine", "N:1", "declared")]
    assert _links([one_way, back], decisions=[chosen(1, one_way), chosen(2, back)]) == [("consegna", "ordine", "N:1", "confirmed")]


def test_a_ratio_is_as_strong_as_its_weaker_direction():
    one_way, back = link("ordine", "consegna", "many"), link("consegna", "ordine", "one")
    assert _links([one_way], [back])[0][2:] == ("N:1", "declared")
    # Chi nomina il legame senza dire quanti non conferma il numero.
    assert _links([one_way], [link("ordine", "consegna")])[0][3] == "declared"


def test_a_quote_that_is_not_in_the_source_supports_no_link():
    unseen = [replace(said(n, "x", link("ordine", "consegna", "many")), quote_verified=False) for n in range(2)]
    assert [one.standing for one in described_links(build(unseen, []))] == ["inferred"]


def test_two_sources_that_count_differently_leave_the_ratio_open():
    back = link("consegna", "ordine", "one")
    assert _links([link("ordine", "consegna", "many"), back], [link("ordine", "consegna", "one")]) == [("consegna", "ordine", None, "contradicted")]


def test_the_links_seen_in_the_data_use_the_same_words():
    def seen(one, other, without, several):
        return SeenSide(one, other, 10, without, several, 3, (), ())

    log = SeenObjects((), (seen("ordine", "consegna", 2, 4), seen("consegna", "ordine", 0, 0)))
    assert [(one.object, one.other, one.cardinality, one.origin) for one in observed_links(log)] == [("ordine", "consegna", "1:N", "observed")]


def test_a_relation_links_two_different_elements():
    with pytest.raises(ValidationError):
        ProcessRelation(id="r", source_id="a", target_id="a", kind="precedes")


RELATION = {"id": "r1", "source_id": "ricevere", "target_id": "ordinare", "kind": "response", "source_evidence": ["prima"]}


def test_relations_survive_a_partial_amendment_and_collect_the_evidence():
    base = _plan(relations=[RELATION]).model_dump(mode="json")
    same = {**RELATION, "id": "altro", "source_evidence": ["seconda"]}
    other = {**RELATION, "id": "r2", "kind": "precedes"}
    merged = merge_process_understanding(base, {"title": "Acquisti", "relations": [same, other]})[0].model_dump(mode="json")
    assert [(one["kind"], one["source_evidence"]) for one in merged["relations"]] == [("response", ["prima", "seconda"]), ("precedes", ["prima"])]


def test_unifying_two_steps_moves_relations_and_compensations():
    plan = _plan(relations=[RELATION, {**RELATION, "id": "r2", "target_id": "preparare", "source_evidence": ["poi"]}])
    plan.steps[4].compensates_step_id = "preparare"
    out = rewrite_references(plan.model_dump(mode="json"), {"preparare": "ordinare"}, {})
    assert [(one["target_id"], one["source_evidence"]) for one in out["relations"]] == [("ordinare", ["prima", "poi"])]
    assert out["steps"][4]["compensates_step_id"] == "ordinare"
    assert rewrite_references(plan.model_dump(mode="json"), {"ordinare": "ricevere", "preparare": "ricevere"}, {})["relations"] == []


def test_a_step_unified_with_the_one_it_undoes_does_not_undo_itself():
    plan = _plan()
    plan.steps[4].compensates_step_id = "ordinare"
    for alias in ({"ordinare": "rifiutare"}, {"rifiutare": "ordinare"}):
        assert rewrite_references(plan.model_dump(mode="json"), alias, {})["steps"][4]["compensates_step_id"] is None


def test_removing_an_exception_removes_what_was_said_of_it():
    late = {"id": "tardi", "label": "Fornitore in ritardo", "attached_to_step_id": "ordinare"}
    plan = _plan(exceptions=[late], relations=[{**RELATION, "target_id": "tardi"}])
    assert remove_plan_element(plan, kind="exception", element_id="tardi").relations == []
    assert remove_plan_element(plan, kind="step", element_id="ordinare").relations == []


def test_removing_a_step_removes_what_was_said_of_it():
    assert remove_plan_element(_plan(relations=[RELATION]), kind="step", element_id="ordinare").relations == []


def test_undoing_a_step_that_is_gone_orders_nothing():
    plan = _plan(flow_edges=[])
    plan.steps[4].compensates_step_id = "ordinare"
    found = _read(remove_plan_element(plan, kind="step", element_id="ordinare"))
    assert not [one for one in found.relations if one.source == "ordinare"]


def test_the_extractor_is_not_asked_for_what_nobody_measured_yet():
    """I campi nuovi stanno nel piano e non nello schema mostrato al modello: l'estrazione resta quella delle baseline."""
    schema = json.dumps(ProcessUnderstanding.model_json_schema())
    assert not [name for name in ("ProcessRelation", "ProcessFrequency", '"relations"', '"presence"') if name in schema]


def test_an_old_plan_opens_as_it_was():
    plan = ProcessUnderstanding.model_validate({"title": "Vecchio", "steps": [{"id": "a", "label": "A"}]})
    assert (plan.relations, plan.steps[0].presence, plan.steps[0].frequency) == ([], None, None)


def test_only_what_was_said_is_saved():
    """Un piano che non usa i campi nuovi si salva come prima: i disegni gia' congelati restano identici."""
    silent = _plan().model_dump(mode="json")
    assert "relations" not in silent and not {"presence", "frequency"} & silent["steps"][0].keys()
    told = _plan(relations=[RELATION])
    told.steps[0].presence, told.steps[0].frequency = "optional", ProcessFrequency(basis="declared", wording="di solito")
    assert ProcessUnderstanding.model_validate(told.model_dump(mode="json")) == told


@pytest.mark.parametrize(("before", "again", "together"), [
    ("ac", "abc", "abc"), ("bc", "abc", "abc"), ("ab", "xy", "abxy"), ("abca", "ad", "adbca"),
])
def test_an_action_told_later_takes_its_place_among_the_others(before, again, together):
    merged = merge_actions([{"label": one} for one in before], [{"label": one} for one in again])
    assert [one["label"] for one in merged] == list(together)


def test_a_source_quoted_only_by_an_action_is_used():
    plan = _plan(steps=[{"id": "giro", "label": "Rilevare le scorte", "source_evidence": ["fa il giro del magazzino"], "actions": COUNTED}],
                 decisions=[], flow_edges=[], main_success_path=[])
    sources = [{"id": "s1", "name": "Voce", "content": "Fa il giro del magazzino."}, {"id": "s2", "name": "Procedura", "content": "Poi annota cosa serve."}]
    assert verify_plan_provenance(plan, sources).unused_sources == []
