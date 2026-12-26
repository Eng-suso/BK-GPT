"""Il miner sui racconti: gli stessi blocchi dei log, decisi dalle prove, e una domanda dove le prove non bastano."""

from __future__ import annotations

import random

import pytest

from backend.behaviour.evidence import Activity, Behaviour, Relation, Trace
from backend.eventlog.discovery import Block
from backend.eventlog.drawing import plan_of
from backend.eventlog.told import discover_told


def _behaviour(arrows: str, *said: Relation, traces: tuple[str, ...] = ()) -> Behaviour:
    """`a>b` e' un ordine, `a<b` un ritorno da b ad a, `a?>b` un ordine a una condizione. Le minuscole sono attivita'."""
    relations = []
    for arrow in arrows.split():
        first, last = arrow[0], arrow[-1]
        if "<" in arrow:
            relations.append(Relation(last, first, "precedes", "described", "inferred", returns=True))
        else:
            relations.append(Relation(first, last, "precedes", "described", "inferred", "se serve" if "?" in arrow else None))
    refs = {ref for one in relations for ref in (one.source, one.target) if ref.islower()} | {s for t in traces for s in t}
    return Behaviour(
        tuple(Activity(ref, ref, "described", "inferred") for ref in sorted(refs)), (*relations, *said),
        tuple(Trace(tuple(trace), False, "described") for trace in traces),
    )


def _text(block: Block) -> str:
    if block.kind in ("step", "nothing"):
        return block.name or "-"
    signs = {"sequence": "", "choice": "X", "parallel": "+", "loop": "*", "flow": "~"}
    return signs[block.kind] + "(" + " ".join(map(_text, block.children)) + ")"


def _said(first: str, last: str, kind) -> Relation:
    return Relation(first, last, kind, "described", "inferred")


@pytest.mark.parametrize(("arrows", "said", "drawn"), [
    ("a>b b>c", (), "(a b c)"),
    ("a>b a>c b>d c>d", (_said("b", "c", "exclusive"),), "(a X(b c) d)"),
    ("a>b a>c b>d c>d", (_said("b", "c", "parallel"),), "(a +(b c) d)"),
    ("a>b b>c a?>c", (), "(a X(b -) c)"),
    # Una freccia lunga senza condizione dice solo «prima di».
    ("a>b b>c a>c", (), "(a b c)"),
    ("a>b b>c c>d b<c", (), "(a *((b c) -) d)"),
    # Il giro parte da una decisione, e la correzione si fa solo per tornare indietro.
    ("a>b b>D D>e D>c b<c", (), "(a *(b c) e)"),
    # Una correzione che torna al controllo: si rifa' finche' serve, poi si esce.
    ("a>D D?>c D?>e D<c", (), "(a *(- c) e)"),
    # Un'attesa che si ripete senza dire come finisce non porta via le attivita'.
    ("a>b b>D D>E D<E", (), "(a b *(- -))"),
    # La prima attivita' puo' essere facoltativa.
    ("S>D D?>a D?>b a>b", (), "(X(a -) b)"),
    # Facoltativo e' solo il ramo che lo dice.
    ("z>P P>a P>D D?>b D?>J b>J a>J J>c", (_said("a", "b", "parallel"),), "(z +(X(b -) a) c)"),
    # Eventi e decisioni non restano nel disegno.
    ("a>E E>b", (), "(a b)"),
])
def test_the_evidence_decides_the_structure(arrows, said, drawn):
    told = discover_told(_behaviour(arrows, *said))
    assert _text(told.block) == drawn
    assert told.open == ()


@pytest.mark.parametrize(("arrows", "drawn_as"), [("a>b a>c b>d c>d", "parallel"), ("a?>b a>c b>d c>d", "choice")])
def test_a_branching_nobody_explained_is_drawn_and_asked(arrows, drawn_as):
    [asked] = discover_told(_behaviour(arrows)).open
    assert set(asked.parts) == {frozenset("b"), frozenset("c")}
    assert asked.drawn_as == drawn_as


