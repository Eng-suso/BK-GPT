"""La stessa attivita' in due punti del processo: riconosciuta, disegnata due volte e confrontata col log come una sola."""

from __future__ import annotations

import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree

import pytest

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.alignment import Corrections, blocks_of, corrections_by_case
from backend.eventlog.analysis import analyze
from backend.eventlog.bpmn_match import ActivityMatch, ModelElement, report_for, same_steps, suggest_matches
from backend.eventlog.conformance import build_petri_net, check_conformance
from backend.eventlog.discovery import Block, Trace
from backend.eventlog.drawing import draw
from backend.eventlog.mapping import QualityReport
from backend.eventlog.model import CanonicalEvent, EventLog
from backend.eventlog.paths import Paths
from backend.eventlog.roles import likely_roles, role_of
from tests.eventlog.test_alignment import _random_block, _searched


def _case(rng: random.Random) -> Trace:
    """Il controllo si fa prima di lavorare la pratica e prima di chiuderla."""
    middle = [rng.choice(("Lavora", "Delega")), "Scrivi", *(["Correggi"] if rng.random() < 0.4 else [])]
    return ("Apri", "Controlla", *middle, "Firma", "Controlla", rng.choice(("Chiudi", "Archivia")))


def _log(seed: int = 0, cases: int = 400) -> Counter[Trace]:
    rng = random.Random(seed)
    return Counter(_case(rng) for _ in range(cases))


def _names(block: Block) -> list[str]:
    return [block.name] if block.kind == "step" else [name for child in block.children for name in _names(child)]


def _events(log: Counter[Trace]) -> EventLog:
    start = datetime(2026, 1, 5, 9, tzinfo=timezone.utc)
    return EventLog(origin="real", events=tuple(
        CanonicalEvent(case_id=f"{at}-{time}", activity=step, end=start + timedelta(minutes=minute))
        for at, (trace, times) in enumerate(log.items()) for time in range(times) for minute, step in enumerate(trace)
    ))


def test_the_two_points_are_told_apart_by_what_is_around_them():
    log = _log()
    role = role_of(log, "Controlla")

    assert next(likely_roles(log)) == "Controlla" and role is not None
    assert all(role.second(case, 1) != role.second(case, len(case) - 2) for case in log)
    assert list(likely_roles(log)) == ["Controlla"]


def test_a_repeated_step_is_drawn_twice_and_the_drawing_refuses_what_never_happens():
    drawing = discover_adaptive(_log())

    assert Counter(_names(drawing))["Controlla"] == 2
    assert all(map(Paths(drawing).admits, _log(seed=1)))
    assert not Paths(drawing).admits(("Apri", "Controlla", "Chiudi"))
    assert drawing == discover_adaptive(_log())


def test_a_step_done_again_in_the_same_point_stays_one():
    rng = random.Random(0)
    log = Counter(("Apri", *("Prova",) * rng.choice((1, 1, 2, 3)), "Chiudi") for _ in range(300))

    assert Counter(_names(discover_adaptive(log)))["Prova"] == 1


def test_every_case_follows_the_compiled_drawing_with_one_match_for_the_repeated_step():
    log = _log()
    drawing = draw(discover_adaptive(log), name="Pratiche")
    events = _events(log)

    counted = corrections_by_case(events, drawing.xml, drawing.elements)
    assert counted.exact and {case.corrections for case in counted.cases} == {0}
    replayed = check_conformance(events, drawing.xml, drawing.elements)
    assert replayed.fitness == 1
    # Il disegno permette solo cio' che succede: la precision deve vederlo anche con due riquadri uguali.
    assert replayed.precision is not None and replayed.precision.value > 0.99


@pytest.mark.parametrize("seed", range(60))
def test_corrections_are_the_true_minimum_when_a_name_is_repeated(seed):
    rng = random.Random(seed)
    names = [f"Passo {n}" for n in range(rng.randint(3, 6))]
    names[rng.randrange(1, len(names))] = names[0]
    drawing = draw(_random_block(rng, names, 3), name="Prova")
    net = build_petri_net(drawing.xml, relevant_elements=drawing.elements.values())
    block = blocks_of(net)

    assert block is not None and block.steps() == set(drawing.elements.values())
    drawn = sorted(drawing.elements.values())
    for _ in range(12):
        trace = tuple(rng.choice(drawn) for _ in range(rng.randint(0, 7)))
        corrections = Corrections(block)
        needed, least = corrections.of(trace), _searched(net, trace)
        assert needed == least if corrections.exact else needed >= least, trace


def test_far_cases_are_an_estimate_only_when_many_long_branches_share_a_step():
    def drawn(branches: str) -> tuple[Corrections, tuple[str, ...], tuple[str, ...]]:
        ways = [[*(f"{b}{n}" for n in range(6)), "Controlla"] for b in branches]
        steps = (Block("sequence", 1, children=tuple(Block("step", 1, name) for name in way)) for way in ways)
        usual = (*(f"{b}{n}" for b in branches for n in range(6)), *("Controlla",) * len(branches))
        backwards = (*(f"{b}{n}" for n in reversed(range(6)) for b in branches), *("Controlla",) * len(branches))
        return Corrections(Block("parallel", 1, children=tuple(steps))), usual, backwards

    corrections, usual, far = drawn("abcd")
    # Di ogni ramo resta al suo posto un passo solo: gli altri cinque vanno tolti e rifatti.
    assert corrections.of(usual) == 0 and corrections.of(far) == 4 * 5 * 2 and corrections.exact

    corrections, usual, far = drawn("abcde")
    assert corrections.of(usual) == 0 and corrections.exact
    # Con pochi passi in comune si prova ogni modo di dividerli: il minimo e' esatto anche con cinque rami.
    assert corrections.of(far[:-4]) == 54 and corrections.exact
    assert corrections.of(far) >= 5 * 5 * 2 and not corrections.exact


def test_a_box_with_the_same_name_is_observed_unless_the_consultant_told_them_apart():
    names = {"uno": "Controlla", "due": "controlla ", "tre": "Firma"}
    elements = [ModelElement(element_id, name) for element_id, name in names.items()]

    assert same_steps(names, ["uno"]) == {"due": "uno"}
    assert same_steps(names, ["uno", "due"]) == {}
    report = report_for([ActivityMatch("Controlla", 10, "uno", "same_name")], elements)
    assert [element.element_id for element in report.unobserved_elements] == ["tre"]


def test_another_log_on_the_same_drawing_finds_the_repeated_step_by_name():
    drawing = draw(discover_adaptive(_log()), name="Pratiche")
    boxes = {element.get("id", ""): element.get("name", "") for element in ElementTree.fromstring(drawing.xml).iter()}
    elements = [ModelElement(element_id, name) for element_id, name in boxes.items() if name in drawing.elements]
    assert len(elements) == len(drawing.elements) + 1
    another = _events(_log(seed=5, cases=50))

    analysis = analyze(another, QualityReport(0, 0, 0, 0, 0, None, None, 0, []), elements)

    assert not analysis.matches.unmatched_activities and not analysis.matches.unobserved_elements
    counted = corrections_by_case(another, drawing.xml, {m.activity: m.element_id for m in analysis.matches.matches})
    assert {case.corrections for case in counted.cases} == {0}


def test_two_resources_with_the_same_name_are_left_to_the_consultant():
    doubled = [ModelElement("uno", "Ufficio"), ModelElement("due", "Ufficio")]

    assert suggest_matches(Counter(["Ufficio"]), doubled).unmatched_activities == ("Ufficio",)
