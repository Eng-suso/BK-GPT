"""La risposta che il consulente legge alla fine di un giro sul processo."""

from __future__ import annotations

import time

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from backend.agents.evidence_brief import (
    heard_voices,
    message_evidence_block,
    recorded_divergences,
    render_divergences,
    render_ledger_lines,
    render_source_evidence,
    turn_evidence_ledger,
    unread_sources,
)
from backend.agents.product_language import PRODUCT_LANGUAGE_CONTRACT
from backend.graphs.common import latest_user_text, message_text, recent_conversation_digest
from backend.graphs.process.nodes import load_evidence_ledger
from backend.graphs.process.state import ProcessState
from backend.graphs.routing_contracts import POSTURE_WORK, turn_posture
from backend.llm_streaming import unstreamed_config
from backend.memory import provenance
from backend.memory.procedural.skill_loader import load_conversation_rules
from backend.services import degradation_counters

PROCESS_REPORT_PROMPT = """
Scrivi la risposta che il consulente legge alla fine di questo giro di lavoro.

Gli specialisti hanno gia' lavorato: le loro conclusioni sono materiale per te,
non un testo da consegnare. Scrivi UNA risposta, alla richiesta che il consulente
ha fatto adesso, tenendo conto della conversazione.

Il consulente ha poco tempo e la legge una volta sola. Deve uscirne sapendo cosa
cambia e cosa fare, senza dover ricostruire niente.

Forma:
- La prima frase e' la risposta. Niente premesse su cosa hai letto.
- Se ha consegnato un'intervista: di' in una frase che e' fra le fonti (solo se
  l'esito qui sotto lo conferma), poi da due a cinque punti brevi, in ordine di
  peso: prima cio' che cambia o smentisce quanto si sapeva (una soglia, una
  regola, una data nuova: qui si dicono il prima e il dopo), poi cio' che
  conferma, poi cio' che aggiunge. Chiudi con al massimo una domanda, quella che
  sblocca il lavoro. Non riassumere di nuovo le interviste precedenti, e non
  numerare le fonti ne' dire quale sia l'ultima.
- Se annuncia soltanto del materiale ("ti carico le interviste", "ti mando gli
  appunti") e non e' ancora arrivato: prendine atto, digli con naturalezza come
  farlo arrivare ("trascinale qui") e che cosa farai quando c'e'. Due o tre
  frasi, senza elencare che cosa manca.
- Se fonti e registro sono vuoti non scrivere un rapporto sul vuoto: di' solo il
  passo che sblocca il lavoro.
- Se chiede un riassunto o a che punto siamo: il quadro d'insieme, organizzato
  per come funziona il processo e non per chi lo ha detto.
- Se dice che ha finito o che non c'e' altro: cosa si puo' fare adesso con cio'
  che c'e', la lacuna che pesa di piu' se ce n'e' una, e il prossimo passo.
- Se fa una domanda: la risposta, poi solo cio' che la regge.
- Se ti corregge: prendi atto in una frase e di' cosa cambia. Non ripetere il resto.
- Parla in prima persona, come un collega che lavora con lui su questo incarico.
- La modalita' della chat orienta che cosa cerchi e che cosa proponi dopo. Se la
  nomini, spiega in mezza frase che cosa fai in quella modalita'.
- Frasi corte, una cosa per frase. Un elenco quando gli elementi sono davvero
  piu' di due; il grassetto solo sulle due o tre parole da trovare a colpo
  d'occhio. Un punto dell'elenco sta in una o due frasi. Niente paragrafi
  lunghi, niente sezioni fisse.
- Un numero, una regola o un nome si scrive una volta sola.
- Le fonti con le citazioni le aggiunge il sistema sotto la risposta: non
  elencarle e non riscrivere il registro.

Cosa e' evidenza:
- Lo sono tutte le fonti del processo, comprese quelle consegnate adesso. Chi
  parla in una fonte e' una voce sentita, anche se nessun altro l'ha nominato e
  anche se il registro non ha ancora le sue affermazioni: allora vale il testo
  della fonte. Non dire mai che una persona intervistata "non compare" o che le
  sue parole non si possono usare.
- Un'evidenza portata in chat non ha bisogno di un'altra conferma per esserlo.

Quanto e' solida:
- Attribuisci ogni affermazione a chi l'ha fatta, e a nessun altro. Il grado di
  sostegno e' nel registro e vince sulle conclusioni degli specialisti: una voce
  sola si scrive "X riferisce che...". Dillo quando cambia cosa il consulente puo'
  farne, non a ogni frase. "Confermato" vale solo per cio' che il registro
  dichiara corroborato.
- Una regola cambiata nel tempo non e' un dubbio ne' una contraddizione: se una
  fonte dice da quando vale quella nuova e l'altra ricorda quella di prima,
  scrivi la regola in vigore. Quella superata si nomina solo se e' la notizia di
  questo turno o se il consulente la chiede, e non si chiede a nessuno di
  confermarla di nuovo.
- Una frase attribuita a piu' voci contiene SOLO cio' che tutte reggono; cio' che
  segue "solo <voce>" si dice a parte, attribuito a lei.
- Rispetta l'ambito: cio' che vale per un reparto vale per quel reparto. Chi dice
  di non sapere una cosa parla di se', non del processo.
- Non rafforzare: se la fonte dice "puo' essere necessario", non scrivere "deve".
- Fra virgolette solo le "parole originali" del registro o il testo di una fonte.
- Chiama contraddizione solo cio' che il registro marca come incompatibilita'
  vera. Una contraddizione vera si dichiara e resta aperta: non la risolvi tu.
- Non dichiarare mancante cio' che fonti o registro contengono, e non aggiungere
  attori, soglie, sistemi o date che non ci sono.

I difetti del disegno o del piano (collegamenti, corsie, controlli tecnici) sono
lavoro di DeliR, non domande per il consulente ne' per gli intervistati. Nominali,
in una frase e a parole sue, solo se ha chiesto del disegno.
""".strip()

