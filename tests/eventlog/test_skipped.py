"""Passi vicini che si saltano sempre insieme: un pezzo facoltativo solo, se i dati lo dicono."""

from collections import Counter

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.discovery import discover
from backend.eventlog.paths import Paths
from backend.eventlog.skipped import skipped_together
from backend.eventlog.views import view_of

#: Chi parte da una richiesta gia' approvata salta la creazione e l'approvazione.
REQUESTS = Counter({("Crea", "Approva", "Chiedi"): 60, ("Chiedi",): 20, ("Crea", "Delega", "Chiedi"): 12})


def test_steps_skipped_together_become_one_optional_piece():
    apart = discover(REQUESTS, rare=0.0)
    together = skipped_together(apart, REQUESTS)
    assert Paths(apart).admits(("Crea", "Chiedi")) and not Paths(together).admits(("Crea", "Chiedi"))
    assert all(Paths(together).admits(trace) for trace in REQUESTS)
    assert Paths(together).precision(REQUESTS) == 1.0
    choice = together.children[0]
    assert (choice.times, [child.times for child in choice.children]) == (92, [72, 20])


def test_the_balanced_drawing_finds_them():
    drawn = Paths(view_of(discover_adaptive(REQUESTS), REQUESTS, "balanced"))
    assert all(drawn.admits(trace) for trace in REQUESTS)
    assert not drawn.admits(("Crea", "Chiedi"))


def test_steps_skipped_one_at_a_time_stay_apart():
    log = Counter({("a", "b", "c"): 10, ("a", "c"): 10, ("b", "c"): 10, ("c",): 10})
    apart = discover(log, rare=0.0)
    assert skipped_together(apart, log) == apart
