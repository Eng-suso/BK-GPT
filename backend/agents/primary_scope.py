from __future__ import annotations

import json
import logging
import xml.etree.ElementTree as ET
from typing import Literal

from defusedxml.common import DefusedXmlException
from pydantic import BaseModel

from backend.agents.attachments import build_attachments_prompt, resolve_attachments
from backend.agents.context_budget import ContextBlock, assemble, count_tokens, note_context_fingerprint
from backend.agents.evidence_brief import evidence_prompt_block
from backend.agents.product_language import PRODUCT_LANGUAGE_CONTRACT
from backend.agents.visual_output import VISUAL_OUTPUT_CONTRACT
from backend.bpmn.compact_canvas_map import compact_canvas_map
from backend.schemas.chat import (
    DEFAULT_CHAT_MODE,
    ChatAttachment,
    ChatMode,
    ChatScope,
    chat_scope_key,
)
from backend.settings import settings

logger = logging.getLogger(__name__)
MAX_INLINE_CANVAS_MAP_TOKENS = 2500


AgentScopeType = Literal["consultant", "project", "process", "canvas"]

# Cosa significa la modalita' scelta dall'utente, detto all'agente. Il runtime la
# fa comunque rispettare (capability filtrate nel router, scritture rifiutate in
# `agents/chat_mode.py`): questo testo serve a far spiegare bene il limite,
# non a imporlo.
# Le modalita' interne parlano al modello con il nome dell'autonomia che il
# consulente ha scelto (`schemas/chat.py: AUTONOMY_TO_MODE`).
CHAT_MODE_CONTRACTS: dict[str, str] = {
    "conversation": (
        "Autonomia Manuale: il consulente vuole proposte, non azioni. Rispondi, "
        "spiega e proponi i passi; non avviare discovery, modeling o review e non "
        "creare record. Se la richiesta chiede di creare o modificare qualcosa, "
        "di' cosa faresti e che serve Chiedi approvazione o Auto per farlo."
    ),
    "plan": (
        "Autonomia Chiedi approvazione: puoi esplorare, raccogliere evidenze, "
        "preparare e correggere il piano di processo. Il canvas cambia solo quando "
        "il consulente approva la review; clienti, progetti e primo setup partono "
        "solo dopo il suo si' esplicito (lo strumento te lo chiede da solo)."
    ),
    "edit": (
        "Autonomia Auto, modifica puntuale: applica la modifica richiesta e "
        "verificala. Non rifare il piano e non ricostruire il modello da zero."
    ),
    # Non e' un'autonomia del consulente: e' il compito delegato da un altro
    # agente (`graphs/delegation.py`), che legge e riferisce.
    "delegated": (
        "Compito delegato da un altro agente, in sola lettura: leggi, analizza e riferisci. "
        "Non scrivi niente; se servirebbe una scrittura, dilla nei punti aperti del rapporto "
        "(cosa e in quale chat il consulente la conferma)."
    ),
    # La stessa delega quando lo specialista risponde lui al consulente (P2).
    "delegated_answer": (
        "Richiesta passata da un altro agente: rispondi tu al consulente, in sola lettura "
        "(le regole sono nel contratto del compito)."
    ),
    "agent": (
        "Autonomia Auto: il consulente ti affida il lavoro. Pianifica, applica e "
        "verifica fino a chiudere la richiesta. Le azioni distruttive chiedono "
        "comunque conferma."
    ),
}

# Vale a ogni autonomia. Il caso che l'ha resa necessaria: "Ho registrato il
# progetto" detto da un agente che non aveva nemmeno lo strumento per farlo.
ACTION_HONESTY_RULE = (
    "Non dire mai di aver creato, registrato, salvato, inoltrato o verificato "
    "qualcosa se uno strumento non lo ha appena confermato in questo turno. Se non "
    "hai lo strumento, o l'esito e' un rifiuto o una proposta in attesa, dillo con "
    "quelle parole."
)
VALID_AGENT_SCOPE_TYPES: set[str] = {"consultant", "project", "process", "canvas"}
REVIEW_MODE_CONTRACT = (
    "Process Review: leggi, spiega e proponi sul task selezionato. Una richiesta "
    "esplicita di modifica autorizza create_review_bpmn_proposal a registrare "
    "soltanto una copia separata As-Is o To-Be, anche in autonomia Manuale. "
    "Una domanda di lettura o parere non autorizza scritture. Non modificare "
    "l'As-Is originale, il piano canonico, fonti o altri record."
)
MAX_CURRENT_BPMN_XML_CHARS = 80_000
MAX_STATE_ARTIFACT_CHARS = 40_000


