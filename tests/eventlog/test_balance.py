"""Il livello bilanciato e il conto veloce delle strade: gli stessi numeri dei conti completi."""

import random
from collections import Counter

import pytest

from backend.eventlog import alignment
from backend.eventlog.adaptive import adaptive_with
from backend.eventlog.alignment import Corrections, _node
from backend.eventlog.balance import _trial, balance, discover_balanced
from backend.eventlog.discovery import Block, discover
from backend.eventlog.paths import Paths
from backend.eventlog.touch_up import recounted, touch_ups

NOTHING = Block("nothing", 0)


def _step(name):
    return Block("step", 0, name)


def _made(kind, *children):
    return Block(kind, 0, children=children)


def _random_log(seed, steps="abcdef", cases=60):
    draw = random.Random(seed)
    usual = [draw.sample(steps, draw.randint(2, len(steps))) for _ in range(4)]
    log = Counter()
    for _ in range(cases):
        trace = list(draw.choice(usual))
        if draw.random() < 0.4:
            trace.insert(draw.randrange(len(trace) + 1), draw.choice(steps))
        log[tuple(trace)] += 1
    return log


@pytest.mark.parametrize("seed", range(12))
def test_the_quick_count_is_the_minimum_of_the_full_one(seed):
    log = _random_log(seed)
    for block in (adaptive_with(log, 0.1), discover(log, rare=0.2), discover(log)):
        paths, full = Paths(block), _node(block)
        for trace in [*log, (), ("a",) * 5, tuple("fedcba")]:
            assert paths.corrections(trace, patience=10**6) == int(full.costs(trace)[-1]), (block, trace)


def test_a_case_too_far_is_left_to_the_full_count():
    assert Paths(_step("a")).corrections(("b",) * 50, patience=10) is None


def test_precision_counts_the_ways_nobody_takes():
    either = _made("sequence", _step("a"), _made("choice", _step("b"), _step("c")))

    assert Paths(either).precision(Counter({("a", "b"): 1})) == pytest.approx(2 / 3)
    assert Paths(either).precision(Counter({("a", "b"): 1, ("a", "c"): 1})) == 1
    assert Paths(either).precision(Counter({("z",): 1})) == 0


def test_the_drawing_explains_the_cases_without_unused_ways():
    log = Counter({("a", "b", "c", "d"): 60, ("a", "c", "b", "d"): 55, ("a", "b", "c"): 30, ("d", "a", "b", "c"): 1})
    drawing = discover_balanced(log)

    assert balance(drawing, log) > 0.97
    assert drawing == discover_balanced(Counter(dict(reversed(log.items()))))


@pytest.mark.parametrize("log", [Counter({("a",): 3}), Counter({(): 3}), Counter({(): 2, ("a", "a"): 2})])
def test_the_smallest_logs_have_a_drawing(log):
    assert discover_balanced(log).steps() <= {"a"}


def test_the_ways_carry_the_cases_that_took_them():
    drawing = _made("sequence", _step("a"), _made("choice", _step("b"), NOTHING), _made("loop", _step("c"), NOTHING))
    _, (way, skipped), (work, again) = (
        child.children for child in recounted(drawing, Counter({("a", "b", "c"): 7, ("a", "c", "c"): 3})).children
    )

    assert (way.times, skipped.times, work.times, again.times) == (7, 3, 13, 3)


def test_a_touch_up_changes_one_piece():
    row = _made("sequence", _step("a"), _step("b"))

    assert _made("sequence", _step("b"), _step("a")) in list(touch_ups(row))
    assert any(child.children and child.children[0].kind == "parallel" for child in touch_ups(row))


def test_a_touch_up_never_cuts_the_only_way_to_an_activity() -> None:
    steps = tuple(Block("step", 1, name) for name in "abc")
    # a e b si raggiungono solo in fila; c ha due strade per arrivarci.
    links = ((None, 0, 1), (0, 1, 1), (1, 2, 1), (0, 2, 1), (2, None, 1))
    cut = [found.links for found in touch_ups(Block("flow", 1, children=steps, links=links)) if found.kind == "flow" and found.children == steps]
    assert cut == [tuple(link for link in links if link != (0, 2, 1))]


def test_a_repetition_that_half_of_the_cases_do_stays_in_the_drawing():
    def case(notes: int, *checked: str) -> tuple[str, ...]:
        return ("Apri", *checked, *("Emetti",) * notes, *("Salda",) * notes, "Chiudi")

    log = Counter({case(1, "Verifica"): 24, case(2, "Verifica"): 19, case(2): 4, case(1): 3})
    corrections = Corrections(discover_balanced(log))

    assert [corrections.of(case) for case in log] == [0, 0, 0, 0]


def test_the_drawing_starts_as_most_cases_do():
    """Un inizio che quasi nessuno prende farebbe sparire gli altri casi dalla precision, che salirebbe."""
    log = Counter({("scrivi", "apri", "chiudi"): 80, ("apri", "chiudi"): 20})
    cut = _made("sequence", _step("apri"), _step("scrivi"), _step("chiudi"))
    assert Paths(cut).precision(log) > 0
    assert _trial(cut, log) == 0.0
    drawn = Paths(discover_balanced(log))
    assert drawn.can_start("scrivi") and drawn.can_start("apri")


def _random_block(dice, depth):
    kind = dice.choice(("step", "sequence", "parallel", "choice", "loop")) if depth else "step"
    if kind == "step":
        return _step(dice.choice("abcdef"))
    return _made(kind, *(_random_block(dice, depth - 1) for _ in range(2 if kind == "loop" else dice.randint(2, 3))))


def test_a_case_whose_followed_paths_never_end_still_gets_a_count(monkeypatch):
    monkeypatch.setattr(alignment, "_SHARED_PATIENCE", 5)
    monkeypatch.setattr(alignment, "_FOLLOWED", 1)
    dice = random.Random(5)
    left = 0
    for _ in range(400):
        block = _made("parallel", _step("a"), _made("sequence", _random_block(dice, 2), _step("a")))
        trace = tuple(dice.choices("abcdefg", k=dice.randint(0, 6)))
        left += Paths(block).corrections(trace, patience=5, then_only=1) is None
        assert Corrections(block).of(trace) >= Paths(block).corrections(trace, patience=10**6)
    assert left