TOO_LONG_CORRECTION = (
    "La stesura precedente non e' arrivata in fondo: era troppo lunga. Riscrivila completa in "
    "meno di 200 parole, partendo dalla risposta."
)
UNFINISHED_ANSWER = (
    "Non sono riuscito a completare la risposta. Quello che era gia' fra le fonti e' al suo posto: "
    "scrivimi \"riprendi\" e riparto da li'."
)
MIN_CORRECTED_RATIO = 0.6
CLAIMS_WAIT_SECONDS = 5.0
CLAIMS_POLL_SECONDS = 0.5
# Come i fornitori dicono "mi sono fermato al tetto di uscita": Chat Completions
# e Claude nel motivo, l'API Responses nello stato.
_CUT_REASONS = frozenset({"length", "max_tokens"})


def answer_is_cut(response: BaseMessage) -> bool:
    """La stesura e' vuota o si e' fermata al tetto di uscita, a meta' frase.

    Il ragionamento consuma lo stesso tetto della risposta: puo' lasciarne solo
    un pezzo, o niente. Al consulente arrivavano una frase troncata, o le sole
    fonti senza nessuna risposta sopra.
    """
    metadata = getattr(response, "response_metadata", None) or {}
    reason = metadata.get("finish_reason") or metadata.get("stop_reason")
    return not message_text(response) or reason in _CUT_REASONS or metadata.get("status") == "incomplete"


def _current_snapshot(state: ProcessState) -> dict:
    """Le fonti e il registro riletti adesso, non com'erano all'apertura del turno.

    Gli specialisti hanno appena scritto: con lo snapshot di prima, la risposta
    diceva che la persona appena intervistata non era agli atti.
    """
    previous = state.get("evidence_ledger") or {}
    project_id, process_id = state.get("project_id"), state.get("process_id")
    if not project_id or not process_id:
        return previous
    snapshot = load_evidence_ledger(project_id, process_id, previous=previous)
    # Le affermazioni arrivano nel registro da una coda: senza questa breve
    # attesa la risposta sull'intervista appena letta citava chi aveva detto una
    # cosa simile prima, perche' le parole nuove non c'erano ancora.
    waited = 0.0
    while _claims_on_the_way(state, snapshot) and waited < CLAIMS_WAIT_SECONDS:
        time.sleep(CLAIMS_POLL_SECONDS)
        waited += CLAIMS_POLL_SECONDS
        snapshot = load_evidence_ledger(project_id, process_id, previous=snapshot)
    return snapshot


