"""Dal piano fuso per fonte a un piano solo: stessi passaggi uniti, ordine dedotto.

Il piano nasce da un'estrazione per fonte: ogni intervista viene letta intera e
da sola, poi i piani parziali si fondono. Sul processo reale di acquisto
materiali indiretti (piano V2, tre interviste) il percorso principale usciva
cosi':

    1. Fattura ricevuta da Amministrazione      <- il processo "inizia" dalla fattura
    9. Esigenza operativa e richiesta del reparto
   15. Inviare la richiesta ad Acquisti
   30. Inviare richiesta ad Acquisti            <- stesso passaggio, altra voce
   34. Selezionare il fornitore                 <- doppione di "Definire il fornitore"

37 passaggi dove il processo ne ha una quindicina. Due cause distinte, e due
rimedi distinti:

**Ordine.** I percorsi parziali si accodavano nell'ordine di lettura delle fonti,
che e' alfabetico per nome: la prima intervista in elenco decideva dove comincia
il processo. Qui l'ordine si deduce dai legami che il piano gia' dichiara - archi,
esiti delle decisioni, l'ordine in cui ogni voce racconta il suo pezzo - con un
ordinamento topologico. E' aritmetica, e resta del runtime: nessun modello.

**Doppioni.** Lo stesso passaggio raccontato da due voci arriva con id ed
etichette diversi, e il merge deduplica per id. Riconoscere che "Emettere
l'ordine" e "Creare l'ordine nel gestionale" sono lo stesso passaggio e' un
giudizio, e va all'LLM in forma tipizzata - una chiamata sul piano fuso, e su un
processo grande una per fase (`unify_within_phases`).
Le prove restano del runtime: un gruppo senza parole in comune, con attori
incompatibili, o fatto di passaggi che una voce racconta in sequenza si scarta e
si conta; nessun id sparisce senza traccia; i riferimenti si riscrivono
sull'elemento sopravvissuto e si rileggono; l'elemento unificato porta le
citazioni di tutte le voci. Se la riscrittura non si verifica, il piano resta
quello di prima: un doppione visibile si corregge, un passaggio perso no.
"""

from __future__ import annotations

from itertools import pairwise
import heapq
import json
import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field

from backend.agents.plan_coherence import (
    _folded,
    close_loose_pieces,
    closing_step,
    closing_steps,
    decisions_follow_their_step,
    decisions_told_twice,
    describe_whole_process,
    ends_have_no_way_out,
    merge_told_twice,
    one_company,
    other_triggers_are_paths,
    own_messages_are_steps,
    steps_before_one_decision,
    voices_go_on,
    waits_are_not_branches,
)
from backend.agents.plan_provenance import content_stems
from backend.agents.process_plan import merge_actions
from backend.process_understanding import (
    ProcessPhase,
    ProcessUnderstanding,
    UnifiedElement,
    process_understanding_diagnostics,
)

if TYPE_CHECKING:
    from backend.agents.verdicts import VerdictMemory

logger = logging.getLogger(__name__)

ElementKind = Literal["actor", "step", "event", "decision"]
UnifierStatus = Literal["done", "skipped", "failed"]
StartBasis = Literal["agent", "reach", "none"]

# In quale lista del piano vive ogni tipo di elemento. L'ordine conta: gli attori
# si unificano per primi, perche' la compatibilita' fra due passaggi si giudica
# sugli attori gia' unificati - "acquisti" e "ufficio_acquisti" sono lo stesso
# responsabile, e due passaggi che li citano non sono incompatibili.
_KIND_FIELD: dict[str, str] = {
    "actor": "actors",
    "event": "events",
    "step": "steps",
    "decision": "decisions",
}
_NODE_KINDS = ("event", "step", "decision")

# L'id del rilievo con cui il piano dichiara il limite dell'ordine. Stabile, cosi'
# una ricostruzione lo sostituisce invece di accumularne uno per volta.
ORDER_FINDING_ID = "ordine_percorso_da_confermare"
# Quanti passaggi il rilievo nomina: oltre, il consulente legge un elenco e non
# una lacuna.
ORDER_FINDING_LABELS = 6
# Quanto di ogni citazione arriva al modello: gli serve a riconoscere il
# passaggio, non a rileggere l'intervista.
EVIDENCE_PREVIEW_CHARS = 160


# --- il contratto dell'agente --------------------------------------------


class SameElementGroup(BaseModel):
    """Elementi del piano che sono lo stesso elemento del processo."""

    kind: ElementKind = Field(description="Il tipo comune a tutti gli elementi del gruppo.")
    element_ids: list[str] = Field(
        description="Gli id degli elementi che sono la stessa cosa: almeno due, tutti dello stesso tipo."
    )
    reason: str = Field(description="Perche' sono lo stesso elemento, in una frase, in italiano.")
    same_outcomes: list[list[str]] = Field(
        default_factory=list,
        description=(
            "Solo per le decisioni: gli esiti che le voci chiamano in modo diverso ma sono lo stesso esito, "
            "come [\"Approvata\", \"Richiesta approvata\"]. Le etichette copiate da esiti."
        ),
    )


class VoiceHandoff(BaseModel):
    """Il punto in cui il racconto di una voce riprende quello di un'altra."""

    from_id: str = Field(description="L'id del passaggio, raccontato da una voce, dopo cui il lavoro passa di mano.")
    to_id: str = Field(
        description=(
            "L'id del punto in cui un'altra voce riprende il lavoro: di norma uno dei candidati_inizio, "
            "oppure il passaggio a cui quella voce salta senza vedere cio' che c'e' in mezzo."
        )
    )
    reason: str = Field(description="Perche' il lavoro passa da li', in una frase, in italiano.")


class PlanUnificationVerdict(BaseModel):
    """I doppioni trovati nel piano fuso, dove le voci si passano il lavoro, e dove comincia il processo."""

    groups: list[SameElementGroup] = Field(default_factory=list)
    handoffs: list[VoiceHandoff] = Field(default_factory=list)
    process_start_id: str | None = Field(
        default=None,
        description=(
            "Fra i candidati_inizio, l'id dell'elemento da cui parte l'intero processo. "
            "null se le fonti non lo dicono."
        ),
    )


@dataclass(frozen=True)
class UnificationRequest:
    """Il piano fuso come lo legge l'agente: elementi, voci e percorsi per voce."""

    process_name: str
    elements: list[dict[str, Any]]
    start_candidates: list[dict[str, Any]]
    source_paths: dict[str, list[str]] = field(default_factory=dict)


PlanUnifier = Callable[[UnificationRequest], PlanUnificationVerdict]


POSITION_REASON = "Le voci li raccontano nello stesso punto del processo, con gli stessi esiti."


UNIFIER_PROMPT = """
Sei il consolidatore del piano di processo di DeliR. Il piano e' stato estratto
intervista per intervista e poi fuso: ogni voce ha dato i suoi id e le sue
etichette, quindi lo stesso passaggio raccontato da due voci compare due volte.

1. groups: raggruppa gli elementi che sono LO STESSO elemento del processo
   raccontato da voci diverse - la stessa attivita' svolta dallo stesso ruolo
   nello stesso punto del processo, lo stesso attore chiamato in due modi, la
   stessa decisione, lo stesso evento. Solo elementi dello stesso tipo.
   NON raggruppare:
   - passaggi consecutivi (chi invia e chi riceve sono due passaggi);
   - passaggi simili svolti da ruoli diversi;
   - un passaggio e la sua variante d'urgenza o d'eccezione;
   - passaggi che la stessa voce racconta come distinti.
   Due voci raccontano spesso lo stesso passaggio con parole e dettaglio diversi:
   chi lo fa lo descrive nel dettaglio, chi lo vede passare lo nomina appena, e il
   ruolo puo' essere detto in modo generico ("il reparto") o specifico ("la
   manutenzione"). Se e' lo stesso momento del processo, e' lo stesso passaggio.
   Quando due voci non concordano davvero su chi lo fa o su quando avviene, non
   raggruppare: il disaccordo va mostrato, non nascosto.
   Per due decisioni uguali indica in same_outcomes gli esiti che coincidono
   anche se detti con parole diverse ("Respinta", "Richiesta rifiutata").
   Una persona e il ruolo o l'ufficio con cui le fonti la presentano ("Francesca
   Neri (Ufficio Acquisti)", "Laura Conti, Responsabile Ufficio Tecnico") sono
   lo stesso attore: raggruppali, anche se li nomina una voce sola. Il processo
   si disegna per responsabilita', e la persona e' chi la ricopre oggi.
2. handoffs: ogni voce racconta il suo pezzo e di solito comincia quando il
   lavoro le arriva ("ricevo la segnalazione assegnata", "Laura mi porta le
   offerte"). Per ogni candidato_inizio che e' il punto in cui una voce entra in
   scena, indica in from_id il passaggio di un'ALTRA voce dopo cui il lavoro le
   arriva ("assegno la segnalazione al tecnico"), e in to_id quel candidato. Solo
   quando le fonti dicono che il lavoro passa da li'; altrimenti niente.
   from_id puo' essere la fine di una voce ("ordine inviato") se un'altra
   racconta cosa succede dopo ("arriva la fattura"): la fine di una voce non e'
   la fine del processo. Una fine negativa ("richiesta respinta") resta una fine.
   Se una voce salta dei passaggi che un'altra racconta ("approvata, poi arriva
   la merce" mentre gli acquisti in mezzo emettono l'ordine), indica in from_id
   l'ultimo dei passaggi saltati e in to_id quello a cui la voce salta.
3. process_start_id: fra i candidati_inizio, l'elemento da cui parte l'intero
   processo - il fabbisogno o l'evento che lo innesca - e non il punto in cui una
   singola voce entra in scena. null se le fonti non lo dicono.

Ogni gruppo viene verificato: etichette senza parole in comune (per due attori
basta una citazione che li nomini insieme, come "Laura Conti (Facility
Manager)"), attori incompatibili, elementi collegati fra loro o raccontati dalla stessa voce vengono
scartati. Liste vuote sono una risposta corretta.
""".strip()


