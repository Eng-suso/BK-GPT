"""Quattro fonti sullo stesso acquisto, come le restituisce l'estrattore.

Riproduce il caso segnalato da Sohayb il 2026-12-23: un tecnico, la buyer, la
delegata di un reparto e la nota operativa sul controllo della fattura. Ogni voce
ha il suo inizio, la sua fine, il suo pool e le sue decisioni, e quella letta per
ultima parla solo della fattura. Le fonti da cui nascono sono in
`tests/golden/acquisti_quattro_fonti/sources`.
"""

from __future__ import annotations

from backend.agents.plan_consolidation import PlanUnificationVerdict, SameElementGroup, VoiceHandoff
from backend.agents.process_synthesis import CorpusExtraction, extract_plan_from_sources
from backend.process_understanding import (
    BpmnLaneCandidate,
    BpmnParticipantTopology,
    BpmnPoolCandidate,
    ProcessActor,
    ProcessBoundaries,
    ProcessDataObject,
    ProcessDecision,
    ProcessDecisionOutcome,
    ProcessEvent,
    ProcessFlowEdge,
    ProcessHandoff,
    ProcessParticipant,
    ProcessPath,
    ProcessStep,
    ProcessUnderstanding,
    ProcessUnderstandingResult,
)

PROCESS_NAME = "Acquisto di materiali e servizi"


def _actor(actor_id: str, label: str, kind: str = "role") -> ProcessActor:
    return ProcessActor(id=actor_id, label=label, kind=kind)


def _step(step_id: str, label: str, *actors: str) -> ProcessStep:
    return ProcessStep(id=step_id, label=label, actor_ids=list(actors))


def _event(event_id: str, label: str, kind: str) -> ProcessEvent:
    return ProcessEvent(id=event_id, label=label, type=kind)


def _edges(voice: str, *pairs: tuple[str, str, str]) -> list[ProcessFlowEdge]:
    return [
        ProcessFlowEdge(id=f"{voice}_{index}", source_id=source, target_id=target, label=label)
        for index, (source, target, label) in enumerate(pairs, start=1)
    ]


def _decision(decision_id: str, label: str, *outcomes: tuple[str, str | None]) -> ProcessDecision:
    return ProcessDecision(
        id=decision_id,
        label=label,
        outcomes=[name for name, _target in outcomes],
        outcome_details=[
            ProcessDecisionOutcome(id=f"{decision_id}_{index}", label=name, target_ref=target)
            for index, (name, target) in enumerate(outcomes, start=1)
        ],
    )


def _own_pool(pool_id: str, label: str, *actors: str) -> BpmnParticipantTopology:
    return BpmnParticipantTopology(
        pools=[BpmnPoolCandidate(id=pool_id, label=label, participant_id=f"p_{pool_id}", actor_ids=list(actors))],
        lanes=[
            BpmnLaneCandidate(id=f"lane_{pool_id}_{actor}", label=actor.replace("_", " ").capitalize(), pool_id=pool_id, actor_ids=[actor])
            for actor in actors
        ],
    )


def _organization(pool_id: str, label: str) -> ProcessParticipant:
    return ProcessParticipant(id=f"p_{pool_id}", label=label, kind="organization", bpmn_container="pool")


