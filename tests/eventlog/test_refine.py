"""I ritocchi al disegno finito: riconoscono un comportamento vero e raro, non inseguono gli errori."""

from __future__ import annotations

import random
from collections import Counter

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.discovery import Block, tidy
from backend.eventlog.paths import Paths
from backend.eventlog.refine import refined
from backend.eventlog.touch_up import tightened
from backend.eventlog.trial import held_out


def _step(name: str) -> Block:
    return Block("step", 1, name)


def _row(*names: str) -> Block:
    return Block("sequence", 1, children=tuple(map(_step, names)))


def _log(early: float) -> Counter[tuple[str, ...]]:
    """Merce e fattura arrivano insieme; il controllo chiude la merce, e a volte arriva prima della fattura."""
    rng = random.Random(3)
    log: Counter[tuple[str, ...]] = Counter()
    for _ in range(800):
        goods, bill = ["Merce", "Conta"], ["Fattura", "Registra"]
        case = []
        while goods or bill:
            side = goods if goods and (not bill or rng.random() < 0.5) else bill
            case.append(side.pop(0))
        if rng.random() < early:
            case.insert(rng.randint(case.index("Conta") + 1, len(case)), "Controllo")
        else:
            case.append("Controllo")
        log[tuple([*case, "Paga"])] += 1
    return log


#: Il controllo aspetta tutto.
_WAITS = Block("sequence", 1, children=(
    Block("parallel", 1, children=(_row("Merce", "Conta"), _row("Fattura", "Registra"))), _step("Controllo"), _step("Paga"),
))
_EARLY = ("Merce", "Conta", "Controllo", "Fattura", "Registra", "Paga")


def test_a_step_that_belongs_to_one_branch_moves_into_it():
    log = _log(early=0.15)
    trial = held_out(log)
    assert trial is not None and not Paths(_WAITS).admits(_EARLY)

    found = Paths(refined(_WAITS, trial, log))

    assert all(map(found.admits, log))
    # Aspetta comunque la merce contata.
    assert not found.admits(("Merce", "Controllo", "Conta", "Fattura", "Registra", "Paga"))


def test_scattered_errors_do_not_change_the_drawing():
    rng = random.Random(5)
    log: Counter[tuple[str, ...]] = Counter()
    for case, times in _log(early=0).items():
        for _ in range(times):
            steps = list(case)
            if rng.random() < 0.15:
                steps.insert(rng.randrange(len(steps)), steps.pop(rng.randrange(len(steps))))
            log[tuple(steps)] += 1
    trial = held_out(log)
    assert trial is not None
    assert refined(_WAITS, trial, log) == _WAITS


def test_the_passages_of_a_changed_drawing_are_the_ones_of_the_log():
    log = _log(early=0.15)
    trial = held_out(log)
    assert trial is not None
    found = refined(_WAITS, trial, log)

    def steps(block: Block) -> list[int]:
        return [block.times] if block.kind == "step" else [times for child in block.children for times in steps(child)]

    assert steps(found) == [800] * 6


def test_the_whole_miner_gives_the_same_drawing_every_time():
    log = _log(early=0.15)
    assert discover_adaptive(log) == discover_adaptive(Counter(dict(reversed(log.items()))))


def test_a_piece_enters_only_the_branches_next_to_it():
    entered = {tidy(block) for block in tightened(_WAITS)}
    assert len(entered) == 2
    assert any(Paths(block).admits(_EARLY) for block in entered)
