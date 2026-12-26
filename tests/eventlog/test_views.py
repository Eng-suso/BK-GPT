"""Le viste del modello di riferimento: piu' corte, e mai in disaccordo con lui."""

import random
from collections import Counter

import pytest

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.discovery import Block
from backend.eventlog.paths import Paths
from backend.eventlog.split import _drawn
from backend.eventlog.views import MAX_SHOWN, simplified, view_of

NAMES = "abcdefgh"


def _block(dice, names, depth=3):
    """Un modello a caso, con ogni passo in un posto solo."""
    if len(names) == 1 or not depth:
        return Block("step", dice.randint(1, 50), names[0])
    kind = dice.choice(("sequence", "parallel", "choice", "loop", "flow"))
    parts = 2 if kind == "loop" else dice.randint(2, len(names))
    cuts = [0, *sorted(dice.sample(range(1, len(names)), parts - 1)), len(names)]
    children = [_block(dice, names[a:b], depth - 1) for a, b in zip(cuts, cuts[1:], strict=False)]
    times = dice.randint(10, 60)
    if kind in ("choice", "loop") and dice.random() < 0.4:
        children[-1] = Block("nothing", dice.randint(1, 50))
    links = ()
    if kind == "flow":
        row = [None, *range(parts), None]
        links = {(a, b) for a, b in zip(row, row[1:], strict=False)}
        links |= {(dice.choice(row[:-1]), dice.choice(row[1:])) for _ in range(3)} - {(None, None)}
        links = tuple((a, b, dice.randint(1, 40)) for a, b in sorted(links, key=repr))
    return Block(kind, times, children=tuple(children), links=links)


def _some_walks(block, dice, many=60):
    paths = Paths(block)
    for _ in range(many):
        state, trace = paths.start, []
        while len(trace) < 9:
            onward = [step for step in NAMES if paths.step(state, step)]
            if paths.may_end(state) and (not onward or dice.random() < 0.3):
                yield tuple(trace)
                break
            if not onward:
                raise AssertionError("una strada senza fine")
            trace.append(dice.choice(onward))
            state = paths.step(state, trace[-1])


def _possible(block, hidden, seen):
    """Se il modello ha una strada che, senza i passi nascosti, e' ``seen``. Per conto proprio: cammina sul modello."""
    paths = Paths(block)
    pending, met = [(paths.start, 0)], set()
    while pending:
        state, at = pending.pop()
        if (state, at) in met:
            continue
        met.add((state, at))
        if at == len(seen) and paths.may_end(state):
            return True
        if at < len(seen) and (after := paths.step(state, seen[at])):
            pending.append((after, at + 1))
        pending += [(after, at) for step in hidden if (after := paths.step(state, step))]
    return False


@pytest.mark.parametrize("seed", range(150))
def test_every_way_of_a_view_is_a_way_of_the_model(seed):
    dice = random.Random(seed)
    model = _block(dice, NAMES[:dice.randint(3, len(NAMES))])
    hidden = frozenset(dice.sample(sorted(model.steps()), dice.randint(0, len(model.steps()) - 1)))
    view = simplified(model, hidden, dice.choice((0.0, 0.1, 0.4, 0.8)), once=dice.random() < 0.5)

    assert view.steps() <= model.steps() - hidden
    for walk in _some_walks(view, dice):
        assert _possible(model, hidden, walk), (model, hidden, view, walk)


@pytest.mark.parametrize("seed", range(60))
def test_hiding_only_steps_loses_no_way(seed):
    dice = random.Random(seed)
    model = _block(dice, NAMES[:dice.randint(3, len(NAMES))])
    hidden = frozenset(dice.sample(sorted(model.steps()), dice.randint(0, len(model.steps()) - 1)))
    view = Paths(simplified(model, hidden, 0.0))

    for walk in _some_walks(model, dice):
        assert view.admits(tuple(step for step in walk if step not in hidden)), (model, hidden, walk)


def _orders(seed=3, cases=600):
    dice = random.Random(seed)
    log = Counter()
    for _ in range(cases):
        case = ["Ordina"]
        if dice.random() < 0.06:
            case.append("Blocca")
        case += dice.sample(["Ricevi merce", "Ricevi fattura"], 2)
        if dice.random() < 0.02:
            case.append("Storna")
        log[(*case, "Paga")] += 1
    return log


@pytest.mark.parametrize("detail", ["essential", "balanced"])
def test_every_level_shows_the_same_model(detail):
    log = _orders()
    model = discover_adaptive(log)
    view = view_of(model, log, detail)

    assert _drawn(log, "detailed") == model and _drawn(log, detail) == view
    assert {"Ordina", "Paga"} <= view.steps() <= model.steps()
    hidden = model.steps() - view.steps()
    assert all(_possible(model, hidden, walk) for walk in _some_words(view))


def _some_words(view):
    paths = Paths(view)
    pending = [((), paths.start)]
    while pending:
        trace, state = pending.pop()
        if paths.may_end(state):
            yield trace
        if len(trace) < 6:
            pending += [((*trace, step), after) for step in view.steps() if (after := paths.step(state, step))]


def test_a_view_fits_on_a_sheet_and_is_never_empty():
    names = [f"Passo {at:03d}" for at in range(MAX_SHOWN + 10)]
    log = Counter({tuple(names): 200})
    assert len(view_of(discover_adaptive(log), log, "balanced").steps()) == MAX_SHOWN
    log = Counter({tuple(names): 5, (): 200})
    assert view_of(discover_adaptive(log), log, "essential").steps() == {names[0]}


def test_a_repeated_box_stays_when_it_says_more_and_the_drawing_is_small():
    """Dopo due fatture arrivano due controlli: con un riquadro solo per passo il disegno non lo dice piu'."""
    one, two = ("fattura", "controllo"), ("fattura", "fattura", "controllo", "controllo")
    log = Counter({(*one, "paga"): 300, (*one, *one, "paga"): 160, (*two, "paga"): 100, (*one, *two, "paga"): 60, (*two, *one, "paga"): 60})
    # Nodi 0 e 1: una fattura e il suo controllo. Nodi 0, 2, 3 e 4: due fatture e i loro due controlli.
    boxes = tuple(Block("step", times, name) for name, times in (
        ("fattura", 900), ("controllo", 680), ("fattura", 220), ("controllo", 220), ("controllo", 220)))
    pairs = Block("flow", 680, children=boxes, links=(
        (None, 0, 680), (0, 1, 680), (0, 2, 220), (2, 3, 220), (3, 4, 220), (1, 0, 220), (4, 0, 60), (1, None, 520), (4, None, 160)))
    view = Paths(view_of(Block("sequence", 680, children=(pairs, Block("step", 680, "paga"))), log, "balanced"))

    assert all(view.admits(trace) for trace in log)
    assert not view.admits(("fattura", "fattura", "controllo", "paga"))