def technician() -> ProcessUnderstanding:
    return ProcessUnderstanding(
        title="Richiesta di acquisto di un ricambio",
        scope="Dalla mancanza del ricambio al ritiro del pezzo.",
        actors=[
            _actor("tecnico_manutenzione", "Tecnico manutenzione"),
            _actor("acquisti", "Acquisti", "team"),
            _actor("responsabile", "Responsabile"),
            _actor("magazzino", "Magazzino", "team"),
        ],
        events=[
            _event("start_ricambio", "Ricambio non disponibile", "start"),
            _event("end_ritiro", "Pezzo ritirato", "end"),
            _event("end_rifiuto", "Richiesta rifiutata", "end"),
        ],
        steps=[
            _step("compilare_richiesta", "Compilare il modulo di richiesta", "tecnico_manutenzione"),
            _step("verificare_completezza", "Verificare importo e codice della richiesta", "acquisti"),
            _step("integrare_richiesta", "Integrare la richiesta", "tecnico_manutenzione"),
            _step("approvare_richiesta", "Approvare la richiesta", "responsabile"),
            _step("registrare_ricezione", "Registrare la ricezione della merce", "magazzino"),
            _step("ritirare_pezzo", "Ritirare il pezzo", "tecnico_manutenzione"),
        ],
        decisions=[
            _decision(
                "dec_completezza_minima",
                "Verifica della completezza minima",
                ("Importo e codice presenti", "approvare_richiesta"),
                ("Importo o codice mancante", "integrare_richiesta"),
            ),
            _decision(
                "dec_esito",
                "Esito della richiesta",
                ("Richiesta approvata", "registrare_ricezione"),
                ("Richiesta rifiutata", "end_rifiuto"),
            ),
        ],
        main_success_path=[
            "start_ricambio", "compilare_richiesta", "verificare_completezza", "dec_completezza_minima",
            "approvare_richiesta", "dec_esito", "registrare_ricezione", "ritirare_pezzo", "end_ritiro",
        ],
        alternative_paths=[
            ProcessPath(
                id="alt_integrazione", label="Integrazione di importo o codice mancanti",
                trigger_or_condition="Importo o codice mancante", sequence=["integrare_richiesta"],
                rejoins_at="verificare_completezza",
            ),
        ],
        flow_edges=_edges(
            "tec",
            ("start_ricambio", "compilare_richiesta", "Il ricambio manca"),
            ("compilare_richiesta", "verificare_completezza", "Modulo inviato"),
            ("verificare_completezza", "dec_completezza_minima", "Dati controllati"),
            ("dec_completezza_minima", "approvare_richiesta", "Importo e codice presenti"),
            ("dec_completezza_minima", "integrare_richiesta", "Importo o codice mancante"),
            ("integrare_richiesta", "verificare_completezza", "Richiesta integrata"),
            ("approvare_richiesta", "dec_esito", "Mail del responsabile"),
            ("dec_esito", "registrare_ricezione", "Richiesta approvata"),
            ("dec_esito", "end_rifiuto", "Richiesta rifiutata"),
            # Dopo il rifiuto se ne presenta una nuova: e' un altro caso.
            ("end_rifiuto", "compilare_richiesta", "Presentare una nuova richiesta"),
            ("registrare_ricezione", "ritirare_pezzo", "Avviso del magazzino"),
            ("ritirare_pezzo", "end_ritiro", "Pezzo consegnato"),
        ),
        handoffs=[
            ProcessHandoff(id="h_richiesta", from_actor_id="tecnico_manutenzione", to_actor_id="acquisti", artifact="modulo_richiesta"),
            ProcessHandoff(id="h_mail", from_actor_id="responsabile", to_actor_id="tecnico_manutenzione", trigger="Il tecnico attende una mail del responsabile."),
        ],
        data_objects=[ProcessDataObject(id="modulo_richiesta", label="Modulo Excel di richiesta", kind="form")],
        participants=[_organization("azienda", "Azienda richiedente")],
        bpmn_topology=_own_pool("azienda", "Azienda richiedente", "tecnico_manutenzione", "acquisti", "responsabile", "magazzino"),
        boundaries=ProcessBoundaries(start_event="Ricambio non disponibile", success_end="Pezzo ritirato", failure_ends=["Richiesta rifiutata"]),
    )


