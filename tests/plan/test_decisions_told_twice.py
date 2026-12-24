"""Quando due scelte che partono dallo stesso punto sono la stessa scelta, e quando no."""

from __future__ import annotations

import pytest

from backend.agents.plan_coherence import decisions_told_twice


def _plan(one: tuple[str, str], other: tuple[str, str]) -> dict:
    """Un passaggio che due voci fanno proseguire ognuna verso la propria scelta."""

    def decision(name: str, answers: tuple[str, str]) -> dict:
        details = [{"label": label, "target_ref": f"{name}_{index}"} for index, label in enumerate(answers)]
        return {"id": name, "label": name, "outcome_details": details}

    return {
        "steps": [{"id": "valutare", "label": "Valutare la richiesta"}],
        "decisions": [decision("attesa", one), decision("presa", other)],
        "flow_edges": [{"source_id": "valutare", "target_id": name, "kind": "sequence"} for name in ("attesa", "presa")],
    }


@pytest.mark.parametrize(
    ("one", "other"),
    [
        (("Approvata", "Rifiutata perché non giustificata"), ("Respinta", "Approvata")),
        (("Richiesta approvata", "Richiesta rifiutata"), ("Approvata", "Respinta")),
    ],
)
def test_the_same_answers_are_one_decision(one, other):
    found = decisions_told_twice(_plan(one, other), {})

    assert [(a, b) for a, b, _ in found] == [("attesa", "presa")]
    approved = next(pair for pair in found[0][2] if "pprovata" in pair[0])
    assert "pprovata" in approved[1]


@pytest.mark.parametrize(
    ("one", "other"),
    [
        (("Richiesta approvata", "Richiesta respinta"), ("Richiesta urgente", "Richiesta ordinaria")),
        (("Approvata", "Respinta"), ("A catalogo", "Fuori catalogo")),
        (("Approvata", "Respinta"), ("Non approvata", "Sospesa")),
    ],
)
def test_different_answers_stay_two_decisions(one, other):
    assert decisions_told_twice(_plan(one, other), {}) == []
