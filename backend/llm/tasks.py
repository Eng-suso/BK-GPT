"""Il registro dei compiti: chi chiama dichiara *cosa* sta facendo, non *come*.

Prima di questo registro ogni modulo costruiva il suo client e scegliva i suoi
parametri. Il risultato: dieci punti di chiamata, `reasoning_effort="medium"` per
sette compiti diversi - un default, non una scelta - e nessun posto in cui
guardare per sapere quanto costa un'estrazione rispetto a un rerank.

Qui il compito e' un nome, e il profilo e' un dato. Cambiare il modello di un
compito e' cambiare una riga di questa tabella, e la si cambia sui numeri:
il costo dal registro dei consumi, la qualita' dal golden set.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache

from backend.llm.providers import Provider, provider_of
from backend.private_logs import Plain
from backend.settings import settings

logger = logging.getLogger(__name__)


class LlmTask(StrEnum):
    """I compiti per cui DeliR chiama un modello.

    Il valore e' la stringa che finisce nel registro dei consumi, quindi non si
    rinomina a cuor leggero: spezzerebbe la continuita' delle serie storiche.
    """

    PLAN_EXTRACTION = "plan_extraction"
    SOURCE_CLAIMS = "source_claims"
    SOURCE_RECONCILE = "source_reconcile"
    SOURCE_TIDY = "source_tidy"
    PLAN_QUALITY = "plan_quality"
    PLAN_UNIFICATION = "plan_unification"
    PLAN_STRUCTURE = "plan_structure"
    PLAN_BRANCHINGS = "plan_branchings"
    CONFORMANCE_AUDIT = "conformance_audit"
    ENTITY_RESOLUTION = "entity_resolution"
    RETRIEVAL_RERANK = "retrieval_rerank"
    PLAYBOOK_EXTRACTION = "playbook_extraction"
    PLAYBOOK_GENERALIZATION = "playbook_generalization"
    CHAT_TURN = "chat_turn"
    CONTEXT_ROUTING = "context_routing"
    EMBEDDING = "embedding"
    TRANSCRIPTION = "transcription"
    EVAL_JUDGE = "eval_judge"
    CLAIM_MATCHING = "claim_matching"
    SIMULATION_PARAMETERS = "simulation_parameters"
    FINANCIAL_IMPACT = "financial_impact"
    SIMULATION_WHAT_IF = "simulation_what_if"
    SIMULATION_NARRATIVE = "simulation_narrative"
    COMPLIANCE_RULE = "compliance_rule"
    SOURCE_CONCEPTS = "source_concepts"
    PROJECT_TRACKING = "project_tracking"
    MEMORY_EXTRACTION = "memory_extraction"
    MEMORY_EMBEDDING = "memory_embedding"
    THREAD_SUMMARY = "thread_summary"
    LIVE_TRANSCRIPTION = "live_transcription"


@dataclass(frozen=True, slots=True)
class TaskProfile:
    """Come si esegue un compito.

    Attributes:
        task: Il compito.
        reasoning_effort: Quanto ragionamento pagare. `"none"` dove l'output e'
            uno schema strict e lo schema fa il lavoro; piu' alto dove la
            difficolta' e' nel giudizio e non nella forma.
        max_output_tokens: Tetto sull'uscita, o `None` per il default del client.
        retry: Se il gateway puo' ritentare questo compito. Un compito lungo con
            una coda dietro non si ritenta qui: si lascia fallire e la coda lo
            riprende con il suo backoff.
        deferrable: Se il lavoro puo' aspettare. Serve a decidere, piu' avanti,
            cosa puo' passare da Batch/Flex - e Batch non e' per la chat ne' per
            un'intervista che il consulente sta aspettando.
        scales_with_input: Se il timeout deve seguire la lunghezza dell'input.
            Vero per le estrazioni; falso per un rerank, che legge poco.
        model_name: Il modello, quando il compito **non** puo' usare quello di
            conversazione ed e' fisso. Serve all'embedding, che ha un modello
            suo e una dimensione vincolata dallo schema del database (INV-4).
        model_setting: Il nome del campo dei settings che porta il modello,
            quando e' configurabile. Serve alla trascrizione, che ha un modello
            suo scelto da chi installa: senza questo campo il profilo
            dichiarerebbe il modello di chat, e il registro scriverebbe il nome
            di un modello che non ha mai girato.
    """

    task: LlmTask
    reasoning_effort: str = "low"
    max_output_tokens: int | None = None
    retry: bool = False
    deferrable: bool = False
    scales_with_input: bool = True
    model_name: str | None = None
    model_setting: str | None = None

    @property
    def model(self) -> str:
        """Il modello del compito.

        Di default e' quello di conversazione, dai settings; un compito puo'
        averne un altro in `LLM_TASK_MODELS_JSON`, scelto con gli eval in mano.
        La chat (`chat_turn`, con l'instradamento e il riassunto che la seguono)
        passa da `chat_model()`, che vale anche per il runtime.

        Restano fissi l'embedding, il cui modello decide la dimensione dei
        vettori gia' scritti (un contratto, non un parametro), e l'audio, che ha
        i suoi modelli configurabili.
        """
        if self.task is LlmTask.CHAT_TURN or self.task in CHAT_FOLLOWER_TASKS:
            chosen = chat_model()
        else:
            chosen = task_models().get(self.task)
        if chosen:
            return chosen
        if self.model_setting:
            return str(getattr(settings, self.model_setting, "") or settings.openai_model)
        return self.model_name or settings.openai_model

    @property
    def max_retries(self) -> int:
        """Quanti tentativi concede l'SDK a questo compito.

        La regola e' quella di P0, applicata per compito: si ritenta dove non c'e'
        nessun altro che ritenta. Un compito con una coda dietro fallisce e la
        coda lo riprende con il suo backoff; un turno di chat non ha niente
        dietro, e un rate limit transitorio diventerebbe un errore in faccia al
        consulente.
        """
        return settings.agent_max_retries if self.retry else settings.model_max_retries

    @property
    def output_cap(self) -> int:
        """Il tetto sull'uscita, o quello del client quando il profilo non lo dice."""
        return self.max_output_tokens or settings.model_max_tokens

    @property
    def provider(self) -> Provider:
        """Il fornitore del modello del compito, cioe' quale client lo esegue."""
        return provider_of(self.model)


# Profili di partenza. Le note dicono *perche'* un valore e' quello: senza la
# ragione, il prossimo che passa lo cambia a intuito.
_PROFILES: dict[LlmTask, TaskProfile] = {
    # L'estrazione e' il compito dove si concentrano i difetti di qualita', e un
    # risultato che non passa i controlli costa due chiamate invece di una. Qui
    # il ragionamento si paga volentieri.
    LlmTask.PLAN_EXTRACTION: TaskProfile(
        LlmTask.PLAN_EXTRACTION, reasoning_effort="medium", scales_with_input=True
    ),
    # Le affermazioni di un file caricato, ognuna legata alla porzione da cui
    # viene. Stesso giudizio dell'estrazione del piano, quindi stesso profilo
    # (decisione del 2 ottobre). Parte solo dopo un gesto del consulente -
    # conferma, o invio in chat - e nessuno la aspetta davanti allo schermo.
    LlmTask.SOURCE_CLAIMS: TaskProfile(
        LlmTask.SOURCE_CLAIMS, reasoning_effort="medium", scales_with_input=True, deferrable=True
    ),
    # Il confronto fra le affermazioni di due file: stesso fatto, o divergenza?
    # E' giudizio, come l'estrazione; le regole di `classify_divergence` possono
    # solo indebolire il verdetto, quindi un errore del modello costa al piu' un
    # conflitto da guardare, non un conflitto nascosto. Nessuno lo aspetta.
    LlmTask.SOURCE_RECONCILE: TaskProfile(
        LlmTask.SOURCE_RECONCILE, reasoning_effort="medium", scales_with_input=True, deferrable=True
    ),
    # Un foglio rimesso in tabella: si copia e si ordina, e il codice ricontrolla ogni
    # valore sulle celle. La risposta riporta il testo, quindi il tetto sta sopra quello
    # del client; dietro c'e' una coda.
    LlmTask.SOURCE_TIDY: TaskProfile(
        LlmTask.SOURCE_TIDY, reasoning_effort="low", max_output_tokens=16_000, scales_with_input=True, deferrable=True
    ),
    LlmTask.PLAN_QUALITY: TaskProfile(
        LlmTask.PLAN_QUALITY, reasoning_effort="low", scales_with_input=True
    ),
    LlmTask.PLAN_UNIFICATION: TaskProfile(
        LlmTask.PLAN_UNIFICATION, reasoning_effort="medium", scales_with_input=True
    ),
    # Ruoli e fasi di un processo grande: si legge tutto il piano e si decide come
    # raccontarlo. E' giudizio, e si paga solo sopra una certa dimensione.
    LlmTask.PLAN_STRUCTURE: TaskProfile(
        LlmTask.PLAN_STRUCTURE, reasoning_effort="medium", scales_with_input=True
    ),
    # Come si dividono le strade dopo un passaggio: si rileggono le fonti, e si
    # chiede bene quello che non dicono. Solo quando il piano ha di questi punti.
    LlmTask.PLAN_BRANCHINGS: TaskProfile(
        LlmTask.PLAN_BRANCHINGS, reasoning_effort="medium", scales_with_input=True
    ),
    # Il revisore decide se un piano regge contro le fonti: e' giudizio, non
    # forma. Non ha una versione economica (L7: si fa intera o si rimanda).
    LlmTask.CONFORMANCE_AUDIT: TaskProfile(
        LlmTask.CONFORMANCE_AUDIT, reasoning_effort="medium", scales_with_input=True
    ),
    # Questi due arrivano al modello solo sui casi che il codice non ha chiuso, e
    # rispondono dentro uno schema strict: lo schema fa il lavoro.
    LlmTask.ENTITY_RESOLUTION: TaskProfile(
        LlmTask.ENTITY_RESOLUTION, reasoning_effort="none", scales_with_input=False
    ),
    LlmTask.RETRIEVAL_RERANK: TaskProfile(
        LlmTask.RETRIEVAL_RERANK, reasoning_effort="none", scales_with_input=False
    ),
    # Arricchimento della memoria: nessuno lo sta aspettando davanti a uno
    # schermo, quindi e' il primo candidato per il lavoro differito.
    LlmTask.PLAYBOOK_EXTRACTION: TaskProfile(
        LlmTask.PLAYBOOK_EXTRACTION, reasoning_effort="low", deferrable=True
    ),
    LlmTask.PLAYBOOK_GENERALIZATION: TaskProfile(
        LlmTask.PLAYBOOK_GENERALIZATION, reasoning_effort="low", deferrable=True
    ),
    # La chat ritenta perche' dietro non c'e' nessuna coda: il guasto arriva al
    # consulente a meta' conversazione. `reasoning_effort="none"` e' cio' che
    # `agent.py` passa gia' oggi.
    LlmTask.CHAT_TURN: TaskProfile(
        LlmTask.CHAT_TURN,
        reasoning_effort="none",
        # Il ragionamento (acceso dal 2026-12-10) consuma lo stesso tetto della
        # risposta: con i 4.096 del client la risposta arrivava troncata, o non
        # arrivava. E' un tetto, non un consumo.
        max_output_tokens=16_000,
        retry=True,
        scales_with_input=False,
    ),
    LlmTask.CONTEXT_ROUTING: TaskProfile(
        LlmTask.CONTEXT_ROUTING,
        reasoning_effort="none",
        # Dal 2026-12-10 (H1.4) l'instradamento sono i router degli scope, che
        # scrivono una decisione strutturata con skill e postura: fino a ~1.200
        # token per turno sul banco. 512 bastava al vecchio classificatore.
        max_output_tokens=2048,
        retry=True,
        scales_with_input=False,
    ),
    # L'embedding non sceglie: il modello e la dimensione sono il contratto v1 del
    # knowledge graph (INV-4), e cambiarli invalida i vettori gia' scritti. Il
    # valore e' lo stesso di `backend.memory.embeddings.EMBED_MODEL`, ed e' scritto
    # qui a mano per non far dipendere il registro dei compiti dalla memoria: un
    # test tiene i due allineati.
    LlmTask.EMBEDDING: TaskProfile(
        LlmTask.EMBEDDING,
        reasoning_effort="none",
        scales_with_input=False,
        model_name="text-embedding-3-small",
    ),
    # Come la chat: c'e' un upload in corso, e rifarlo costa piu' del retry. Il
    # modello non e' quello di conversazione e lo sceglie chi installa, quindi
    # il profilo lo legge dai settings invece di dichiararlo.
    LlmTask.TRANSCRIPTION: TaskProfile(
        LlmTask.TRANSCRIPTION,
        reasoning_effort="none",
        retry=True,
        scales_with_input=False,
        model_setting="openai_transcription_model",
    ),
    # Il giudice degli eval L2: legge un pezzo di lavoro dell'agente e risponde
    # dentro uno schema. Non gira mai in produzione, ma passa dal gateway come
    # ogni chiamata, cosi' i suoi consumi stanno nel registro sotto
    # l'operazione EVAL. Ritenta: gira sul modello dei test, spesso un free
    # tier, dove un 429 transitorio e' la norma e dietro non c'e' una coda.
    LlmTask.EVAL_JUDGE: TaskProfile(
        LlmTask.EVAL_JUDGE, reasoning_effort="low", retry=True, scales_with_input=True
    ),
    # Il ripiego dell'abbinamento affermazione -> attivita' (gate G5): arriva al
    # modello solo per le attivita' che il confronto lessicale lascia senza
    # proposte, e risponde con id gia' mostrati dentro uno schema strict. Lo
    # schema fa il lavoro; il consulente conferma ogni proposta. Il pannello
    # aspetta la risposta: niente retry, un guasto ricade sul solo lessicale.
    LlmTask.CLAIM_MATCHING: TaskProfile(
        LlmTask.CLAIM_MATCHING, reasoning_effort="none", max_output_tokens=1024, scales_with_input=False
    ),
    # I valori della simulazione citati nelle interviste: il modello indica
    # affermazione, elemento e numero dentro uno schema strict; numero, unita',
    # id e conversioni li verifica il codice. Distinguere lavoro, attesa e
    # scadenza chiede un minimo di ragionamento. Il pannello aspetta: niente
    # retry, un guasto ricade sulle durate riconosciute dai nomi.
    LlmTask.SIMULATION_PARAMETERS: TaskProfile(
        LlmTask.SIMULATION_PARAMETERS, reasoning_effort="low", max_output_tokens=8192, scales_with_input=True
    ),
    # CORE-M10: le inefficienze raccontate nelle fonti, con lo stesso patto dei
    # parametri: il modello indica affermazione e numero, il codice verifica e
    # converte. Il pannello aspetta: niente retry, un guasto si dice.
    LlmTask.FINANCIAL_IMPACT: TaskProfile(
        LlmTask.FINANCIAL_IMPACT, reasoning_effort="low", max_output_tokens=8192, scales_with_input=True
    ),
    # SIM-23 (gate G4): una frase del consulente tradotta in modifiche tipizzate
    # dello scenario. Il modello sceglie fra id gia' mostrati dentro uno schema
    # strict; i limiti dei valori e l'applicazione alla bozza sono codice, e il
    # consulente vede l'anteprima prima di ogni run. Il consulente aspetta
    # davanti al pannello: niente retry, un guasto si dice e si riprova a mano.
    LlmTask.SIMULATION_WHAT_IF: TaskProfile(
        LlmTask.SIMULATION_WHAT_IF, reasoning_effort="none", max_output_tokens=1024, scales_with_input=False
    ),
    # SIM-24b (gate G4): la lettura gia' calcolata di un'alternativa, riscritta in
    # poche frasi per il cliente. Il modello non scrive cifre: cita i KPI con
    # segnaposti che il codice sostituisce con i valori dei run, e un testo con
    # un numero suo si rifiuta. E' redazione, non giudizio: niente ragionamento.
    LlmTask.SIMULATION_NARRATIVE: TaskProfile(
        LlmTask.SIMULATION_NARRATIVE, reasoning_effort="none", max_output_tokens=600, scales_with_input=False
    ),
    # Una regola di compliance scritta a parole, tradotta in una delle forme che il
    # codice sa controllare. Come il what-if: id gia' mostrati, schema strict, e il
    # consulente rilegge e conferma prima di salvare. Il controllo dei casi e' codice.
    LlmTask.COMPLIANCE_RULE: TaskProfile(
        LlmTask.COMPLIANCE_RULE, reasoning_effort="low", max_output_tokens=2048, scales_with_input=False
    ),
    # Gli oggetti, i legami e le regole che le affermazioni gia' estratte contengono.
    # Un fatto senza la sua frase, o con un nome che la frase non dice, lo scarta il codice.
    LlmTask.SOURCE_CONCEPTS: TaskProfile(
        LlmTask.SOURCE_CONCEPTS, reasoning_effort="medium", scales_with_input=True
    ),
    # La lettura di fine turno che aggiorna fase, stato, avanzamento e prossimo
    # passo dell'incarico. Decidere se uno scambio cambia davvero qualcosa e'
    # giudizio, ma breve: il tetto basta per le voci corte che la scheda accetta.
    LlmTask.PROJECT_TRACKING: TaskProfile(
        LlmTask.PROJECT_TRACKING, reasoning_effort="low", max_output_tokens=3072, scales_with_input=False
    ),
    # Le chiamate che Mem0 fa da se' (`backend/llm/mem0_meter.py`). Il gateway non
    # le esegue - la libreria ha i suoi client - ma il profilo serve lo stesso:
    # dice quale modello scrivere nel registro quando la risposta non lo porta.
    # Sono lavoro di memoria, che puo' aspettare.
    LlmTask.MEMORY_EXTRACTION: TaskProfile(
        LlmTask.MEMORY_EXTRACTION,
        reasoning_effort="none",
        deferrable=True,
        scales_with_input=False,
        model_setting="mem0_llm_model",
    ),
    LlmTask.MEMORY_EMBEDDING: TaskProfile(
        LlmTask.MEMORY_EMBEDDING,
        reasoning_effort="none",
        deferrable=True,
        scales_with_input=False,
        model_setting="mem0_embedder_model",
    ),
    # Il riassunto del thread gira con il client della chat, ma non e' la
    # risposta: e' manutenzione del contesto. Prima finiva dentro `chat_turn`, e
    # "quanto costa riassumere" non aveva risposta. Stesso profilo della chat.
    LlmTask.THREAD_SUMMARY: TaskProfile(
        LlmTask.THREAD_SUMMARY, reasoning_effort="none", retry=True, scales_with_input=False
    ),
    # La registrazione dal vivo: un WebSocket diretto con OpenAI Realtime, non
    # una chiamata del gateway. Il profilo dice quale modello scrivere nella
    # riga che la sessione lascia nel registro, con i suoi secondi di audio.
    LlmTask.LIVE_TRANSCRIPTION: TaskProfile(
        LlmTask.LIVE_TRANSCRIPTION,
        reasoning_effort="none",
        scales_with_input=False,
        model_setting="openai_live_transcription_model",
    ),
}


#: I compiti che non passano dal client della chat: l'embedding (il modello e'
#: il contratto dei vettori gia' scritti, INV-4) e l'audio (modelli suoi).
NON_CHAT_TASKS = frozenset({LlmTask.EMBEDDING, LlmTask.TRANSCRIPTION, LlmTask.LIVE_TRANSCRIPTION})
#: I compiti che esegue Mem0 con i suoi client (`backend/llm/mem0_meter.py`).
MEM0_TASKS = frozenset({LlmTask.MEMORY_EXTRACTION, LlmTask.MEMORY_EMBEDDING})
#: I compiti che girano con il modello della chat, quello di `chat_model()`: il
#: runtime costruisce i tre client con lo stesso modello (`agent.normalize_model_name`).
CHAT_FOLLOWER_TASKS = frozenset({LlmTask.CONTEXT_ROUTING, LlmTask.THREAD_SUMMARY})
#: I compiti il cui modello non si sceglie in `LLM_TASK_MODELS_JSON`.
FIXED_MODEL_TASKS = NON_CHAT_TASKS | MEM0_TASKS | CHAT_FOLLOWER_TASKS


def chat_model() -> str | None:
    """Il modello scelto per la chat in `LLM_TASK_MODELS_JSON`, se e' permesso.

    Un nome fuori da `CHAT_MODELS` non vale: sostituirebbe ogni richiesta di
    chat con un modello che il fornitore non conosce. L'avvio lo dice
    (`egress.assert_egress_is_defensible`).
    """
    from backend.settings import CHAT_MODELS

    chosen = task_models().get(LlmTask.CHAT_TURN)
    return chosen if chosen in CHAT_MODELS else None


def task_models() -> dict[LlmTask, str]:
    """I modelli scelti per compito in `LLM_TASK_MODELS_JSON`."""
    return _parse_task_models((settings.llm_task_models_json or "").strip())


@lru_cache(maxsize=4)
def _parse_task_models(raw: str) -> dict[LlmTask, str]:
    """Come il listino: una voce sbagliata si dice forte e si salta.

    Un compito sconosciuto o fisso non ferma il prodotto: quel compito resta sul
    modello di conversazione, che costa e funziona come prima.
    """
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        logger.error("LLM_TASK_MODELS_JSON non e' JSON valido: ogni compito resta sul modello di conversazione")
        return {}
    if not isinstance(parsed, dict):
        logger.error("LLM_TASK_MODELS_JSON deve essere un oggetto {compito: modello}")
        return {}
    chosen: dict[LlmTask, str] = {}
    for name, model in parsed.items():
        try:
            task = LlmTask(str(name).strip())
        except ValueError:
            logger.error("LLM_TASK_MODELS_JSON: compito sconosciuto %r", Plain(name))
            continue
        if task in FIXED_MODEL_TASKS:
            logger.error("LLM_TASK_MODELS_JSON: il modello di %s non si sceglie qui", Plain(task.value))
            continue
        if not isinstance(model, str) or not model.strip():
            logger.error("LLM_TASK_MODELS_JSON: il modello di %s deve essere un nome", Plain(task.value))
            continue
        chosen[task] = model.strip()
    return chosen


def profile_for(task: LlmTask) -> TaskProfile:
    """Il profilo di un compito.

    Raises:
        KeyError: Se un compito e' dichiarato nell'enum ma non ha un profilo. E'
            un errore di programmazione, non una configurazione mancante: un
            default silenzioso qui rimetterebbe in piedi il `medium` per tutto.
    """
    return _PROFILES[task]


def all_profiles() -> dict[LlmTask, TaskProfile]:
    """Tutti i profili, per i test di completezza e per esporli in diagnostica."""
    return dict(_PROFILES)
