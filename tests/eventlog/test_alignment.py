"""Le correzioni minime: uguali a una ricerca esaustiva sulla rete, su disegni e casi a caso."""

from __future__ import annotations

import heapq
import random
from collections import Counter

import pytest

from backend.eventlog.alignment import Corrections, blocks_of
from backend.eventlog.conformance import SINK, PetriNet, Transition, build_petri_net
from backend.eventlog.discovery import Block
from backend.eventlog.drawing import draw


def _random_block(rng: random.Random, names: list[str], depth: int) -> Block:
    if len(names) == 1 or depth == 0:
        step = Block("step", 1, names[0])
        return Block("choice", 1, children=(step, Block("nothing", 1))) if rng.random() < 0.3 else step
    cut = rng.randint(1, len(names) - 1)
    parts = tuple(_random_block(rng, part, depth - 1) for part in (names[:cut], names[cut:]))
    kind = rng.choice(["sequence", "choice", "parallel", "loop"])
    if kind == "loop" and rng.random() < 0.5:
        return Block("loop", 1, children=(_random_block(rng, names, depth - 1), Block("nothing", 1)))
    return Block(kind, 1, children=parts)


def _searched(net: PetriNet, trace: tuple[str, ...]) -> int:
    """Il minimo di correzioni provando ogni strada (Dijkstra su posizione e marcatura)."""
    start = (0, frozenset(net.initial.items()))
    best = {start: 0}
    queue = [(0, 0, start)]
    tick = 0
    while queue:
        cost, _, state = heapq.heappop(queue)
        if cost > best[state]:
            continue
        at, marking = state
        if at == len(trace) and dict(marking) == {SINK: 1}:
            return cost
        ways = [(1, (at + 1, marking))] if at < len(trace) else []
        tokens = Counter(dict(marking))
        for transition in net.transitions:
            if any(tokens[place] < 1 for place in transition.consume):
                continue
            after = Counter(tokens)
            after.subtract(transition.consume)
            after.update(transition.produce)
            reached = frozenset((place, count) for place, count in after.items() if count)
            ways.append((int(transition.element_id is not None), (at, reached)))
            if at < len(trace) and transition.element_id == trace[at]:
                ways.append((0, (at + 1, reached)))
        for extra, following in ways:
            if cost + extra < best.get(following, 10**9):
                best[following] = cost + extra
                tick += 1
                heapq.heappush(queue, (cost + extra, tick, following))
    raise AssertionError("la rete non arriva alla fine")


@pytest.mark.parametrize("seed", range(150))
def test_corrections_are_the_true_minimum_on_the_compiled_drawing(seed):
    rng = random.Random(seed)
    names = [f"Passo {n}" for n in range(rng.randint(1, 6))]
    drawing = draw(_random_block(rng, names, 3), name="Prova")
    net = build_petri_net(drawing.xml)
    block = blocks_of(net)

    assert block is not None and block.steps() == set(drawing.elements.values())
    corrections = Corrections(block)
    drawn = sorted(drawing.elements.values())
    for _ in range(12):
        trace = tuple(rng.choice(drawn) for _ in range(rng.randint(0, 7)))
        assert corrections.of(trace) == _searched(net, trace), trace


def test_a_step_unknown_to_the_drawing_is_one_correction():
    corrections = Corrections(Block("sequence", 1, children=(Block("step", 1, "A"), Block("step", 1, "B"))))

    assert corrections.of(("A", "B")) == 0
    assert corrections.of(("A", "X", "B")) == 1
    assert corrections.of(("B", "A")) == 2
    assert corrections.of(()) == 2


def test_a_drawing_that_is_not_made_of_blocks_has_none():
    # Due rami paralleli con un'attesa di traverso: a destra si aspetta anche un pezzo di sinistra.
    ways = [
        ("apri", None, ("source",), ("p1", "p2")), ("a", "A", ("p1",), ("p3", "p4")), ("b", "B", ("p3",), ("p5",)),
        ("c", "C", ("p2", "p4"), ("p6",)), ("chiudi", None, ("p5", "p6"), ("sink",)),
    ]
    assert blocks_of(PetriNet([Transition(*way) for way in ways], Counter({"source": 1}), {}, {})) is None


@pytest.mark.parametrize("seed", range(20))
def test_a_drawing_folded_into_phases_gives_the_same_corrections(seed):
    rng = random.Random(seed)
    names = [f"Passo {n}" for n in range(40)]
    # Una parte dopo l'altra: un parallelo grande non si divide in fasi, una sequenza si'.
    block = Block("sequence", 1, children=tuple(_random_block(rng, names[at:at + 5], 4) for at in range(0, 40, 5)))
    drawing = draw(block, name="Prova")
    found = blocks_of(build_petri_net(drawing.xml))

    assert "subProcess" in drawing.xml
    assert found is not None and found.steps() == set(drawing.elements.values())
    direct, folded = Corrections(block), Corrections(found)
    for _ in range(5):
        trace = tuple(rng.choice(names) for _ in range(rng.randint(0, 15)))
        elements = tuple(drawing.elements.get(name, "") for name in trace)
        assert folded.of(elements) == direct.of(tuple(name if name in drawing.elements else "" for name in trace))


def _random_path(rng: random.Random, names: list[str]) -> Block:
    """Un percorso con salti e ritorni a caso, sempre intero dall'inizio alla fine."""
    cuts = sorted(rng.sample(range(1, len(names)), rng.randint(1, len(names) - 1)))
    parts = [names[a:b] for a, b in zip([0, *cuts], [*cuts, len(names)], strict=True)]
    size = len(parts)
    links = {(None, 0), (size - 1, None), *((at, at + 1) for at in range(size - 1))}
    ends = [None, *range(size)]
    links |= {link for _ in range(rng.randint(1, 5)) if (link := (rng.choice(ends), rng.choice(ends))) != (None, None)}
    ordered = sorted(links, key=str)
    return Block(
        "flow", 1, children=tuple(_random_block(rng, part, 2) for part in parts),
        links=tuple((begin, end, 1) for begin, end in ordered),
    )


@pytest.mark.parametrize("seed", range(80))
def test_a_path_with_free_jumps_and_returns_is_drawn_and_aligned_exactly(seed):
    rng = random.Random(seed)
    names = [f"Passo {n}" for n in range(rng.randint(2, 6))]
    block = _random_path(rng, names)
    if seed % 3 == 0:
        block = Block("parallel", 1, children=(block, Block("step", 1, "Accanto")))
        names = [*names, "Accanto"]
    drawing = draw(block, name="Prova")
    net = build_petri_net(drawing.xml)
    found = blocks_of(net)

    assert found is not None and found.steps() == set(drawing.elements.values())
    drawn, direct = Corrections(found), Corrections(block)
    names = sorted(drawing.elements)
    for _ in range(8):
        trace = tuple(rng.choice(names) for _ in range(rng.randint(0, 7)))
        elements = tuple(drawing.elements[name] for name in trace)
        assert drawn.of(elements) == direct.of(trace) == _searched(net, elements), trace
