"""Il valutatore del KDB si misura prima di misurare: cosa deve premiare, cosa punire, cosa ignorare."""

from __future__ import annotations

import json
import re

import pytest
from lxml import etree

from tests.evals.bef4llm import parse
from tests.evals.kdb import corpus
from tests.evals.kdb.behaviour import Net, Undecided, compare_behaviour, probes
from tests.evals.kdb.evaluate import Outcome, aggregate, ambiguity, score, told_order
from tests.evals.kdb.pet import compare_knowledge, read_pet
from tests.evals.kdb.quality import bpmn_quality
from tests.evals.kdb.scores import Counts, percentile, summary
from tests.evals.kdb.structure import (
    MATCH_THRESHOLD,
    calibrate,
    compare_structure,
    match_activities,
    rename,
)

EVERYTHING = frozenset({"activity", "gateway", "decision", "control_flow", "loop", "lane", "participant", "message_flow"})


def bpmn(nodes: str, flows: str, extra: str = "", lanes: str = "") -> str:
    """`nodes`: "a:task:Check order; g:exclusiveGateway". `flows`: "s>a a>g". Un inizio `s` e una fine `e` ci sono sempre."""
    drawn = ['<startEvent id="s"/>', '<endEvent id="e"/>']
    for item in filter(None, (part.strip() for part in nodes.split(";"))):
        key, tag, *name = item.split(":")
        drawn.append(f'<{tag} id="{key}" name="{name[0] if name else ""}"/>')
    arrows = [
        f'<sequenceFlow id="q{n}" sourceRef="{a}" targetRef="{b}"/>'
        for n, (a, b) in enumerate(pair.split(">") for pair in flows.split())
    ]
    return (
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" targetNamespace="t">'
        f'<process id="p">{lanes}{"".join(drawn + arrows)}{extra}</process></definitions>'
    )


CHOICE = bpmn(
    "a:task:Check order; g:exclusiveGateway; b:task:Ship goods; c:task:Refuse request; j:exclusiveGateway; d:task:Send invoice",
    "s>a a>g g>b g>c b>j c>j j>d d>e",
)
PARALLEL = CHOICE.replace("exclusiveGateway", "parallelGateway")


def compare(candidate: str, reference: str) -> dict[str, dict]:
    mine, theirs = parse(candidate), parse(reference)
    return compare_behaviour(mine, theirs, match_activities(mine, theirs), "prova")


def counts(candidate: str, reference: str) -> dict[str, Counts]:
    return compare_structure(parse(candidate), parse(reference), EVERYTHING)[0]


# --- cosa non deve cambiare il voto ------------------------------------------


def test_every_reference_is_perfect_against_itself() -> None:
    reports = [score(item, Outcome(xml=item.truth.bpmn)) for item in corpus.load("pmo")]
    total = aggregate(reports)
    assert {name: value["micro"]["f1"] for name, value in total["dimensions"].items()} == dict.fromkeys(
        total["dimensions"], 1.0
    )
    assert total["behaviour"]["strict"] == {"tpr": 1.0, "tnr": 1.0, "f1": 1.0, "balanced": 1.0}
    assert total["undecided"] == 0


def test_ids_do_not_matter() -> None:
    renamed = re.sub(r'(id|sourceRef|targetRef)="(\w+)"', r'\1="x_\2"', CHOICE)
    assert renamed != CHOICE
    assert all(value.f1 == 1.0 for value in counts(renamed, CHOICE).values())
    assert compare(renamed, CHOICE)["strict"]["balanced"] == 1.0


def test_two_drawings_of_the_same_behaviour_behave_the_same() -> None:
    one = bpmn(
        "a:task:Check order; g:exclusiveGateway; b:task:Ship goods; c:task:Refuse request; d:task:Send invoice",
        "s>a a>g g>b g>c g>d b>e c>e d>e",
    )
    two = bpmn(
        "a:task:Check order; g:exclusiveGateway; h:exclusiveGateway; b:task:Ship goods; c:task:Refuse request; "
        "d:task:Send invoice; j:exclusiveGateway",
        "s>a a>g g>b g>h h>c h>d b>j c>j d>j j>e",
    )
    assert compare(two, one)["strict"]["balanced"] == compare(one, two)["strict"]["balanced"] == 1.0
    assert counts(two, one)["gateway_type"].f1 < 1.0, "il disegno e' diverso e la struttura lo dice"
    assert counts(two, one)["control_flow"].f1 == 1.0


def test_a_glossary_translates_without_touching_the_drawing() -> None:
    glossary = {"Controlla ordine": "Check order"}
    italian = parse(CHOICE.replace("Check order", "Controlla ordine"))
    assert len(match_activities(italian, parse(CHOICE))) == 3
    assert len(match_activities(rename(italian, glossary), parse(CHOICE))) == 4