def agent_scope_type(scope: ChatScope | None) -> AgentScopeType:
    """Determine the agent scope type, defaulting to ``"consultant"`` when no scope is provided.
    
    Args:
        scope: Untrusted scope data whose type is used when available.
    
    Returns:
        The scope type, or ``"consultant"`` when ``scope`` is ``None``.
    
    This function performs no side effects or persistence and does not raise errors explicitly.
    """
    if scope is None:
        return "consultant"
    return scope.type


def _open_pending_action(thread_id: str | None) -> dict | None:
    """Loads the pending destructive action associated with a conversation thread.
    
    Args:
        thread_id (str | None): Untrusted thread identifier used to locate the pending
            action.
    
    Returns:
        dict | None: The pending action, or `None` when the identifier is missing or
            the action store cannot be accessed.
    
    The lookup is best effort and has no persistence side effects. Errors from the
    action store and its dependencies are suppressed so the calling turn can
    continue.
    """
    if not thread_id:
        return None
    try:
        from backend.memory import pending_actions
        from backend.security import get_current_consultant_id

        return pending_actions.open_action(
            consultant_id=get_current_consultant_id(), thread_id=thread_id
        )
    except Exception:  # noqa: BLE001 — mai bloccare un turno per l'anteprima
        return None


def agent_scope_state(
    scope: ChatScope | None,
    chat_mode: ChatMode | None = None,
    attachments: list[ChatAttachment] | None = None,
    thread_id: str | None = None,
    posture: str = "auto",
) -> dict:
    """Build the per-turn state used by scoped agent processing.
    
    Args:
        scope: Untrusted scope context used to determine identifiers and scope type.
        chat_mode: Untrusted requested chat mode; defaults to the configured mode when absent.
        attachments: Untrusted attachment references to resolve for the current turn.
        thread_id: Untrusted thread identifier used to load any pending action.
    
    Returns:
        A state dictionary containing the resolved scope type, chat mode, attachments,
        pending action, scope identifiers, and current BPMN XML.
    
    The function does not persist changes. Missing scope, chat mode, attachments, or
    thread identifiers are represented by defaults or `None` values.
    """
    scope_type = agent_scope_type(scope)
    review_context = None
    if getattr(scope, "review_node_id", None):
        from backend.schemas.chat import CanvasChatScope
        from backend.workspace_services.task_review_context import read_task_review_context

        if isinstance(scope, CanvasChatScope):
            review_context = read_task_review_context(scope)
    return {
        "scope_type": scope_type,
        "review_task_context": review_context,
        "pending_action": _open_pending_action(thread_id),
        "chat_mode": "conversation" if review_context else chat_mode or DEFAULT_CHAT_MODE,
        # Scelta dal consulente, o "auto": guida router e risposta, non le scritture.
        "posture": posture or "auto",
        # Risolti qui, una volta per turno: i nodi a valle leggono contenuto,
        # non id da andare a cercare.
        "attachments": resolve_attachments(attachments),
        "scope_key": chat_scope_key(scope),
        "project_id": getattr(scope, "project_id", None),
        "process_id": getattr(scope, "process_id", None),
        "bpmn_model_id": getattr(scope, "bpmn_model_id", None),
        "current_bpmn_xml": None if review_context else getattr(scope, "current_bpmn_xml", None),
    }


