"""Le risposte date blocco per blocco sono quelle di chi segue il disegno intero."""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import replace

import pytest

from backend.eventlog.discovery import Block
from backend.eventlog.paths import Paths
from backend.eventlog.trial import held_out, worth
from backend.eventlog.verdicts import Verdicts
from tests.eventlog.test_alignment import _random_block


def _with_free_paths(rng: random.Random, block: Block) -> Block:
    """Qualche blocco diventa un percorso libero, con collegamenti a caso, anche ritorni sullo stesso nodo."""
    children = tuple(_with_free_paths(rng, child) for child in block.children)
    if len(children) < 2 or rng.random() < 0.5:
        return replace(block, children=children)
    ends = [None, *range(len(children))]
    links = {(begin, end, 1) for begin in ends for end in ends if rng.random() < 0.55}
    return Block("flow", 1, children=children, links=tuple(sorted(links, key=repr)))


@pytest.mark.parametrize("seed", range(240))
def test_asking_each_block_gives_the_answers_of_the_whole_drawing(seed):
    rng = random.Random(seed)
    names = [f"Passo {n}" for n in range(rng.randint(2, 7))]
    if seed % 2:  # Lo stesso passo in due punti.
        names[-1] = names[0]
    block = _with_free_paths(rng, _random_block(rng, names, 4))
    paths, verdicts = Paths(block), Verdicts()

    for _ in range(80):
        trace = tuple(rng.choice([*names, "Mai disegnato"] if rng.random() < 0.1 else names) for _ in range(rng.randint(0, 6)))
        assert verdicts.admitted(block, [(trace, 1)]) == paths.admits(trace), trace


def test_a_drawing_that_cannot_win_is_never_worth_more_than_the_one_to_beat():
    rng = random.Random(0)
    names = [f"Passo {n}" for n in range(5)]
    trial = held_out(Counter(tuple(names if rng.random() < 0.7 else names[:3]) for _ in range(300)))
    assert trial is not None
    steps = [Block("step", 1, name) for name in names]
    rest = Block("choice", 1, children=(Block("sequence", 1, children=tuple(steps[3:])), Block("nothing", 1)))
    drawings = [
        Block("sequence", 1, children=tuple(steps)),
        Block("sequence", 1, children=(*steps[:3], rest)),
        Block("parallel", 1, children=tuple(steps)),
    ]
    for drawing in drawings:
        admits = Paths(drawing).admits
        whole = worth(*(sum(map(admits, cases)) / len(cases) for cases in (trial.real, trial.altered)))
        assert trial.worth(drawing) == whole
        for beat in (0.0, whole / 2, whole, 0.9):
            found = trial.worth(drawing, beat=beat)
            assert found == whole if whole > beat else found <= beat