def buyer() -> ProcessUnderstanding:
    return ProcessUnderstanding(
        title="Dalla richiesta all'ordine",
        scope="Dalla ricezione della richiesta all'invio dell'ordine.",
        actors=[
            _actor("buyer", "Buyer"),
            _actor("responsabile_reparto", "Responsabile di reparto"),
            _actor("fornitore", "Fornitore", "external_party"),
        ],
        events=[
            _event("start_richiesta", "Richiesta ricevuta", "start"),
            _event("end_ordine", "Ordine inviato", "end"),
            _event("end_respinta", "Richiesta respinta", "end"),
        ],
        steps=[
            _step("controllare_richiesta", "Controllare la completezza della richiesta", "buyer"),
            _step("rimandare_richiesta", "Rimandare la richiesta al reparto", "buyer"),
            _step("approvare_acquisto", "Approvare la richiesta di acquisto", "responsabile_reparto"),
            _step("chiedere_preventivi", "Chiedere e confrontare tre preventivi", "buyer"),
            _step("contattare_fornitore_urgente", "Contattare il fornitore piu' rapido", "buyer"),
            _step("emettere_ordine", "Emettere l'ordine nel gestionale", "buyer"),
        ],
        decisions=[
            _decision("dec_completa", "La richiesta è completa?", ("Completa", "approvare_acquisto"), ("Incompleta", "rimandare_richiesta")),
            _decision("dec_approvata", "La richiesta è approvata?", ("Approvata", "dec_catalogo"), ("Respinta", "end_respinta")),
            _decision("dec_catalogo", "L'articolo è a catalogo?", ("A catalogo", "emettere_ordine"), ("Fuori catalogo", "dec_urgenza")),
            _decision("dec_urgenza", "L'urgenza fuori catalogo è motivata?", ("Sì, urgenza motivata", "contattare_fornitore_urgente"), ("No", "chiedere_preventivi")),
        ],
        main_success_path=[
            "start_richiesta", "controllare_richiesta", "dec_completa", "approvare_acquisto", "dec_approvata",
            "dec_catalogo", "emettere_ordine", "end_ordine",
        ],
        alternative_paths=[
            ProcessPath(id="alt_incompleta", label="Richiesta incompleta e integrazione", trigger_or_condition="Incompleta", sequence=["rimandare_richiesta"], rejoins_at="controllare_richiesta"),
            ProcessPath(id="alt_fuori_catalogo", label="Fuori catalogo senza urgenza motivata", trigger_or_condition="No", sequence=["chiedere_preventivi"], rejoins_at="emettere_ordine"),
            ProcessPath(id="alt_urgenza", label="Fuori catalogo con urgenza motivata", trigger_or_condition="Sì, urgenza motivata", sequence=["contattare_fornitore_urgente"], rejoins_at="emettere_ordine"),
        ],
        flow_edges=_edges(
            "buy",
            ("start_richiesta", "controllare_richiesta", "Arriva la richiesta"),
            ("controllare_richiesta", "dec_completa", "Richiesta controllata"),
            ("dec_completa", "approvare_acquisto", "Completa"),
            ("dec_completa", "rimandare_richiesta", "Incompleta"),
            ("rimandare_richiesta", "controllare_richiesta", "Richiesta integrata"),
            ("approvare_acquisto", "dec_approvata", "Decisione presa"),
            ("dec_approvata", "dec_catalogo", "Approvata"),
            ("dec_approvata", "end_respinta", "Respinta"),
            ("dec_catalogo", "emettere_ordine", "A catalogo"),
            ("dec_catalogo", "dec_urgenza", "Fuori catalogo"),
            ("dec_urgenza", "contattare_fornitore_urgente", "Sì, urgenza motivata"),
            ("dec_urgenza", "chiedere_preventivi", "No"),
            ("contattare_fornitore_urgente", "emettere_ordine", "Fornitore scelto"),
            ("chiedere_preventivi", "emettere_ordine", "Fornitore scelto"),
            ("emettere_ordine", "end_ordine", "Ordine inviato"),
        ),
        handoffs=[ProcessHandoff(id="h_ordine", from_actor_id="buyer", to_actor_id="fornitore", artifact="ordine")],
        data_objects=[ProcessDataObject(id="ordine", label="Ordine", kind="document")],
        participants=[
            _organization("interna", "Organizzazione interna"),
            ProcessParticipant(id="p_fornitore", label="Fornitore", actor_id="fornitore", kind="organization", bpmn_container="black_box"),
        ],
        bpmn_topology=BpmnParticipantTopology(
            pools=[
                *_own_pool("interna", "Organizzazione interna", "buyer", "responsabile_reparto").pools,
                BpmnPoolCandidate(id="pool_fornitore", label="Fornitore", participant_id="p_fornitore", actor_ids=["fornitore"], is_external=True, rendering_intent="black_box"),
            ],
            lanes=_own_pool("interna", "Organizzazione interna", "buyer", "responsabile_reparto").lanes,
        ),
        boundaries=ProcessBoundaries(start_event="Richiesta ricevuta", success_end="Ordine inviato", failure_ends=["Richiesta respinta"]),
    )