# Il Consulente vede i progetti e i processi con i loro id, per delegare senza
# leggere prima il workspace (P2). Un tetto sulle righe, perche' la lista entra
# in ogni turno: oltre, la lettura resta `get_workspace_overview`.
MAX_WORKSPACE_MAP_LINES = 60
MAX_WORKSPACE_MAP_NAME = 80


def _map_name(value) -> str:
    """Un nome di record fra virgolette e corto: e' un dato, non un'istruzione."""
    text = " ".join(str(value or "").split())[:MAX_WORKSPACE_MAP_NAME]
    return '"' + text.replace('"', "'") + '"'


def workspace_map_lines(projects: list | None) -> list[str]:
    """Progetti e processi del workspace con i loro id, per il contesto del Consulente."""
    projects = [project for project in projects or [] if isinstance(project, dict) and project.get("id")]
    if not projects:
        return []
    entries: list[str] = []
    for project in projects:
        entries.append(
            f"- progetto {_map_name(project.get('name'))} cliente {_map_name(project.get('client'))} "
            f"project_id={project['id']}"
        )
        for process in project.get("processes") or []:
            if isinstance(process, dict) and process.get("id"):
                entries.append(f"  - processo {_map_name(process.get('name'))} process_id={process['id']}")
    lines = [
        "",
        "Progetti e processi del workspace (id da usare con delegate; stato, priorita' e "
        "prossimi passi si leggono con get_workspace_overview):",
        *entries[:MAX_WORKSPACE_MAP_LINES],
    ]
    if len(entries) > MAX_WORKSPACE_MAP_LINES:
        lines.append(f"- altre {len(entries) - MAX_WORKSPACE_MAP_LINES} voci: get_workspace_overview")
    return lines


