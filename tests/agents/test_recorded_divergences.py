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


def _divergence(kind: str, *claims: str, question: str = "") -> dict:
    return {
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
        _divergence("complementary", "Il tecnico registra la chiusura.", "La FM archivia."),
        _divergence("incompatible", MARCO, LAURA),
    )

    items = recorded_divergences(state)

    assert len(items) == 2
    assert items[0]["divergence_type"] == "incompatible"


def test_the_turn_version_of_the_same_divergence_wins():
    state = {
        **_persisted(_divergence("tension_to_explore", MARCO, LAURA)),
        "contradictions": [_divergence("incompatible", LAURA, MARCO)],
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
