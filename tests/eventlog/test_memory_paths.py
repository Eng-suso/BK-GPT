"""Un percorso che ricorda da dove si e' passati, e i rami che hanno un'attivita' in comune."""

from __future__ import annotations

import random
from collections import Counter

from backend.eventlog.adaptive import adaptive_with, discover_adaptive
from backend.eventlog.alignment import Corrections
from backend.eventlog.discovery import Block
from backend.eventlog.memory_paths import with_memory
from backend.eventlog.paths import Paths
from backend.eventlog.sharing import ways_to_share
from backend.eventlog.trial import alterations


def _rounds(cases: int, rng: random.Random) -> Counter[tuple[str, ...]]:
    """Giri di lavoro da due inizi: il corriere parte solo nei giri urgenti, la posta solo negli altri. Si puo' ricominciare."""
    log: Counter[tuple[str, ...]] = Counter()
    for _ in range(cases):
        case: list[str] = []
        while not case or rng.random() < 0.4:
            begin, end = rng.choice((("urgente", "corriere"), ("normale", "posta")))
            case += [begin, "controlla", "firma", end]
        log[tuple(case)] += 1
    return log


def test_the_drawing_remembers_how_the_round_began():
    drawing = Paths(discover_adaptive(_rounds(600, random.Random(1))))

    urgent, normal = ("urgente", "controlla", "firma", "corriere"), ("normale", "controlla", "firma", "posta")
    assert drawing.admits(urgent + normal + normal)
    # L'inizio e' tre passi indietro: collegando solo i passi vicini passerebbero tutti e due.
    assert not drawing.admits(("normale", "controlla", "firma", "corriere"))
    assert not drawing.admits((*urgent, "normale", "controlla", "firma", "corriere"))


def test_a_follow_up_missing_by_chance_does_not_divide_a_node():
    # 0 o 1, poi 2, poi 3 o 4 senza legame; con 10 casi da ``1`` non vedere mai ``4`` puo' essere fortuna.
    walks = Counter({(0, 2, 3): 300, (0, 2, 4): 300, (1, 2, 3): 10})

    node_of, on_copies = with_memory(walks, 5)

    assert node_of == [0, 1, 2, 3, 4]
    assert on_copies == {walk: walk for walk in walks}


def test_recording_errors_do_not_hide_what_never_happens():
    walks = Counter({(0, 2, 3): 300, (1, 2, 4): 300, (0, 2, 4): 3, (1, 2, 3): 2})

    node_of, on_copies = with_memory(walks, 5)

    assert sorted(node_of) == [0, 1, 2, 2, 3, 4]
    assert on_copies[0, 2, 3][1] != on_copies[1, 2, 4][1]


def test_every_copy_has_cases_and_every_case_keeps_its_nodes():
    rng = random.Random(3)
    walks: Counter[tuple[int, ...]] = Counter()
    for _ in range(400):
        begin = rng.randrange(3)
        walks[begin, 3, *(4, 3) * rng.randrange(3), 5 + begin, 8] += 1

    node_of, on_copies = with_memory(walks, 9)

    assert {copy for copies in on_copies.values() for copy in copies} == set(range(len(node_of)))
    assert all(tuple(node_of[copy] for copy in copies) == walk for walk, copies in on_copies.items())


def test_every_way_to_share_a_step_is_tried_once():
    ways = ways_to_share(("a", "x", "x", "b"), [frozenset("ax"), frozenset("bx")])

    assert ways is not None
    assert sorted(ways) == sorted([
        [("a", "x", "x"), ("b",)], [("a", "x"), ("x", "b")], [("a",), ("x", "x", "b")],
    ])
    assert ways_to_share(("x",) * 9, [frozenset("x"), frozenset("x")]) is None


def test_corrections_are_exact_when_two_branches_share_a_step():
    a, b, x = (Block("step", 1, name) for name in "abx")
    drawing = Block("parallel", 1, children=(Block("sequence", 1, children=(a, x)), Block("sequence", 1, children=(x, b))))
    corrections = Corrections(drawing)

    assert corrections.of(("a", "x", "x", "b")) == 0
    assert corrections.of(("x", "b", "a", "x")) == 0
    assert corrections.of(("a", "x", "b")) == 1
    assert corrections.of(("b", "x", "x", "a")) == 4
    assert corrections.exact


def test_remembering_only_narrows_the_drawing_even_among_errors():
    log = _rounds(600, random.Random(2))
    rng = random.Random(5)
    for case in rng.choices(sorted(log), k=60):
        at = rng.randrange(len(case))
        log[(*case[:at], *case[at + 1:])] += 1

    plain, remembering = (adaptive_with(log, 0.05, memory=memory) for memory in (False, True))

    assert len(list(remembering.steps())) == len(list(plain.steps()))
    alone, narrower = Paths(plain), Paths(remembering)
    cases = [*log, *alterations(sorted(log), 3)]
    assert all(alone.admits(case) for case in cases if narrower.admits(case))
    assert sum(map(narrower.admits, cases)) < sum(map(alone.admits, cases))


def test_a_copy_born_from_one_error_is_not_drawn():
    log = _rounds(600, random.Random(3))
    log["urgente", "controlla", "firma", "posta"] += 1

    drawing = Paths(adaptive_with(log, 0.05, memory=True))

    assert not drawing.admits(("urgente", "controlla", "firma", "posta"))
    assert drawing.admits(("urgente", "controlla", "firma", "corriere"))