def delegate() -> ProcessUnderstanding:
    return ProcessUnderstanding(
        title="Richieste del reparto Produzione",
        scope="Le richieste raccolte dalla delegata di reparto.",
        actors=[_actor("delegato_reparto", "Delegato di reparto"), _actor("buyer", "Buyer")],
        events=[_event("start_esigenza", "Esigenza del reparto", "start")],
        steps=[_step("raccogliere_richieste", "Raccogliere le richieste del reparto", "delegato_reparto")],
        main_success_path=["start_esigenza", "raccogliere_richieste"],
        flow_edges=_edges("del", ("start_esigenza", "raccogliere_richieste", "Un collega segnala l'esigenza")),
        participants=[_organization("produzione", "Reparto Produzione")],
        bpmn_topology=_own_pool("produzione", "Reparto Produzione", "delegato_reparto", "buyer"),
        boundaries=ProcessBoundaries(start_event="Esigenza del reparto", success_end="Richiesta inviata"),
    )


def invoice() -> ProcessUnderstanding:
    return ProcessUnderstanding(
        title="Controllo della fattura fornitore",
        scope="Il controllo della fattura descritto dalla nota MECNOVA.",
        objective="Pagare solo fatture coerenti con ordine e ricezione.",
        actors=[
            _actor("contabilita", "Contabilità", "team"),
            _actor("responsabile_amministrativo", "Responsabile amministrativo"),
        ],
        events=[
            _event("start_fattura", "Fattura ricevuta", "start"),
            _event("end_pagamento", "Fattura in pagamento", "end"),
        ],
        steps=[
            _step("confrontare_fattura", "Confrontare fattura, ordine e ricezione", "contabilita"),
            _step("chiarire_discordanza", "Chiarire la discordanza", "contabilita"),
            _step("registrare_fattura", "Registrare la fattura", "contabilita"),
        ],
        decisions=[
            _decision("dec_concorda", "I tre elementi concordano?", ("Concordano", "registrare_fattura"), ("Discordanza", "chiarire_discordanza")),
        ],
        main_success_path=["start_fattura", "confrontare_fattura", "dec_concorda", "registrare_fattura", "end_pagamento"],
        alternative_paths=[
            ProcessPath(id="alt_discordanza", label="Discordanza fra ordine, ricezione e fattura", trigger_or_condition="Discordanza", sequence=["chiarire_discordanza"], rejoins_at="confrontare_fattura"),
        ],
        flow_edges=_edges(
            "fat",
            ("start_fattura", "confrontare_fattura", "Arriva la fattura"),
            ("confrontare_fattura", "dec_concorda", "Confronto fatto"),
            ("dec_concorda", "registrare_fattura", "Concordano"),
            ("dec_concorda", "chiarire_discordanza", "Discordanza"),
            ("chiarire_discordanza", "confrontare_fattura", "Discordanza chiarita"),
            ("registrare_fattura", "end_pagamento", "Alla scadenza"),
        ),
        participants=[
            _organization("mecnova", "MECNOVA S.r.l."),
            ProcessParticipant(id="p_buyer", label="Buyer", actor_id=None, kind="role", bpmn_container="out_of_scope"),
        ],
        bpmn_topology=BpmnParticipantTopology(
            **{**_own_pool("mecnova", "MECNOVA S.r.l.", "contabilita", "responsabile_amministrativo").model_dump(), "out_of_scope_participant_ids": ["p_buyer"]},
        ),
        boundaries=ProcessBoundaries(start_event="Fattura ricevuta", success_end="Fattura in pagamento"),
    )