# --- cosa deve punire --------------------------------------------------------


def test_a_choice_drawn_as_parallel_is_wrong_in_both_directions() -> None:
    wrong = compare(PARALLEL, CHOICE)["strict"]
    assert wrong["tpr"] == 0.0 and wrong["balanced"] == 0.0
    result = counts(PARALLEL, CHOICE)
    assert result["gateway_role"].f1 == 1.0 and result["gateway_type"].f1 == 0.0
    assert result["decision"].f1 == 0.0


def test_a_model_that_allows_everything_accepts_the_valid_and_stops_nothing() -> None:
    flower = bpmn(
        "g:exclusiveGateway; a:task:Check order; b:task:Ship goods; c:task:Refuse request; d:task:Send invoice",
        "s>g g>a g>b g>c g>d a>g b>g c>g d>g g>e",
    )
    result = compare(flower, CHOICE)["strict"]
    assert result["tpr"] == 1.0 and result["tnr"] == 0.0 and result["balanced"] == 0.0
    assert 0.0 < result["f1"] < 1.0, "l'F1 consueto e la media armonica dicono cose diverse"


def test_a_missing_step_breaks_the_strict_view_but_not_the_order_of_the_rest() -> None:
    shorter = bpmn(
        "a:task:Check order; g:exclusiveGateway; b:task:Ship goods; c:task:Refuse request; j:exclusiveGateway",
        "s>a a>g g>b g>c b>j c>j j>e",
    )
    result = compare(shorter, CHOICE)
    assert result["strict"]["tpr"] == 0.0
    assert result["projected"]["balanced"] == 1.0
    assert counts(shorter, CHOICE)["activity"].recall == 0.75


def test_agreeing_on_one_step_only_is_not_a_right_order() -> None:
    lonely = bpmn("a:task:Check order", "s>a a>e")
    assert compare(lonely, CHOICE)["projected"]["balanced"] == 0.0


def test_an_engine_that_delivers_nothing_scores_zero_and_is_counted() -> None:
    item = next(item for item in corpus.load("pmo") if "loop" in item.dimensions)
    empty = aggregate([score(item, Outcome(xml=None, error="nessun BPMN"))])
    assert empty["failed"] == 1
    assert empty["dimensions"]["activity"]["micro"]["f1"] == 0.0
    assert empty["behaviour"]["strict"]["balanced"] == 0.0


def test_a_loop_and_a_lane_are_scored_where_the_work_is() -> None:
    again = bpmn("a:task:Check order; g:exclusiveGateway; b:task:Ship goods", "s>a a>g g>a g>b b>e")
    once = bpmn("a:task:Check order; b:task:Ship goods", "s>a a>b b>e")
    assert counts(again, once)["loop"] == Counts(0, 1, 0)
    lanes = (
        '<laneSet id="l"><lane id="l1" name="Sales"><flowNodeRef>a</flowNodeRef></lane>'
        '<lane id="l2" name="{}"><flowNodeRef>b</flowNodeRef></lane></laneSet>'
    )
    steps = ("a:task:Check order; b:task:Ship goods", "s>a a>b b>e")
    right, wrong = (bpmn(*steps, lanes=lanes.format(name)) for name in ("Warehouse", "Accounting"))
    assert counts(right, right)["lane"].f1 == 1.0
    assert counts(wrong, right)["lane"] == Counts(1, 2, 2)


# --- l'esecutore -------------------------------------------------------------


def net(xml: str) -> Net:
    model = parse(xml)
    return Net(model, {node.id: node.id for node in model.activities})


def test_an_inclusive_join_waits_only_for_what_can_still_arrive() -> None:
    inclusive = net(
        bpmn("g:inclusiveGateway; a:task; b:task; j:inclusiveGateway; c:task", "s>g g>a g>b a>j b>j j>c c>e")
    )
    for trace in (("a", "c"), ("b", "c"), ("a", "b", "c"), ("b", "a", "c")):
        assert inclusive.accepts(trace), trace
    for trace in (("c",), ("a", "c", "b", "c"), ("a", "c", "c")):
        assert not inclusive.accepts(trace), trace