def llm_plan_unifier(memory: VerdictMemory) -> PlanUnifier | None:
    """Il consolidatore basato sul modello, se il modello e' configurato.

    Args:
        memory: I verdetti gia' dati: sullo stesso piano fuso il giudizio e' lo stesso.

    Returns:
        Il consolidatore, o ``None`` quando manca la chiave: chi chiama deve
        poter dire "unificazione non eseguita" invece di scambiarla per
        "nessun doppione".
    """
    from backend.settings import settings

    if not settings.openai_api_key:
        return None

    from langchain_core.messages import HumanMessage, SystemMessage

    from backend.llm import LlmTask
    from backend.llm import run as llm_run
    from backend.llm.prompts import prompt_version, schema_part

    versione = prompt_version(
        LlmTask.PLAN_UNIFICATION.value, UNIFIER_PROMPT, schema_part(PlanUnificationVerdict)
    )

    def _unify(request: UnificationRequest) -> PlanUnificationVerdict:
        question = {
            "processo": request.process_name,
            "elementi": request.elements,
            "candidati_inizio": request.start_candidates,
            "percorso_raccontato_da_ogni_voce": request.source_paths,
        }

        def ask() -> PlanUnificationVerdict:
            domanda = json.dumps(question, ensure_ascii=False)
            raw = llm_run(
                task=LlmTask.PLAN_UNIFICATION,
                messages=[
                    SystemMessage(content=UNIFIER_PROMPT),
                    HumanMessage(content=domanda),
                ],
                output=PlanUnificationVerdict,
                # L'unificazione vede tutti gli elementi di tutte le voci: e' la
                # chiamata con l'input piu' grande dopo l'estrazione.
                input_characters=len(domanda),
                prompt_version=versione,
            )
            return (
                raw
                if isinstance(raw, PlanUnificationVerdict)
                else PlanUnificationVerdict.model_validate(raw)
            )

        return memory.recall(
            task=LlmTask.PLAN_UNIFICATION, about="passaggi raccontati da piu' voci", question=question,
            prompt_version=versione, schema=PlanUnificationVerdict, ask=ask,
        )

    return _unify


# --- esito ---------------------------------------------------------------


@dataclass(frozen=True)
class DiscardedGroup:
    """Un gruppo proposto che il runtime non ha potuto accettare, e perche'."""

    kind: str
    element_ids: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class PlanConsolidation:
    """Il piano consolidato e cio' che e' successo per arrivarci."""

    process: ProcessUnderstanding
    unified: list[UnifiedElement] = field(default_factory=list)
    discarded: list[DiscardedGroup] = field(default_factory=list)
    unifier_status: UnifierStatus = "skipped"
    unifier_note: str = ""
    llm_calls: int = 0
    start_id: str | None = None
    start_basis: StartBasis = "none"
    # I punti in cui una voce riprende il lavoro di un'altra, come legati.
    handoffs: list[dict[str, str]] = field(default_factory=list)
    # I passaggi del percorso che nessun legame collega all'inizio: stanno in
    # coda, e il piano lo dichiara.
    unordered: list[str] = field(default_factory=list)

    def as_log_entry(self) -> dict[str, Any]:
        return {
            "unifier_status": self.unifier_status,
            "unifier_note": self.unifier_note,
            "unified": [item.model_dump(mode="json") for item in self.unified],
            "discarded_groups": len(self.discarded),
            "discarded": [
                {"kind": item.kind, "element_ids": list(item.element_ids), "reason": item.reason}
                for item in self.discarded
            ],
            "start_id": self.start_id,
            "start_basis": self.start_basis,
            "handoffs": list(self.handoffs),
            "unordered": list(self.unordered),
            "llm_calls": self.llm_calls,
        }


# --- riferimenti -----------------------------------------------------------


def _dedupe(items: Iterable[Any]) -> list[Any]:
    seen: list[Any] = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen


def _remap(value: Any, alias: dict[str, str]) -> Any:
    return alias.get(value, value) if isinstance(value, str) else value


def _remap_list(values: Any, alias: dict[str, str]) -> list:
    return _dedupe(_remap(item, alias) for item in values or [])


def rewrite_references(
    data: dict[str, Any],
    node_alias: dict[str, str],
    actor_alias: dict[str, str],
) -> dict[str, Any]:
    """Riscrive sull'elemento sopravvissuto ogni riferimento a un id assorbito.

    L'elenco dei campi e' esplicito perche' ogni campo ha il suo spazio di nomi:
    un id di attore e un id di passaggio possono coincidere, e una sostituzione
    cieca su tutto il piano ne riscriverebbe uno con l'alias dell'altro. Cio' che
    l'elenco dimentica lo trova la verifica che segue (`_leftover_references`).
    """
    out = json.loads(json.dumps(data))
    n, a = node_alias, actor_alias

    for key in ("sequence", "main_success_path"):
        out[key] = _remap_list(out.get(key), n)

    edges: list[dict] = []
    seen_edges: dict[tuple, dict] = {}
    for edge in out.get("flow_edges") or []:
        original = (edge.get("source_id"), edge.get("target_id"))
        edge["source_id"] = _remap(edge.get("source_id"), n)
        edge["target_id"] = _remap(edge.get("target_id"), n)
        # Un arco fra due voci dello stesso passaggio diventa un anello su se'
        # stesso: non e' un flusso del processo, e' la traccia del doppione.
        if edge["source_id"] == edge["target_id"] and original[0] != original[1]:
            continue
        signature = (edge["source_id"], edge["target_id"], (edge.get("condition") or "").strip().casefold())
        if signature in seen_edges:
            kept = seen_edges[signature]
            kept["source_evidence"] = _dedupe([*(kept.get("source_evidence") or []), *(edge.get("source_evidence") or [])])
            continue
        seen_edges[signature] = edge
        edges.append(edge)
    out["flow_edges"] = edges

    relations: dict[tuple, dict] = {}
    for relation in out.get("relations") or []:
        relation["source_id"] = _remap(relation.get("source_id"), n)
        relation["target_id"] = _remap(relation.get("target_id"), n)
        if relation["source_id"] == relation["target_id"]:
            continue
        said = (relation["source_id"], relation["target_id"], relation.get("kind"), (relation.get("condition") or "").strip().casefold())
        kept = relations.setdefault(said, relation)
        kept["source_evidence"] = _dedupe([*(kept.get("source_evidence") or []), *(relation.get("source_evidence") or [])])
    if relations or out.get("relations"):
        out["relations"] = list(relations.values())
    for step in out.get("steps") or []:
        if step.get("compensates_step_id"):
            undone = _remap(step["compensates_step_id"], n)
            # Unito al passaggio che annulla, e' un passaggio solo: nessuno annulla se stesso.
            step["compensates_step_id"] = undone if undone != _remap(step.get("id"), n) else None

    # Passaggi, eventi e decisioni dicono chi li fa: tutti si riscrivono.
    for key in ("steps", "events", "decisions"):
        for item in out.get(key) or []:
            if "actor_ids" in item:
                item["actor_ids"] = _remap_list(item.get("actor_ids"), a)
    for decision in out.get("decisions") or []:
        for outcome in decision.get("outcome_details") or []:
            outcome["target_ref"] = _remap(outcome.get("target_ref"), n)
            outcome["rejoins_at"] = _remap(outcome.get("rejoins_at"), n)
    for exception in out.get("exceptions") or []:
        exception["attached_to_step_id"] = _remap(exception.get("attached_to_step_id"), n)
    for key in ("alternative_paths", "out_of_scope_alternatives"):
        for path in out.get(key) or []:
            path["sequence"] = _remap_list(path.get("sequence"), n)
            path["rejoins_at"] = _remap(path.get("rejoins_at"), n)
            path["ends_at"] = _remap(path.get("ends_at"), n)
    for loop in out.get("loops") or []:
        loop["repeated_steps"] = _remap_list(loop.get("repeated_steps"), n)
    for control in out.get("controls") or []:
        control["pass_target_ref"] = _remap(control.get("pass_target_ref"), n)
        control["fail_target_ref"] = _remap(control.get("fail_target_ref"), n)
        control["subject_ids"] = _remap_list(control.get("subject_ids"), n)
        control["control_owner_actor_id"] = _remap(control.get("control_owner_actor_id"), a)
    for rule in out.get("structured_business_rules") or []:
        # Una regola si applica a passaggi o ad attori ("vale per Laura"): ogni id
        # si riscrive nel suo spazio di nomi, mai due volte.
        rule["applies_to_ids"] = _dedupe(
            a[item] if item in a else n.get(item, item) for item in rule.get("applies_to_ids") or []
        )
    for item in out.get("input_outputs") or []:
        item["step"] = _remap(item.get("step"), n)
    for handoff in out.get("handoffs") or []:
        handoff["from_actor_id"] = _remap(handoff.get("from_actor_id"), a)
        handoff["to_actor_id"] = _remap(handoff.get("to_actor_id"), a)
    for participant in out.get("participants") or []:
        participant["actor_id"] = _remap(participant.get("actor_id"), a)
    for item in out.get("document_requirements") or []:
        for key in ("provided_by_actor_id", "received_by_actor_id", "validation_owner_actor_id"):
            item[key] = _remap(item.get(key), a)
    for hint in out.get("bpmn_modeling_hints") or []:
        hint["element"] = _remap(_remap(hint.get("element"), n), a)
    boundaries = out.get("boundaries")
    if isinstance(boundaries, dict):
        for key in ("start_event", "success_end"):
            boundaries[key] = _remap(boundaries.get(key), n)
        for key in ("failure_ends", "terminating_ends"):
            boundaries[key] = _remap_list(boundaries.get(key), n)
    relationships: dict[str, dict] = {}
    for item in out.get("actor_relationships") or []:
        item["actor_id"] = _remap(item.get("actor_id"), a)
        item["organization_id"] = _remap(item.get("organization_id"), a)
        relationships.setdefault(item["actor_id"], item)
    if out.get("actor_relationships"):
        out["actor_relationships"] = list(relationships.values())
    topology = out.get("bpmn_topology")
    if isinstance(topology, dict):
        for pool in topology.get("pools") or []:
            pool["actor_ids"] = _remap_list(pool.get("actor_ids"), a)
        for lane in topology.get("lanes") or []:
            lane["actor_ids"] = _remap_list(lane.get("actor_ids"), a)
        for flow in topology.get("message_flows") or []:
            flow["from_actor_id"] = _remap(flow.get("from_actor_id"), a)
            flow["to_actor_id"] = _remap(flow.get("to_actor_id"), a)
            flow["source_ref"] = _remap(flow.get("source_ref"), n)
            flow["target_ref"] = _remap(flow.get("target_ref"), n)
    return out