#: Le parole che riconoscono la fonte, e il piano che l'estrattore ne ricava. In
#: ordine di lettura: l'ultima e' quella che parla solo della fattura.
PARTIAL_PLANS = {
    "Davide Rota": technician,
    "Sara Fontana (Buyer, Ufficio Acquisti)": buyer,
    "Elena Marchi": delegate,
    "MECNOVA": invoice,
}


def verdict(*, handoffs: bool = True) -> PlanUnificationVerdict:
    """Il giudizio sui doppioni: cio' che un consolidatore attento risponde."""
    return PlanUnificationVerdict(
        groups=[
            SameElementGroup(kind="actor", element_ids=["responsabile", "responsabile_reparto"], reason="Il responsabile che approva."),
            SameElementGroup(kind="actor", element_ids=["acquisti", "buyer"], reason="La buyer e' l'ufficio Acquisti."),
            SameElementGroup(kind="step", element_ids=["verificare_completezza", "controllare_richiesta"], reason="Lo stesso controllo della richiesta."),
            SameElementGroup(kind="decision", element_ids=["dec_completezza_minima", "dec_completa"], reason="La stessa verifica di completezza.", same_outcomes=[["Importo e codice presenti", "Completa"], ["Importo o codice mancante", "Incompleta"]]),
            SameElementGroup(kind="step", element_ids=["approvare_richiesta", "approvare_acquisto"], reason="La stessa approvazione."),
            SameElementGroup(kind="decision", element_ids=["dec_esito", "dec_approvata"], reason="Lo stesso esito.", same_outcomes=[["Richiesta approvata", "Approvata"], ["Richiesta rifiutata", "Respinta"]]),
        ],
        handoffs=[
            VoiceHandoff(from_id="raccogliere_richieste", to_id="start_richiesta", reason="La delegata manda la richiesta ad Acquisti"),
            VoiceHandoff(from_id="rimandare_richiesta", to_id="integrare_richiesta", reason="Acquisti la rimanda e il tecnico la integra"),
            VoiceHandoff(from_id="emettere_ordine", to_id="registrare_ricezione", reason="Dopo l'ordine arriva la merce"),
            VoiceHandoff(from_id="end_ordine", to_id="start_fattura", reason="Dopo l'ordine il fornitore manda la fattura"),
        ]
        if handoffs
        else [],
        process_start_id="start_ricambio",
    )


def install_extractor(monkeypatch) -> None:
    """L'estrattore finto: a ogni fonte il suo piano parziale."""

    def _fake(title: str, source_text: str, *, with_quality_report: bool = True):
        marker = next(marker for marker in PARTIAL_PLANS if marker in source_text)
        return ProcessUnderstandingResult(status="success", process=PARTIAL_PLANS[marker]())

    monkeypatch.setattr("backend.agents.process_synthesis.build_process_understanding", _fake)


def extract(*, handoffs: bool, order: tuple[str, ...] = tuple(PARTIAL_PLANS)) -> CorpusExtraction:
    """Il piano delle quattro fonti, dopo `install_extractor`."""
    sources = [{"id": marker, "name": marker, "content": marker} for marker in order]
    return extract_plan_from_sources(PROCESS_NAME, sources, unifier=lambda _: verdict(handoffs=handoffs))
