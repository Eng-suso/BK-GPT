"""Un giro intero che si ripete e una scelta dentro un ramo parallelo: passo per passo sembrano rami indipendenti."""

from __future__ import annotations

import random
from collections import Counter

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.discovery import Trace
from backend.eventlog.passes import passes
from backend.eventlog.paths import Paths


def _shuffled(rng: random.Random, *parts: tuple[str, ...]) -> Trace:
    order = [at for at, part in enumerate(parts) for _ in part]
    rng.shuffle(order)
    waiting = [iter(part) for part in parts]
    return tuple(next(waiting[at]) for at in order)


def _rounds(seed: int, *, redo: tuple[str, ...] = ()) -> Counter[Trace]:
    """A ogni giro: il controllo e, insieme, una delle due verifiche."""
    rng = random.Random(seed)
    log: Counter[Trace] = Counter()
    for _ in range(500):
        case = _shuffled(rng, ("Controllo",), (rng.choice(("Verifica", "Perizia")),))
        while rng.random() < 0.35:
            case += redo + _shuffled(rng, ("Controllo",), (rng.choice(("Verifica", "Perizia")),))
        log[case] += 1
    return log


def test_a_whole_round_repeats_together():
    drawing = Paths(discover_adaptive(_rounds(0)))

    assert all(map(drawing.admits, _rounds(1)))
    assert not drawing.admits(("Controllo", "Controllo", "Verifica"))
    assert not drawing.admits(("Controllo", "Verifica", "Perizia"))


def test_what_is_done_between_two_rounds_is_not_part_of_the_round():
    found = passes(_rounds(0, redo=("Rimanda",)))

    assert found is not None
    laps, between = found
    assert between.keys() == {("Rimanda",)} and all(len(lap) == 2 for lap in laps)


def test_branches_that_repeat_on_their_own_are_not_a_round():
    rng = random.Random(0)
    log = Counter(
        _shuffled(rng, ("Chiama",) * rng.choice((1, 1, 2, 3, 4)), ("Scrivi",) * rng.choice((1, 1, 2, 3, 4))) for _ in range(500)
    )

    assert passes(log) is None
    assert Paths(discover_adaptive(log)).admits(("Chiama", "Chiama", "Chiama", "Scrivi"))


def test_a_choice_inside_a_parallel_branch_is_a_choice():
    rng = random.Random(0)
    log = Counter(
        ("Apri", *_shuffled(rng, ("Prepara", "Spedisci"), (rng.choice(("Bonifico", "Carta", "Contanti")),)), "Chiudi")
        for _ in range(500)
    )
    drawing = Paths(discover_adaptive(log))

    assert all(map(drawing.admits, log))
    assert not drawing.admits(("Apri", "Prepara", "Bonifico", "Spedisci", "Carta", "Chiudi"))
    assert not drawing.admits(("Apri", "Prepara", "Spedisci", "Chiudi"))
