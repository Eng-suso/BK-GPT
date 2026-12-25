"""I processi generati fuori dalla forma a blocchi: la verita' con cui si vota deve essere giusta."""

from __future__ import annotations

import pytest

from scripts.generated_nets import _END, _START, FAMILIES, Net, make


@pytest.mark.parametrize("family", FAMILIES)
def test_the_same_seed_gives_the_same_process(family):
    assert make(3, family, noise=0.2, repeated=True) == make(3, family, noise=0.2, repeated=True)
    assert make(3, family) != make(4, family)


@pytest.mark.parametrize("family", FAMILIES)
def test_the_cases_to_judge_are_half_right_and_half_wrong(family):
    made = make(5, family)
    right = {trace for trace, regular in made.tested if regular}
    wrong = {trace for trace, regular in made.tested if not regular}
    assert sum(regular for _, regular in made.tested) * 2 == len(made.tested)
    assert not right & wrong
    # Senza errori il log viene dallo stesso processo: nessun suo caso puo' essere fra gli sbagliati.
    assert not wrong & set(made.training)


def test_a_net_waits_for_both_branches_and_accepts_every_order():
    net = Net()
    one, other, first, second = (net.place() for _ in range(4))
    net.add(None, [_START], [one, other])
    net.add("a", [one], [first])
    net.add("b", [other], [second])
    net.add("fine", [first, second], [_END])
    assert net.sound()
    assert net.admits(("a", "b", "fine")) and net.admits(("b", "a", "fine"))
    assert not net.admits(("a", "fine")) and not net.admits(("a", "b"))


def test_a_net_that_can_get_stuck_is_refused():
    net = Net()
    one, other = net.place(), net.place()
    net.add("a", [_START], [one])
    net.add("b", [_START], [other])
    net.add("fine", [one, other], [_END])
    assert not net.sound()