def test_a_condition_before_an_event_is_still_a_condition():
    [asked] = discover_told(_behaviour("a>D D?>V D?>W V>b W>c b>d c>d")).open
    assert asked.drawn_as == "choice"


def test_shortcuts_that_cross_are_declared():
    told = discover_told(_behaviour("a>b b>c c>d d>e a?>d b?>e"))
    assert told.undrawn == (("b", "e"),)


@pytest.mark.parametrize("against", [Relation("a", "b", "precedes", "described", "contradicted"), _said("a", "b", "parallel")])
def test_a_path_never_joins_against_a_relation(against):
    told = discover_told(_behaviour("", against, traces=("ab",)))
    assert told.block.kind == "parallel"


def test_what_no_cut_divides_asks_where_the_sources_say_together():
    told = discover_told(_behaviour("S>a S>b a>c a>d b>d", _said("a", "b", "parallel")))
    assert told.block.kind == "flow"
    assert (frozenset("a"), frozenset("b")) in {one.parts for one in told.open}


def test_two_branches_that_exclude_each_other_say_nothing_of_a_third():
    told = discover_told(_behaviour("a>b a>c a>d", _said("b", "c", "exclusive")))
    assert len(told.open) == 1


def test_a_round_that_does_not_fit_is_declared_and_not_forgotten():
    # Il secondo giro comincia dentro il primo e finisce fuori.
    told = discover_told(_behaviour("a>b b>c c>d d>e a<c b<d"))
    assert told.undrawn == (("d", "b"),)
    assert told.block.steps() == set("abcde")


@pytest.mark.parametrize("seed", range(4))
def test_whatever_the_story_every_activity_is_drawn_once_or_more(seed):
    chance = random.Random(seed)  # noqa: S311 - non e' sicurezza, sono racconti a caso
    for _ in range(150):
        names = "abcdefg"[: chance.randint(1, 7)]
        relations = tuple(
            Relation(one, other, "precedes", "described", "inferred", chance.choice([None, "se serve"]))
            for one in names for other in names if one != other and chance.random() < (0.35 if one < other else 0.1)
        )
        told = discover_told(Behaviour(tuple(Activity(ref, ref, "described", "inferred") for ref in names), relations))
        assert told.block.steps() == set(names)
        assert plan_of(told.block, title="Racconto").steps


def test_sources_that_disagree_leave_the_question_open():
    told = discover_told(_behaviour("a>b a>c", _said("b", "c", "exclusive"), _said("b", "c", "parallel")))
    assert len(told.open) == 1


def test_a_contradicted_order_does_not_shape_the_drawing():
    denied = Relation("c", "a", "precedes", "described", "contradicted")
    assert _text(discover_told(_behaviour("a>b b>c", denied)).block) == "(a b c)"


def test_a_partial_path_joins_only_what_nothing_else_joins():
    pieces = _behaviour("a>b c>d", traces=("abcd",))
    assert _text(discover_told(pieces).block) == "(a b c d)"
    assert len(discover_told(pieces, join=False).open) == 1
    assert _text(discover_told(_behaviour("a>b b>c", traces=("acb",))).block) == "(a b c)"


def test_what_no_cut_divides_is_drawn_as_told_and_loses_nothing():
    told = discover_told(_behaviour("a>c a>d b>d b>e c>f d>f d>g e>g a<g"))
    assert told.block.steps() == set("abcdefg")


def test_a_round_around_a_piece_no_cut_divides_leaves_no_dead_end():
    told = discover_told(_behaviour("a>e a>g b?>d a<c c?>f d?>a b<d c<e f>g d<g"))
    assert plan_of(told.block, title="Racconto").steps


def test_no_activities_no_process():
    assert discover_told(Behaviour()).block.kind == "nothing"