def test_boundary_events_and_terminate_and_messages() -> None:
    timeout = '<boundaryEvent id="t" attachedToRef="a"{}/><sequenceFlow id="qt" sourceRef="t" targetRef="c"/>'
    steps = ("a:task; b:task; c:task", "s>a a>b b>e c>e")
    stops = net(bpmn(*steps, extra=timeout.format("")))
    assert stops.accepts(("a", "c")) and stops.accepts(("a", "b")) and not stops.accepts(("a", "b", "c"))
    goes_on = net(bpmn(*steps, extra=timeout.format(' cancelActivity="false"')))
    assert goes_on.accepts(("a", "b", "c")) and goes_on.accepts(("a", "c", "b"))
    ends = net(
        bpmn(
            "g:parallelGateway; a:task; b:task",
            "s>g g>a g>b a>x b>e",
            extra='<endEvent id="x"><terminateEventDefinition/></endEvent>',
        )
    )
    assert ends.accepts(("a",)) and ends.accepts(("b", "a")) and not ends.accepts(("b",))
    talk = net(
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><collaboration id="c">'
        '<messageFlow id="m" sourceRef="a" targetRef="s2"/></collaboration>'
        '<process id="p1"><startEvent id="s1"/><task id="a"/><endEvent id="e1"/>'
        '<sequenceFlow id="1" sourceRef="s1" targetRef="a"/><sequenceFlow id="2" sourceRef="a" targetRef="e1"/></process>'
        '<process id="p2"><startEvent id="s2"/><task id="b"/><endEvent id="e2"/>'
        '<sequenceFlow id="3" sourceRef="s2" targetRef="b"/><sequenceFlow id="4" sourceRef="b" targetRef="e2"/></process>'
        "</definitions>"
    )
    assert talk.accepts(("a", "b")) and not talk.accepts(("b", "a"))


def test_a_blocked_model_accepts_nothing_and_a_huge_choice_gives_no_verdict() -> None:
    stuck = net(bpmn("g:exclusiveGateway; a:task; b:task; j:parallelGateway", "s>g g>a g>b a>j b>j j>e"))
    assert not stuck.accepts(("a",)) and not stuck.accepts(("a", "b"))
    branches = "".join(f"; t{n}:task" for n in range(8))
    wide = net(bpmn(f"g:inclusiveGateway{branches}", "s>g " + " ".join(f"g>t{n} t{n}>e" for n in range(8))))
    with pytest.raises(Undecided):
        wide.accepts(("t1",))


def test_the_labels_agree_with_logs_we_did_not_write() -> None:
    """Oracolo indipendente: i log pubblicati da Kourani et al. per gli stessi processi."""
    try:
        base = corpus.dataset_dir("kourani-llm-process-modeling") / "ground_truth"
    except corpus.DatasetMissing as missing:
        pytest.skip(str(missing))
    checked = 0
    for item in corpus.load("pmo"):
        log = base / "ground_truth_xes_one_trace_per_variant" / f"{item.id[-2:]}.xes"
        if item.domain != "kourani":
            continue
        model = parse(item.truth.bpmn or "")
        reference = Net(model, {node.id: " ".join(node.name.casefold().split()) for node in model.activities})
        published = {
            tuple(
                " ".join(event.xpath("*[@key='concept:name']/@value")[0].casefold().split())
                for event in trace.findall("{*}event")
            )
            for trace in etree.parse(str(log)).getroot().iter("{*}trace")
        }
        assert all(reference.accepts(trace) for trace in sorted(published)[:60]), item.id
        assert not published & set(probes(reference, item.id).invalid), item.id
        checked += 1
    assert checked >= 10


# --- PET, conoscenza, conteggi -----------------------------------------------


def pet_document() -> dict:
    words = "The clerk checks the order . If valid , he ships the goods , otherwise he refuses it .".split()
    spans = [("Actor", [0, 1]), ("Activity", [2]), ("Activity Data", [3, 4]), ("XOR Gateway", [6]),
             ("Condition Specification", [7]), ("Actor", [9]), ("Activity", [10]), ("Activity Data", [11, 12]),
             ("XOR Gateway", [14]), ("Activity", [16]), ("Activity Data", [17])]
    links = [("actor performer", 1, 0), ("uses", 1, 2), ("flow", 1, 3), ("same gateway", 3, 8), ("flow", 3, 4),
             ("flow", 4, 6), ("actor performer", 6, 5), ("uses", 6, 7), ("flow", 8, 9), ("uses", 9, 10)]
    return {
        "tokens": [{"text": word} for word in words],
        "mentions": [{"type": kind, "tokenDocumentIndices": span} for kind, span in spans],
        "entities": [{"mentionIndices": ids} for ids in ([0, 5], [1], [2, 10], [3], [4], [6], [7], [8], [9])],
        "relations": [{"type": k, "headMentionIndex": a, "tailMentionIndex": b} for k, a, b in links],
    }


def test_pet_annotations_become_a_comparable_model() -> None:
    reference = read_pet(pet_document())
    assert [node.name for node in reference.model.activities] == ["checks the order", "ships the goods", "refuses it"]
    assert len(reference.model.gateways) == 1, "«if» e «otherwise» sono la stessa scelta"
    assert reference.model.nodes["m6"].lane == "The clerk", "«he» e' l'impiegato gia' nominato"
    drawn = bpmn(
        "a:task:Check order; g:exclusiveGateway; b:task:Ship goods; c:task:Refuse order",
        "s>a a>g g>b g>c b>e c>e",
    )
    result, _ = compare_structure(parse(drawn), reference.model, frozenset({"activity", "decision", "control_flow"}))
    assert all(value.f1 == 1.0 for value in result.values()), result