def _leftover_references(data: dict[str, Any], absorbed: set[str]) -> list[str]:
    """Dove il piano nomina ancora un id che non esiste piu'.

    Scansione cieca di tutto il piano, al contrario della riscrittura: e' la
    rilettura dopo la scrittura. Un campo nuovo nello schema che la riscrittura
    non conosce lascerebbe un riferimento rotto, e qui lo si vede prima che il
    piano venga salvato.
    """
    found: list[str] = []

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                # Input e output di un passaggio sono nomi di documenti in testo
                # libero, non riferimenti: "registro_segnalazioni" lo e' anche
                # quando un attore con quell'id viene assorbito.
                if key in {"unified_elements", "id", "inputs", "outputs", "input", "output", "source_evidence"}:
                    continue
                walk(item, f"{path}.{key}")
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]")
        elif isinstance(value, str) and value in absorbed:
            found.append(f"{path}={value}")

    walk(data, "piano")
    for kind_field in _KIND_FIELD.values():
        for entry in data.get(kind_field) or []:
            if entry.get("id") in absorbed:
                found.append(f"{kind_field}.id={entry['id']}")
    return found


# --- unificazione ----------------------------------------------------------


def _richer_label(labels: list[str]) -> str:
    """Fra i nomi dello stesso passaggio, quello che dice di piu'.

    "Presentare richiesta di approvazione" e "Raccogliere offerte e presentarle
    alla Direzione" sono lo stesso lavoro (l'unificatore e la verifica lo hanno
    gia' stabilito), ma solo il secondo dice che le offerte si raccolgono. Vince
    il nome con piu' parole di contenuto; a parita' quello del sopravvissuto (il
    primo), poi il primo in ordine alfabetico: il risultato non dipende
    dall'ordine in cui arrivano le voci.
    """
    survivor = labels[0]
    return max(labels, key=lambda label: (len(content_stems(label)), label == survivor, [-ord(c) for c in label]))


