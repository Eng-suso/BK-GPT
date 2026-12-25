"""Pratiche interrotte e combinazioni che non capitano mai: che cosa un log insegna oltre ai passi uno per uno."""

from __future__ import annotations

import random
from collections import Counter

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.combinations import Combinations
from backend.eventlog.discovery import Trace
from backend.eventlog.habits import learn
from backend.eventlog.paths import Paths
from backend.eventlog.unfinished import finished

_STEPS = tuple(f"Passo {n}" for n in range(10))


def _with_open_cases(share: float) -> Counter[Trace]:
    rng = random.Random(0)
    return Counter(_STEPS[:rng.randint(1, 9)] if rng.random() < share else _STEPS for _ in range(600))


def test_cases_cut_halfway_are_left_out_and_the_drawing_ends_only_at_the_end():
    # Interrotte quasi in ogni passo: nessun passo a meta' e' la fine di piu' del 5% delle sue volte.
    log = _with_open_cases(0.2)

    assert finished(log) == Counter({_STEPS: log[_STEPS]})
    assert not Paths(discover_adaptive(log)).admits(_STEPS[:5])


def test_a_rare_but_real_closing_is_kept():
    log = Counter({_STEPS: 570, (*_STEPS[:4], "Rifiuta"): 20, _STEPS[:3]: 10})

    assert finished(log) == log


def test_a_log_of_finished_cases_is_returned_as_it_is():
    log = Counter({_STEPS: 100})

    assert finished(log) is log
    assert finished(Counter()) == Counter()


def _conditional(seed: int, cases: int) -> list[Trace]:
    """Con la perizia, la firma viene prima del sollecito; senza, l'ordine e' libero."""
    rng = random.Random(seed)
    found = []
    for _ in range(cases):
        survey = rng.random() < 0.5
        pair = ["Firma", "Sollecito"]
        if not survey and rng.random() < 0.5:
            pair.reverse()
        found.append(("Apri", *(["Perizia"] if survey else []), "Calcola", "Scrivi", *pair, "Chiudi"))
    return found


def test_a_condition_between_three_steps_is_learned():
    log = Counter(_conditional(0, 800))
    wrong = ("Apri", "Perizia", "Calcola", "Scrivi", "Sollecito", "Firma", "Chiudi")
    known = Combinations.of(log)

    assert known.against(wrong) > 60
    assert all(known.against(case) == 0 for case in _conditional(1, 200))
    # Una combinazione rara ma vista davvero non e' impossibile.
    assert Combinations.of(log + Counter({wrong: 20})).against(wrong) == 0


def test_the_condition_makes_a_case_unusual_even_if_the_drawing_allows_it():
    log = Counter(_conditional(0, 800))
    habits = learn(log, drawing=discover_adaptive(log))

    assert habits.unusual(("Apri", "Perizia", "Calcola", "Scrivi", "Sollecito", "Firma", "Chiudi"))
    assert not any(map(habits.unusual, _conditional(1, 200)))


def test_nothing_is_said_of_an_empty_log():
    assert Combinations.of(Counter()).against(("Apri",)) == 0


def test_a_process_that_ends_anywhere_is_still_drawn():
    # Casi lunghi: ogni passo e' l'ultimo solo di rado, e sembrerebbero tutti interrotti.
    rng = random.Random(3)
    steps = [f"Passo {n}" for n in range(30)]
    log = Counter(tuple(rng.choices(steps, k=50)) for _ in range(200))

    assert finished(log) == log
    assert discover_adaptive(log).steps()