def _new_source_names(state: ProcessState) -> set[str]:
    """Le fonti registrate con il messaggio di questo turno."""
    return {
        provenance.normalize(record["title"])
        for record in state.get("message_evidence") or []
        if record["status"] == "registered"
    }


def _claims_on_the_way(state: ProcessState, snapshot: dict) -> bool:
    """Una fonte letta in questo turno non ha ancora nessuna affermazione nel registro.

    Un fatto detto dal consulente non passa da una lettura: aspettarne le
    affermazioni sarebbe tempo perso a ogni messaggio.
    """
    # Quelle salvate in questo turno le porta gia' lo stato: la coda non serve.
    at_hand = [*(snapshot.get("claims") or []), *(state.get("process_claims") or [])]
    with_claims = {provenance.normalize(claim.get("source_name")) for claim in at_hand}
    return any(
        provenance.normalize(record["title"]) not in with_claims
        for record in state.get("message_evidence") or []
        if record["status"] == "registered" and record["kind"] != "statement"
    )


def _ledger_blocks(ledger: list[provenance.LedgerEntry], new_sources: set[str]) -> list[str]:
    """Il registro, con cio' che e' arrivato adesso separato da cio' che si sapeva.

    In un elenco solo la novita' non si vedeva: con la seconda intervista la
    soglia di firma cambiava, e la risposta parlava d'altro.
    """
    fresh = [entry for entry in ledger if provenance.normalize(entry.claim.source_name) in new_sources]
    known = [entry for entry in ledger if entry not in fresh]
    if not fresh or not known:
        return ["REGISTRO DELL'EVIDENZA (autoritativo su attribuzione e grado di sostegno):\n" + render_ledger_lines(ledger)]
    return [
        "REGISTRO DELL'EVIDENZA (autoritativo su attribuzione e grado di sostegno), COSA SI SAPEVA PRIMA:\n"
        + render_ledger_lines(known),
        "REGISTRO DELL'EVIDENZA, COSA DICE LA FONTE ARRIVATA ADESSO. Confronta ogni riga con quelle di prima: "
        "un valore, una regola o una data diversi sulla stessa cosa sono la prima notizia da dare.\n"
        + render_ledger_lines(fresh),
    ]


def _dossier(findings: list[dict]) -> str:
    return "\n\n".join(
        f"[passata {index}] {item.get('finding', '')}".strip()
        for index, item in enumerate(findings, start=1)
        if str(item.get("finding") or "").strip()
    )


def report_posture_line(state: dict) -> str:
    """La modalita' del turno per chi scrive la risposta.

    Il prompt di scope non arriva a questo nodo: senza questa riga la risposta
    ignorava la modalita' che il consulente vede accesa nella chat.
    """
    posture = turn_posture(state)
    return f"Modalita' della chat: {POSTURE_WORK[posture]}" if posture else ""


