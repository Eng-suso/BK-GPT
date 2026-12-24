"""Il percorso unico: cosa lascia passare la verifica, cosa ferma, e che piano ne esce.

La lettura e' vera ed e' una di quelle che le regole non sanno ricucire
(`acquisti_quattro_fonti_6_non_regge`). Il percorso unico qui e' scritto a mano:
prova la verifica e il disegno, non la bravura del modello a scriverlo.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.agents.plan_path import (
    DecisionOutcomes,
    LeftOut,
    NewEvent,
    NotFollowed,
    OutcomeNames,
    PathArrow,
    PathRequest,
    SameElement,
    UnifiedPath,
)
from backend.agents.process_synthesis import extract_plan_from_sources
from backend.bpmn.graph_mode import plan_is_a_graph
from backend.process_understanding import ProcessUnderstanding, ProcessUnderstandingResult
from tests.plan.four_sources import PROCESS_NAME

HERE = Path(__file__).parent
SOURCES = HERE.parent / "golden" / "acquisti_quattro_fonti" / "sources"
RECORDED = json.loads((HERE / "recorded" / "acquisti_quattro_fonti_6_non_regge.json").read_text(encoding="utf-8"))
TEXTS = {name: (SOURCES / name).read_text(encoding="utf-8") for name in RECORDED["sources"]}

ARROWS = [
    ("avvio_ricambio_mancante", "compilare_inviare_richiesta"),
    ("compilare_inviare_richiesta", "inizio_richiesta", None, "lo mando via email ad Acquisti"),
    ("raccogliere_richieste", "decisione_fermo_linea"),
    ("decisione_fermo_linea", "approvare_richiesta", "No, linea non ferma"),
    ("decisione_fermo_linea", "telefonare_buyer", "Sì, linea ferma"),
    ("telefonare_buyer", "scrivere_richiesta_dopo"),
    ("approvare_richiesta", "inviare_modulo_acquisti"),
    ("inviare_modulo_acquisti", "inizio_richiesta", None, "le mando ad Acquisti con il modulo di richiesta"),
    ("inizio_richiesta", "verificare_completezza"),
    ("verificare_completezza", "decisione_completezza"),
    ("decisione_completezza", "restituire_richiesta_incompleta", "Incompleta"),
    ("restituire_richiesta_incompleta", "integrare_richiesta", None, "Acquisti me la rimanda indietro e io la integro"),
    ("integrare_richiesta", "verificare_completezza"),
    ("decisione_completezza", "inviare_per_approvazione", "Completa"),
    ("inviare_per_approvazione", "valutare_approvazione"),
    ("valutare_approvazione", "attesa_esito_approvazione", None, "Mi arriva una mail del responsabile"),
    ("attesa_esito_approvazione", "decisione_approvazione"),
    ("decisione_approvazione", "avvisare_reparto_rifiuto", "Respinta"),
    ("avvisare_reparto_rifiuto", "presentare_nuova_richiesta", None, "devo presentare una nuova richiesta"),
    ("presentare_nuova_richiesta", "richiesta_respinta"),
    ("decisione_approvazione", "verificare_catalogo", "Approvata"),
    ("verificare_catalogo", "decisione_catalogo"),
    ("decisione_catalogo", "emettere_ordine", "A catalogo"),
    ("decisione_catalogo", "decisione_urgenza", "Fuori catalogo"),
    ("decisione_urgenza", "selezionare_fornitore_urgente", "Sì, urgenza motivata per iscritto"),
    ("decisione_urgenza", "richiedere_confrontare_preventivi", "No, si richiedono tre preventivi"),
    ("selezionare_fornitore_urgente", "emettere_ordine"),
    ("richiedere_confrontare_preventivi", "emettere_ordine"),
    ("emettere_ordine", "inviare_ordine_fornitore"),
    ("inviare_ordine_fornitore", "attesa_conferma_fornitore"),
    ("attesa_conferma_fornitore", "registrare_ricezione_avvisare", None, "Quando la merce arriva se ne occupa il magazzino"),
    ("registrare_ricezione_avvisare", "avviso_merce_pronta"),
    ("avviso_merce_pronta", "ritirare_pezzo"),
    ("ritirare_pezzo", "fine_ritiro"),
    ("ev_fattura_ricevuta", "st_verificare_ricezione"),
    ("st_verificare_ricezione", "dec_ricezione_registrata"),
    ("dec_ricezione_registrata", "st_confrontare_elementi", "Sì, ricezione registrata"),
    ("dec_ricezione_registrata", "ev_attesa_registrazione_ricezione", "No, ricezione non ancora registrata"),
    ("ev_attesa_registrazione_ricezione", "st_confrontare_elementi"),
    ("st_confrontare_elementi", "dec_esito_confronto"),
    ("dec_esito_confronto", "st_registrare_e_mettere_in_pagamento", "Sì, gli elementi concordano"),
    ("st_registrare_e_mettere_in_pagamento", "ev_fine_fattura_pronta_pagamento"),
    ("dec_esito_confronto", "st_chiedere_chiarimento", "No, discordanza di prezzo o quantità"),
    ("st_chiedere_chiarimento", "st_risolvere_discordanza"),
    ("st_risolvere_discordanza", "st_confrontare_elementi"),
]


def _names(decision: str, *names: tuple[str, ...]) -> DecisionOutcomes:
    return DecisionOutcomes(
        decision_id=decision, outcomes=[OutcomeNames(label=label, told_as=list(told)) for label, *told in names]
    )


def _path() -> UnifiedPath:
    return UnifiedPath(
        same=[
            SameElement(kind="actor", ids=["acquisti", "buyer"], reason="Buyer, Ufficio Acquisti"),
            SameElement(kind="actor", ids=["responsabile", "responsabile_reparto"], reason="E' il responsabile del reparto"),
            SameElement(kind="actor", ids=["contabilita", "contabilita_fornitori"], reason="Stesso ufficio"),
            SameElement(
                kind="step", ids=["verificare_completezza_richiesta", "verificare_completezza"], reason="Lo stesso controllo"
            ),
        ],
        outcomes=[
            _names("decisione_completezza", ("Completa",), ("Incompleta", "Manca importo o codice")),
            _names("decisione_approvazione", ("Approvata",), ("Respinta", "Rifiutata perché non giustificata")),
        ],
        left_out=[LeftOut(event_id="fine_attesa_conferma", reason="Il processo prosegue con la merce")],
        new_events=[
            NewEvent(
                id="richiesta_respinta", type="end", label="Richiesta respinta e chiusa",
                quote="avviso il reparto e la richiesta si chiude li'",
            )
        ],
        arrows=[
            PathArrow(from_id=a, to_id=b, outcome=rest[0] if rest else None, quote=rest[1] if len(rest) > 1 else None)
            for a, b, *rest in ARROWS
        ],
        not_followed=[
            NotFollowed(
                from_id="presentare_nuova_richiesta", to_id="verificare_completezza", why="new_case",
                quote="devo presentare una nuova richiesta, non posso correggere quella vecchia",
            )
        ],
        start_id="avvio_ricambio_mancante",
    )


@pytest.fixture()
def synthesize(monkeypatch):
    def _recorded(title: str, source_text: str, *, with_quality_report: bool = True):
        name = next(name for name, text in TEXTS.items() if text.strip() in source_text)
        return ProcessUnderstandingResult(
            status="success", process=ProcessUnderstanding.model_validate(RECORDED["sources"][name])
        )

    monkeypatch.setattr("backend.agents.process_synthesis.build_process_understanding", _recorded)

    def _run(*answers: UnifiedPath):
        asked: list[PathRequest] = []

        def writer(request: PathRequest) -> UnifiedPath:
            asked.append(request)
            return answers[min(len(asked), len(answers)) - 1]

        sources = [{"id": name, "name": name, "content": text} for name, text in TEXTS.items()]
        return extract_plan_from_sources(PROCESS_NAME, sources, path_writer=writer), asked

    return _run


def _without(path: UnifiedPath, source: str, target: str) -> UnifiedPath:
    return path.model_copy(update={"arrows": [a for a in path.arrows if (a.from_id, a.to_id) != (source, target)]})


def _with(path: UnifiedPath, **arrow) -> UnifiedPath:
    return path.model_copy(update={"arrows": [*path.arrows, PathArrow(**arrow)]})


def test_a_path_that_tells_everything_is_accepted_at_once(synthesize):
    extraction, asked = synthesize(_path())

    assert len(asked) == 1
    assert extraction.consolidation.unifier_status == "done"
    assert plan_is_a_graph(extraction.process)


def test_the_plan_tells_the_path(synthesize):
    plan = synthesize(_path())[0].process
    arrows = {(edge.source_id, edge.target_id) for edge in plan.flow_edges if edge.kind == "sequence"}
    decisions = {decision.id: decision for decision in plan.decisions}

    assert [o.label for o in decisions["decisione_completezza"].outcome_details] == ["Completa", "Incompleta"]
    assert [o.label for o in decisions["decisione_approvazione"].outcome_details] == ["Approvata", "Respinta"]
    assert ("attesa_conferma_fornitore", "registrare_ricezione_avvisare") in arrows
    assert ("presentare_nuova_richiesta", "richiesta_respinta") in arrows
    # Il controllo raccontato due volte tiene un id solo.
    kept = {"verificare_completezza": "verificare_completezza_richiesta"}
    written = {(kept.get(a.from_id, a.from_id), kept.get(a.to_id, a.to_id)) for a in _path().arrows}
    assert written <= arrows
    # Di piu' ci sono solo l'inizio e la fine che nessuna voce dice.
    assert all("start_" in source or "end_" in target for source, target in arrows - written)
    assert any("caso nuovo" in rule for rule in plan.business_rules)
    assert not {"buyer", "acquisti"} <= {actor.id for actor in plan.actors}


def test_what_no_voice_connects_stays_a_question(synthesize):
    plan = synthesize(_path())[0].process
    asked = [item for item in plan.unknowns if item.question.startswith("Come si collega")]

    assert len(asked) == 1
    assert "attura" in asked[0].question
    assert any(item.question == "Cosa succede dopo «Scrivere la richiesta dopo la telefonata»?" for item in plan.unknowns)


@pytest.mark.parametrize(
    ("wrong", "told"),
    [
        (lambda p: _without(p, "emettere_ordine", "inviare_ordine_fornitore"), "la strada si interrompe"),
        (lambda p: _without(p, "decisione_approvazione", "avvisare_reparto_rifiuto"), "non porta da nessuna parte"),
        (
            lambda p: _with(p, from_id="decisione_approvazione", to_id="ritirare_pezzo", outcome="Approvata",
                            quote="Io a quel punto ritiro il pezzo"),
            "ha piu' strade",
        ),
        (
            lambda p: _with(p, from_id="ritirare_pezzo", to_id="ev_fattura_ricevuta"),
            "manca la frase che lo dice",
        ),
        (
            lambda p: _with(p, from_id="ritirare_pezzo", to_id="ev_fattura_ricevuta", quote="la fattura arriva dopo il ritiro"),
            "la frase indicata non e' in nessuna intervista",
        ),
        (lambda p: p.model_copy(update={"not_followed": []}), "nel percorso unico no"),
        (
            lambda p: p.model_copy(update={"left_out": [*p.left_out, LeftOut(event_id="emettere_ordine", reason="x")]}),
            "non e' un evento",
        ),
        (
            lambda p: p.model_copy(
                update={"same": [*p.same, SameElement(kind="step", ids=["emettere_ordine", "inviare_ordine_fornitore"], reason="x")]}
            ),
            "della stessa voce",
        ),
        (
            lambda p: p.model_copy(
                update={"same": [*p.same, SameElement(kind="step", ids=["approvare_richiesta", "ritirare_pezzo"], reason="x")]}
            ),
            "ruoli diversi",
        ),
    ],
)
def test_what_does_not_hold_goes_back_to_be_corrected(synthesize, wrong, told):
    extraction, asked = synthesize(wrong(_path()), _path())

    assert len(asked) == 2
    assert any(told in problem for problem in asked[1].problems), asked[1].problems
    assert asked[1].previous is not None
    assert extraction.consolidation.llm_calls == 2
    assert plan_is_a_graph(extraction.process)


def test_a_path_that_never_holds_is_not_drawn(synthesize):
    wrong = _without(_path(), "emettere_ordine", "inviare_ordine_fornitore")
    extraction, asked = synthesize(wrong)

    assert len(asked) == 3
    assert extraction.consolidation.unifier_status == "skipped"
