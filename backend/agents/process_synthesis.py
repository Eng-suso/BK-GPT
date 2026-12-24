"""Da cio' che le fonti hanno detto a un piano che si puo' disegnare.

Il difetto che questo modulo chiude non era nel Canvas. Con tre interviste agli
atti, lo stato reale del processo era questo:

    fonti: 3   claim: 0   modello semantico: assente   modelable: no

Il piano del processo - la `ProcessUnderstanding` - vive dentro la review BPMN, e
la review esiste solo se qualcuno la prepara. Preparare la review era un passo
dell'agente: il router doveva scegliere `modeling`, il subagente doveva chiamare
`prepare_process_understanding_review` e doveva riempirne bene l'argomento. Tre
condizioni, tutte affidate a un prompt, per un'invariante che invece e' dura:
**se il processo ha evidenza agli atti, il processo ha un piano.**

Quando quel passo non avveniva, il gate del canvas rifiutava per prerequisito
mancante e il turno finiva in chiarimento. Da li' venivano, tutti insieme,
"nessuna intervista disponibile", "nessun attore", il modello start -> end e le
domande da questionario su trigger, attori e prima attivita': non era il Canvas
che perdeva la conoscenza, era la conoscenza che non era mai stata sintetizzata.

Qui la sintesi diventa un passo deterministico del confine, di proprieta' del
Process Agent. Non inventa: usa l'estrattore che la review gia' usava, sul corpus
autoritativo delle fonti, e le domande non ancorate all'evidenza vengono scartate
dallo stesso filtro di sempre. Il Canvas continua a non poter scrivere il piano.

Il piano dichiara su quale set di fonti e' nato (`evidence_source_set_id`). Cosi'
"il piano e' aggiornato rispetto alle interviste?" e' una domanda con risposta:
una quarta intervista cambia il set, il piano risulta indietro e viene
risintetizzato invece di restare a descrivere un processo di tre fonti fa.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from typing import Literal

from pydantic import ValidationError

from backend.agents.plan_consolidation import (
    PlanConsolidation,
    PlanUnifier,
    consolidate_plan,
    unify_within_phases,
    llm_plan_unifier,
)
from backend.agents.plan_structure import (
    PlanStructurer,
    decide_phases,
    decide_roles,
    llm_plan_structurer,
    needs_phases,
    role_of_actor,
)
from backend.agents.process_snapshot import (
    ProcessKnowledgeSnapshot,
    build_process_snapshot,
    plan_ignores_evidence,
)
from backend.agents.verdicts import VerdictMemory
from backend.llm import inherit_operation
from backend.process_understanding import (
    ExtractionFailure,
    ProcessStructure,
    ProcessUnderstanding,
    ProcessUnderstandingExtractionError,
    ProcessUnderstandingResult,
    build_process_understanding,
)
from backend.workspace_services.write_verification import (
    PersistenceVerificationError,
    verify_review_persisted,
)

logger = logging.getLogger(__name__)

SynthesisAction = Literal[
    "reused",
    "synthesized",
    "no_evidence",
    "synthesis_failed",
    "process_not_found",
]


@dataclass(frozen=True)
class PlanSynthesis:
    """L'esito del passo che porta l'evidenza dentro il piano.

    `action` dice cosa e' successo davvero, non cosa si sperava: `reused` quando
    il piano c'era gia' ed era costruito sulle fonti di adesso, `synthesized`
    quando e' stato costruito ora, `no_evidence` quando non c'e' niente da cui
    costruirlo, `synthesis_failed` quando l'estrazione non ha prodotto un piano
    utilizzabile. Le ultime due non sono lo stesso stato e non si raccontano allo
    stesso modo: la prima e' un processo senza interviste, la seconda e' un
    guasto.
    """

    action: SynthesisAction
    snapshot: ProcessKnowledgeSnapshot | None
    reason: str = ""
    blockers: list[str] = field(default_factory=list)
    # Quante chiamate al modello e' costata questa sintesi. Serve a chi misura
    # il percorso critico: un piano riusato ne costa zero, uno ricostruito ne
    # costa una per fonte, una per il consolidamento dei doppioni e una per il
    # giudizio di qualita'.
    llm_calls: int = 0
    # Cosa il consolidamento ha unito, scartato e ordinato. Serve a chi misura:
    # i gruppi scartati sono il numero che dice quanto l'agente propone unioni
    # che non reggono.
    consolidation: dict = field(default_factory=dict)

    @property
    def has_plan(self) -> bool:
        return bool(self.snapshot and self.snapshot.has_semantic_model)

    def as_log_entry(self) -> dict:
        return {
            "action": self.action,
            "reason": self.reason,
            "snapshot_id": self.snapshot.snapshot_id if self.snapshot else None,
            "snapshot_label": self.snapshot.label if self.snapshot else None,
            "has_plan": self.has_plan,
            "llm_calls": self.llm_calls,
            "consolidation": dict(self.consolidation),
        }


def plan_is_built_on(review: dict | None, source_set_id: str) -> bool:
    """Il piano salvato e' costruito sul set di fonti che c'e' adesso?

    Una review preparata prima che la colonna esistesse non dichiara nulla: e'
    `None`, che significa "non si sa", non "costruita su nessuna fonte". Un piano
    di cui non si sa la provenienza, mentre l'evidenza esiste, va risintetizzato:
    l'alternativa e' fidarsi di un piano che potrebbe ignorare un'intervista.
    """
    if not review:
        return False
    recorded = review.get("evidence_source_set_id")
    return bool(recorded) and str(recorded) == str(source_set_id)


# Quanto testo entra nel corpus della review. Piu' largo del budget di un prompt
# di routing e piu' stretto del testo che l'estrazione legge: qui il testo serve
# a giudicare l'ancoraggio delle domande e a far valutare la qualita' del piano,
# e ogni carattere in piu' entra in quei due prompt.
CORPUS_SOURCE_CHAR_LIMIT = 24_000
CORPUS_TOTAL_CHAR_LIMIT = 80_000


def evidence_corpus(ledger_snapshot: dict) -> str:
    """Il materiale su cui il piano viene costruito, voce per voce.

    Le fonti con il loro testo integrale, e sotto il registro dei claim proiettati
    quando c'e'. I due piani restano separati e dichiarati: la proiezione del
    knowledge graph e' asincrona, e quando e' indietro le interviste valgono
    comunque - contarne zero perche' il grafo non ha ancora ingerito e' il modo in
    cui un processo con tre interviste diventava un processo senza evidenza.
    """
    from backend.agents.evidence_brief import render_ledger_lines, render_source_evidence
    from backend.memory import provenance

    sections = [
        "FONTI AGLI ATTI (autoritative: ogni voce resta separata dalle altre)",
        render_source_evidence(
            ledger_snapshot,
            include_content=True,
            # Piu' largo del budget di un prompt di routing: questo testo diventa
            # il `source_text` della review, ed e' il vocabolario contro cui si
            # giudica se una domanda del piano e' ancorata a una lacuna reale.
            # Quando e' tagliato stretto, una domanda legittima su cio' che la
            # fonte diceva a pagina tre viene scartata come "non ancorata".
            # L'estrazione non passa piu' di qui: quella legge le fonti intere,
            # una per volta.
            source_limit=CORPUS_SOURCE_CHAR_LIMIT,
            total_limit=CORPUS_TOTAL_CHAR_LIMIT,
        ),
    ]

    entries = provenance.build_ledger(ledger_snapshot.get("claims") or [])
    if entries:
        sections += [
            "",
            "REGISTRO DEI CLAIM PROIETTATI (attribuzione e grado di sostegno)",
            render_ledger_lines(entries),
        ]
    elif ledger_snapshot.get("claim_status") not in {"ok", "empty"}:
        sections += [
            "",
            "La proiezione dei claim non e' disponibile in questo momento: "
            "usa il testo delle fonti, non concludere che l'evidenza sia assente.",
        ]

    return "\n".join(sections)


# Quanto testo di UNA fonte entra nella sua estrazione. Il limite del confine
# (12k per fonte, 30k in tutto) serve a far stare piu' fonti in un prompt solo:
# qui la fonte e' una, e tagliarla a un quarto significa costruire il piano sul
# primo quarto dell'intervista. Un'ora di trascrizione sta sotto questa soglia.
SOURCE_EXTRACTION_CHAR_LIMIT = 120_000

# Quante estrazioni contemporanee. Sono chiamate di rete: aspettarle in fila
# moltiplica per il numero di fonti il tempo di una ricostruzione, e quel tempo
# e' quello che separa «il piano c'e' gia'» da «il piano si sta ancora facendo».
MAX_PARALLEL_EXTRACTIONS = 4


def _source_notes(source: dict, process_name: str, reviewer_notes: list[str] | None = None) -> str:
    """Il testo di una fonte come lo legge l'estrattore: una voce sola.

    Le fonti restano separate perche' e' la separazione a portare
    l'informazione: cio' che descrive il reparto di Paolo non e' la regola
    generale, e fondere tre trascrizioni in un blocco unico e' il modo piu'
    diretto per farlo diventare tale.
    """
    participants = ", ".join(str(item) for item in source.get("participants") or [])
    full_text = str(source.get("content") or "").strip()
    content = full_text[:SOURCE_EXTRACTION_CHAR_LIMIT]
    header = [
        f"Processo: {process_name}",
        f"Fonte: {source.get('name') or source.get('id') or 'senza nome'}",
        f"Tipo: {source.get('type') or 'fonte'}",
    ]
    if participants:
        header.append(f"Voci in questa fonte: {participants}")
    summary = str(source.get("summary") or "").strip()
    if summary:
        header.append(f"Sintesi dichiarata: {summary}")
    header.append(
        "Estrai solo cio' che questa fonte dice. Cio' che non dice non e' una "
        "lacuna del processo: e' una cosa che questa voce non copre."
    )
    if reviewer_notes:
        # I rilievi del revisore di conformita' sul piano precedente, con le
        # citazioni gia' verificate nel testo di questa fonte. Non sono fatti
        # nuovi: sono punti del testo che l'estrazione precedente non ha portato
        # nel piano, e restano da estrarre solo se la fonte li dice davvero.
        header.append(
            "Verifica di conformita' sul piano precedente: in questa fonte ci sono "
            "passaggi che quel piano non rappresentava o contraddiceva. Rileggili nel "
            "testo e, se la fonte li afferma, estraili:"
        )
        header.extend(f"- {note}" for note in reviewer_notes)
    # Un taglio si dichiara sempre, anche quando e' improbabile: un testo che
    # finisce senza preavviso fa concludere che il processo finisce li'.
    tail = (
        ["", "(testo troncato: la fonte continua oltre questo punto)"]
        if len(content) < len(full_text)
        else []
    )
    return "\n".join([*header, "", content, *tail])


# Quante volte si chiede all'estrattore di correggere i riferimenti rotti di un
# piano parziale. Budget del runtime, non del modello (CODE_QUALITY.md): una
# correzione che non converge al primo giro non converge al terzo, e ogni giro
# costa quanto un'estrazione.
REFERENCE_REPAIR_MAX_ATTEMPTS = 1


def _with_reference_corrections(notes: str, errors: list[str]) -> str:
    """Il testo della fonte, con i riferimenti rotti da correggere in coda.

    Si rilegge la fonte intera e non si ripara il JSON a parte: un riferimento
    rotto e' quasi sempre un elemento che la fonte nomina e l'estrazione non ha
    definito, e per definirlo serve il testo. Se la fonte non lo nomina, il
    riferimento va tolto - la stessa regola di sempre, niente fatti inventati.
    """
    return "\n".join(
        [
            notes,
            "",
            "CORREZIONE RICHIESTA. L'estrazione precedente di questa fonte conteneva "
            "riferimenti a elementi che non definisce. Estrai di nuovo la fonte e, per "
            "ciascun punto qui sotto, definisci l'elemento se la fonte lo nomina, "
            "altrimenti togli il riferimento. Non aggiungere elementi che la fonte non nomina.",
            *(f"- {error}" for error in errors),
        ]
    )


def warm_provider_imports() -> None:
    """Importa il client del modello nel thread che chiama, prima del pool.

    Il client carica i suoi moduli alla prima chiamata. Con quattro estrazioni
    partite insieme, quattro thread importavano gli stessi moduli nello stesso
    istante e Python rompeva il ciclo con un `_DeadlockError` sul lock del
    modulo (`openai.resources.embeddings`, coda di materializzazione,
    2026-09-17): una fonte persa per un difetto di import, raccontata come
    estrazione fallita. Importare qui, una volta, toglie la gara.

    Idempotente e senza rete.
    """
    import importlib

    for module in ("openai", "openai.resources", "langchain_openai"):
        try:
            importlib.import_module(module)
        except ImportError:  # pragma: no cover - dipendenza opzionale assente
            logger.debug("modulo del provider non disponibile: %s", module)


@dataclass(frozen=True)
class CorpusExtraction:
    """Il piano ricavato dalle fonti, e quanto e' costato ricavarlo."""

    process: ProcessUnderstanding | None
    llm_calls: int
    sources_read: int
    failures: list[str] = field(default_factory=list)
    # Cosa e' stato unito, scartato e ordinato dopo il merge. `None` quando non
    # c'era un piano da consolidare.
    consolidation: PlanConsolidation | None = None
    # Quante fonti sono state riusate invece che rilette dal modello. E' il
    # numero di P2, e sta qui accanto a `llm_calls` di proposito: le due cifre
    # insieme dicono quanto e' costata questa sintesi *e* quanto sarebbe
    # costata senza artefatti.
    reused: int = 0
    # P0.6: quante fonti hanno avuto bisogno di una correzione dei riferimenti
    # (una chiamata ciascuna, gia' contata in `llm_calls`), e cosa e' rimasto
    # rotto dopo, per fonte. Vuoto e' il caso buono.
    reference_repairs: int = 0
    unresolved_references: dict[str, list[str]] = field(default_factory=dict)