def test_pet_knowledge_counts_actors_objects_and_rules() -> None:
    plan = {
        "actors": [{"id": "x", "label": "Impiegato"}, {"id": "y", "label": "Manager"}],
        "data_objects": [{"id": "o", "label": "order"}],
        "steps": [{"id": "1", "label": "Check order", "inputs": ["o"], "outputs": ["goods"]}],
        "decisions": [{"id": "d", "outcome_details": [{"label": "sì", "condition": "valid"}, {"label": "no"}]}],
    }
    found = compare_knowledge(plan, read_pet(pet_document()), {"Check order": "m1"}, {"Impiegato": "clerk"})
    assert found["actor"] == Counts(1, 2, 1)
    assert found["object_type"] == Counts(2, 2, 2)
    assert found["object_relation"] == Counts(1, 2, 3)
    assert found["business_rule"] == Counts(1, 2, 1)


def test_asking_about_the_ambiguous_sentence_is_what_counts() -> None:
    sentences = [
        {"sentence": "The parcel is shipped soon after approval", "ambiguous": True},
        {"sentence": "The manager signs the contract", "ambiguous": False},
    ]
    plan = {"unknowns": [{"question": "How soon after approval is the parcel shipped?"}]}
    assert ambiguity(plan, sentences, {}) == Counts(1, 1, 1)
    assert ambiguity({}, sentences, {}) == Counts(0, 0, 1)


def test_a_told_step_that_is_not_drawn_is_lost() -> None:
    plan = {
        "steps": [{"id": "1", "label": "Check order"}, {"id": "2", "label": "Ship goods"}, {"id": "3", "label": "Archive"}],
        "flow_edges": [{"source_id": "1", "target_id": "2"}, {"source_id": "2", "target_id": "3"}],
    }
    assert told_order(plan, parse(CHOICE)) == {"steps": 3, "steps_lost": 1, "told_edges": 2, "told_edges_kept": 1}


def test_nothing_to_find_is_neither_a_success_nor_a_failure() -> None:
    result = summary([{"loop": Counts()}, {"loop": Counts(1, 2, 1)}])
    assert result["loop"]["processes"] == 1
    assert result["loop"]["macro_f1"] == pytest.approx(0.6667)
    assert Counts(0, 0, 3).precision == 0.0 and Counts(0, 3, 0).recall == 0.0
    assert [percentile([3.0, 1.0, 2.0, 4.0], share) for share in (0.5, 0.95)] == [2.0, 4.0]


def test_the_matching_threshold_is_the_one_the_hand_labels_choose() -> None:
    scores = {step / 20: calibrate(step / 20).f1 for step in range(2, 20)}
    assert scores[MATCH_THRESHOLD] == max(scores.values())
    assert scores[MATCH_THRESHOLD] >= 0.79


def test_drawing_defects_are_counted() -> None:
    clean = bpmn_quality(CHOICE)
    assert clean["omg_valid"] and clean["sound"] and not clean["gateways_1_1"] and not clean["gateways_redundant"]
    messy = bpmn_quality(
        bpmn(
            "a:task:Check order; x:exclusiveGateway; g:exclusiveGateway; h:exclusiveGateway; b:task:Ship; c:task:Ship; "
            "d:task:Refuse; z:task:Lost",
            "s>a a>x x>g g>b g>h h>c h>d b>e c>e d>e",
        )
    )
    assert (messy["gateways_1_1"], messy["gateways_redundant"], messy["isolated"], messy["duplicated_activities"]) == (1, 1, 1, 1)


# --- sicurezza ---------------------------------------------------------------


def test_a_hostile_bpmn_is_refused_before_it_is_read(tmp_path) -> None:
    secret = tmp_path / "segreto.txt"
    secret.write_text("riservato", encoding="utf-8")
    entity = f'<!DOCTYPE d [<!ENTITY x SYSTEM "{secret.as_uri()}">]>'
    laughs = '<!DOCTYPE d [<!ENTITY a "ha"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
    item = corpus.load("pmo")[0]
    for prefix in (entity, laughs):
        with pytest.raises(ValueError, match="DTD"):
            score(item, Outcome(xml=prefix + CHOICE))


def test_a_report_carries_no_source_text_and_no_reference() -> None:
    item = corpus.load("pmo")[0]
    text = json.dumps(score(item, Outcome(xml=item.truth.bpmn)).as_dict(), ensure_ascii=False)
    assert item.sources[0].content[:60] not in text and "sequenceFlow" not in text
