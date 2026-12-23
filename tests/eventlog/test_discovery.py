"""Il disegno ricavato da un log: i blocchi giusti, e nessun caso che il disegno pieno non sappia rifare."""

import random
from collections import Counter

import pytest

from backend.agents.run_context import BpmnSaveRejected
from backend.bpmn.compiler import build_bpmn_semantic_model
from backend.bpmn.graph_mode import plan_is_a_graph
from backend.bpmn.omg_conformance import assert_agent_bpmn_xsd_transition
from backend.bpmn.plan_import import plan_from_bpmn
from backend.bpmn.validation import validate_bpmn_semantic_model
from backend.eventlog.conformance import SINK, PetriNet, Transition, build_petri_net, measure_precision, replay_trace
from backend.eventlog.discovery import Block, discover
from backend.eventlog.drawing import draw, plan_of
from backend.eventlog.drawn_processes import BPMN_SOURCE
from backend.simulation.engine import get_engine


def shape(block: Block) -> str:
    if block.kind == "step":
        return block.name
    if block.kind == "nothing":
        return "-"
    return f"{block.kind}({', '.join(sorted(map(shape, block.children)) if block.kind in ('choice', 'parallel') else map(shape, block.children))})"


def log(*traces: str) -> Counter[tuple[str, ...]]:
    return Counter(tuple(trace) for trace in traces)


@pytest.mark.parametrize(("traces", "expected"), [
    (["abc"], "sequence(a, b, c)"),
    (["abd", "acd"], "sequence(a, choice(b, c), d)"),
    (["abcd", "acbd"], "sequence(a, parallel(b, c), d)"),
    (["abc", "ac"], "sequence(a, choice(-, b), c)"),
    (["ab", "abb", "abbb"], "sequence(a, loop(b, -))"),
    (["abd", "abcbd", "abcbcbd"], "sequence(a, loop(b, c), d)"),
    (["a"], "a"),
    (["", "a"], "choice(-, a)"),
])
def test_the_blocks_say_what_the_cases_do(traces: list[str], expected: str) -> None:
    assert shape(discover(log(*traces))) == expected


def test_a_rare_shortcut_does_not_change_the_shape_unless_asked() -> None:
    cases = Counter({tuple("abcd"): 97, tuple("dabc"): 3})
    assert shape(discover(cases, rare=0.2)) == "sequence(a, b, c, d)"
    assert shape(discover(cases)) == "parallel(d, sequence(a, b, c))"


def test_every_road_counts_how_many_cases_take_it() -> None:
    block = discover(Counter({tuple("abd"): 30, tuple("acd"): 10}))
    choice = next(child for child in block.children if child.kind == "choice")
    assert {child.name: child.times for child in choice.children} == {"b": 30, "c": 10}
    flows = draw(block, name="Prova").xml
    assert 'name="75%"' in flows and 'name="25%"' in flows


def _some_logs() -> list[Counter[tuple[str, ...]]]:
    dice = random.Random(2019)
    logs = []
    for _ in range(80):
        steps = "abcd"[: dice.randint(2, 4)]
        logs.append(Counter(
            {tuple(dice.choices(steps, k=dice.randint(1, 7))): dice.randint(1, 9) for _ in range(dice.randint(1, 8))}
        ))
    return logs


@pytest.mark.parametrize("cases", _some_logs())
def test_the_full_drawing_can_redo_every_case(cases: Counter[tuple[str, ...]]) -> None:
    drawing = draw(discover(cases), name="Prova")
    net = build_petri_net(drawing.xml, relevant_elements=drawing.elements.values())
    for trace in cases:
        assert _allows(net, [drawing.elements[step] for step in trace]), trace