def _fuse(survivor: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    """L'elemento sopravvissuto con cio' che l'altra voce aggiunge.

    Id ed etichetta restano del sopravvissuto; le liste si uniscono, cosi' le
    citazioni di tutte le voci restano attaccate al passaggio - e' cio' che fa
    risultare piu' sostenuto un passaggio confermato da due interviste.
    """
    fused = dict(survivor)
    for key, value in other.items():
        if key in {"id", "label"}:
            continue
        current = fused.get(key)
        if isinstance(value, list) and isinstance(current, list):
            if key == "outcome_details":
                # Lo stesso esito che le voci fanno proseguire altrove resta, con la
                # sua destinazione: quale delle due vale lo decide `merge_told_twice`.
                told = {(_folded(item.get("label")), item.get("target_ref")) for item in current}
                labels = {label for label, _target in told}
                fused[key] = [
                    *current,
                    *(
                        item
                        for item in value
                        if _folded(item.get("label")) not in labels
                        or (item.get("target_ref") and (_folded(item.get("label")), item["target_ref"]) not in told)
                    ),
                ]
            elif key == "actions":
                fused[key] = merge_actions(current, value)
            else:
                fused[key] = _dedupe([*current, *value])
        elif current in (None, "", []) and value not in (None, "", []):
            fused[key] = value
    return fused


def _named_together(entries: list[dict[str, Any]], source_texts: Iterable[str] = ()) -> bool:
    """Ogni coppia di attori e' detta la stessa da una citazione: "Laura Conti (Facility Manager)".

    Una persona e il suo ruolo non condividono parole, ma la fonte li lega da
    se', mettendo l'uno accanto all'altro come apposizione: fra parentesi, dopo
    una virgola o un trattino. Due etichette che compaiono solo nella stessa
    frase ("Laura passa la richiesta ad Acquisti") sono due attori che lavorano
    insieme, non lo stesso attore.
    """
    labels = [str(entry.get("label") or "").strip().casefold() for entry in entries]
    if not all(labels):
        return False
    # Oltre alle citazioni degli attori si legge la fonte: "Sara Fontana (Buyer,
    # Ufficio Acquisti)" sta nell'intestazione, che nessun estrattore cita.
    texts = [str(text).casefold() for text in source_texts]
    quotes = [
        [str(text).casefold() for text in entry.get("source_evidence") or []] + texts
        for entry in entries
    ]

    def appositive(first: str, second: str, quote: str) -> bool:
        # Fino a tre parole fra il separatore e l'etichetta: "Francesca Neri
        # (Ufficio Acquisti)", "Laura Conti, Responsabile Ufficio Tecnico".
        pattern = rf"{re.escape(first)}\s*[(,\-\u2013\u2014]\s*(?:\w+\s+){{0,3}}{re.escape(second)}"
        return re.search(pattern, quote) is not None

    return all(
        any(
            appositive(labels[i], labels[j], quote) or appositive(labels[j], labels[i], quote)
            for quote in [*quotes[i], *quotes[j]]
        )
        for i in range(len(entries))
        for j in range(i + 1, len(entries))
    )


def _labels_share_words(labels: list[str]) -> bool:
    """Ogni coppia di etichette ha almeno una parola di contenuto in comune."""
    stems = [content_stems(label) for label in labels]
    return all(
        stems[i] & stems[j]
        for i in range(len(stems))
        for j in range(i + 1, len(stems))
    )


def _linked_pairs(data: dict[str, Any], source_paths: dict[str, list[str]]) -> set[frozenset]:
    """Le coppie di elementi che il piano o una voce mettono uno dopo l'altro."""
    pairs: set[frozenset] = set()
    for edge in data.get("flow_edges") or []:
        pairs.add(frozenset((edge.get("source_id"), edge.get("target_id"))))
    for path in source_paths.values():
        for before, after in pairwise(path):
            pairs.add(frozenset((before, after)))
    return pairs


def _validate_group(
    group: SameElementGroup,
    *,
    data: dict[str, Any],
    claimed: set[str],
    actor_alias: dict[str, str],
    linked: set[frozenset],
    origins: dict[str, list[str]],
    role_of: dict[str, str],
    source_texts: tuple[str, ...] = (),
    from_structure: bool = False,
) -> tuple[list[str] | None, str]:
    """Il gruppo regge? Ritorna i membri che sono davvero lo stesso elemento, o il motivo del rifiuto.

    Un gruppo di sei con un id scritto male o un estraneo non perde gli altri
    cinque: si tiene la parte piu' grande in cui ogni coppia regge. Sulle dieci
    interviste del ciclo passivo un id sbagliato lasciava nel disegno cinque
    volte "Inserire la richiesta di acquisto".
    """
    kind_field = _KIND_FIELD[group.kind]
    entries = data.get(kind_field) or []
    ids = _dedupe(item for item in group.element_ids if item)
    if len(ids) < 2:
        return None, "meno di due elementi"
    by_id = {entry.get("id"): entry for entry in entries}
    missing = [item for item in ids if item not in by_id]
    taken = [item for item in ids if item in claimed]
    usable = [item for item in ids if item in by_id and item not in claimed]
    if len(usable) < 2:
        if missing:
            return None, f"elementi non presenti fra i {kind_field}: {', '.join(missing)}"
        return None, f"elementi gia' unificati in un altro gruppo: {', '.join(taken)}"
    # Il sopravvissuto e' il primo per id, non il primo letto: una regola che
    # dipendesse dall'ordine delle fonti darebbe un piano diverso a ogni fonte
    # rinominata. Fra una persona e il suo ruolo sopravvive il ruolo: una corsia
    # BPMN e' una responsabilita', e "Francesca Neri" non lo e'.
    candidates = sorted(usable, key=lambda item: (by_id[item].get("kind") == "person", item))

    def performers(item: str) -> set[str]:
        return {role_of.get(actor, actor_alias.get(actor, actor)) for actor in by_id[item].get("actor_ids") or []}

    def objection(left: str, right: str) -> str:
        """Perche' i due non sono lo stesso elemento; vuoto quando possono esserlo."""
        pair = [by_id[left], by_id[right]]
        # Una voce che dice "Paolo Marchetti (Capo Manutenzione)" sta dicendo lei
        # stessa che sono lo stesso attore: non servono parole in comune.
        appositive = group.kind == "actor" and _named_together(pair, source_texts)
        if not appositive and not from_structure and not _labels_share_words([str(item.get("label") or "") for item in pair]):
            return "etichette senza parole in comune"
        if frozenset((left, right)) in linked:
            return f"{left} e {right} sono collegati uno dopo l'altro: una sequenza, non un doppione"
        if group.kind == "actor":
            # La natura di un attore la sceglie ogni estrazione per conto suo: la
            # stessa "Acquisti" e' un ruolo per una voce e un ufficio per l'altra.
            # Un sistema invece non e' mai la persona che lo usa.
            kinds = {item.get("kind") for item in pair}
            if "system" in kinds and len(kinds) > 1:
                return "un sistema e un attore umano: " + ", ".join(sorted(str(kind) for kind in kinds))
        if group.kind == "step":
            first, second = performers(left), performers(right)
            if first and second and not first & second:
                return "attori incompatibili"
        return ""

    members: list[str] = []
    for seed in candidates:
        together = [seed]
        for item in candidates:
            if item != seed and not any(objection(other, item) for other in together):
                together.append(item)
        if len(together) > len(members):
            members = [item for item in candidates if item in together]
    if len(members) < 2:
        return None, objection(candidates[0], candidates[1])

    appositive = group.kind == "actor" and _named_together([by_id[item] for item in members], source_texts)
    voices = [origins.get(f"{group.kind}:{item}", []) for item in members]
    if not appositive and all(voices) and len({voice for sources in voices for voice in sources}) < 2:
        return None, "tutti gli elementi vengono dalla stessa voce"
    return members, ""


def _elements_for_request(
    data: dict[str, Any], origins: dict[str, list[str]]
) -> list[dict[str, Any]]:
    actor_labels = {entry.get("id"): entry.get("label") for entry in data.get("actors") or []}
    elements: list[dict[str, Any]] = []
    for kind, kind_field in _KIND_FIELD.items():
        for entry in data.get(kind_field) or []:
            item: dict[str, Any] = {
                "tipo": kind,
                "id": entry.get("id"),
                "etichetta": entry.get("label"),
                "voci": origins.get(f"{kind}:{entry.get('id')}", []),
            }
            if kind == "actor":
                item["natura"] = entry.get("kind")
            if entry.get("description"):
                item["descrizione"] = entry["description"]
            if entry.get("question"):
                item["domanda"] = entry["question"]
            if entry.get("type"):
                item["natura"] = entry["type"]
            if entry.get("outcome_details") or entry.get("outcomes"):
                item["esiti"] = [outcome["label"] for outcome in entry.get("outcome_details") or []] or entry["outcomes"]
            if entry.get("actor_ids"):
                item["attori"] = [actor_labels.get(actor, actor) for actor in entry["actor_ids"]]
            evidence = [str(text)[:EVIDENCE_PREVIEW_CHARS] for text in (entry.get("source_evidence") or [])[:2]]
            if evidence:
                item["citazioni"] = evidence
            elements.append(item)
    return elements


def _apply_groups(
    data: dict[str, Any],
    accepted: list[tuple[str, list[str], str]],
) -> tuple[dict[str, Any], dict[str, str], dict[str, str], list[UnifiedElement]]:
    node_alias: dict[str, str] = {}
    actor_alias: dict[str, str] = {}
    unified: list[UnifiedElement] = []
    out = json.loads(json.dumps(data))
    for kind, members, reason in accepted:
        kind_field = _KIND_FIELD[kind]
        by_id = {entry.get("id"): entry for entry in out.get(kind_field) or []}
        survivor_id, absorbed = members[0], members[1:]
        fused = by_id[survivor_id]
        for other in absorbed:
            fused = _fuse(fused, by_id[other])
        labels = [str(by_id[member].get("label") or "") for member in members]
        if kind == "step":
            fused["label"] = _richer_label(labels)
        out[kind_field] = [
            fused if entry.get("id") == survivor_id else entry
            for entry in out.get(kind_field) or []
            if entry.get("id") not in absorbed
        ]
        alias = actor_alias if kind == "actor" else node_alias
        for other in absorbed:
            alias[other] = survivor_id
        unified.append(
            UnifiedElement(
                id=survivor_id,
                kind=kind,
                absorbed_ids=list(absorbed),
                # Ogni nome che il passaggio non porta piu', anche quello del
                # sopravvissuto quando ha vinto un nome assorbito.
                absorbed_labels=[label for label in labels if label != fused.get("label")],
                reason=reason,
            )
        )
    return out, node_alias, actor_alias, unified


def _handed_over_later(data: dict[str, Any], handoffs: list[VoiceHandoff]) -> dict[str, set[str]]:
    """Per ogni elemento, cio' che le voci raccontano dopo, passaggi di mano compresi.

    I ritorni indietro non contano: "la rimando e la ricontrollo" non mette il
    secondo controllo in un altro momento del processo. Un ritorno e' una freccia
    verso un punto da cui si e' passati per forza per arrivare fin li'.
    """
    graph = _build_graph(data, [], {})
    entries = set(_roots(graph))
    for handoff in handoffs:
        source, target = handoff.from_id, handoff.to_id
        # Conta solo dove una voce entra in scena: dentro un giro di correzioni
        # ("la rimando", "la integro") il prima e il dopo si rincorrono.
        if target not in entries:
            continue
        source = closing_step(data, source) or source
        if source in graph.successors and target in graph.successors and target not in graph.successors[source]:
            graph.successors[source].append(target)
            graph.predecessors[target].add(source)
    everywhere = set(graph.nodes)
    decisions = {entry["id"] for entry in data.get("decisions") or []}
    starts = [node for node in _roots(graph) if node not in decisions] or graph.nodes[:1]

    def reached_without(removed: str) -> set[str]:
        seen = {node for node in starts if node != removed}
        frontier = list(seen)
        while frontier:
            for nxt in graph.successors[frontier.pop()]:
                if nxt != removed and nxt not in seen:
                    seen.add(nxt)
                    frontier.append(nxt)
        return seen

    behind = {node: everywhere - reached_without(node) for node in graph.nodes}
    onward = _Graph(
        nodes=graph.nodes,
        successors={
            node: [target for target in targets if node not in behind[target]]
            for node, targets in graph.successors.items()
        },
        predecessors=graph.predecessors,
        rank=graph.rank,
    )
    return {node: _reach(onward, node) - {node} for node in graph.nodes}


def _actors_of_shared_work(
    data: dict[str, Any], groups: list[SameElementGroup], source_texts: tuple[str, ...]
) -> list[SameElementGroup]:
    """Chi svolge lo stesso passaggio, detto con due nomi da due voci, e' lo stesso ruolo.

    Il tecnico dice "Acquisti la controlla", la buyer dice "la controllo io".
    Non basta che il modello unisca i passaggi: o una fonte presenta i due nomi
    insieme ("Buyer, Ufficio Acquisti"), o uno e' l'altro detto per intero
    ("Responsabile", "Responsabile del reparto"). "Ufficio Tecnico" e "Ufficio
    Acquisti" hanno una parola in comune e sono due uffici.
    """
    actors = {entry.get("id"): entry for entry in data.get("actors") or []}

    def same_role(names: list[str]) -> bool:
        entries = [actors[name] for name in names if name in actors]
        if len(entries) != len(names):
            return False
        stems = sorted((content_stems(str(entry.get("label") or "")) for entry in entries), key=len)
        return _named_together(entries, source_texts) or bool(
            stems[0] and all(short <= full for short, full in pairwise(stems))
        )

    implied: list[SameElementGroup] = []
    for group in groups:
        if group.kind not in ("step", "decision"):
            continue
        by_id = {entry.get("id"): entry for entry in data.get(_KIND_FIELD[group.kind]) or []}
        performers = [by_id[item].get("actor_ids") or [] for item in group.element_ids if item in by_id]
        names = _dedupe(who[0] for who in performers if len(who) == 1)
        named = {item for other in implied for item in other.element_ids}
        if len(names) > 1 and not named & set(names) and all(len(who) <= 1 for who in performers) and same_role(names):
            implied.append(SameElementGroup(kind="actor", element_ids=names, reason=group.reason))
    return implied


def _unify(
    data: dict[str, Any],
    verdict: PlanUnificationVerdict,
    *,
    origins: dict[str, list[str]],
    source_paths: dict[str, list[str]],
    role_of: dict[str, str],
    source_texts: tuple[str, ...] = (),
    from_structure: bool = False,
) -> tuple[dict[str, Any], dict[str, str], list[UnifiedElement], list[DiscardedGroup]]:
    """Applica i gruppi che reggono, e non dichiara riuscita una riscrittura che non si rilegge.

    `from_structure`: i gruppi li ha dedotti il runtime dal punto del processo in cui
    stanno, non il modello dalle parole. Parole e momento sono gia' provati.
    """
    linked = _linked_pairs(data, source_paths)
    claimed: set[str] = set()
    actor_alias: dict[str, str] = {}
    accepted: list[tuple[str, list[str], str]] = []
    discarded: list[DiscardedGroup] = []

    later = _handed_over_later(data, verdict.handoffs)
    groups: list[SameElementGroup] = []
    for group in verdict.groups:
        # Prima di mandarla e dopo averla ricevuta sono due momenti: unirli
        # farebbe tornare indietro un processo che nessuno racconta cosi'.
        apart = [
            item
            for item in group.element_ids
            for other in later.get(item, set()) & set(group.element_ids)
            if frozenset((item, other)) not in linked
        ]
        if group.kind != "actor" and apart and not from_structure:
            discarded.append(
                DiscardedGroup(group.kind, tuple(group.element_ids), "le voci li collocano in due momenti diversi")
            )
        else:
            groups.append(group)
    named = {item for group in groups if group.kind == "actor" for item in group.element_ids}
    groups += [group for group in _actors_of_shared_work(data, groups, source_texts) if not named & set(group.element_ids)]

    ordered_groups = sorted(
        enumerate(groups), key=lambda pair: (list(_KIND_FIELD).index(pair[1].kind), pair[0])
    )
    for _index, group in ordered_groups:
        members, why = _validate_group(
            group,
            data=data,
            claimed=claimed,
            actor_alias=actor_alias,
            linked=linked,
            origins=origins,
            source_texts=source_texts,
            role_of=role_of,
            from_structure=from_structure,
        )
        if members is None:
            discarded.append(DiscardedGroup(group.kind, tuple(group.element_ids), why))
            continue
        left_out = [item for item in _dedupe(group.element_ids) if item and item not in members]
        if left_out:
            discarded.append(DiscardedGroup(group.kind, tuple(left_out), f"non e' lo stesso elemento di {members[0]}"))
        claimed.update(members)
        accepted.append((group.kind, members, group.reason))
        if group.kind == "actor":
            for other in members[1:]:
                actor_alias[other] = members[0]

    if not accepted:
        return data, {}, [], discarded

    applied, node_alias, actor_alias, unified = _apply_groups(data, accepted)
    rewritten = rewrite_references(applied, node_alias, actor_alias)
    rewritten["unified_elements"] = [
        *(data.get("unified_elements") or []),
        *(item.model_dump(mode="json") for item in unified),
    ]

    # Rilettura: nessun id assorbito resta citato, e la riscrittura non ha
    # introdotto riferimenti rotti che prima non c'erano.
    leftovers = _leftover_references(rewritten, set(node_alias) | set(actor_alias))
    before = process_understanding_diagnostics(ProcessUnderstanding.model_validate(data)).blocking
    after = process_understanding_diagnostics(ProcessUnderstanding.model_validate(rewritten)).blocking
    if leftovers or len(after) > len(before):
        why = (
            "riferimenti ancora rivolti a id assorbiti: " + ", ".join(leftovers[:4])
            if leftovers
            else "la riscrittura introduce riferimenti rotti: " + "; ".join(after[:3])
        )
        logger.warning("unificazione del piano annullata: %s", why)
        discarded.extend(
            DiscardedGroup(kind, tuple(members), f"riscrittura non verificata: {why}")
            for kind, members, _reason in accepted
        )
        return data, {}, [], discarded
    return rewritten, node_alias, unified, discarded


def _unify_by_position(
    data: dict[str, Any],
    same_outcomes: dict[str, list[list[str]]],
    *,
    origins: dict[str, list[str]],
    source_paths: dict[str, list[str]],
    role_of: dict[str, str],
) -> tuple[dict[str, Any], dict[str, str], list[UnifiedElement], dict[str, list[list[str]]]]:
    """Unisce cio' che il modello non ha riconosciuto e che la struttura prova.

    Chi aspetta l'approvazione e chi la da' usano parole diverse, ma partono dallo
    stesso esito e arrivano a una scelta con gli stessi esiti: e' la stessa. Allo
    stesso modo, due controlli dello stesso ruolo che portano alla stessa scelta
    sono un controllo.
    """
    alias: dict[str, str] = {}
    unified: list[UnifiedElement] = []
    outcomes = dict(same_outcomes)
    # Una decisione riconosciuta ne fa riconoscere altre a valle: si ripete finche'
    # c'e' qualcosa da unire, e ogni giro toglie almeno un elemento.
    for _round in range(len(data.get("decisions") or []) + len(data.get("steps") or [])):
        groups = [
            SameElementGroup(kind="decision", element_ids=[one, other], reason=POSITION_REASON, same_outcomes=pairs)
            for one, other, pairs in decisions_told_twice(data, outcomes)
        ] or [
            SameElementGroup(kind="step", element_ids=list(pair), reason=POSITION_REASON)
            for pair in steps_before_one_decision(data, outcomes, role_of)
        ]
        verdict = PlanUnificationVerdict(groups=groups)
        merged, renamed, found, _discarded = _unify(
            data, verdict, origins=origins, source_paths=source_paths, role_of=role_of, from_structure=True
        )
        if not renamed:
            break
        data = merged
        origins = {
            **origins,
            **{
                f"{item.kind}:{item.id}": _dedupe(
                    voice for member in (item.id, *item.absorbed_ids) for voice in origins.get(f"{item.kind}:{member}") or []
                )
                for item in found
            },
        }
        outcomes = {renamed.get(key, key): value for key, value in outcomes.items()}
        outcomes.update(_outcomes_of_unified_decisions(verdict, found))
        source_paths = {name: _remap_list(path, renamed) for name, path in source_paths.items()}
        alias = {**{old: renamed.get(new, new) for old, new in alias.items()}, **renamed}
        unified += found
    return data, alias, unified, outcomes


def _skips_ahead(data: dict[str, Any], source: str, target: str, kind_of: dict[str, str]) -> bool:
    """Una voce arriva a `target` saltando dei passaggi che un'altra racconta fino a `source`.

    Vale solo se chi porta a `target` porta anche a `source`, e se `target` non
    viene gia' prima: altrimenti il legame inventerebbe un ordine o un ciclo.
    """
    if kind_of.get(target) != "step":
        return False
    graph = _build_graph(data, [], {})
    if source not in graph.predecessors or source in _reach(graph, target):
        return False
    before = graph.predecessors[target]
    return bool(before) and all(source in _reach(graph, node) for node in before)


def _same_exit(data: dict[str, Any], source: str, target: str, same_outcomes: dict[str, list[list[str]]]) -> bool:
    """Vero quando due voci fanno seguire `source` e `target` allo stesso esito.

    "Se e' incompleta la rimando" e "se e' incompleta la integro" sono la stessa
    uscita vista dalle due parti: prima l'uno, poi l'altro.
    """
    for decision_id, groups in same_outcomes.items():
        for group in groups:
            names = {_folded(name) for name in group}
            reached = {
                edge["target_id"]
                for edge in data.get("flow_edges") or []
                if edge["source_id"] == decision_id and names & {_folded(edge.get("label")), _folded(edge.get("condition"))}
            } | {
                outcome.get("target_ref")
                for decision in data.get("decisions") or []
                if decision["id"] == decision_id
                for outcome in decision.get("outcome_details") or []
                if _folded(outcome.get("label")) in names
            }
            if {source, target} <= reached:
                return True
    return False


def _shortcuts(data: dict[str, Any], source: str, target: str) -> set[tuple[str, str]]:
    """Le frecce di `source` verso cio' che ora si raggiunge passando da `target`.

    Da un passaggio parte un seguito solo: "la rimando, poi la ricontrollo"
    salta l'integrazione che l'altra voce racconta in mezzo.
    """
    graph = _build_graph({**data, "flow_edges": [e for e in data.get("flow_edges") or [] if e["source_id"] != source]}, [], {})
    if target not in graph.predecessors:
        return set()
    beyond = _reach(graph, target) - {target, source}
    return {
        (source, edge["target_id"])
        for edge in data.get("flow_edges") or []
        if edge["source_id"] == source and edge["target_id"] in beyond
    }


def _from_every_way_in(data: dict[str, Any], handoffs: list[VoiceHandoff]) -> list[VoiceHandoff]:
    """Una voce che si ferma in un punto solo dopo passaggi diversi passa il lavoro da ognuno.

    "La mando con il modulo, o se e' urgente telefono e poi la scrivo; per me
    finisce li'": chi riprende la riceve da tutte e due le strade.
    """
    steps = {entry["id"] for entry in data.get("steps") or []}
    out: list[VoiceHandoff] = []
    for handoff in handoffs:
        ways = closing_steps(data, handoff.from_id)
        if len(ways) > 1 and set(ways) <= steps:
            out += [handoff.model_copy(update={"from_id": way}) for way in ways]
        else:
            out.append(handoff)
    return out


def _link_voices(
    data: dict[str, Any],
    handoffs: list[VoiceHandoff],
    *,
    entries: list[str],
    start: str | None,
    origins: dict[str, list[str]],
    same_outcomes: dict[str, list[list[str]]],
) -> tuple[dict[str, Any], dict[str, str], list[dict[str, str]], list[DiscardedGroup]]:
    """Lega il punto in cui una voce entra in scena al passaggio dell'altra voce che glielo passa.

    Senza questo legame ogni voce resta un pezzo staccato: il percorso le mette
    in fila nell'ordine in cui sono state lette, e il passaggio di mano - dove un
    AS-IS perde tempo e informazioni - non compare. Un evento d'inizio di una
    voce che riprende il lavoro non e' l'inizio del processo: si assorbe nel
    passaggio da cui il lavoro arriva, e i suoi flussi partono da li'.

    Returns:
        Il piano legato, gli alias degli eventi assorbiti, i legami fatti e
        quelli scartati.
    """
    kind_of = {
        entry.get("id"): kind
        for kind in _NODE_KINDS
        for entry in data.get(_KIND_FIELD[kind]) or []
        if entry.get("id")
    }
    start_events = {
        entry.get("id") for entry in data.get("events") or [] if entry.get("type") == "start"
    }
    end_events = {entry.get("id") for entry in data.get("events") or [] if entry.get("type") == "end"}
    alias: dict[str, str] = {}
    edges: list[dict[str, Any]] = []
    linked: list[dict[str, str]] = []
    discarded: list[DiscardedGroup] = []
    # Se due voci portano il lavoro nello stesso punto ("arriva una richiesta"),
    # quel punto resta nel disegno: e' li' che i due percorsi si incontrano.
    targets = [target for _source, target in _dedupe((item.from_id, item.to_id) for item in handoffs)]
    meeting = {target for target in start_events if targets.count(target) > 1}
    waited: set[str] = set()
    shortcuts: set[tuple[str, str]] = set()
    for handoff in handoffs:
        pair = (handoff.from_id, handoff.to_id)
        missing = [item for item in pair if item not in kind_of]
        # Un inizio gia' assorbito vale il passaggio in cui e' stato assorbito.
        source = alias.get(handoff.from_id, handoff.from_id)
        # La fine di una voce, quando un'altra riprende da li', e' il passaggio
        # che la chiudeva. Un esito di decisione ("respinta") resta una fine.
        closed_by = closing_step(data, source) if source in end_events else None
        why = ""
        if missing:
            why = "elementi non presenti nel piano: " + ", ".join(missing)
        elif closed_by is None and kind_of.get(source) != "step":
            why = "il lavoro passa di mano dopo un passaggio, non dopo una decisione o un suo esito"
        elif handoff.to_id == start or (
            handoff.to_id not in entries
            and not _skips_ahead(data, closed_by or source, handoff.to_id, kind_of)
            and not _same_exit(data, source, handoff.to_id, same_outcomes)
        ):
            why = "il punto di arrivo non e' un punto in cui una voce entra in scena"
        elif any(
            item["to_id"] == handoff.to_id and (handoff.to_id not in meeting or item["from_id"] in (source, closed_by))
            for item in linked
        ):
            why = "punto di arrivo gia' legato"
        else:
            voices = [set(origins.get(f"{kind_of[item]}:{item}") or []) for item in (source, handoff.to_id)]
            if all(voices) and voices[0] & voices[1]:
                why = "lo stesso racconto: un passaggio di mano e' fra due voci"
        if why:
            discarded.append(DiscardedGroup("handoff", pair, why))
            continue
        if closed_by is not None:
            alias[source] = closed_by
            source = closed_by
            if handoff.to_id in start_events:
                waited.add(handoff.to_id)
        if handoff.to_id in meeting:
            waited.add(handoff.to_id)
        linked.append({"from_id": source, "to_id": handoff.to_id, "reason": handoff.reason})
        shortcuts |= _shortcuts(data, source, handoff.to_id)
        if handoff.to_id in start_events and handoff.to_id not in waited:
            alias[handoff.to_id] = source
        else:
            edges.append(
                {
                    "id": f"handoff_{source}_{handoff.to_id}",
                    "source_id": source,
                    "target_id": handoff.to_id,
                    "label": handoff.reason,
                    "kind": "sequence",
                }
            )
    if not linked:
        return data, {}, [], discarded

    out = json.loads(json.dumps(data))
    # Fra la fine di una voce e l'inizio di un'altra c'e' un'attesa vera ("fattura
    # ricevuta"): l'evento resta, in mezzo al flusso.
    out["events"] = [
        {**entry, "type": "intermediate"} if entry.get("id") in waited else entry
        for entry in out.get("events") or []
        if entry.get("id") not in alias
    ]
    out["flow_edges"] = [
        *(edge for edge in out.get("flow_edges") or [] if (edge["source_id"], edge["target_id"]) not in shortcuts),
        *edges,
    ]
    out = rewrite_references(out, alias, {})
    leftovers = _leftover_references(out, set(alias))
    before = process_understanding_diagnostics(ProcessUnderstanding.model_validate(data)).blocking
    after = process_understanding_diagnostics(ProcessUnderstanding.model_validate(out)).blocking
    if leftovers or len(after) > len(before):
        why = (
            "riferimenti ancora rivolti a eventi assorbiti: " + ", ".join(leftovers[:4])
            if leftovers
            else "il legame introduce riferimenti rotti: " + "; ".join(after[:3])
        )
        logger.warning("passaggi di mano fra le voci annullati: %s", why)
        discarded.extend(
            DiscardedGroup("handoff", (item["from_id"], item["to_id"]), f"legame non verificato: {why}")
            for item in linked
        )
        return data, {}, [], discarded
    return out, alias, linked, discarded


# --- ordine ------------------------------------------------------------------


@dataclass
class _Graph:
    nodes: list[str]
    successors: dict[str, list[str]]
    predecessors: dict[str, set[str]]
    rank: dict[str, int]


def _build_graph(data: dict[str, Any], members: list[str], source_paths: dict[str, list[str]]) -> _Graph:
    """I legami che il piano dichiara, come grafo.

    Gli archi del piano, gli esiti delle decisioni e l'ordine in cui ogni voce
    racconta il suo pezzo. I flussi di dati no: dicono cosa passa, non cosa viene
    prima.
    """
    known: list[str] = list(members)
    for kind in _NODE_KINDS:
        for entry in data.get(_KIND_FIELD[kind]) or []:
            if entry.get("id"):
                known.append(entry["id"])
    for entry in data.get("exceptions") or []:
        if entry.get("id"):
            known.append(entry["id"])
    nodes = _dedupe(known)
    node_set = set(nodes)
    # Il rango e' l'ordine in cui il piano fuso elenca le cose. Decide solo fra
    # elementi che nessun legame ordina, cosi' due ricostruzioni sulle stesse
    # fonti danno lo stesso percorso.
    rank = {node: index for index, node in enumerate(nodes)}

    successors: dict[str, list[str]] = {node: [] for node in nodes}
    predecessors: dict[str, set[str]] = {node: set() for node in nodes}

    def link(source: Any, target: Any) -> None:
        if source in node_set and target in node_set and source != target and target not in successors[source]:
            successors[source].append(target)
            predecessors[target].add(source)

    for edge in data.get("flow_edges") or []:
        if edge.get("kind") != "data":
            link(edge.get("source_id"), edge.get("target_id"))
    for decision in data.get("decisions") or []:
        for outcome in decision.get("outcome_details") or []:
            link(decision.get("id"), outcome.get("target_ref"))
    # Un'eccezione accade durante il passaggio a cui e' attaccata: senza questo
    # legame sarebbe una radice isolata, e cio' verso cui rientra aspetterebbe
    # in coda un elemento che nessun inizio raggiunge.
    for exception in data.get("exceptions") or []:
        link(exception.get("attached_to_step_id"), exception.get("id"))
    sequences = [
        *source_paths.values(),
        *((path.get("sequence") or []) for path in data.get("alternative_paths") or []),
    ]
    for path in sequences:
        for before, after in pairwise(path):
            link(before, after)
    for node in nodes:
        successors[node].sort(key=lambda item: (rank[item], item))
    return _Graph(nodes=nodes, successors=successors, predecessors=predecessors, rank=rank)


def _reach(graph: _Graph, root: str) -> set[str]:
    seen = {root}
    frontier = [root]
    while frontier:
        node = frontier.pop()
        for nxt in graph.successors[node]:
            if nxt not in seen:
                seen.add(nxt)
                frontier.append(nxt)
    return seen


def _roots(graph: _Graph) -> list[str]:
    return [node for node in graph.nodes if not graph.predecessors[node]]


def _start_candidates(data: dict[str, Any], graph: _Graph) -> list[str]:
    starts = [
        entry["id"]
        for entry in data.get("events") or []
        if entry.get("type") == "start" and entry.get("id")
    ]
    return _dedupe([*starts, *(root for root in _roots(graph) if graph.successors[root])])


def _topological_order(graph: _Graph, anchor: str | None) -> list[str]:
    """Ordinamento topologico con un tie-break stabile, cicli compresi.

    Una visita in profondita' dall'inizio del processo, poi dalle altre radici,
    riconosce gli archi che tornano indietro - una rilavorazione, un "rimanda
    indietro la richiesta" - e li mette da parte: sono legami veri, ma non
    dicono cosa viene prima. Sul grafo che resta, l'ordine di scoperta della
    visita decide fra gli elementi pronti insieme: cio' che si raggiunge
    dall'inizio viene prima di cio' che non vi e' collegato.
    """
    roots = [anchor] if anchor else []
    roots += sorted(_roots(graph), key=lambda node: (graph.rank[node], node))
    roots += sorted(graph.nodes, key=lambda node: (graph.rank[node], node))

    discovery: dict[str, int] = {}
    back_edges: set[tuple[str, str]] = set()
    for root in roots:
        if root in discovery:
            continue
        discovery[root] = len(discovery)
        on_stack = {root}
        stack: list[tuple[str, int]] = [(root, 0)]
        while stack:
            node, index = stack[-1]
            nexts = graph.successors[node]
            if index >= len(nexts):
                stack.pop()
                on_stack.discard(node)
                continue
            stack[-1] = (node, index + 1)
            nxt = nexts[index]
            if nxt in on_stack:
                back_edges.add((node, nxt))
            elif nxt not in discovery:
                discovery[nxt] = len(discovery)
                on_stack.add(nxt)
                stack.append((nxt, 0))

    # Un pezzo che l'inizio non raggiunge ha una posizione che nessuno conosce, e
    # va in coda dichiarato. I suoi archi verso cio' che l'inizio raggiunge - una
    # voce che rimanda indietro la richiesta, per esempio - non possono tenere in
    # ostaggio la parte nota del percorso: la farebbero finire in coda con lui.
    reached = _reach(graph, anchor) if anchor else set()

    def orders(pred: str, node: str) -> bool:
        if (pred, node) in back_edges:
            return False
        return not (node in reached and pred not in reached)

    pending = {
        node: sum(1 for pred in graph.predecessors[node] if orders(pred, node))
        for node in graph.nodes
    }
    ready = [(discovery[node], node) for node, count in pending.items() if count == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        _, node = heapq.heappop(ready)
        order.append(node)
        for nxt in graph.successors[node]:
            if not orders(node, nxt):
                continue
            pending[nxt] -= 1
            if pending[nxt] == 0:
                heapq.heappush(ready, (discovery[nxt], nxt))
    return order


def _labels_by_id(data: dict[str, Any]) -> dict[str, str]:
    labels: dict[str, str] = {}
    for kind_field in ("steps", "events", "decisions", "exceptions"):
        for entry in data.get(kind_field) or []:
            if entry.get("id"):
                labels[entry["id"]] = str(entry.get("label") or entry["id"])
    return labels


def _order_finding(labels: list[str], total: int) -> dict[str, Any]:
    named = ", ".join(f'"{label}"' for label in labels[:ORDER_FINDING_LABELS])
    more = f" e altri {total - ORDER_FINDING_LABELS}" if total > ORDER_FINDING_LABELS else ""
    return {
        "id": ORDER_FINDING_ID,
        "finding": (
            f"Le fonti non collegano all'inizio del processo {total} passaggi del percorso "
            f"principale ({named}{more}): la loro posizione non si deduce da cio' che le "
            "voci raccontano, e sono in coda al percorso."
        ),
        "category": "scope",
        "severity": "warning",
        "recommendation": "Conferma dove si collocano nel processo, o quale passaggio li precede.",
    }


def derive_path_order(
    data: dict[str, Any],
    *,
    source_paths: dict[str, list[str]] | None = None,
    start_id: str | None = None,
    start_basis: StartBasis = "none",
) -> tuple[dict[str, Any], str | None, StartBasis, list[str]]:
    """Il percorso principale nell'ordine che i legami del piano dicono.

    Args:
        data: Il piano, come dizionario.
        source_paths: Il percorso che ogni voce racconta, per nome di fonte.
        start_id: L'inizio del processo gia' giudicato, quando c'e'.
        start_basis: Da dove viene `start_id`.

    Returns:
        Il piano riordinato, l'inizio usato, su quale base, e i passaggi che
        nessun legame collega all'inizio.
    """
    paths = source_paths or {}
    out = json.loads(json.dumps(data))
    members = _dedupe([*(out.get("main_success_path") or []), *(out.get("sequence") or [])])
    if not members:
        return out, start_id, start_basis, []
    graph = _build_graph(out, members, paths)

    anchor = start_id if start_id in graph.predecessors else None
    basis: StartBasis = start_basis if anchor else "none"
    if anchor is None:
        # Senza un giudizio sull'inizio, conta cio' che il grafo dimostra:
        # l'inizio del processo e' l'elemento che precede la parte piu' grande
        # del percorso. A parita' vince l'inizio che il piano dichiara nei suoi
        # confini, poi il rango.
        member_set = set(members)
        declared = _declared_start(out)
        # Un evento d'inizio e' una dichiarazione delle fonti; una radice qualunque
        # e' solo un elemento senza predecessori, e un pezzo che rimanda indietro
        # una richiesta "raggiunge" molto proprio grazie al suo arco di ritorno.
        # Le radici contano solo quando nessuna voce dichiara un inizio.
        starts = [
            entry["id"]
            for entry in out.get("events") or []
            if entry.get("type") == "start" and graph.successors.get(entry.get("id"))
        ]
        candidates = starts or _start_candidates(out, graph)
        if candidates:
            anchor = min(
                candidates,
                key=lambda node: (
                    -len(_reach(graph, node) & member_set),
                    node not in declared,
                    graph.rank[node],
                ),
            )
            basis = "reach"

    order = _topological_order(graph, anchor)
    position = {node: index for index, node in enumerate(order)}
    for key in ("main_success_path", "sequence"):
        if out.get(key):
            out[key] = sorted(_dedupe(out[key]), key=lambda node: (position.get(node, len(order)), node))

    reached = _reach(graph, anchor) if anchor else set()
    unordered = [node for node in out.get("main_success_path") or out.get("sequence") or [] if node not in reached]

    out, unordered = _declare_unordered(out, unordered)
    return out, anchor, basis, unordered


def _declare_unordered(
    data: dict[str, Any], unordered: list[str], *, asked: bool = False
) -> tuple[dict[str, Any], list[str]]:
    """Il rilievo sui passaggi del percorso principale che nessuna fonte colloca, e quali restano."""
    path = data.get("main_success_path") or data.get("sequence") or []
    still = [node for node in unordered if node in path]
    findings = [item for item in data.get("consultant_findings") or [] if item.get("id") != ORDER_FINDING_ID]
    if still and not asked:
        labels = _labels_by_id(data)
        findings.append(_order_finding([labels.get(node, node) for node in still], len(still)))
    return {**data, "consultant_findings": findings}, still


def _declared_start(data: dict[str, Any]) -> set[str]:
    """Gli elementi che i confini del piano nominano come inizio, per id o etichetta."""
    boundaries = data.get("boundaries") or {}
    names = {
        " ".join(str(value).split()).casefold()
        for value in (boundaries.get("start_event"), boundaries.get("trigger"))
        if value
    }
    if not names:
        return set()
    declared: set[str] = set()
    for kind_field in ("events", "steps"):
        for entry in data.get(kind_field) or []:
            keys = {
                " ".join(str(entry.get("id") or "").split()).casefold(),
                " ".join(str(entry.get("label") or "").split()).casefold(),
            }
            if keys & names:
                declared.add(entry.get("id"))
    return declared


def _boundaries_for_order(
    data: dict[str, Any],
    start_id: str | None,
    source_paths: dict[str, list[str]],
    partial_boundaries: dict[str, dict[str, Any]],
    *,
    loose: set[str],
    merged_ends: set[str],
) -> dict[str, Any] | None:
    """L'inizio e la fine dichiarati dalle voci che li raccontano.

    Il merge per fonte tiene i confini dell'ultima voce letta, e l'ultima voce
    letta e' un fatto alfabetico: l'evento iniziale del disegno prendeva il nome
    da chi entra in scena per ultimo. Qui l'inizio viene dalla voce il cui
    racconto parte dall'inizio scelto, e la fine dalla voce il cui racconto
    finisce dove finisce il percorso. Il resto dei confini non cambia.
    """
    if not partial_boundaries:
        return None
    merged = dict(data.get("boundaries") or {})
    labels = _labels_by_id(data)
    changed = False

    for key in ("failure_ends", "terminating_ends", "in_scope", "out_of_scope"):
        told = _dedupe(item for boundaries in partial_boundaries.values() for item in boundaries.get(key) or [])
        told = [item for item in told if _folded(item) not in merged_ends]
        if told != (merged.get(key) or []):
            merged[key] = told
            changed = True

    if start_id:
        keys = {_folded(start_id), _folded(labels.get(start_id))}
        voice = next(
            (
                name
                for name, boundaries in partial_boundaries.items()
                if _folded(boundaries.get("start_event")) in keys
            ),
            None,
        ) or next(
            (name for name, path in source_paths.items() if path and path[0] == start_id),
            None,
        )
        declared = partial_boundaries.get(voice or "") or {}
        for key in ("start_event", "trigger"):
            if declared.get(key):
                merged[key] = declared[key]
                changed = True

    # La fine del processo e' quella del flusso che parte dall'inizio, non quella
    # di un pezzo che nessuna fonte gli aggancia.
    path = [node for node in data.get("main_success_path") or data.get("sequence") or [] if node not in loose]
    if path:
        voice = next(
            (name for name, told in source_paths.items() if told and told[-1] == path[-1]),
            None,
        )
        end = (partial_boundaries.get(voice or "") or {}).get("success_end")
        terminating = {_folded(item) for item in merged.get("terminating_ends") or []}
        # Una fine di successo che un'altra voce dichiara come interruzione non
        # si sceglie qui: e' un disaccordo fra le fonti, non un nome da copiare.
        if end and _folded(end) not in terminating:
            merged["success_end"] = end
            changed = True
    return merged if changed else None


def _end_names(data: dict[str, Any]) -> set[str]:
    return {_folded(event[key]) for event in data.get("events") or [] if event.get("type") == "end" for key in ("id", "label")}


def _outcomes_of_unified_decisions(
    verdict: PlanUnificationVerdict, unified: list[UnifiedElement]
) -> dict[str, list[list[str]]]:
    """Per ogni decisione unificata, gli esiti che le voci chiamano in modo diverso."""
    outcomes: dict[str, list[list[str]]] = {}
    for item in unified:
        if item.kind == "decision":
            members = {item.id, *item.absorbed_ids}
            outcomes[item.id] = next(
                (g.same_outcomes for g in verdict.groups if g.kind == "decision" and set(g.element_ids) == members), []
            )
    return outcomes


# --- ingresso ----------------------------------------------------------------


def consolidate_plan(
    plan: ProcessUnderstanding,
    *,
    process_name: str,
    origins: dict[str, list[str]] | None = None,
    source_paths: dict[str, list[str]] | None = None,
    partial_boundaries: dict[str, dict[str, Any]] | None = None,
    unifier: PlanUnifier | None = None,
    skip_note: str = "",
    source_texts: tuple[str, ...] = (),
    role_of: dict[str, str] | None = None,
) -> PlanConsolidation:
    """Unifica i doppioni e deduce l'ordine del percorso principale.

    Args:
        plan: Il piano fuso dalle estrazioni per fonte.
        process_name: Il nome del processo, per l'agente.
        origins: Da quali fonti viene ogni elemento, per chiave ``tipo:id``.
        source_paths: Il percorso che ogni voce racconta, per nome di fonte.
        partial_boundaries: I confini dichiarati da ogni voce, per nome di fonte.
        unifier: Il giudizio sui doppioni. ``None`` salta l'unificazione, e il
            rapporto lo dice.
        skip_note: Perche' `unifier` manca, quando chi chiama lo sa: "modello
            non configurato" e "fonti non lette" sono due guasti diversi.
        source_texts: Il testo delle fonti: vi si cerca se due nomi di attore
            sono presentati come la stessa persona o lo stesso ruolo.
        role_of: Il ruolo di ogni attore, quando gli attori sono gia' riuniti per
            ruolo: due voci che danno lo stesso passaggio a due nomi dello
            stesso ruolo non sono in disaccordo.

    Returns:
        Il piano consolidato, con cio' che e' stato unito, scartato e ordinato.

    Side effects:
        Chiama il modello una volta, quando `unifier` c'e'.
    """
    origins = origins or {}
    paths = {name: list(path) for name, path in (source_paths or {}).items()}
    data = decisions_follow_their_step(own_messages_are_steps(plan.model_dump(mode="json")))

    status: UnifierStatus = "skipped"
    note = skip_note or "unificazione dei doppioni non eseguita: modello non configurato"
    llm_calls = 0
    unified: list[UnifiedElement] = []
    discarded: list[DiscardedGroup] = []
    handoffs: list[dict[str, str]] = []
    agent_start: str | None = None
    same_outcomes: dict[str, list[list[str]]] = {}

    if unifier is not None:
        members = _dedupe([*(data.get("main_success_path") or []), *(data.get("sequence") or [])])
        graph = _build_graph(data, members, paths)
        candidates = _start_candidates(data, graph)
        labels = _labels_by_id(data)
        request = UnificationRequest(
            process_name=process_name,
            elements=_elements_for_request(data, origins),
            start_candidates=[{"id": node, "etichetta": labels.get(node, node)} for node in candidates],
            source_paths={name: [labels.get(node, node) for node in path] for name, path in paths.items()},
        )
        llm_calls = 1
        try:
            verdict = unifier(request)
        except Exception as exc:  # noqa: BLE001
            # Un consolidatore che non risponde non costa il piano: resta quello
            # fuso, con i doppioni visibili, e il rapporto lo dice.
            status, note = "failed", f"{type(exc).__name__}: {exc}"
            logger.warning("unificazione del piano non riuscita: %s", note)
        else:
            status, note = "done", ""
            data, node_alias, unified, discarded = _unify(
                data,
                verdict,
                origins=origins,
                source_paths=paths,
                role_of=role_of or {},
                source_texts=source_texts,
            )
            same_outcomes = _outcomes_of_unified_decisions(verdict, unified)
            actor_names = {old: item.id for item in unified if item.kind == "actor" for old in item.absorbed_ids}
            data, more_alias, more, same_outcomes = _unify_by_position(
                data,
                same_outcomes,
                origins=origins,
                source_paths={name: _remap_list(path, node_alias) for name, path in paths.items()},
                role_of={**actor_names, **(role_of or {})},
            )
            node_alias = {**{old: more_alias.get(new, new) for old, new in node_alias.items()}, **more_alias}
            unified += more
            paths = {name: _remap_list(path, node_alias) for name, path in paths.items()}
            chosen = verdict.process_start_id
            if chosen and chosen in candidates:
                agent_start = node_alias.get(chosen, chosen)
            elif chosen:
                discarded.append(
                    DiscardedGroup("start", (chosen,), "inizio proposto fuori dai candidati")
                )
            data, link_alias, handoffs, link_discarded = _link_voices(
                data,
                _from_every_way_in(
                    data,
                    [
                        handoff.model_copy(
                            update={
                                "from_id": node_alias.get(handoff.from_id, handoff.from_id),
                                "to_id": node_alias.get(handoff.to_id, handoff.to_id),
                            }
                        )
                        for handoff in verdict.handoffs
                    ],
                ),
                entries=[node_alias.get(item, item) for item in candidates],
                start=agent_start,
                origins=origins,
                same_outcomes=same_outcomes,
            )
            discarded.extend(link_discarded)
            paths = {name: _remap_list(path, link_alias) for name, path in paths.items()}

    told_ends = _end_names(data)
    if len(paths) > 1:
        data = waits_are_not_branches(voices_go_on(data))
    voices = {key.partition(":")[2]: set(names) for key, names in origins.items() if key.startswith(("step:", "event:"))}
    data = ends_have_no_way_out(merge_told_twice(data, same_outcomes, voices))
    drawn = {entry["id"] for kind in _NODE_KINDS for entry in data[_KIND_FIELD[kind]]}
    paths = {name: [node for node in path if node in drawn] for name, path in paths.items()}
    ordered, start_id, basis, unordered = derive_path_order(
        data,
        source_paths=paths,
        start_id=agent_start,
        start_basis="agent" if agent_start else "none",
    )
    boundaries = _boundaries_for_order(
        ordered,
        start_id,
        paths,
        partial_boundaries or {},
        loose=set(unordered),
        merged_ends=told_ends - _end_names(data),
    )
    if boundaries:
        ordered["boundaries"] = boundaries
    if len(paths) > 1:
        questions = len(ordered.get("unknowns") or [])
        ordered = close_loose_pieces(
            ordered, start_id=start_id, source_paths=paths, partial_boundaries=partial_boundaries or {}
        )
        ordered = other_triggers_are_paths(ordered, start_id)
        # Una domanda dice gia' quale pezzo manca di collegamento, e si risponde li'.
        ordered, unordered = _declare_unordered(ordered, unordered, asked=len(ordered["unknowns"]) > questions)
        absorbed = {ref for item in unified if item.kind == "actor" for ref in item.absorbed_ids}
        ordered = one_company(
            ordered,
            unified_actors=absorbed | {actor.label for actor in plan.actors if actor.id in absorbed},
        )
        ordered = describe_whole_process(ordered, process_name=process_name, voices=paths, start_id=start_id)

    return PlanConsolidation(
        process=ProcessUnderstanding.model_validate(ordered),
        unified=unified,
        discarded=discarded,
        unifier_status=status,
        unifier_note=note,
        llm_calls=llm_calls,
        start_id=start_id,
        start_basis=basis,
        handoffs=handoffs,
        unordered=unordered,
    )


def unify_within_phases(
    consolidation: PlanConsolidation,
    phases: list[ProcessPhase],
    *,
    process_name: str,
    origins: dict[str, list[str]],
    source_paths: dict[str, list[str]],
    unifier: PlanUnifier,
    role_of: dict[str, str],
) -> tuple[PlanConsolidation, list[ProcessPhase]]:
    """Rilegge i doppioni una fase per volta, su un elenco che si tiene in testa.

    Su duecento passaggi in una domanda sola il giudizio ne riconosce pochi: con
    dieci interviste "Compilare la richiesta di acquisto" restava cinque volte.
    Le voci che raccontano lo stesso passaggio lo mettono nella stessa fase, e li'
    si confrontano venti o trenta passaggi. Il costo e' una domanda per fase, non
    per intervista.

    Args:
        consolidation: L'esito della prima lettura.
        phases: Le fasi del piano consolidato.
        process_name: Il nome del processo.
        origins: Da quali fonti viene ogni elemento, prima della prima lettura.
        source_paths: Il percorso raccontato da ogni voce, prima della prima lettura.
        unifier: Il giudizio sui doppioni.
        role_of: Il ruolo di ogni attore.

    Returns:
        Il piano senza i doppioni trovati, e le fasi con i passaggi rimasti.

    Side effects:
        Una chiamata al modello per ogni fase con almeno due voci, in parallelo.
    """
    # Le fasi si restituiscono a parte, gia' senza i passaggi assorbiti: dentro il
    # piano sarebbero riferimenti rotti, e la riscrittura si annullerebbe.
    data = consolidation.process.model_dump(mode="json", exclude={"structure"})
    alias = {old: item.id for item in consolidation.unified for old in item.absorbed_ids if item.kind != "actor"}
    alias |= {item["to_id"]: item["from_id"] for item in consolidation.handoffs if item["to_id"] not in _node_ids(data)}
    voices: dict[str, list[str]] = {}
    for key, names in origins.items():
        kind, _, item = key.partition(":")
        voices.setdefault(f"{kind}:{alias.get(item, item)}", []).extend(names)
    voices = {key: _dedupe(names) for key, names in voices.items()}
    # Il consolidamento toglie anche passaggi che nessun gruppo assorbe: un percorso non li nomina piu'.
    drawn = _node_ids(data)
    paths = {name: [node for node in _remap_list(path, alias) if node in drawn] for name, path in source_paths.items()}
    labels = _labels_by_id(data)

    requests: list[UnificationRequest] = []
    for members in _elements_by_phase(data, phases):
        elements = [item for item in _elements_for_request(data, voices) if item["tipo"] != "actor" and item["id"] in members]
        if len({voice for item in elements for voice in item["voci"]}) < 2:
            continue
        requests.append(UnificationRequest(
            process_name=process_name, elements=elements, start_candidates=[],
            source_paths={
                name: [labels.get(node, node) for node in path if node in members]
                for name, path in paths.items() if members & set(path)
            },
        ))
    if not requests:
        return consolidation, phases

    groups, failures = _ask_each(unifier, requests)
    data, found, unified, discarded = _unify(
        data, PlanUnificationVerdict(groups=groups), origins=voices, source_paths=paths, role_of=role_of
    )
    if failures:
        logger.warning("doppioni non riletti in %s fasi: %s", len(failures), "; ".join(failures))
    start = found.get(consolidation.start_id or "", consolidation.start_id)
    ordered, start_id, basis, unordered = derive_path_order(
        data,
        source_paths={name: _remap_list(path, found) for name, path in paths.items()},
        start_id=start if consolidation.start_basis == "agent" else None,
        start_basis=consolidation.start_basis if consolidation.start_basis == "agent" else "none",
    )
    # Se la prima lettura ha gia' posto la domanda al posto del rilievo, il rilievo non torna.
    found_before = {item.id for item in consolidation.process.consultant_findings}
    ordered, unordered = _declare_unordered(
        ordered, unordered, asked=bool(consolidation.unordered) and ORDER_FINDING_ID not in found_before
    )
    remaining = [
        phase.model_copy(update={"step_ids": [item for item in phase.step_ids if item not in found]}) for phase in phases
    ]
    return replace(
        consolidation,
        process=ProcessUnderstanding.model_validate(ordered),
        unified=[*consolidation.unified, *unified],
        discarded=[*consolidation.discarded, *discarded],
        llm_calls=consolidation.llm_calls + len(requests),
        start_id=start_id,
        start_basis=basis,
        unordered=unordered,
    ), [phase for phase in remaining if phase.step_ids]


def _node_ids(data: dict[str, Any]) -> set[str]:
    return {entry.get("id") for kind in _NODE_KINDS for entry in data.get(_KIND_FIELD[kind]) or []}


def _elements_by_phase(data: dict[str, Any], phases: list[ProcessPhase]) -> list[set[str]]:
    """I passaggi di ogni fase, con le decisioni e gli eventi che toccano; ognuno in una fase sola."""
    steps = {step_id: index for index, phase in enumerate(phases) for step_id in phase.step_ids}
    members = [set(phase.step_ids) for phase in phases]
    touching: dict[str, list[int]] = {}
    for edge in data.get("flow_edges") or []:
        pair = (edge.get("source_id"), edge.get("target_id"))
        for near, far in (pair, pair[::-1]):
            if far in steps:
                touching.setdefault(near, []).append(steps[far])
    for decision in data.get("decisions") or []:
        for outcome in decision.get("outcome_details") or []:
            if outcome.get("target_ref") in steps:
                touching.setdefault(decision.get("id"), []).append(steps[outcome["target_ref"]])
    for node_id in sorted(_node_ids(data) - set(steps)):
        if near := touching.get(node_id):
            members[max(sorted(set(near)), key=near.count)].add(node_id)
    return members


def _ask_each(
    unifier: PlanUnifier, requests: list[UnificationRequest]
) -> tuple[list[SameElementGroup], list[str]]:
    """Le risposte di tutte le fasi; una che non risponde lascia i suoi doppioni visibili."""
    from concurrent.futures import ThreadPoolExecutor

    from backend.llm import OperationNotOpen, inherit_operation

    def ask(request: UnificationRequest) -> list[SameElementGroup] | Exception:
        try:
            return unifier(request).groups
        except OperationNotOpen:
            raise
        except Exception as exc:  # noqa: BLE001 - una fase non riletta non costa il piano
            return exc

    with ThreadPoolExecutor(max_workers=min(4, len(requests))) as pool:
        answers = list(pool.map(inherit_operation(ask), requests))
    groups = [group for answer in answers if not isinstance(answer, Exception) for group in answer]
    return groups, [f"{type(answer).__name__}: {answer}" for answer in answers if isinstance(answer, Exception)]