def build_scope_system_prompt(
    state: dict, *, compact_canvas_patch: bool = False, process_artifacts_on_demand: bool = False
) -> str:
    """
    Build the localized system prompt for the active conversation scope.
    
    Args:
        state (dict): Untrusted per-turn state containing scope identifiers, chat
            mode, project metadata, attachments, and process or canvas
            artifacts. Posture and pending actions change every turn and go in
            `build_turn_context_prompt`, after the conversation.
        process_artifacts_on_demand (bool): Give the ProcessUnderstanding as its
            prose review and leave the quality report and the BPMNSemanticModel
            JSON to `get_process_semantic_context`. For the process agent that
            answers and delegates: the JSON weighs about 24k tokens on each of
            its calls, the prose about 3k.
    
    Returns:
        str: A newline-delimited prompt containing scoped context and operational
            constraints. Oversized state artifacts and BPMN XML are truncated
            according to the configured limits.
    
    Raises:
        KeyError: If the resolved chat mode is not present in
            ``CHAT_MODE_CONTRACTS``.
    
    The generated prompt preserves scope boundaries, uses only available
    identifiers, and does not persist data or perform other side effects.
    """
    scope_type = str(state.get("scope_type") or "consultant")
    compact_canvas_patch = compact_canvas_patch and scope_type == "canvas"
    chat_mode = str(state.get("chat_mode") or "conversation")
    lines: list[str | ContextBlock] = [
        "Contesto operativo del thread.",
        "Lo scope arriva dalla UI/backend: non dedurlo dal testo utente.",
        f"chat_scope: {scope_type}",
        f"scope_key: {state.get('scope_key') or 'consultant'}",
        "",
        f"chat_mode: {chat_mode}",
        REVIEW_MODE_CONTRACT if state.get("review_task_context") else CHAT_MODE_CONTRACTS[chat_mode],
        ACTION_HONESTY_RULE,
    ]
    if state.get("review_task_context"):
        lines.append(ContextBlock(
            "task in review",
            _state_value_to_text(state["review_task_context"], MAX_STATE_ARTIFACT_CHARS),
            priority=95,
            header=("", "Task selezionato nella Process Review, verificato dal backend:"),
        ))

    if state.get("project_id"):
        lines.append(f"project_id: {state['project_id']}")
    if state.get("process_id"):
        lines.append(f"process_id: {state['process_id']}")
    if state.get("bpmn_model_id"):
        lines.append(f"bpmn_model_id: {state['bpmn_model_id']}")
    if state.get("project_name"):
        lines.append(f"project_name: {state['project_name']}")
    if state.get("client_name"):
        lines.append(f"client_name: {state['client_name']}")
    if scope_type == "consultant":
        lines.extend(workspace_map_lines(state.get("workspace_projects")))
    # L'obiettivo dell'incarico prima dei campi di stato: e' il perche' del
    # progetto, e senza di lui la chat conosce il contenitore ma non il mandato.
    if state.get("engagement_objective"):
        lines.append(f"project_objective: {state['engagement_objective']}")
    elif state.get("project_id"):
        # Il tool si nomina solo dove esiste. Ogni scope sotto un progetto porta
        # il `project_id`, ma `update_workspace_project` sta nei tool del
        # progetto: chiederlo alla chat processo o al canvas e' promettere una
        # capability che quello scope non ha (la stessa lezione di PROJECT-05).
        lines.append(
            "project_objective: non registrato."
            + (
                " Se il consulente enuncia l'obiettivo dell'incarico, salvalo "
                "con update_workspace_project invece di lasciarlo nella sola "
                "conversazione."
                if scope_type == "project"
                else " Registrarlo e' lavoro della chat di progetto."
            )
        )
    if state.get("project_phase"):
        lines.append(f"project_phase: {state['project_phase']}")
    if state.get("project_status"):
        lines.append(f"project_status: {state['project_status']}")
    if state.get("progress") is not None:
        lines.append(f"project_progress: {state['progress']}")
    if state.get("next_step"):
        lines.append(f"project_next_step: {state['next_step']}")
    if state.get("process_name"):
        lines.append(f"process_name: {state['process_name']}")

    # PROCESS-V2-11/13: il registro dell'evidenza arrivava al solo nodo che
    # scrive la risposta. Ogni specialista - quello che pianifica il BPMN per
    # primo - apriva la sua passata senza vederlo, e ricominciava dal nome del
    # processo come se le interviste non fossero mai state fatte. Sta qui perche'
    # qui lo leggono tutti: e' il prompt di scope, non il prompt di un nodo.
    evidence = evidence_prompt_block(state)
    if evidence:
        lines.append(ContextBlock("registro dell'evidenza", "\n".join(evidence), priority=82))

    if scope_type == "project":
        processes = state.get("project_processes") or []
        project_snapshot = {
            "processes": processes,
            "sources": state.get("project_sources") or [],
            "decisions": state.get("project_decisions") or [],
            "deliverables": state.get("project_deliverables") or [],
            "open_issues": state.get("project_open_issues") or [],
        }
        lines.append(
            ContextBlock(
                "snapshot del progetto",
                _state_value_to_text(project_snapshot, MAX_STATE_ARTIFACT_CHARS),
                priority=70,
                header=("", "Snapshot progetto corrente precaricato dal workspace DB:"),
            )
        )
        if not processes:
            # PROJECT-02: senza processi registrati la chat elencava le lacune di
            # un processo inesistente. Non e' prudenza: e' inventare lo stato di
            # una cosa che nel workspace non c'e'.
            lines.extend(
                [
                    "",
                    "Il progetto non ha ancora processi registrati (process_count: 0).",
                    "Con zero processi la readiness di processo non e' valutabile, non "
                    "esistono dipendenze fra processi e non c'e' conoscenza di processo "
                    "mancante: non elencarla, non dedurla e non anticipare le domande "
                    "della discovery.",
                    "Il lavoro disponibile qui e' il perimetro del portfolio: concordare "
                    "quali processi entrano in scope e registrarli con "
                    "create_project_process. La discovery di un processo comincia dopo, "
                    "nella chat processo, quando il consulente lo decide.",
                ]
            )

    # PROCESS-V2-01: i blocchi qui sotto sono stato di lavoro. L'agente li legge
    # per decidere; il consulente non deve leggerne i nomi. Il marcatore sta
    # prima del primo blocco tecnico presente, cosi' la regola arriva insieme al
    # materiale a cui si applica invece che in fondo, dopo l'XML.
    if any(
        state.get(field) is not None
        for field in (
            "readiness_score",
            "process_understanding",
            "process_understanding_diagnostics",
            "process_quality_report",
            "bpmn_semantic_model",
            # Anche il giudizio sul piano e le due soglie sono materiale interno:
            # sono blocchi tecnici come gli altri, e senza il marker arrivavano
            # nel prompt senza la riga che dice di non consegnarli cosi' come sono.
            "plan_review",
            "draft_readiness",
            "validation_readiness",
        )
    ):
        lines.extend(
            [
                "",
                "Stato di lavoro interno. Serve a te per decidere, non al "
                "consulente per leggerlo: usane il contenuto, non i nomi dei "
                "campi ne' i punteggi grezzi.",
            ]
        )

    if state.get("readiness_score") is not None:
        lines.append(f"readiness_score: {state['readiness_score']}")
    if state.get("missing_information"):
        lines.append(
            ContextBlock(
                "missing_information",
                _state_value_to_text(state["missing_information"], MAX_STATE_ARTIFACT_CHARS),
                priority=65,
                header=("missing_information:",),
            )
        )

    open_questions = state.get("review_open_questions") or []
    if open_questions:
        answered = [item for item in open_questions if item.get("answer")]
        unanswered = [item for item in open_questions if not item.get("answer")]
        lines.append("")
        if answered:
            lines.append(
                "Domande del piano gia' decise dal consulente. Sono decisioni sue: "
                "non riproporle e tienine conto quando rivedi il piano."
            )
            for item in answered:
                lines.append(f"- {item.get('question')} -> {item.get('answer')}")
        if unanswered:
            lines.append(
                "Domande del piano ancora aperte. Quando le riproponi, dai da 2 a 4 "
                "alternative concrete fra cui scegliere, non una domanda a campo libero."
            )
            for item in unanswered:
                options = ", ".join(
                    str(option.get("label")) for option in item.get("options") or []
                )
                suffix = f" [alternative gia' proposte: {options}]" if options else ""
                lines.append(f"- ({item.get('severity')}) {item.get('question')}{suffix}")

    # Il loop di review del piano, come il canvas ha il suo. I difetti li ha
    # trovati il runtime rileggendo il piano dal database: chi deve correggerli
    # li riceve, invece di dover indovinare cosa non andava.
    plan_review = state.get("plan_review")
    if plan_review and (plan_review.get("issues") or plan_review.get("warnings")):
        lines.append(
            ContextBlock(
                "review del piano",
                _state_value_to_text(
                    {
                        "issues": plan_review.get("issues") or [],
                        "warnings": plan_review.get("warnings") or [],
                        "draft_allowed": plan_review.get("draft_allowed"),
                        "validation_complete": plan_review.get("validation_complete"),
                        "attempt": plan_review.get("attempt"),
                    },
                    MAX_STATE_ARTIFACT_CHARS,
                ),
                priority=85,
                header=(
                    "",
                    "Review del piano, sulla versione riletta dal database "
                    f"({plan_review.get('plan_snapshot_label') or 'senza versione'}). "
                    "Correggi i difetti elencati amendando il piano - non ricostruirlo da "
                    "capo, e non togliere cio' che il piano gia' sa per far sparire un "
                    "difetto.",
                ),
            )
        )

    # Le due soglie, dichiarate come due. "Non ancora validato" non e' "non
    # modellabile": una bozza utile si disegna prima dell'approvazione, con le
    # lacune dentro invece che al posto delle attivita'.
    draft_status = (state.get("draft_readiness") or {}).get("status")
    validation_status = (state.get("validation_readiness") or {}).get("status")
    if draft_status or validation_status:
        lines.extend(
            [
                "",
                f"Soglia bozza: {draft_status or 'non calcolata'} | "
                f"soglia validazione: {validation_status or 'non calcolata'}. "
                "Sono due soglie diverse. Conoscenza riferita da una sola fonte, o non "
                "ancora corroborata, entra nella bozza con la sua provenance e la sua "
                "incertezza dichiarate: non si toglie dal modello.",
            ]
        )

    attachments = build_attachments_prompt(state.get("attachments"))
    if attachments:
        # Il consulente li ha mandati apposta con questo messaggio.
        lines.append(ContextBlock("allegati del messaggio", "\n".join(attachments), priority=88))

    if compact_canvas_patch and scope_type == "canvas":
        lines.extend([
            "",
            "Modifica locale del canvas: usa solo id esatti dalla mappa completa. "
            "Se la mappa manca o e' troncata, usa il tool map prima di modificare. "
            "Inspect e il contesto semantico sono disponibili tramite tool se servono. "
            "Non dedurre struttura o id da un riassunto parziale.",
        ])
        live_xml = state.get("effective_bpmn_xml") or state.get("current_bpmn_xml")
        if live_xml:
            try:
                navigation_map = compact_canvas_map(str(live_xml))
            except (ET.ParseError, DefusedXmlException):
                lines.append("Mappa canvas indisponibile: XML non leggibile; non modificare senza verifica.")
            else:
                if count_tokens(navigation_map) <= MAX_INLINE_CANVAS_MAP_TOKENS:
                    lines.append(ContextBlock(
                        "mappa canvas locale", navigation_map, priority=100,
                        header=("", "Mappa di navigazione del canvas corrente (non e' BPMN completo):"),
                    ))
                else:
                    lines.append("Mappa canvas troppo grande per il prompt: usa il tool map.")

    full_artifacts = not compact_canvas_patch
    process_review = (
        _process_review_text(state.get("process_understanding"))
        if full_artifacts and process_artifacts_on_demand
        else None
    )
    if process_review:
        # Il piano in prosa, come lo legge il consulente: ~3k token invece dei
        # ~24k dei JSON (ProcessUnderstanding, quality report, BPMNSemanticModel)
        # che l'agente di processo pagava a ogni chiamata.
        lines.append(
            ContextBlock(
                "piano del processo",
                process_review,
                priority=75,
                header=(
                    "",
                    "Piano del processo (il ProcessUnderstanding reso in prosa). Il dettaglio "
                    "strutturato - JSON del piano, quality report, BPMNSemanticModel - sta "
                    "nel tool `get_process_semantic_context` e negli specialisti di modellazione.",
                ),
            )
        )
    full_artifacts = full_artifacts and not process_review
    if state.get("process_understanding") and full_artifacts:
        lines.append(
            ContextBlock(
                "ProcessUnderstanding",
                _state_value_to_text(state["process_understanding"], MAX_STATE_ARTIFACT_CHARS),
                priority=75,
                header=("", "ProcessUnderstanding corrente nello state:"),
            )
        )
    # La diagnostica resta sempre: e' piccola, e il tool non la restituisce.
    if state.get("process_understanding_diagnostics") and not compact_canvas_patch:
        lines.append(
            ContextBlock(
                "diagnostica del ProcessUnderstanding",
                _state_value_to_text(state["process_understanding_diagnostics"], MAX_STATE_ARTIFACT_CHARS),
                priority=40,
                header=("", "Diagnostica ProcessUnderstanding corrente:"),
            )
        )
    if state.get("process_quality_report") and full_artifacts:
        lines.append(
            ContextBlock(
                "quality report",
                _state_value_to_text(state["process_quality_report"], MAX_STATE_ARTIFACT_CHARS),
                priority=50,
                header=("", "Quality report ProcessUnderstanding corrente:"),
            )
        )

    if state.get("bpmn_semantic_model") and full_artifacts:
        lines.append(
            ContextBlock(
                "BPMNSemanticModel",
                _state_value_to_text(state["bpmn_semantic_model"], MAX_STATE_ARTIFACT_CHARS),
                priority=60,
                header=("", "BPMNSemanticModel corrente nello state:"),
            )
        )

    effective_bpmn_xml = state.get("effective_bpmn_xml")
    current_bpmn_xml = state.get("current_bpmn_xml")
    if scope_type == "canvas" and effective_bpmn_xml and not compact_canvas_patch:
        xml = str(effective_bpmn_xml)
        source_line = (
            f"effective_bpmn_xml_source: {state.get('effective_bpmn_xml_source') or 'unknown'}"
        )
        if current_bpmn_xml and xml == str(current_bpmn_xml):
            # Lo stesso XML due volte e' il doppio dei token per la stessa
            # informazione: e' il caso normale, quando la UI manda il canvas.
            lines.extend(
                ["", source_line, "effective_bpmn_xml: identico a current_bpmn_xml, qui sotto."]
            )
        else:
            truncated = len(xml) > MAX_CURRENT_BPMN_XML_CHARS
            if truncated:
                xml = xml[:MAX_CURRENT_BPMN_XML_CHARS]
            lines.append(
                ContextBlock(
                    "effective_bpmn_xml",
                    xml,
                    priority=80,
                    header=("", source_line, "effective_bpmn_xml:"),
                )
            )
            lines.append(f"effective_bpmn_xml_truncated: {str(truncated).lower()}")

    if scope_type == "canvas" and state.get("canvas_loop_status"):
        loop_snapshot = {
            "status": state.get("canvas_loop_status"),
            "attempt": state.get("canvas_loop_attempt") or 0,
            "max_attempts": state.get("canvas_loop_max_attempts") or 0,
            "objective": state.get("canvas_objective"),
            "next_actions": state.get("canvas_next_actions") or [],
            "latest_validation": state.get("canvas_last_validation") or state.get("validation_report"),
            "task_log": state.get("canvas_task_log") or [],
        }
        lines.append(
            ContextBlock(
                "canvas completion loop",
                _state_value_to_text(loop_snapshot, MAX_STATE_ARTIFACT_CHARS),
                priority=78,
                header=(
                    "",
                    "Canvas completion loop corrente.",
                    "Se lo status e' needs_fix, correggi solo i problemi indicati dalla latest_validation e poi lascia verificare di nuovo il canvas.",
                ),
            )
        )

    if scope_type == "canvas" and current_bpmn_xml and not compact_canvas_patch:
        xml = str(current_bpmn_xml)
        truncated = len(xml) > MAX_CURRENT_BPMN_XML_CHARS
        if truncated:
            xml = xml[:MAX_CURRENT_BPMN_XML_CHARS]
        lines.append(
            ContextBlock(
                "current_bpmn_xml",
                xml,
                priority=90,
                header=(
                    "",
                    "BPMN XML corrente del canvas, letto dalla UI prima dell'invio del messaggio.",
                    "Questo XML e' transiente e puo' includere modifiche non ancora salvate nel backend.",
                    "Usalo come sorgente primaria quando l'utente chiede di leggere o interpretare il canvas corrente.",
                    f"current_bpmn_xml_truncated: {str(truncated).lower()}",
                    "current_bpmn_xml:",
                ),
            )
        )

    lines.extend(
        [
            "",
            "Usa gli id disponibili come confini operativi del thread.",
            "Non mischiare dati tra chat generale, progetto, processo e canvas.",
            "Se un'operazione richiede un id mancante, chiedi il contesto invece di inventarlo.",
            "I tool disponibili per questo scope definiscono le azioni consentite.",
            # PROJECT-05: davanti a una capability mancante l'agente inventava un
            # giro nella UI ("Aggiungi processo"). Un pulsante inesistente e' una
            # falsa promessa, e il consulente la scopre solo cercandolo.
            "Non inventare percorsi nell'interfaccia. Non nominare pulsanti, voci "
            "di menu, schermate o scorciatoie come alternativa a quello che non "
            "puoi fare: descrivi solo cio' che sai esistere.",
            "Quando una capability manca, dillo apertamente e nomina cosa manca. "
            "Un limite dichiarato vale piu' di un'alternativa inventata.",
            "Il riferimento a un'entita' nominata nei turni precedenti - \"il "
            "processo\", \"quello\", \"aggiungilo\" - va risolto leggendo la "
            "conversazione. Richiedi il nome solo se resta davvero ambiguo.",
            "",
            PRODUCT_LANGUAGE_CONTRACT,
        ]
    )
    # Ogni chat puo' rispondere con uno schema. Il turno compatto di modifica
    # del canvas no: produce una patch, il disegno e' il canvas stesso, e il
    # suo prompt e' tenuto al minimo di proposito.
    if not compact_canvas_patch:
        lines.extend(["", VISUAL_OUTPUT_CONTRACT])
    assembled = assemble(lines, settings.agent_scope_context_budget_tokens)
    if compact_canvas_patch and any(
        block.name == "mappa canvas locale" and block.fate != "included"
        for block in assembled.report.blocks
    ):
        # A partial ID map can make an absent element look nonexistent. Remove
        # it entirely and force an explicit tool read before any mutation.
        lines = [part for part in lines
                 if not (isinstance(part, ContextBlock) and part.name == "mappa canvas locale")]
        lines.append("Mappa canvas non inclusa per intero nel budget: usa il tool map prima di modificare.")
        assembled = assemble(lines, settings.agent_scope_context_budget_tokens)
    logger.info("contesto di scope %s: %s", scope_type, assembled.report.as_log())
    note_context_fingerprint(assembled.report.fingerprint)
    return assembled.text