def _allows(net: PetriNet, trace: list[str]) -> bool:
    """Se il disegno ammette la sequenza, provando ogni strada: il replay ne sceglie una sola e puo' sbagliarla."""
    def spread(states: set[frozenset[tuple[str, int]]]) -> set[frozenset[tuple[str, int]]]:
        waiting = list(states)
        while waiting:
            marking = Counter(dict(waiting.pop()))
            for silent in (t for t in net.transitions if t.element_id is None):
                if after := _after(marking, silent):
                    if after not in states:
                        states.add(after)
                        waiting.append(after)
        return states

    states = spread({frozenset(net.initial.items())})
    for element in trace:
        states = spread({
            after for state in states for step in net.by_element[element] if (after := _after(Counter(dict(state)), step))
        })
    return frozenset({(SINK, 1)}) in states


def _after(marking: Counter[str], transition: Transition) -> frozenset[tuple[str, int]] | None:
    if any(marking[place] < 1 for place in transition.consume):
        return None
    marking = marking.copy()
    marking.subtract(transition.consume)
    marking.update(transition.produce)
    return frozenset((place, count) for place, count in marking.items() if count)


@pytest.mark.parametrize("rare", [0.0, 0.2, 0.4])
def test_the_drawing_is_a_valid_bpmn(rare: float) -> None:
    for cases in _some_logs()[:20]:
        plan = plan_of(discover(cases, rare=rare), title="Prova")
        # Il compilatore lo disegna com'e', senza ricucire niente: dal log manca solo chi fa cosa.
        assert plan_is_a_graph(plan)
        model = build_bpmn_semantic_model(process_id="P", process_name="Prova", process=plan)
        assert model.model_warnings == ["Nessun ruolo/lane rilevato dalle note."]
        assert validate_bpmn_semantic_model(model) == []
        # Lo stesso controllo OMG BPMN 2.0 dei disegni degli agenti: schema ufficiale e comportamento.
        xml = draw(discover(cases, rare=rare), name="Prova").xml
        assert_agent_bpmn_xsd_transition(previous_xml=None, proposed_xml=xml, source=BPMN_SOURCE)


def test_a_drawing_that_would_get_stuck_is_not_saved() -> None:
    xml = draw(discover(log("abc", "acb")), name="Prova").xml
    broken = xml.replace("<bpmn:parallelGateway", "<bpmn:exclusiveGateway", 1).replace(
        "</bpmn:parallelGateway>", "</bpmn:exclusiveGateway>", 1
    )
    assert broken != xml
    with pytest.raises(BpmnSaveRejected):
        assert_agent_bpmn_xsd_transition(previous_xml=None, proposed_xml=broken, source=BPMN_SOURCE)


def test_the_agents_can_read_the_drawing() -> None:
    drawing = draw(discover(log("abd", "acd", "abcbd")), name="Prova")
    assert {step.label for step in plan_from_bpmn(drawing.xml).steps} >= {"a", "b", "c", "d"}


def test_many_parallel_branches_are_replayed_to_the_end() -> None:
    """Sei rami in parallelo: provare ogni ordine fermava il calcolo a meta', e la fitness usciva troppo bassa."""
    tasks = [Block("choice", 10, children=(Block("step", 9, name), Block("nothing", 1))) for name in "abcdef"]
    drawing = draw(Block("parallel", 10, children=tuple(tasks)), name="Prova")
    net = build_petri_net(drawing.xml, relevant_elements=drawing.elements.values())
    for trace in ("abcdef", "fbd", "a"):
        tally, _, final = replay_trace(net, [drawing.elements[step] for step in trace])
        assert (tally.missing, final) == (0, Counter({SINK: 1}))
    precision = measure_precision(net, [(tuple(drawing.elements[step] for step in "abcdef"), 1)])
    assert precision is not None and precision.allowed == 6 + 5 + 4 + 3 + 2 + 1


def test_a_large_process_found_in_the_data_is_drawn_by_phases_and_replays_the_same():
    """Un disegno grande si legge a fasi; ripassarci sopra i casi da' le stesse attivita'."""
    steps = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRST"
    drawing = draw(discover(log(steps, steps[:20] + steps[21] + steps[20] + steps[22:])), name="Grande")
    assert drawing.xml.count("<bpmn:subProcess") > 1
    net = build_petri_net(get_engine().prepare_bpmn(drawing.xml))
    assert set(drawing.elements.values()) <= set(net.activities)
