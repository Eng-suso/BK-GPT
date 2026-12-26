"""Il miner adattivo su processi con verita' nota: ritrova cio' che l'Inductive Miner non puo' ritrovare."""

from __future__ import annotations

import random
from collections import Counter

import pytest

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.alignment import Corrections
from backend.eventlog.discovery import Block, discover
from backend.eventlog.trial import _altered

Trace = tuple[str, ...]


def _walk(rng: random.Random, links: dict[str, str]) -> list[str]:
    """Una strada a caso da ``>`` a ``.`` seguendo i passi possibili, tutti ugualmente probabili."""
    at, done = ">", []
    while (at := rng.choice(links[at])) != ".":
        done.append(at)
    return done


def _merged(rng: random.Random, one: list[str], other: list[str]) -> Trace:
    one, other, both = one[:], other[:], []
    while one or other:
        both.append((one if not other or one and rng.random() < 0.5 else other).pop(0))
    return tuple(both)


#: Un ciclo che rientra a meta': nessun albero di blocchi lo dice senza ripetere passi.
_CROSSED = {">": "a", "a": "b", "b": "cd", "c": "a", "d": "e", "e": "f.", "f": "cd"}
_BESIDE = {">": "p", "p": "qr", "q": "s", "r": "s", "s": "p."}


def _cases(seed: int, count: int = 1000) -> list[Trace]:
    rng = random.Random(seed)
    return [("in", *_merged(rng, _walk(rng, _CROSSED), _walk(rng, _BESIDE)), "out") for _ in range(count)]


def _with_errors(cases: list[Trace], seed: int, share: float = 0.2) -> Counter[Trace]:
    rng = random.Random(seed)
    return Counter((_altered(case, rng) or case) if rng.random() < share else case for case in cases)


def _follow(block: Block, cases: list[Trace]) -> float:
    corrections = Corrections(block)
    return sum(corrections.of(case) == 0 for case in cases) / len(cases)


@pytest.mark.parametrize("share", [0.0, 0.2])
def test_two_parallel_paths_with_crossing_returns_are_found_even_among_errors(share):
    block = discover_adaptive(_with_errors(_cases(1), 2, share))

    assert _follow(block, _cases(3, 300)) >= 0.99
    # Un passo di meno si vede: il disegno non ammette qualunque cosa.
    short = [tuple(step for step in case if step != "b") for case in _cases(4, 100)]
    assert _follow(block, short) == 0.0


def test_the_plain_miner_gives_up_on_the_same_cases():
    """Il motivo per cui ``adaptive`` esiste: se un giorno non serve piu', questa prova lo dice."""
    short = [tuple(step for step in case if step != "b") for case in _cases(4, 100)]

    assert _follow(discover(Counter(_cases(1)), rare=0.2), short) > 0.5


def test_the_same_log_always_gives_the_same_drawing():
    cases = _with_errors(_cases(5), 6)

    assert discover_adaptive(cases) == discover_adaptive(Counter(dict(reversed(cases.items()))))


@pytest.mark.parametrize("log", [{("a",): 1}, {(): 3}, {("a", "b"): 2, (): 1}, {("a", "a", "a"): 5}])
def test_tiny_logs_are_drawn_too(log):
    block = discover_adaptive(log)

    assert block.steps() == {step for case in log for step in case}


@pytest.mark.parametrize(("twice", "usual"), [(200, True), (10, False)])
def test_a_process_of_one_activity_says_if_it_usually_repeats(twice, usual):
    block = discover_adaptive(Counter({("paga",): 1_000 - twice, ("paga", "paga"): twice}))

    assert (_follow(block, [("paga", "paga")]) == 1.0) is usual
