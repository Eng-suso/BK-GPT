"""Il miner sui racconti: gli stessi blocchi dei log, decisi dalle prove, e una domanda dove le prove non bastano."""

from __future__ import annotations

import pytest

from backend.behaviour.evidence import Activity, Behaviour, Relation, Trace
from backend.eventlog.discovery import Block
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
    # Eventi e decisioni si attraversano.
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


def test_no_activities_no_process():
    assert discover_told(Behaviour()).block.kind == "nothing"