def extraction_artifact_key(
    notes: str,
    *,
    prompt_version: str,
    model: str,
    reasoning_effort: str,
) -> str:
    """L'identita' di un'estrazione: cosa e' stato letto, e come.

    Nella chiave entra il **testo esatto** che il modello riceve, non quello
    della fonte: dentro ci sono gia' il nome del processo, i presenti, la
    dichiarazione di troncamento e i rilievi del revisore di conformita'. Una
    riparazione guidata dal revisore e' quindi un'estrazione diversa per
    costruzione - cosa che una chiave sulla sola intervista non avrebbe visto, e
    avrebbe riusato il piano parziale che il revisore stava correggendo.

    Ci entrano anche prompt, modello e livello di ragionamento, perche' sono le
    tre cose che cambiano il risultato a parita' di testo. Cambiarne una non
    invalida niente: produce chiavi nuove, e gli artefatti di prima restano
    dove sono, leggibili, senza una migrazione.

    Il tenant chiude la chiave (L8). Ogni lettura filtra gia' per tenant e il
    vincolo del database e' `(tenant, chiave)`: averlo anche qui vuol dire che
    per riusare l'artefatto di un altro cliente non basta dimenticare un filtro,
    bisogna sbagliare due cose.

    Args:
        notes: Il testo come lo legge l'estrattore.
        prompt_version: La versione del prompt, schema compreso.
        model: Il modello che eseguira' il compito.
        reasoning_effort: Quanto ragionamento gli viene chiesto.

    Returns:
        Un'impronta stabile di 32 caratteri.
    """
    from backend.security import get_current_tenant_id

    material = json.dumps(
        {
            "tenant": get_current_tenant_id(),
            "notes": notes,
            "prompt_version": prompt_version,
            "model": model,
            "reasoning_effort": reasoning_effort,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


def _stored_partial_plans(keys: list[str]) -> dict[str, ProcessUnderstanding]:
    """I piani parziali gia' estratti, fra quelli chiesti.

    Una cache che non si raggiunge non e' un guasto dell'estrazione: si rilegge
    la fonte e si paga, che e' esattamente cio' che si faceva prima di avere gli
    artefatti. Alzare qui vorrebbe dire far fallire una sintesi perche' un
    risparmio non era disponibile.

    Un artefatto che non si valida viene ignorato allo stesso modo. Non dovrebbe
    succedere - lo schema di uscita e' dentro la versione del prompt, quindi un
    campo nuovo produce chiavi nuove - ma un artefatto che non si valida non e'
    un artefatto, e rileggere la fonte e' sempre una risposta corretta.
    """
    from backend import workspace_database

    try:
        rows = workspace_database.plan_extractions_by_key(keys)
    except Exception:  # noqa: BLE001 - un risparmio mancato non e' un guasto
        logger.warning("artefatti di estrazione non leggibili", exc_info=True)
        return {}

    plans: dict[str, ProcessUnderstanding] = {}
    for key, row in rows.items():
        try:
            plans[key] = ProcessUnderstanding.model_validate(row.get("plan") or {})
        except Exception:  # noqa: BLE001 - si rilegge la fonte
            logger.warning("artefatto di estrazione non valido: %s", key, exc_info=True)
    return plans


def _remember_partial_plan(
    key: str,
    plan: ProcessUnderstanding,
    *,
    source: dict,
    prompt_version: str,
    model: str,
) -> None:
    """Mette da parte il piano parziale appena pagato.

    Best-effort per la stessa ragione della lettura: l'estrazione e' riuscita e
    il piano e' in mano: perderla perche' il database non accetta la riga
    costerebbe una fonte al piano, cioe' molto piu' di una chiamata.
    """
    from backend import workspace_database
    from backend.workspace_services.source_document import content_digest

    try:
        workspace_database.save_plan_extraction(
            artifact_key=key,
            plan=plan.model_dump(mode="json"),
            source_id=str(source.get("id") or ""),
            source_name=str(source.get("name") or ""),
            input_digest=content_digest(str(source.get("content") or "")),
            prompt_version=prompt_version,
            model=model,
        )
    except Exception:  # noqa: BLE001 - l'estrazione e' comunque riuscita
        logger.warning(
            "artefatto di estrazione non salvato per la fonte %s",
            source.get("id"),
            exc_info=True,
        )


def _distinct_sources(sources: list[dict]) -> list[dict]:
    """Le fonti con un testo, ognuna una volta: la stessa intervista caricata due volte e' una voce sola."""
    distinct: dict[str, dict] = {}
    for source in sources:
        text = " ".join(str(source.get("content") or "").split())
        if text:
            distinct.setdefault(text, source)
    return list(distinct.values())


def extract_plan_from_sources(
    process_name: str,
    sources: list[dict],
    reviewer_notes: dict[str, list[str]] | None = None,
    *,
    unifier: PlanUnifier | None = None,
    structurer: PlanStructurer | None = None,
    decided: ProcessStructure | None = None,
    reuse_artifacts: bool = False,
) -> CorpusExtraction:
    """Una estrazione per fonte, a testo intero, poi un merge e un consolidamento.

    L'estrazione unica leggeva un corpus tagliato a 12k caratteri per fonte e 30k
    in tutto: con tre interviste vere il piano nasceva da circa il primo terzo di
    ognuna, e i passaggi raccontati a meta' colloquio non arrivavano al disegno.
    Nessun prompt puo' recuperare un testo che non ha letto.

    Qui ogni fonte viene letta intera e da sola, e i piani parziali si fondono
    con la stessa regola deterministica che governa gli emendamenti del piano
    (`merge_process_understanding`): niente LLM nel merge, identita' stabile per
    le liste, e cio' che una fonte non ripete non viene cancellato.

    Il merge da solo lasciava due difetti, e il consolidamento li chiude
    (`consolidate_plan`): il percorso principale seguiva l'ordine di lettura
    delle fonti - alfabetico, quindi il processo cominciava da chi aveva il nome
    piu' basso - e lo stesso passaggio raccontato da due voci restava due
    passaggi. L'ordine ora si deduce dai legami del piano; i doppioni li
    riconosce l'agente e li verifica il runtime.

    Due ricostruzioni sulle stesse fonti danno lo stesso piano: l'ordine di
    lettura resta stabile, e decide solo dove nessun legame decide.

    **Una fonte gia' letta non si rilegge.** Il piano parziale e' un artefatto
    (`workspace_plan_extractions`), chiavato su cio' che lo determina: il testo
    esatto, la versione del prompt, il modello, il ragionamento. Una quarta
    intervista costa quindi una estrazione e non quattro, ed e' il caso normale
    - nel lavoro vero le fonti si aggiungono una per volta. Il merge e il
    consolidamento si rifanno comunque: sono deterministici, e il secondo vale
    una chiamata sola sul piano intero.

    Args:
        process_name: Il nome del processo, per l'estrattore.
        sources: Le fonti del registro, con il loro testo.
        reviewer_notes: I rilievi verificati del revisore di conformita', per id
            di fonte, quando l'estrazione ripara un piano gia' verificato. Sono
            dentro il testo che l'estrattore legge, quindi dentro la chiave
            dell'artefatto: una riparazione non riusa il piano parziale che sta
            correggendo.
        unifier: Il giudizio sui doppioni. ``None`` lascia i doppioni come sono,
            e il consolidamento lo dichiara.
        structurer: Il giudizio su ruoli e fasi di un processo grande. ``None``
            lascia quelli gia' decisi.
        decided: I ruoli e le fasi del piano di prima, che restano.
        reuse_artifacts: Se guardare in magazzino prima di estrarre, e depositare
            cio' che si estrae. Il riuso si chiede invece di essere il default
            perche' porta con se' due dipendenze - il database e un'operazione
            aperta, senza la quale la riga del lavoro evitato non si puo'
            scrivere (L2) - e chi verifica il merge non deve ereditarle, ne'
            dipendere da cio' che un'altra esecuzione ha lasciato in magazzino.
            Il percorso del prodotto passa da `synthesize_process_plan`, che lo
            chiede.

    Returns:
        Il piano consolidato (o `None` se nessuna fonte ha prodotto niente), il
        numero di chiamate al modello spese, quante fonti sono state riusate, i
        guasti per fonte e l'esito del consolidamento.

    Side effects:
        Chiama il modello una volta per ogni fonte **non** gia' estratta, in
        parallelo, e una volta sul piano fuso quando `unifier` c'e'. Salva il
        piano parziale di ogni estrazione riuscita, e lascia nel registro dei
        consumi una riga `cache_hit` per ogni chiamata evitata.
    """
    from concurrent.futures import ThreadPoolExecutor

    from backend.agents.process_plan import merge_process_understanding
    from backend.llm import LlmTask, OperationNotOpen, profile_for, record_avoided_call
    from backend.process_understanding import (
        plan_extraction_prompt_version,
        plan_reference_errors,
    )

    readable = _distinct_sources(sources)
    if not readable:
        return CorpusExtraction(process=None, llm_calls=0, sources_read=0)

    # Il testo si compone prima del pool, perche' e' cio' che identifica
    # l'estrazione: la chiave si calcola su quello che il modello ricevera',
    # non su quello che la fonte contiene.
    notes = [
        _source_notes(
            source,
            process_name,
            (reviewer_notes or {}).get(str(source.get("id") or "")),
        )
        for source in readable
    ]
    profile = profile_for(LlmTask.PLAN_EXTRACTION)
    version = plan_extraction_prompt_version()
    keys = [
        extraction_artifact_key(
            item,
            prompt_version=version,
            model=profile.model,
            reasoning_effort=profile.reasoning_effort,
        )
        for item in notes
    ]
    stored = _stored_partial_plans(keys) if reuse_artifacts else {}

    # Le correzioni dei riferimenti rotti: quante chiamate sono costate, e cosa e'
    # rimasto rotto dopo. Scritte dai thread del pool; `append` e l'assegnazione
    # di una chiave sono atomiche, e ogni thread scrive la propria fonte.
    repairs: list[str] = []
    unresolved: dict[str, list[str]] = {}

    def _repair_references(index: int, result: ProcessUnderstandingResult) -> ProcessUnderstandingResult:
        """P0.6: un riferimento rotto si intercetta sul piano parziale, prima del merge.

        Dopo il merge il difetto e' di tutti e di nessuno: un'attivita'
        assegnata a un attore che non esiste non dice piu' da quale intervista
        e' arrivata, e il consulente la trova nella diagnostica del piano intero
        senza sapere cosa rileggere. Qui si sa, e si chiede alla stessa fonte.

        La correzione si **verifica** con lo stesso controllo che l'ha chiesta,
        ed e' tenuta solo se i riferimenti rotti sono diminuiti: a parita', il
        piano di prima resta, perche' una correzione che non corregge ha solo
        cambiato il piano senza motivo. Cio' che resta rotto si dichiara.
        """
        if result.process is None:
            return result
        name = str(readable[index].get("name") or readable[index].get("id") or "fonte")
        errors = plan_reference_errors(result.process)
        best, best_errors = result, errors
        for _ in range(REFERENCE_REPAIR_MAX_ATTEMPTS):
            if not best_errors:
                break
            repairs.append(name)
            try:
                repaired = build_process_understanding(
                    process_name,
                    _with_reference_corrections(notes[index], best_errors),
                    with_quality_report=False,
                )
            except OperationNotOpen:
                raise
            except Exception:  # noqa: BLE001 - la correzione mancata non costa la fonte
                logger.warning(
                    "correzione dei riferimenti non riuscita su %s", readable[index].get("id"), exc_info=True
                )
                break
            if repaired.status != "success" or repaired.process is None:
                break
            remaining = plan_reference_errors(repaired.process)
            if len(remaining) < len(best_errors):
                best, best_errors = repaired, remaining
        if best_errors:
            unresolved[name] = best_errors
            logger.warning(
                "riferimenti rotti nel piano parziale di %s: %s", readable[index].get("id"), "; ".join(best_errors)
            )
        return best

    def _extract(index: int) -> ProcessUnderstandingResult:
        try:
            result = build_process_understanding(
                process_name,
                notes[index],
                # Il giudizio di qualita' si da' sul piano intero, non su ogni
                # pezzo: chiederlo per fonte moltiplicherebbe le chiamate per
                # giudicare frammenti che nessuno usera' da soli.
                with_quality_report=False,
            )
        except OperationNotOpen:
            # Non e' un guasto della fonte: e' un punto d'ingresso che non ha
            # aperto il lavoro (L2). Contarlo come fonte persa lo nasconderebbe
            # dietro un "provider_error" ritentato - lo stesso difetto che
            # teneva spento il revisore di conformita'.
            raise
        except Exception as exc:  # noqa: BLE001
            # Una fonte che esplode e' una fonte persa, non l'estrazione persa.
            # Senza questo, un'eccezione non classificata dentro `pool.map`
            # risalirebbe e porterebbe via anche le fonti gia' estratte.
            return ProcessUnderstandingResult(
                status="failed",
                failure=ExtractionFailure(
                    kind="provider_error",
                    message=f"{type(exc).__name__}: {exc}",
                    retryable=True,
                    attempt=1,
                ),
            )
        if result.status == "success" and result.process is not None:
            result = _repair_references(index, result)
        if reuse_artifacts and result.status == "success" and result.process is not None:
            # Si deposita il piano **corretto**, sotto la chiave della lettura
            # originale: la prossima volta la correzione non si ripaga.
            #
            # Si deposita qui, nel thread che ha appena pagato: un piano parziale
            # messo da parte solo a fine sintesi andrebbe perso ogni volta che
            # una fonte successiva fallisce, cioe' proprio quando la coda
            # riprovera' e lo ripagherebbe.
            _remember_partial_plan(
                keys[index],
                result.process,
                source=readable[index],
                prompt_version=version,
                model=profile.model,
            )
        return result

    results: list[ProcessUnderstandingResult | None] = [
        ProcessUnderstandingResult(status="success", process=stored[key])
        if key in stored
        else None
        for key in keys
    ]
    reused = sum(1 for item in results if item is not None)
    # La riga del lavoro evitato si scrive qui, nel thread che ha l'operazione
    # aperta, e prima di estrarre il resto: se una sintesi fallisse a meta', le
    # chiamate risparmiate sono comunque state risparmiate. Senza queste righe
    # il risparmio sarebbe indistinguibile dall'inattivita'.
    for _ in range(reused):
        record_avoided_call(LlmTask.PLAN_EXTRACTION, prompt_version=version)

    to_extract = [index for index, item in enumerate(results) if item is None]
    if to_extract:
        workers = max(1, min(MAX_PARALLEL_EXTRACTIONS, len(to_extract)))
        if workers > 1:
            warm_provider_imports()
        # Un thread nuovo nasce con i `ContextVar` vuoti: senza questo, le estrazioni
        # - una per intervista, cioe' le chiamate piu' care che facciamo - girerebbero
        # senza operazione e senza tenant. Il gateway le rifiuterebbe, e giustamente:
        # sarebbe spesa non attribuibile. Vedi backend/llm/operation.py.
        extract_in_this_operation = inherit_operation(_extract)
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="plan-extract") as pool:
            # `map` conserva l'ordine dell'input: il merge resta deterministico
            # anche se le chiamate finiscono in ordine diverso.
            for index, extracted in zip(to_extract, pool.map(extract_in_this_operation, to_extract), strict=True):
                results[index] = extracted

    # Un guasto temporaneo del provider - timeout, rate limit - non deve costare
    # un'intervista al piano. Sul caso Esaote l'estrazione di Francesca e' andata
    # in timeout e il piano e' nato su due voci su tre, dichiarato costruito. Un
    # secondo tentativo, in fila per non ripetere la raffica che ha causato il
    # guasto, e poi quello che resta fallito resta fallito.
    retried = 0
    for index, result in enumerate(results):
        if result is None:
            # Ne' letta ne' riusata: un posto che il pool non ha riempito. Non
            # puo' succedere, e se succedesse ritentare alla cieca nasconderebbe
            # il difetto - la fonte risulta persa, che e' la verita'.
            continue
        failure = result.failure
        if result.status == "success" or failure is None or not failure.retryable:
            continue
        retried += 1
        results[index] = _extract(index)

    merged = None
    failures: list[str] = []
    # Cio' che il merge cancella e il consolidamento deve sapere: da quale voce
    # viene ogni elemento, in che ordine ogni voce racconta il suo pezzo, e dove
    # ciascuna dice che il processo comincia e finisce.
    origins: dict[str, list[str]] = {}
    source_paths: dict[str, list[str]] = {}
    partial_boundaries: dict[str, dict] = {}
    for source, result in zip(readable, results, strict=True):
        name = str(source.get("name") or source.get("id") or "fonte senza nome")
        if result is None or result.status != "success" or result.process is None:
            reason = (
                result.failure.message
                if result is not None and result.failure
                else "estrazione non riuscita"
            )
            failures.append(f"{name}: {reason}")
            continue
        partial = result.process
        for kind, entries in (
            ("actor", partial.actors),
            ("event", partial.events),
            ("step", partial.steps),
            ("decision", partial.decisions),
        ):
            for entry in entries:
                voices = origins.setdefault(f"{kind}:{entry.id}", [])
                if name not in voices:
                    voices.append(name)
        told = list(dict.fromkeys(partial.main_success_path or partial.sequence))
        if told:
            source_paths[name] = told
        if partial.boundaries is not None:
            partial_boundaries[name] = partial.boundaries.model_dump(mode="json")
        # `append` e non `replace`: ogni intervista descrive il pezzo di processo
        # che ha visto, e nessuna descrive il percorso intero. Sostituire il
        # percorso a ogni fonte lascerebbe nel piano solo i passaggi dell'ultima
        # voce letta. L'ordine accodato non e' ancora il percorso: lo diventa
        # nel consolidamento, dedotto dai legami.
        merged, _diff = merge_process_understanding(
            merged, partial, ordered_sequences="append"
        )

    consolidation = None
    if merged is not None:
        # Un piano con una fonte persa non verra' salvato: come per i doppioni,
        # il giudizio su ruoli e fasi si darebbe a vuoto.
        judge = structurer if not failures else None
        roles = decide_roles(merged, process_name=process_name, structurer=judge, decided=decided)
        consolidation = consolidate_plan(
            merged,
            process_name=process_name,
            origins=origins,
            source_paths=source_paths,
            partial_boundaries=partial_boundaries,
            source_texts=tuple(str(source.get("content") or "") for source in readable),
            # Un piano con una fonte persa non verra' salvato (vedi
            # `synthesize_process_plan`): giudicarne i doppioni e' una chiamata
            # spesa su un piano che nessuno usera'.
            unifier=unifier if not failures else None,
            skip_note=(
                "unificazione dei doppioni non eseguita: fonti non lette"
                if failures and unifier is not None
                else ""
            ),
            role_of=role_of_actor(roles),
        )
        merged = consolidation.process
        merged.structure = ProcessStructure(roles=roles, detail=decided.detail if decided else "phases")
        merged.structure.phases = decide_phases(
            merged, process_name=process_name, structurer=judge, decided=decided
        )
        if merged.structure.phases and unifier is not None and not failures:
            structure = merged.structure
            consolidation, structure.phases = unify_within_phases(
                consolidation, structure.phases, process_name=process_name, origins=origins,
                source_paths=source_paths, unifier=unifier, role_of=role_of_actor(roles),
            )
            merged = consolidation.process
            merged.structure = structure

    return CorpusExtraction(
        process=merged,
        # Le fonti riusate non si contano: `llm_calls` e' quanto questa sintesi
        # e' costata davvero, e sommarci il lavoro evitato lo renderebbe di
        # nuovo invisibile - al contrario.
        llm_calls=(
            len(to_extract)
            + retried
            + len(repairs)
            + (consolidation.llm_calls if consolidation else 0)
        ),
        sources_read=len(readable),
        failures=failures,
        consolidation=consolidation,
        reused=len(readable) - len(to_extract),
        reference_repairs=len(repairs),
        unresolved_references=dict(unresolved),
    )


def _previous_plan(review: dict | None) -> ProcessUnderstanding | None:
    """Il piano che questa sintesi sostituisce, se c'e' e si legge."""
    stored = (review or {}).get("process_understanding")
    if not stored:
        return None
    try:
        return ProcessUnderstanding.model_validate(stored)
    except ValidationError:
        logger.warning("piano precedente non leggibile: si riparte dalle fonti", exc_info=True)
        return None


def _all_notes(before: dict[str, list[str]], now: dict[str, list[str]]) -> dict[str, list[str]]:
    """I rilievi di ogni fonte, i vecchi prima dei nuovi, ognuno una volta."""
    return {
        source_id: list(dict.fromkeys([*before.get(source_id, []), *now.get(source_id, [])]))
        for source_id in dict.fromkeys([*before, *now])
    }


def structure_existing_plan(process_id: str) -> bool:
    """Da' ruoli e fasi a un piano grande nato prima che DeliR li decidesse.

    Il piano non si ricostruisce: restano i passaggi e le risposte del consulente,
    si aggiunge solo come leggerli.

    Returns:
        Se il piano e' stato riscritto. `False` quando non serve, o quando il
        modello non ha deciso niente: il disegno si divide comunque da solo.
    """
    from backend import workspace_database

    process = workspace_database.get_process(process_id)
    model_id = str((process or {}).get("bpmn_model_id") or "")
    review = workspace_database.get_bpmn_review(model_id, include_approved=True) if model_id else None
    plan = _previous_plan(review)
    if process is None or plan is None or (plan.structure and plan.structure.phases) or not needs_phases(plan):
        return False
    judge = llm_plan_structurer(VerdictMemory())
    if judge is None:
        return False
    roles = decide_roles(plan, process_name=process["name"], structurer=judge, decided=plan.structure)
    plan.structure = ProcessStructure(roles=roles)
    plan.structure.phases = decide_phases(plan, process_name=process["name"], structurer=judge)
    if not plan.structure.phases:
        return False
    workspace_database.revise_bpmn_review(
        model_id, plan.model_dump(mode="json"), change_summary="Processo diviso in fasi e ruoli"
    )
    return True


def synthesize_process_plan(
    process_id: str,
    *,
    reviewer_notes: dict[str, list[str]] | None = None,
) -> PlanSynthesis:
    """Costruisce il piano del processo dall'evidenza agli atti e lo persiste.

    Il piano che ne esce e' preliminare per costruzione: porta con se' le lacune
    che le fonti non chiudono, e quelle diventano domande del piano invece di
    diventare un divieto di disegnarlo. Cio' che le fonti non dicono non entra:
    l'estrattore lavora sul corpus, e il filtro di ancoraggio che governa gia' le
    domande del piano scarta cio' che non cita una lacuna reale.

    Args:
        process_id: Il processo, non affidabile.

    Returns:
        L'esito, con lo snapshot aggiornato quando il piano e' stato scritto.

    Side effects:
        Scrive una nuova versione della review, e la rilegge per verificare che
        contenga davvero un piano prima di dichiarare la sintesi riuscita.
    """
    from backend import workspace_database
    from backend.graphs.process.nodes import evidence_count, load_evidence_ledger

    process = workspace_database.get_process(process_id)
    if process is None:
        return PlanSynthesis(
            action="process_not_found",
            snapshot=None,
            reason=f"Processo non trovato: {process_id}",
        )

    ledger = load_evidence_ledger(process.get("project_id"), process_id)
    if evidence_count(ledger) == 0:
        return PlanSynthesis(
            action="no_evidence",
            snapshot=build_process_snapshot(process_id),
            reason=(
                "Il processo non ha ancora fonti ne' claim agli atti: non c'e' "
                "evidenza da cui costruire un piano."
            ),
            blockers=["Nessuna evidenza registrata per questo processo."],
        )

    corpus = evidence_corpus(ledger)
    previous = workspace_database.get_bpmn_review(
        process["bpmn_model_id"], include_approved=True
    )
    before = _previous_plan(previous)
    # Cio' che il consulente ha gia' fatto integrare resta segnalato a ogni
    # rilettura: portare solo i punti di adesso farebbe sparire quelli di prima,
    # e il disegno oscillerebbe fra due versioni.
    notes = _all_notes(before.integrated_notes if before else {}, reviewer_notes or {})
    verdicts = VerdictMemory()
    # Una estrazione per fonte, a testo intero. Il corpus resta il testo della
    # review - e' il materiale contro cui si giudica se una domanda del piano e'
    # ancorata all'evidenza - ma non e' piu' cio' su cui si estrae: li' le fonti
    # sono tagliate per stare tutte in un prompt solo.
    extraction = extract_plan_from_sources(
        process["name"],
        ledger.get("sources") or [],
        reviewer_notes=notes,
        unifier=llm_plan_unifier(verdicts),
        structurer=llm_plan_structurer(verdicts),
        decided=before.structure if before else None,
        # Il percorso del prodotto: qui l'operazione e' aperta e il magazzino
        # e' quello del tenant, quindi una fonte che non e' cambiata dalla
        # sintesi precedente non si rilegge.
        reuse_artifacts=True,
    )
    llm_calls = extraction.llm_calls - verdicts.avoided
    understanding = extraction.process
    consolidation = (
        extraction.consolidation.as_log_entry() if extraction.consolidation else {}
    )
    if extraction.consolidation is not None:
        logger.info(
            "consolidamento del piano %s: %s", process_id, json.dumps(consolidation, ensure_ascii=False)
        )

    if understanding is None and extraction.sources_read:
        # Le fonti c'erano e nessuna estrazione ha prodotto un piano: e' un
        # guasto - rate limit, provider giu' - e ritentare qui su un corpus
        # tagliato spenderebbe un'altra chiamata per fallire di nuovo. La coda
        # di materializzazione riprova piu' tardi, con il suo backoff.
        reason = "; ".join(extraction.failures) or "Estrazione del piano non riuscita."
        logger.warning("sintesi piano fallita per il processo %s: %s", process_id, reason)
        return PlanSynthesis(
            action="synthesis_failed",
            snapshot=build_process_snapshot(process_id),
            reason=reason,
            blockers=list(extraction.failures) or [reason],
            llm_calls=llm_calls,
        )

    if understanding is None:
        # Nessuna fonte con un testo leggibile: restano nomi, sintesi e claim
        # proiettati, e su quelli si estrae una volta sola. E' il caso di un
        # processo le cui interviste non hanno trascrizione, non un guasto.
        result = build_process_understanding(process["name"], corpus)
        llm_calls += 2  # estrazione + quality report dell'estrattore
        if result.status != "success" or result.process is None:
            failure = result.failure
            reason = failure.message if failure else "Estrazione del piano non riuscita."
            logger.warning("sintesi piano fallita per il processo %s: %s", process_id, reason)
            return PlanSynthesis(
                action="synthesis_failed",
                snapshot=build_process_snapshot(process_id),
                reason=reason,
                blockers=[reason],
                llm_calls=llm_calls,
            )
        understanding = result.process
    elif extraction.failures:
        # Una fonte con un testo che non si e' riusciti a leggere, anche dopo un
        # secondo tentativo. Un piano costruito senza di lei e dichiarato
        # "costruito sulle fonti" e' un piano che non coincide con le fonti: il
        # disegno che ne esce contraddice un'intervista che il consulente ha
        # fatto. Si chiude come guasto, e la coda riprova con il suo backoff.
        reason = "Fonti non lette: " + "; ".join(extraction.failures)
        logger.warning("estrazione parziale per il processo %s: %s", process_id, reason)
        return PlanSynthesis(
            action="synthesis_failed",
            snapshot=build_process_snapshot(process_id),
            reason=reason,
            blockers=list(extraction.failures),
            llm_calls=llm_calls,
        )

    understanding.integrated_notes = notes
    result = ProcessUnderstandingResult(status="success", process=understanding)

    # La regola del confine vale anche per la sintesi: un piano senza attori,
    # partecipanti ne' attivita' su un processo che ha fonti agli atti non e'
    # prudenza, e' evidenza che non e' arrivata fino al piano. Salvarlo lo
    # renderebbe lo stato ufficiale del processo, e tutto cio' che viene dopo
    # leggerebbe quel vuoto invece delle interviste.
    ignored = plan_ignores_evidence(result.process, evidence_count(ledger))
    if ignored:
        logger.warning("sintesi piano vuota per il processo %s: %s", process_id, ignored)
        return PlanSynthesis(
            action="synthesis_failed",
            snapshot=build_process_snapshot(process_id),
            reason=ignored,
            blockers=[ignored],
            llm_calls=llm_calls,
        )

    previous_version = int((previous or {}).get("version") or 0)

    try:
        workspace_database.prepare_bpmn_review(
            bpmn_model_id=process["bpmn_model_id"],
            process_description=corpus,
            process_understanding=understanding.model_dump(mode="json"),
            evidence_source_set_id=str(ledger.get("source_set_id") or ""),
        )
        # Write -> persistence -> read-after-write. Un piano che il database non
        # ha non e' un piano, e dichiararlo scritto e' esattamente il difetto che
        # faceva dire "review aggiornata" davanti a una review a zero attori.
        verify_review_persisted(
            process["bpmn_model_id"],
            expect_plan_content=True,
            minimum_version=previous_version + 1,
        )
    except (ProcessUnderstandingExtractionError, PersistenceVerificationError, ValueError) as exc:
        logger.warning(
            "piano non persistito per il processo %s: %s", process_id, exc, exc_info=True
        )
        return PlanSynthesis(
            action="synthesis_failed",
            snapshot=build_process_snapshot(process_id),
            reason=str(exc),
            blockers=[str(exc)],
            llm_calls=llm_calls,
        )

    # Il giudizio di qualita' lo da' `prepare_bpmn_review` sul piano intero, una
    # volta sola: e' la chiamata che l'estrazione per fonte non fa piu' su ogni
    # pezzo.
    llm_calls += 1
    snapshot = build_process_snapshot(process_id)
    return PlanSynthesis(
        action="synthesized",
        snapshot=snapshot,
        reason=(
            f"Piano costruito su {len(ledger.get('sources') or [])} fonti "
            f"(set {ledger.get('source_set_id')})."
            # Le fonti riusate si dicono: e' la differenza fra "ha ricostruito
            # tutto" e "ha letto l'intervista nuova", e sono due fatti diversi
            # per chi guarda una sintesi che e' durata poco.
            + (
                f" {extraction.reused} gia' estratte, rilette dall'artefatto."
                if extraction.reused
                else ""
            )
        ),
        llm_calls=llm_calls,
        consolidation=consolidation,
    )


def ensure_process_plan(process_id: str, *, force: bool = False) -> PlanSynthesis:
    """Il processo ha un piano costruito sull'evidenza che ha adesso.

    E' il passo che il confine Process -> Canvas attraversa prima di ogni run di
    modellazione. Deterministico su *quando* sintetizzare: il piano si rifa' solo
    se non c'e', o se e' nato su un set di fonti diverso da quello corrente.
    Rifarlo a ogni giro cancellerebbe le risposte che il consulente ha gia' dato,
    che sono conoscenza e non ipotesi.

    Args:
        process_id: Il processo.
        force: Risintetizza anche se il piano risulta allineato. Serve quando il
            consulente chiede esplicitamente di ricostruire dalle fonti.

    Returns:
        L'esito, con lo snapshot che il Canvas dovra' leggere.
    """
    from backend import workspace_database
    from backend.graphs.process.nodes import evidence_count, load_evidence_ledger

    process = workspace_database.get_process(process_id)
    if process is None:
        return PlanSynthesis(
            action="process_not_found",
            snapshot=None,
            reason=f"Processo non trovato: {process_id}",
        )

    ledger = load_evidence_ledger(process.get("project_id"), process_id)
    review = workspace_database.get_bpmn_review(
        process["bpmn_model_id"], include_approved=True
    )
    snapshot = build_process_snapshot(process_id)

    if evidence_count(ledger) == 0:
        # Senza evidenza non si sintetizza, ma un piano scritto a mano resta
        # valido: e' conoscenza del consulente, non un residuo da cancellare.
        return PlanSynthesis(
            action="reused" if (snapshot and snapshot.has_semantic_model) else "no_evidence",
            snapshot=snapshot,
            reason="Nessuna evidenza agli atti per questo processo.",
            blockers=[]
            if (snapshot and snapshot.has_semantic_model)
            else ["Nessuna evidenza registrata per questo processo."],
        )

    source_set_id = str(ledger.get("source_set_id") or "")
    if (
        snapshot is not None
        and snapshot.has_semantic_model
        and plan_is_built_on(review, source_set_id)
        and not force
    ):
        return PlanSynthesis(
            action="reused",
            snapshot=snapshot,
            reason=f"Il piano {snapshot.label} e' gia' costruito sul set di fonti corrente.",
        )

    if ledger.get("source_status") in {"error", "stale"} and snapshot and snapshot.has_semantic_model:
        # Il registro non e' stato riletto in questo turno: risintetizzare su un
        # set che potrebbe essere parziale farebbe sparire dal piano cio' che non
        # si e' riusciti a leggere. Meglio il piano di prima, dichiarato.
        return PlanSynthesis(
            action="reused",
            snapshot=snapshot,
            reason=(
                "Il set di fonti non e' leggibile in questo turno: tengo il piano "
                f"{snapshot.label} invece di ricostruirlo su un'evidenza parziale."
            ),
        )

    return synthesize_process_plan(process_id)


def repair_plan_from_audit(process_id: str, report) -> PlanSynthesis:
    """Ricostruisce il piano portando nell'estrazione i rilievi del revisore.

    E' il ritorno del loop di verifica: il revisore ha trovato in una fonte
    passaggi che il piano non rappresenta, o che contraddice, e ne ha portato le
    parole esatte - gia' ritrovate nel testo dal runtime. Si rilegge ogni fonte
    intera con quei punti segnalati, e il piano che ne esce prende il posto del
    precedente come nuova versione.

    Non e' prompt tuning e non e' un secondo tentativo alla cieca: l'input nuovo
    e' un fatto verificato sul testo, e la riparazione avviene al massimo il
    numero di volte che chi chiama concede.

    Args:
        process_id: Il processo.
        report: Il `ConformanceReport` con i rilievi da chiudere.

    Returns:
        L'esito della sintesi; `synthesized` quando il piano nuovo e' scritto.
    """
    from backend.agents.conformance_audit import reviewer_notes_by_source

    notes = reviewer_notes_by_source(report)
    if not notes:
        return PlanSynthesis(
            action="reused",
            snapshot=build_process_snapshot(process_id),
            reason="Nessun rilievo sulle fonti da riportare nel piano.",
        )
    return synthesize_process_plan(process_id, reviewer_notes=notes)
