"""La stessa intervista letta due volte resta una sola volta nel registro.

Il caso visto dal vivo (2026-12-24): lo specialista salva l'intervista, trova il
registro ancora vuoto perche' le affermazioni arrivano dalla coda, e la salva di
nuovo. Il registro teneva ogni affermazione due volte.
"""

from __future__ import annotations

import pytest

from backend.agents.evidence_brief import CHANGED_RULE, evidence_prompt_block, today_line
from backend.graphs.process.report import PROCESS_REPORT_PROMPT
from backend.memory.knowledge_graph.canonical import SourceDivergence, _resolution_question
from backend.memory.provenance import ClaimRecord, restates_claim

BELOW = "Sotto i 500 euro firma solo il capo reparto."
ABOVE = "Sopra serve anche il direttore."
BOTH = "Sotto i 500 euro firma il capo reparto, sopra i 500 euro firma il direttore."


def _claim(statement: str, quote: str, **fields) -> ClaimRecord:
    return ClaimRecord(statement=statement, quote=quote, attributed_to=fields.pop("voice", "Marco Bini"), **fields)


@pytest.mark.parametrize(
    ("new", "known"),
    [
        (_claim("Per una richiesta sotto i 500 euro firma solo il capo reparto.", BELOW), _claim(BELOW, BELOW)),
        (_claim("Per una richiesta sopra i 500 euro è richiesta anche la firma del direttore.", ABOVE),
         _claim("Sopra i 500 euro serve anche il direttore.", ABOVE)),
        (_claim("Il numero dell’ordine manca.", ""), _claim("Il numero dell'ordine manca", "")),
        (_claim(BELOW, BELOW, scope_label="Magazzino"), _claim(BELOW, BELOW)),
    ],
)
def test_a_second_reading_is_recognised(new: ClaimRecord, known: ClaimRecord) -> None:
    assert restates_claim(new, known)


@pytest.mark.parametrize(
    ("new", "known"),
    [
        # Una frase, due regole: la seconda arriva da una lettura successiva.
        (_claim("Sopra i 500 euro firma il direttore.", BOTH), _claim("Sotto i 500 euro firma il capo reparto.", BOTH)),
        # La citazione non dice di che cosa si parla: lo dice l'enunciato.
        (_claim("Il capo reparto verifica le ferie.", "Lo fa sempre il capo reparto."),
         _claim("Il capo reparto approva l'ordine.", "Lo fa sempre il capo reparto.")),
        (_claim(BELOW, BELOW, voice="Giulia Esposito"), _claim(BELOW, BELOW)),
        (_claim("Il direttore non firma.", ABOVE), _claim("Il direttore firma.", ABOVE)),
        (_claim("Firma il direttore.", ""), _claim("Firma il capo reparto.", "")),
        (_claim(BELOW, BELOW, scope_label="Produzione"), _claim(BELOW, BELOW, scope_label="Magazzino")),
        (_claim(BELOW, BELOW, epistemic_status="declared_unknown"), _claim(BELOW, BELOW)),
        # Aggiunge un dettaglio che il registro non ha: si tiene.
        (_claim("Il capo reparto firma solo sotto i 500 euro.", BELOW), _claim("Firma il capo reparto.", BELOW)),
    ],
)
def test_a_different_claim_is_kept(new: ClaimRecord, known: ClaimRecord) -> None:
    assert not restates_claim(new, known)


def test_everyone_who_reads_the_sources_knows_the_date_and_the_rule_in_force() -> None:
    source = {"id": "s1", "name": "Intervista", "content": "Dal primo dicembre la soglia e' 1.000 euro."}
    prompt = "\n".join(evidence_prompt_block({"scope_type": "process", "evidence_ledger": {"sources": [source]}}))

    assert CHANGED_RULE in prompt
    assert today_line() in prompt
    assert CHANGED_RULE in PROCESS_REPORT_PROMPT
    assert "{changed_rule}" not in PROCESS_REPORT_PROMPT


def test_an_updated_rule_from_two_files_asks_nothing() -> None:
    def question(kind: str) -> str:
        return _resolution_question(
            SourceDivergence(1, 0, "c1", kind, "La soglia e' 1.000 euro.", "La soglia e' 500 euro.", "Nuova", "Vecchia")
        )

    assert question("complementary") == ""
    assert "Quale vale" in question("incompatible")