def build_turn_context_prompt(state: dict) -> str:
    """Cio' che il turno decide: postura e azione in attesa di conferma.

    Non sta nel prompt di scope: cambia a ogni turno, e va dopo la
    conversazione (il perche' in `backend.agent.build_context_messages`).
    """
    sections: list[str] = []
    posture = state.get("detected_posture") or (
        state.get("posture") if state.get("posture") not in {None, "auto"} else None
    )
    if posture:
        from backend.graphs.routing_contracts import POSTURE_GUIDE

        if posture in POSTURE_GUIDE:
            sections.append(f"postura: {posture}\nLavora con questa postura: {POSTURE_GUIDE[posture]}.")

    pending = state.get("pending_action")
    if pending:
        resolver = (
            "confirm_workspace_write"
            if pending.get("action") == "workspace_write"
            else "manage_consultant_memory"
        )
        sections.append("\n".join([
            "AZIONE IN ATTESA DI CONFERMA su questa conversazione.",
            f"tipo: {pending.get('action')}",
            "oggetto:",
            # Fuori dal budget dello scope: il tetto lo mette qui.
            _state_value_to_text(pending.get("preview") or "", MAX_STATE_ARTIFACT_CHARS),
            "Se il consulente conferma o rifiuta, chiama subito "
            f"{resolver}(operation='confirm'|'cancel'). "
            "L'oggetto e' gia' congelato: non richiederlo, non ricostruirlo dal "
            "testo e non ripetere la domanda.",
        ]))
    return "\n\n".join(sections)


def tool_scope_type(scope_type: str | None) -> AgentScopeType:
    if scope_type in VALID_AGENT_SCOPE_TYPES:
        return scope_type
    return "consultant"


def _process_review_text(value) -> str | None:
    """Il ProcessUnderstanding reso in prosa, o None se lo stato non lo regge.

    Con None chi chiama mette il JSON intero: un piano che non si rende non
    sparisce dal prompt.
    """
    if not value:
        return None
    from pydantic import ValidationError

    from backend.process_understanding import ProcessUnderstanding, render_process_review

    try:
        understanding = (
            value if isinstance(value, ProcessUnderstanding) else ProcessUnderstanding.model_validate(value)
        )
    except ValidationError:
        logger.warning("piano del processo non rendibile in prosa: resta il JSON")
        return None
    return render_process_review(understanding) or None


def _state_value_to_text(value, max_chars: int) -> str:
    if isinstance(value, str):
        text = value
    elif isinstance(value, BaseModel):
        text = value.model_dump_json(indent=2)
    else:
        text = json.dumps(value, ensure_ascii=False, indent=2)

    if len(text) <= max_chars:
        return text

    return text[:max_chars] + "\n...[troncato]"