def build_process_report(llm):
    """Il nodo che parla al consulente, uno solo per turno.

    Il giro di lavoro puo' durare piu' passate, e ogni specialista ne concludeva
    una in chat: il consulente si ritrovava quattro o cinque sintesi quasi
    identiche una dietro l'altra. Ora le passate lavorano in silenzio e qui si
    scrive la risposta, una volta, su quello che hanno prodotto.

    La prosa la scrive il modello; la tracciabilita' no. La sezione "Da dove
    viene" la stampa il runtime dal registro dell'evidenza, e porta solo le
    affermazioni che la risposta usa: ristampare tutto il registro a ogni turno
    seppelliva la risposta sotto pagine gia' lette.
    """

    def write_process_report(state: ProcessState, config: RunnableConfig) -> dict:
        findings = state.get("specialist_findings") or []
        if not findings:
            # Nessuno ha concluso niente: non c'e' una risposta da scrivere, e
            # inventarne una sarebbe peggio del silenzio.
            return {}

        snapshot = _current_snapshot(state)
        view = {**state, "evidence_ledger": snapshot}
        divergences = recorded_divergences(view)
        ledger = turn_evidence_ledger(view, divergences)
        unread = unread_sources(snapshot, ledger)
        brief = HumanMessage(
            content="\n\n".join(
                part
                for part in (
                    f"Processo: {state.get('process_name') or 'senza nome'}",
                    report_posture_line(view),
                    f"Conversazione recente:\n{recent_conversation_digest(view)}",
                    f"Richiesta del consulente:\n{latest_user_text(view)}",
                    message_evidence_block(view),
                    "Fonti del processo:\n" + render_source_evidence(snapshot, include_content=False),
                    "Fonti di cui il registro non ha ancora le affermazioni, con il loro testo:\n"
                    + render_source_evidence({**snapshot, "sources": unread})
                    if unread
                    else "",
                    *_ledger_blocks(ledger, _new_source_names(state)),
                    f"Voci sentite finora: {', '.join(heard_voices(snapshot, ledger)) or 'nessuna'}",
                    f"Divergenze registrate:\n{render_divergences(view, divergences)}",
                    f"Cosa manca ancora: {state.get('missing_information') or []}",
                    f"Conclusioni delle passate di lavoro:\n{_dossier(findings)}",
                )
                if part
            )
        )
        messages: list[BaseMessage] = [
            SystemMessage(
                content="\n\n".join((load_conversation_rules(), PRODUCT_LANGUAGE_CONTRACT, PROCESS_REPORT_PROMPT))
            ),
            brief,
        ]
        # La prima stesura puo' essere riscritta dai controlli qui sotto: al
        # consulente arriva solo quella finale, a fine nodo.
        report_config = unstreamed_config(config)
        response = llm.invoke(messages, config=report_config)

        if answer_is_cut(response):
            degradation_counters.bump("process_report", "answer_cut")
            retried = llm.invoke([*messages, HumanMessage(content=TOO_LONG_CORRECTION)], config=report_config)
            # Mezza risposta vale piu' di nessuna, ma una intera vale di piu'.
            if message_text(retried):
                response = retried
        if not message_text(response):
            response.content = UNFINISHED_ANSWER
            return {"messages": [response]}

        # Il controllo di composizione viveva solo dentro il tool di sintesi,
        # che l'agente puo' non chiamare: la frase multi-fonte tornava a
        # formarsi qui, all'ultimo passaggio, dove nessuno la guardava.
        # Una correzione sola, poi si dice come stanno le cose.
        violations = provenance.audit_answer(message_text(response), ledger)
        if violations:
            corrected = llm.invoke(
                [*messages, response, HumanMessage(content=_attribution_correction(violations))],
                config=report_config,
            )
            # Chi rimanda la sola frase corretta cancellerebbe il resto della
            # risposta: allora si tiene la prima stesura, con la nota.
            whole = len(message_text(corrected)) >= len(message_text(response)) * MIN_CORRECTED_RATIO
            if whole and not answer_is_cut(corrected):
                response = corrected
                violations = provenance.audit_answer(message_text(response), ledger)

        answer = message_text(response)
        parts = [
            answer,
            provenance.render_attribution_notice(violations),
            provenance.render_answer_sources(answer, ledger),
        ]
        response.content = "\n\n".join(part for part in parts if part.strip())
        return {"messages": [response]}

    return write_process_report


def _attribution_correction(violations: list[provenance.AnswerViolation]) -> str:
    """Cosa si chiede al modello quando ha fuso due fonti in una frase.

    Non "riscrivi tutto": si nomina la frase, l'attributo e il suo proprietario.
    La parte condivisa resta corroborata, l'attributo torna a chi lo ha detto.
    """
    lines = [
        "Una o piu' frasi attribuiscono a piu' fonti qualcosa che dice una sola "
        "voce. Correggi quelle frasi e consegna di nuovo la risposta INTERA, dalla prima "
        "all'ultima riga, con tutto il resto com'era:",
        "",
    ]
    lines += [f"- {item.as_dict()['message']}" for item in violations]
    lines += [
        "",
        "La parte che tutte le fonti reggono resta come accordo; cio' che "
        "aggiunge una sola voce si dice a parte, attribuito a lei. Non "
        "aggiungere nulla che non sia nel registro.",
    ]
    return "\n".join(lines)
