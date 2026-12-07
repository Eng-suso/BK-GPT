"""Le divergenze persistite arrivano nel prompt del Processo (E1.1).

Prima il prompt leggeva solo le divergenze scritte dai tool nel turno: a turno
appena aperto diceva "nessuna" e l'agente rispondeva che Laura e Marco erano
d'accordo su chi chiude un intervento interno, mentre il registro li dava in
disaccordo.
"""

from backend.agents.evidence_brief import (
    recorded_divergences,
    render_divergences,
    turn_evidence_ledger,
)

LAURA = "La Facility Manager chiude la segnalazione dopo aver verificato l'intervento."
MARCO = "Se il tecnico risolve direttamente il guasto, chiude la riga nel registro."
PAIR = "b2_marco_gallo_tecnico_sede.md e b1_laura_conti_facility.md"


def _persisted(*items: dict) -> dict:
    return {"evidence_ledger": {"divergences": list(items)}}


def _divergence(kind: str, *claims: str, question: str = "", ident: str = "kg-1") -> dict:
    return {
        "contradiction_id": ident,
        "title": PAIR,
        "divergence_type": kind,
        "conflicting_claims": list(claims),
        "resolution_question": question,
    }


def test_a_persisted_divergence_is_in_the_prompt_with_what_each_side_says():
    state = _persisted(
        _divergence("incompatible", MARCO, LAURA, question="Chi chiude un intervento interno?")
    )

    text = render_divergences(state)

    assert text != "nessuna"
    assert "incompatibilita' vera" in text
    assert MARCO in text and LAURA in text
    assert "Chi chiude un intervento interno?" in text


def test_divergences_between_the_same_pair_of_sources_are_not_collapsed():
    state = _persisted(
        _divergence("complementary", "Il tecnico registra la chiusura.", "La FM archivia.", ident="kg-1"),
        _divergence("incompatible", MARCO, LAURA, ident="kg-2"),
    )

    items = recorded_divergences(state)

    assert len(items) == 2
    assert items[0]["divergence_type"] == "incompatible"


def test_the_turn_version_of_the_same_divergence_wins():
    state = {
        **_persisted(_divergence("tension_to_explore", MARCO, LAURA)),
        "contradictions": [_divergence("incompatible", LAURA, MARCO, ident="chi-chiude")],
    }

    items = recorded_divergences(state)

    assert [item["divergence_type"] for item in items] == ["incompatible"]


def test_a_persisted_incompatibility_contests_the_claims_of_the_turn():
    state = {
        "scope_type": "process",
        "evidence_ledger": {
            "claims": [{"statement": MARCO, "attributed_to": "Marco Gallo"}],
            "divergences": [_divergence("incompatible", MARCO, LAURA)],
        },
    }

    (entry,) = turn_evidence_ledger(state)

    assert entry.support == "contradicted"


def test_no_divergence_anywhere_still_reads_none():
    assert render_divergences({}) == "nessuna"


def test_divergences_without_claims_between_the_same_sources_stay_apart():
    state = _persisted(
        _divergence("incompatible", ident="kg-1"),
        _divergence("complementary", ident="kg-2"),
    )

    assert len(recorded_divergences(state)) == 2


def test_a_divergence_resolved_in_the_turn_is_no_longer_open():
    state = {
        **_persisted(_divergence("incompatible", MARCO, LAURA, ident="kg-7")),
        "contradictions": [{"contradiction_id": "kg-7", "title": PAIR, "resolution": "resolved"}],
    }

    assert recorded_divergences(state) == []
    assert render_divergences(state) == "nessuna"


def test_a_conclusion_that_does_not_close_it_leaves_it_open():
    state = {
        **_persisted(_divergence("incompatible", MARCO, LAURA, ident="kg-7")),
        "contradictions": [{"contradiction_id": "kg-7", "title": PAIR, "resolution": "still_blocking"}],
    }

    assert [item["contradiction_id"] for item in recorded_divergences(state)] == ["kg-7"]


def test_a_title_that_names_several_divergences_closes_none_of_them():
    state = {
        **_persisted(
            _divergence("incompatible", MARCO, LAURA, ident="kg-1"),
            _divergence("complementary", "a", "b", ident="kg-2"),
        ),
        "contradictions": [{"title": PAIR, "resolution": "resolved"}],
    }

    assert len(recorded_divergences(state)) == 2


def test_a_claim_is_contested_through_its_assertion_too():
    state = {
        "evidence_ledger": {
            "claims": [
                {"statement": MARCO, "assertion": "il tecnico chiude l'intervento", "attributed_to": "Marco"},
                {"statement": "Il tecnico chiude.", "assertion": "il tecnico chiude l'intervento", "attributed_to": "Anna"},
            ],
            "divergences": [_divergence("incompatible", MARCO, LAURA)],
        },
    }

    assert {entry.support for entry in turn_evidence_ledger(state)} == {"contradicted"}


def test_an_unreadable_ledger_never_reads_as_no_divergence():
    state = {"evidence_ledger": {"claim_status": "error", "claims": []}}

    assert "non dire che le fonti concordano" in render_divergences(state)
