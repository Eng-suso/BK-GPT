from __future__ import annotations

import json
import time
from contextlib import nullcontext
from queue import Empty, Queue
from threading import Event
from threading import Lock
from threading import Thread
from typing import Any, Iterator, TypedDict
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

from backend.agent import NODE_TASKS, SUMMARY_NODE, TURN_CONTEXT_NODE, get_agent, normalize_model_name
from backend.agent_checkpoint import agent_checkpoint_thread_id
from backend.agents.context_budget import collect_context_fingerprints, latest_context_fingerprint
from backend.agents.chat_mode import bind_active_mode
from backend.agents.primary_scope import agent_scope_state
from backend.agents.run_context import bind_active_thread, bind_turn_writes
from backend.graphs.agent_plan import PLAN_KEY, plan_progress
from backend.agents.scope_guard import bind_active_scope
from backend.llm import LlmTask, OperationKind, adopt, new_operation, record_streamed_usage
from backend.llm_streaming import (
    INTERNAL_STREAM_METADATA_KEY,
    INTERNAL_STREAM_METADATA_VALUE,
    TURN_METERED_TAG,
)
from backend.private_logs import Plain
from backend.rate_limits import current_place
from backend.schemas.api import AgentStreamEvent, ApiError, TraceContext
from backend.services.agent_progress import (
    DRAFTING,
    RECORDING,
    UNDERSTANDING,
    ProgressNarrator,
    ProgressPhase,
    bind_progress_sink,
)
from backend.schemas.chat import (
    DEFAULT_CHAT_MODE,
    DEFAULT_REASONING_EFFORT,
    PROVIDER_REASONING_EFFORT,
    CanvasChatScope,
    ChatAttachment,
    ChatMode,
    ChatScope,
    ReasoningEffort,
    chat_scope_key,
)
from backend.services.thread_lock import get_thread_lock
from backend.services.trace_recorder import elapsed_ms, new_trace_context, trace_event
from backend.workspace_services.project_tracking import track_turn
from backend.settings import (
    effective_langsmith_model_name,
    langsmith_metadata,
    langsmith_tags,
    langsmith_tracing_enabled,
    settings,
)

try:
    import langsmith as ls
except ImportError:  # pragma: no cover - langsmith is provided by LangChain deps.
    ls = None


THREAD_LOCK_TIMEOUT_SECONDS = 30
#: L'evento che dice che la risposta e' finita, anche se il turno non lo e' ancora.
ANSWER_COMPLETE = "answer_complete"
# Il ciclo di lettura della coda si sveglia per accorgersi che il worker e' morto
# senza sentinella. Non e' piu' un battito che genera testo: il progresso esce
# quando cambia la fase, non allo scadere di un timer.
QUEUE_POLL_SECONDS = 1.0
# Ogni quanto, senza altri eventi, lo stream manda un segno di vita.
KEEPALIVE_SECONDS = 15.0
# Agent work is visible by default. These two sets are the exceptions, so a node
# added to a graph reports progress without anyone remembering to register it -
# the previous allow-list of 44 node names silently swallowed every new node.
#
# Nodes whose work is plumbing, not the agent's answer: context loaders, routers,
# loop evaluators. They emit nothing.
INTERNAL_AGENT_NODES = {
    SUMMARY_NODE,
    TURN_CONTEXT_NODE,
    "load_process_context",
    "load_canvas_context",
    "ensure_current_plan",
    "load_context",
    "load_workspace_records",
    "load_project_context",
    "consulting_router",
    "consult_router",
    "project_router",
    "process_router",
    "register_message_evidence",
    "evaluate_plan_review",
    "evaluate_process_iteration",
    "evaluate_canvas_completion",
    "refresh_canvas_context_after_work",
}

# Nodes that report progress but whose token stream is not an answer to the user:
# a router's structured decision, a subgraph wrapper replaying its child's tokens.
#
# `agent.stream(...)` gira con `subgraphs=True`: i token arrivano anche dai nodi
# dei sotto-grafi, attribuiti al nodo che li scrive, ed e' cosi' che la risposta
# esce parola per parola. Cio' che non deve essere letto va tenuto fuori dallo
# stream alla fonte, con `unstreamed_config` (tag `nostream`): vedi
# `findings_channel` in `build_tool_chat_subgraph` e il nodo `process_report`.
# Filtrarlo qui non basta: LangGraph lo darebbe per consegnato e non
# riconsegnerebbe il messaggio a fine nodo.
NON_DELTA_AGENT_NODES = {
    "canvas_router",
    "patch_edit_subgraph",
    "construction_subgraph",
    "layout_subgraph",
    "validation_subgraph",
}


def is_internal_agent_node(node_name: str) -> bool:
    """Determine whether an agent node should be excluded from the user-visible stream.
    
    Args:
        node_name (str): Untrusted node name to classify.
    
    Returns:
        bool: `True` if the node is an internal node or ends with ``"_tools"``,
            `False` otherwise.
    """
    return node_name in INTERNAL_AGENT_NODES or node_name == "tools" or node_name.endswith("_tools")


def _canvas_base_versions(scope: ChatScope | None) -> dict[str, int | None]:
    """La versione da cui viene l'XML del canvas mandato con il messaggio.

    `null` esplicito vale "nessuna versione": il diagramma iniziale. Un client
    che il campo non lo manda resta sul solo controllo dell'istante.
    """
    if (
        isinstance(scope, CanvasChatScope)
        and scope.current_bpmn_xml
        and "current_bpmn_version_id" in scope.model_fields_set
    ):
        return {scope.bpmn_model_id: scope.current_bpmn_version_id}
    return {}


def merge_usage_metadata(
    totals: dict[str, Any],
    usage_metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    if not usage_metadata:
        return totals

    for key, value in usage_metadata.items():
        if isinstance(value, bool):
            continue

        if isinstance(value, int | float):
            totals[key] = totals.get(key, 0) + value
            continue

        if isinstance(value, dict):
            nested = totals.setdefault(key, {})
            if isinstance(nested, dict):
                merge_usage_metadata(nested, value)

    return totals


def task_for_node(node_name: str) -> LlmTask:
    """Quale compito ha speso, dato il nodo del grafo che stremava.

    L'instradamento ha un profilo suo (512 token in uscita, nessun
    ragionamento) e nel registro resta distinto dal turno: sommarli renderebbe
    invisibile il piu' economico dei due proprio mentre si decide quanto farlo
    ragionare. Il nome del nodo arriva da `backend.agent`, cosi' un rename non
    puo' far ricadere l'instradamento dentro il turno senza che niente si rompa.
    """
    return NODE_TASKS.get(node_name, LlmTask.CHAT_TURN)


def prompt_version_for(task: LlmTask) -> str | None:
    """La versione del prompt che ha girato, per il compito dato (L5).

    I due compiti di un turno hanno due prompt diversi e vanno versionati
    separatamente. Quello del turno e' la **memoria procedurale**, cioe' un file
    che cresce mentre il prodotto impara: e' l'unico prompt del sistema che
    cambia senza che nessuno modifichi il codice, ed e' esattamente per questo
    che la sua versione nel registro conta piu' delle altre.

    Best-effort: se il file non si legge, la riga di consumo si scrive lo stesso
    senza versione. La contabilita' di un turno non e' un buon motivo per non
    rispondere al consulente.
    """
    from backend.llm.prompts import prompt_version

    try:
        if task is LlmTask.CONTEXT_ROUTING:
            from backend.agent import routing_prompt_text

            return prompt_version(task.value, routing_prompt_text())
        if task is LlmTask.THREAD_SUMMARY:
            # Il riassunto non legge la memoria procedurale: dargli la sua
            # versione direbbe che un prompt mai mandato ha cambiato la spesa.
            return None

        from backend.agent import load_procedural_memory

        return prompt_version(task.value, load_procedural_memory())
    except Exception:  # noqa: BLE001 - una versione mancante non vale un turno
        # Si perde la versione, non la riga - ma non in silenzio: il contatore e'
        # lo stesso posto in cui il gateway dichiara le righe che non riesce a
        # scrivere.
        from backend.services import degradation_counters

        degradation_counters.bump("llm_usage", "prompt_version_unavailable", detail=Plain(task.value))
        return None


class UnstreamedUsageMeter(BaseCallbackHandler):
    """Conta la spesa delle chiamate della chat che non passano dallo stream.

    Le chiamate con `unstreamed_config` (tag `nostream`: le passate degli
    specialisti, la prima stesura del rapporto) LangGraph non le inoltra nello
    stream del turno, quindi il loro `usage_metadata` non arriva dove il turno
    somma i token. Pagate lo sono lo stesso, e contano per il limite di spesa
    della persona: le si legge qui, a chiamata finita, per nodo.

    Solo quelle: le altre le conta gia' lo stream, e contarle due volte
    gonfierebbe il registro.
    """

    def __init__(self) -> None:
        self._nodes: dict[UUID, str] = {}
        self._lock = Lock()
        self.usage_by_node: dict[str, dict[str, Any]] = {}

    def on_chat_model_start(self, serialized, messages, *, run_id, tags=None, metadata=None, **kwargs):
        from langgraph.constants import TAG_NOSTREAM

        tags = tags or []
        if TAG_NOSTREAM in tags and TURN_METERED_TAG in tags:
            with self._lock:
                self._nodes[run_id] = str((metadata or {}).get("langgraph_node") or "")

    def on_llm_end(self, response, *, run_id, **kwargs):
        with self._lock:
            node = self._nodes.pop(run_id, None)
        if node is None:
            return
        for generations in getattr(response, "generations", None) or []:
            for generation in generations:
                usage = getattr(getattr(generation, "message", None), "usage_metadata", None)
                if usage:
                    with self._lock:
                        merge_usage_metadata(self.usage_by_node.setdefault(node, {}), dict(usage))

    def on_llm_error(self, error, *, run_id, **kwargs):
        with self._lock:
            self._nodes.pop(run_id, None)


def record_turn_usage(
    usage_by_node: dict[str, dict[str, Any]],
    *,
    model: str,
    elapsed_seconds: float,
    reasoning_effort: str | None = None,
    context_fingerprint: str | None = None,
) -> None:
    """Scrive nel registro la spesa di un turno, una riga per compito.

    I nodi sono tanti ma i compiti sono due: l'instradamento e tutto il resto.
    Si sommano per compito prima di scrivere, altrimenti un turno lascerebbe
    una riga per nodo e "quanto costa un turno di chat" tornerebbe a essere una
    ricostruzione invece di una somma.

    Il modello e' quello che ha girato davvero: la chat e' l'unico compito in
    cui lo sceglie il consulente, e il default del profilo sarebbe una
    supposizione su cui poi si stima un costo.

    La durata la riceve solo il turno. Di quanto sia durata la parte
    dell'instradamento non sappiamo niente - i pezzi arrivano mescolati in un
    solo stream - e scriverci la durata dell'intero turno sarebbe un numero
    plausibile e falso, cioe' il tipo di numero su cui poi si fanno i budget.

    L'impronta del contesto, per la stessa ragione, la riceve solo il turno:
    l'instradamento il contesto di scope non lo vede.
    """
    if not usage_by_node:
        return

    per_task: dict[LlmTask, dict[str, Any]] = {}
    for node_name, usage in usage_by_node.items():
        merge_usage_metadata(per_task.setdefault(task_for_node(node_name), {}), usage)

    for task, usage in per_task.items():
        record_streamed_usage(
            task,
            usage,
            model=model,
            duration_ms=int(elapsed_seconds * 1000) if task is LlmTask.CHAT_TURN else 0,
            prompt_version=prompt_version_for(task),
            reasoning_effort=reasoning_effort if task is LlmTask.CHAT_TURN else None,
            context_fingerprint=context_fingerprint if task is LlmTask.CHAT_TURN else None,
        )


def message_content_to_text(content) -> str:
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts = []

        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text") or item.get("content") or ""))

        return "".join(parts)

    return str(content or "")


def is_internal_stream_metadata(metadata: dict[str, Any]) -> bool:
    if metadata.get(INTERNAL_STREAM_METADATA_KEY) == INTERNAL_STREAM_METADATA_VALUE:
        return True

    nested = metadata.get("metadata")
    if isinstance(nested, dict) and nested.get(INTERNAL_STREAM_METADATA_KEY) == INTERNAL_STREAM_METADATA_VALUE:
        return True

    return _has_tag(metadata, INTERNAL_STREAM_METADATA_VALUE)


USAGE_LIMIT_CODE = "usage_limit_reached"


def usage_limit_error(context: TraceContext) -> ApiError | None:
    """L'errore da mostrare se il consulente ha esaurito il suo limite d'uso."""
    from backend.llm import current_user_id
    from backend.llm.budget import UsageLimitReached, check

    try:
        check(current_user_id())
    except UsageLimitReached as exc:
        return ApiError(
            code=USAGE_LIMIT_CODE,
            message=str(exc),
            detail=f"window={exc.window}",
            request_id=context.request_id,
            trace_id=context.trace_id,
            origin="agent",
            retryable=False,
        )
    return None


def is_turn_metered(metadata: dict[str, Any]) -> bool:
    """Se il pezzo viene da un client della chat, la cui spesa la scrive il turno.

    Un tool della chat che chiama `llm.run()` gira dentro il grafo, e LangGraph
    ne inoltra i pezzi nello stream del turno con i loro `usage_metadata`; il
    gateway pero' ha gia' scritto la riga del suo compito. Il turno somma solo i
    client che non registrano da se', e li riconosce dal tag.
    """
    return _has_tag(metadata, TURN_METERED_TAG)


def _has_tag(metadata: dict[str, Any], tag: str) -> bool:
    tags = metadata.get("tags")
    return isinstance(tags, list) and tag in tags


def progress_event(
    *,
    context: TraceContext,
    thread_id: str,
    payload: dict | None,
) -> AgentStreamEvent | None:
    """Confeziona un cambio di fase come evento di stream, o niente se non c'e'.

    Il nodo non viaggia nell'evento: il consulente non deve mai leggere un nome
    interno, e il livello di traccia lo riporta comunque a parte.
    """
    if not payload:
        return None

    return AgentStreamEvent(
        type="activity",
        request_id=context.request_id,
        trace_id=context.trace_id,
        thread_id=thread_id,
        message=payload["label"],
        payload=payload,
    )


def normalize_stream_event(event: Any) -> tuple[str, Any]:
    """Riporta un elemento dello stream a ``(modo, payload)``.

    Con piu' `stream_mode` LangGraph antepone il nome del modo; con
    `subgraphs=True` antepone anche lo spazio del sotto-grafo
    (``(namespace, modo, payload)``); con un modo solo consegna direttamente la
    coppia ``(chunk, metadata)``. Gli agenti finti dei test usano ancora la
    forma corta, e devono continuare a funzionare.
    """
    if (
        isinstance(event, tuple)
        and len(event) == 3
        and isinstance(event[0], tuple)
        and isinstance(event[1], str)
    ):
        return event[1], event[2]

    if (
        isinstance(event, tuple)
        and len(event) == 2
        and isinstance(event[0], str)
        and event[0] in {"messages", "updates", "values", "custom", "debug"}
    ):
        return event[0], event[1]

    if isinstance(event, tuple) and len(event) == 2:
        return "messages", event

    return "messages", (event, {})


def stream_namespace(event: Any) -> tuple | None:
    """Lo spazio del sotto-grafo da cui viene l'evento: `()` il grafo esterno.

    `None` se l'evento non lo dice (un modo solo, o gli agenti finti dei test).
    """
    if isinstance(event, tuple) and len(event) == 3 and isinstance(event[0], tuple):
        return event[0]
    return None


def tool_calls_in_update(update: Any) -> list[dict]:
    """Raccoglie le chiamate a tool contenute in un aggiornamento di stato.

    LangGraph consegna gli update come mappa nodo -> stato parziale, e i
    sottografi possono annidarli. La ricerca e' strutturale invece che per
    percorso noto, cosi' un grafo nuovo non smette di raccontare cosa fa.

    Args:
        update: Aggiornamento di stato emesso dal grafo.

    Returns:
        list[dict]: Chiamate trovate, ognuna con ``name``, ``args`` e ``id``.
    """
    found: list[dict] = []

    def walk(value: Any, depth: int = 0) -> None:
        if depth > 4:
            return

        if isinstance(value, dict):
            for item in value.values():
                walk(item, depth + 1)
            return

        if isinstance(value, list | tuple):
            for item in value:
                walk(item, depth + 1)
            return

        calls = getattr(value, "tool_calls", None)
        if not calls:
            return

        for call in calls:
            if isinstance(call, dict):
                found.append(
                    {"name": call.get("name"), "args": call.get("args"), "id": call.get("id")}
                )
            else:
                found.append(
                    {
                        "name": getattr(call, "name", None),
                        "args": getattr(call, "args", None),
                        "id": getattr(call, "id", None),
                    }
                )

    walk(update)
    return found


class ChatScopeFields(TypedDict):
    """Colonne di ambito di una sessione di chat, in `create_chat_session`."""

    scope_type: str
    project_id: str | None
    process_id: str | None
    bpmn_model_id: str | None
    scope_key: str


def scope_fields(scope: ChatScope | None) -> ChatScopeFields:
    if isinstance(scope, CanvasChatScope) and (scope.review_node_id or scope.review_base_revision):
        from backend.workspace_services.task_review_context import read_task_review_context

        read_task_review_context(scope)
    key = chat_scope_key(scope)

    if scope is None:
        return {
            "scope_type": "consultant",
            "project_id": None,
            "process_id": None,
            "bpmn_model_id": None,
            "scope_key": key,
        }

    return {
        "scope_type": scope.type,
        "project_id": getattr(scope, "project_id", None),
        "process_id": getattr(scope, "process_id", None),
        "bpmn_model_id": getattr(scope, "bpmn_model_id", None),
        "scope_key": key,
    }


def build_trace_context(
    *,
    thread_id: str,
    model_name: str | None,
    scope: ChatScope | None,
) -> TraceContext:
    """Build trace metadata for a request and its scoped checkpoint thread.
    
    Args:
        thread_id (str): Untrusted request thread identifier.
        model_name (str | None): Model name to associate with the trace.
        scope (ChatScope | None): Optional scope used to derive scope type, scope key,
            and checkpoint thread identity.
    
    Returns:
        TraceContext: Trace context containing the request thread, scoped checkpoint
            thread, scope metadata, and model name.
    """
    fields = scope_fields(scope)
    checkpoint_thread_id = agent_checkpoint_thread_id(thread_id, fields["scope_key"])
    return new_trace_context(
        thread_id=thread_id,
        checkpoint_thread_id=checkpoint_thread_id,
        scope_type=fields["scope_type"],
        scope_key=fields["scope_key"],
        model_name=model_name,
    )


def _latest_user_message(messages: list[dict]) -> str:
    """Extract the most recent user message content.
    
    Args:
        messages (list[dict]): Untrusted message records to search in reverse order.
    
    Returns:
        str: The stripped content of the most recent user or human message, or an
            empty string when no such message exists.
    """
    for message in reversed(messages or []):
        role = message.get("role") or message.get("type")
        if role in {"user", "human"}:
            return str(message.get("content") or "").strip()
    return ""


def fake_agent_events(
    *,
    thread_id: str,
    messages: list[dict],
    scope: ChatScope | None,
    context: TraceContext,
) -> Iterator[AgentStreamEvent]:
    """Emits a deterministic fake agent stream without invoking an agent graph or language model.
    
    The stream preserves the standard event sequence: start, request-start trace,
    node, token deltas, and request-end trace. It uses the supplied scope and trace
    context consistently across all events and performs no external side effects or
    persistence.
    
    Args:
        thread_id (str): Untrusted thread identifier included in each emitted event.
        messages (list[dict]): Untrusted input messages used to identify the latest
            user message.
        scope (ChatScope | None): Optional scope associated with the request.
        context (TraceContext): Request and trace identifiers attached to each event.
    
    Returns:
        Iterator[AgentStreamEvent]: Deterministic fake agent stream events.
    """
    fields = scope_fields(scope)
    user_text = _latest_user_message(messages)
    reply = (
        f"[fake-llm] Ricevuto in scope '{fields['scope_type']}'. "
        f"Messaggio: {user_text or '(vuoto)'}"
    )

    yield AgentStreamEvent(
        type="start",
        request_id=context.request_id,
        trace_id=context.trace_id,
        thread_id=thread_id,
        payload={
            "scope_type": fields["scope_type"],
            "scope_key": fields["scope_key"],
            "fake_llm": True,
        },
    )
    yield AgentStreamEvent(
        type="trace",
        request_id=context.request_id,
        trace_id=context.trace_id,
        thread_id=thread_id,
        payload=trace_event(context, "request_start", message="Fake agent stream started.").model_dump(),
    )
    yield AgentStreamEvent(
        type="node",
        request_id=context.request_id,
        trace_id=context.trace_id,
        thread_id=thread_id,
        node="fake_agent",
        payload=trace_event(context, "node", node="fake_agent", message="Fake agent node.").model_dump(),
    )
    for token in reply.split(" "):
        yield AgentStreamEvent(
            type="delta",
            request_id=context.request_id,
            trace_id=context.trace_id,
            thread_id=thread_id,
            node="fake_agent",
            content=token + " ",
        )
    yield AgentStreamEvent(
        type="trace",
        request_id=context.request_id,
        trace_id=context.trace_id,
        thread_id=thread_id,
        payload=trace_event(context, "request_end", message="Fake agent stream completed.").model_dump(),
    )


def detected_posture(update: Any) -> str | None:
    """La postura rilevata dal router, se questo aggiornamento di stato la porta.

    Gli aggiornamenti arrivano come `{nodo: stato}`; i sotto-grafi restituiscono
    il loro stato intero, quindi la chiave puo' stare un livello sotto.
    """
    if not isinstance(update, dict):
        return None
    value = update.get("detected_posture")
    if isinstance(value, str) and value:
        return value
    for nested in update.values():
        if isinstance(nested, dict):
            value = nested.get("detected_posture")
            if isinstance(value, str) and value:
                return value
    return None

def plan_in_update(update: Any) -> list[dict] | None:
    """Il piano del compito, se questo aggiornamento lo porta da un nodo dei tool.

    Solo il nodo dei tool che ha eseguito `plan_update` conta: l'update di un
    sotto-grafo che ritorna porta di nuovo il suo stato intero, e rimostrarlo
    sostituirebbe il piano dell'agente che sta lavorando adesso (per esempio
    il Canvas dentro un turno di processo). Quando un nodo scrive piu' volte lo
    stesso canale nello stesso passo, LangGraph consegna una lista di update
    parziali invece di un dizionario.
    """
    if not isinstance(update, dict):
        return None
    for node, value in update.items():
        if not (node == "tools" or str(node).endswith("_tools")):
            continue
        parts = value if isinstance(value, list | tuple) else [value]
        for part in reversed(parts):
            plan = part.get(PLAN_KEY) if isinstance(part, dict) else None
            if isinstance(plan, list) and plan:
                return [step for step in plan if isinstance(step, dict)]
    return None


def _question_text(messages: list[dict]) -> str:
    """L'ultimo messaggio del consulente in questo turno."""
    for message in reversed(messages):
        if message.get("role") == "user":
            return message_content_to_text(message.get("content", ""))
    return ""


def stream_agent_events(
    *,
    thread_id: str,
    model_name: str | None,
    messages: list[dict],
    scope: ChatScope | None = None,
    chat_mode: ChatMode | None = None,
    posture: str = "auto",
    attachments: list[ChatAttachment] | None = None,
    reasoning_effort: ReasoningEffort = DEFAULT_REASONING_EFFORT,
    trace_context: TraceContext | None = None,
    emit_activity: bool = True,
) -> Iterator[AgentStreamEvent]:
    """
    Stream scoped agent responses as structured events.
    
    The stream enforces one active request per scoped checkpoint thread and may persist
    agent checkpoint state. Busy sessions produce retryable error events; agent
    execution failures produce non-retryable error events.
    
    Args:
        thread_id: (Untrusted input.) Conversation identifier.
        model_name: (Untrusted input.) Requested model name, or ``None`` for the
            default model.
        messages: (Untrusted input.) Conversation messages supplied to the agent.
        scope: (Untrusted input.) Optional scope used to select the agent and
            checkpoint namespace.
        chat_mode: (Untrusted input.) Optional chat mode for the agent execution.
        reasoning_effort: (Untrusted input.) Quanto il modello deve pensare prima
            di rispondere, scelto dal consulente per questo turno.
        attachments: (Untrusted input.) Optional attachments associated with the
            request.
        trace_context: Optional context used for emitted trace and lifecycle events.
        emit_activity: Whether to emit activity progress events while the agent runs.
    
    Yields:
        AgentStreamEvent: Lifecycle, node, text-delta, usage, trace, activity,
            warning, or error events.
    """
    fields = scope_fields(scope)
    if isinstance(scope, CanvasChatScope) and scope.review_node_id:
        chat_mode = "conversation"
    selected_model = normalize_model_name(model_name)
    checkpoint_thread_id = agent_checkpoint_thread_id(thread_id, fields["scope_key"])
    context = trace_context or new_trace_context(
        thread_id=thread_id,
        checkpoint_thread_id=checkpoint_thread_id,
        scope_type=fields["scope_type"],
        scope_key=fields["scope_key"],
        model_name=model_name,
    )

    if settings.delir_fake_llm:
        yield from fake_agent_events(
            thread_id=thread_id,
            messages=messages,
            scope=scope,
            context=context,
        )
        return

    agent = get_agent(
        selected_model,
        scope_type=fields["scope_type"],
        reasoning_effort=reasoning_effort,
    )
    thread_lock = get_thread_lock(checkpoint_thread_id)
    last_node = None
    first_token_recorded = False
    usage_totals: dict[str, Any] = {}
    # Gli stessi token, tenuti separati per nodo: il turno e l'instradamento sono
    # due compiti con due profili, e sommarli renderebbe invisibile il piu'
    # economico dei due proprio mentre si decide quanto farlo ragionare.
    usage_by_node: dict[str, dict[str, Any]] = {}
    unstreamed_meter = UnstreamedUsageMeter()
    narrator = ProgressNarrator()
    run_tags = langsmith_tags(
        "consultant-chat",
        f"scope:{fields['scope_type']}",
        f"scope_key:{fields['scope_key']}",
    )
    run_metadata = {
        **langsmith_metadata(
            selected_model,
            thread_id=thread_id,
            session_id=thread_id,
            conversation_id=thread_id,
            checkpoint_thread_id=checkpoint_thread_id,
            scope_type=fields["scope_type"],
            scope_key=fields["scope_key"],
            trace_id=context.trace_id,
            request_id=context.request_id,
        ),
        "delir_requested_model_name": model_name or "",
        "delir_model_name": selected_model,
        "delir_effective_langsmith_model_name": effective_langsmith_model_name(selected_model),
    }

    yield AgentStreamEvent(
        type="start",
        request_id=context.request_id,
        trace_id=context.trace_id,
        thread_id=thread_id,
        payload={
            "scope_type": fields["scope_type"],
            "scope_key": fields["scope_key"],
            "chat_mode": chat_mode or DEFAULT_CHAT_MODE,
            "posture": posture,
            "checkpoint_thread_id": checkpoint_thread_id,
        },
    )
    yield AgentStreamEvent(
        type="trace",
        request_id=context.request_id,
        trace_id=context.trace_id,
        thread_id=thread_id,
        payload=trace_event(context, "request_start", message="Agent stream started.").model_dump(),
    )

    # Il limite d'uso si guarda qui, all'inizio: un turno iniziato finisce sempre
    # (fermarlo a meta' butterebbe la spesa gia' fatta). Si ferma il prossimo.
    limit_error = usage_limit_error(context)
    if limit_error is not None:
        yield AgentStreamEvent(
            type="error",
            request_id=context.request_id,
            trace_id=context.trace_id,
            thread_id=thread_id,
            error=limit_error,
        )
        return

    acquired = thread_lock.acquire(timeout=THREAD_LOCK_TIMEOUT_SECONDS)
    if not acquired:
        # PROCESS-V2-14: questo non e' un backend caduto, ed e' l'unica cosa che
        # il consulente deve capire. Il turno precedente su questa conversazione
        # sta ancora lavorando: il messaggio lo dice, e `retryable` lascia
        # riprovare senza ricaricare niente.
        error = ApiError(
            code="agent_thread_busy",
            message=(
                "Il turno precedente di questa conversazione sta ancora "
                "lavorando. Aspetta che finisca e reinvia: il backend risponde."
            ),
            detail="A previous request is still running for this checkpoint thread.",
            request_id=context.request_id,
            trace_id=context.trace_id,
            origin="agent",
            retryable=True,
        )
        yield AgentStreamEvent(
            type="error",
            request_id=context.request_id,
            trace_id=context.trace_id,
            thread_id=thread_id,
            error=error,
        )
        yield AgentStreamEvent(
            type="trace",
            request_id=context.request_id,
            trace_id=context.trace_id,
            thread_id=thread_id,
            payload=trace_event(
                context,
                "error",
                status="error",
                message=error.message,
                payload=error.model_dump(),
            ).model_dump(),
        )
        return

    output_queue: Queue[AgentStreamEvent | None] = Queue()
    # PROCESS-V2-14: chi legge questo stream puo' sparire prima della fine - la
    # connessione cade, il consulente cambia pagina, il client annulla. Il lock
    # del thread di checkpoint pero' vive nel worker, e finche' il worker macina
    # passate nessun altro turno puo' partire su questa conversazione: il
    # messaggio dopo trovava "sessione occupata" e sembrava un backend spento.
    # Qui il worker viene a sapere che non c'e' piu' nessuno, e si ferma.
    consumer_gone = Event()

    def enqueue(event: AgentStreamEvent) -> None:
        output_queue.put(event)

    narrator_lock = Lock()

    def announce_phase(phase: ProgressPhase) -> None:
        """Una fase annunciata da un lavoro lungo dentro un nodo.

        Puo' arrivare da un thread dell'executor del grafo, mentre il ciclo sugli
        eventi usa lo stesso narratore: il lock tiene coerente la fase corrente.
        """
        if not emit_activity:
            return
        with narrator_lock:
            payload = narrator.enter(phase)
        progress = progress_event(context=context, thread_id=thread_id, payload=payload)
        if progress is not None:
            enqueue(progress)

    def run_agent_stream() -> None:
        """Run the agent stream and enqueue node, content, usage, completion, or error events.
        
        The active scope, mode, and checkpoint thread remain bound for the duration of
        agent execution. Internal nodes and metadata, as well as non-delta nodes, are
        excluded from content events, while usage is aggregated across streamed
        chunks.
        
        Agent execution failures are converted into non-retryable error and trace
        events rather than propagated. The per-thread lock is always released, and a
        queue sentinel is always emitted to signal stream termination. This function
        does not persist results.
        """
        nonlocal last_node, first_token_recorded, usage_totals, usage_by_node
        started_at = time.monotonic()
        answer: list[str] = []
        tracing_context = (
            ls.tracing_context(
                enabled=True,
                project_name=settings.langsmith_project,
                tags=run_tags,
                metadata=run_metadata,
            )
            if ls is not None and langsmith_tracing_enabled()
            else nullcontext()
        )

        try:
            with (
                tracing_context,
                bind_active_scope(scope),
                bind_active_mode(chat_mode),
                bind_active_thread(checkpoint_thread_id),
                # Un salvataggio del consulente a meta' turno non va sovrascritto.
                bind_turn_writes(_canvas_base_versions(scope)),
                bind_progress_sink(announce_phase),
            ):
                def trace_stream_event(kind: str, *, message: str, payload: dict) -> AgentStreamEvent:
                    return AgentStreamEvent(
                        type="trace",
                        request_id=context.request_id,
                        trace_id=context.trace_id,
                        thread_id=thread_id,
                        payload=trace_event(context, kind, message=message, payload=payload).model_dump(),
                    )

                announced_posture: str | None = None
                announced_plan: list[dict] | None = None
                events = agent.stream(
                    {
                        "messages": messages,
                        **agent_scope_state(
                            scope,
                            chat_mode,
                            attachments,
                            thread_id=checkpoint_thread_id,
                            posture=posture,
                        ),
                    },
                    config={
                        "configurable": {
                            "thread_id": checkpoint_thread_id,
                        },
                        "run_id": UUID(context.trace_id),
                        "run_name": "DeliR scoped agent",
                        "tags": run_tags,
                        "metadata": run_metadata,
                        "callbacks": [unstreamed_meter],
                    },
                    # "updates" porta le chiamate a tool: senza questo modo il
                    # consulente resta al buio proprio mentre l'agente cerca in
                    # memoria o rilegge le fonti, che e' l'attesa piu' lunga.
                    stream_mode=["messages", "updates"],
                    # Senza, i token scritti dentro un sotto-grafo (la risposta
                    # del consulente, del progetto, del processo) arrivano in un
                    # blocco solo a fine turno: lo schermo resta fermo per tutto
                    # il ragionamento (docs/load-test/README.md).
                    subgraphs=True,
                )
                announced_tool_calls: set[str] = set()

                for event in events:
                    if consumer_gone.is_set():
                        # Uscire dal `for` chiude il generatore del grafo: le
                        # passate in corso si fermano e il `finally` qui sotto
                        # libera il lock invece di tenerlo fino a fine giro.
                        break

                    stream_mode_name, payload = normalize_stream_event(event)
                    namespace = stream_namespace(event)

                    if stream_mode_name == "updates":
                        posture_seen = detected_posture(payload)
                        if posture_seen and posture_seen != announced_posture:
                            # La postura con cui il router ha letto la richiesta:
                            # la UI la mostra nel selettore ("Discover · auto").
                            announced_posture = posture_seen
                            enqueue(
                                trace_stream_event(
                                    "posture",
                                    message=f"Postura: {posture_seen}",
                                    payload={"posture": posture_seen, "requested": posture},
                                )
                            )
                        plan_seen = plan_in_update(payload)
                        if plan_seen and plan_seen != announced_plan:
                            # Il piano del compito: la UI lo mostra e lo aggiorna
                            # a ogni passo spuntato.
                            announced_plan = plan_seen
                            done, total = plan_progress(plan_seen)
                            enqueue(
                                trace_stream_event(
                                    "plan",
                                    message=f"Piano: {done} passi fatti su {total}",
                                    payload={"steps": plan_seen},
                                )
                            )
                        # Al livello piu' esterno l'update di un sotto-grafo porta
                        # tutto lo storico della conversazione, chiamate dei turni
                        # passati comprese: raccontarle ora riporterebbe la UI a
                        # una fase finita. Le chiamate di questo turno arrivano
                        # gia' dall'interno del sotto-grafo, mentre succedono.
                        if emit_activity and namespace != ():
                            for call in tool_calls_in_update(payload):
                                key = call.get("id") or json.dumps(
                                    [call.get("name"), call.get("args")], sort_keys=True, default=str
                                )
                                if key in announced_tool_calls:
                                    continue
                                announced_tool_calls.add(key)
                                progress = progress_event(
                                    context=context,
                                    thread_id=thread_id,
                                    payload=narrator.enter_for_tool(
                                        call["name"], call["args"]
                                    ),
                                )
                                if progress is not None:
                                    enqueue(progress)
                        continue

                    chunk, metadata = payload

                    node_name = metadata.get("langgraph_node")

                    is_model_chunk = getattr(chunk, "type", None) in {"AIMessageChunk", "ai"}
                    chunk_usage = getattr(chunk, "usage_metadata", None) if is_model_chunk else None

                    # I token si contano **prima** del filtro sui nodi interni.
                    # Quel filtro decide cosa il consulente vede, non cosa
                    # abbiamo pagato: l'instradamento e' un nodo interno, e
                    # scartarlo qui lo rendeva spesa invisibile - proprio il
                    # compito che si vorrebbe misurare per decidere se pagargli
                    # del ragionamento.
                    #
                    # Si sommano solo i client della chat: le chiamate del gateway
                    # fatte dentro un tool passano di qui, ma la loro riga l'ha gia'
                    # scritta il gateway.
                    if chunk_usage and is_turn_metered(metadata):
                        merge_usage_metadata(
                            usage_by_node.setdefault(node_name or "", {}),
                            dict(chunk_usage),
                        )

                    if node_name and is_internal_agent_node(node_name):
                        continue

                    if node_name and node_name != last_node:
                        last_node = node_name
                        if emit_activity:
                            progress = progress_event(
                                context=context,
                                thread_id=thread_id,
                                payload=narrator.enter_for_node(node_name),
                            )
                            if progress is not None:
                                enqueue(progress)
                        node_trace = trace_event(
                            context,
                            "node",
                            node=node_name,
                            message=f"Agent entered node: {node_name}",
                        )
                        enqueue(
                            AgentStreamEvent(
                                type="node",
                                request_id=context.request_id,
                                trace_id=context.trace_id,
                                thread_id=thread_id,
                                node=node_name,
                                payload=node_trace.model_dump(),
                            )
                        )

                    if not is_model_chunk:
                        continue

                    # `usage_totals` e' cio' che va al frontend, e resta quello
                    # che era: i soli nodi visibili. Il registro conta a parte,
                    # sopra, perche' le due domande sono diverse.
                    if chunk_usage:
                        merge_usage_metadata(usage_totals, dict(chunk_usage))

                    content = message_content_to_text(getattr(chunk, "content", ""))

                    if is_internal_stream_metadata(metadata):
                        continue

                    if node_name and node_name in NON_DELTA_AGENT_NODES:
                        continue

                    if content and emit_activity:
                        # La risposta ha iniziato a formarsi: la fase e' questa,
                        # qualunque cosa il grafo stia facendo sotto.
                        progress = progress_event(
                            context=context,
                            thread_id=thread_id,
                            payload=narrator.enter(DRAFTING),
                        )
                        if progress is not None:
                            enqueue(progress)

                    if content and not first_token_recorded:
                        first_token_recorded = True
                        first_token_trace = trace_event(
                            context,
                            "first_token",
                            node=node_name,
                            message="First streamed model token received.",
                            payload={"ttft_ms": elapsed_ms(context.trace_id)},
                        )
                        enqueue(
                            AgentStreamEvent(
                                type="trace",
                                request_id=context.request_id,
                                trace_id=context.trace_id,
                                thread_id=thread_id,
                                payload=first_token_trace.model_dump(),
                            )
                        )

                    if content:
                        answer.append(content)
                        enqueue(
                            AgentStreamEvent(
                                type="delta",
                                request_id=context.request_id,
                                trace_id=context.trace_id,
                                thread_id=thread_id,
                                node=node_name,
                                content=content,
                            )
                        )

            if usage_totals:
                enqueue(
                    AgentStreamEvent(
                        type="trace",
                        request_id=context.request_id,
                        trace_id=context.trace_id,
                        thread_id=thread_id,
                        payload=trace_event(
                            context,
                            "usage",
                            message="Aggregated streamed model usage received.",
                            payload={"usage_metadata": usage_totals},
                        ).model_dump(),
                    )
                )

            # La risposta e' intera: chi la archivia lo fa adesso, non dopo la
            # lettura della scheda qui sotto, che dura qualche secondo.
            enqueue(
                AgentStreamEvent(
                    type="trace",
                    request_id=context.request_id,
                    trace_id=context.trace_id,
                    thread_id=thread_id,
                    payload=trace_event(context, ANSWER_COMPLETE, message="Risposta completa.").model_dump(),
                )
            )

            # Solo in autonomia Auto: in Chiedi e Manuale nessuno scrive senza un si'.
            if (chat_mode or DEFAULT_CHAT_MODE) == "agent" and not consumer_gone.is_set():
                updated_projects = track_turn(
                    scope,
                    _question_text(messages),
                    "".join(answer),
                    on_start=lambda: announce_phase(RECORDING),
                )
                if updated_projects:
                    enqueue(
                        AgentStreamEvent(
                            type="trace",
                            request_id=context.request_id,
                            trace_id=context.trace_id,
                            thread_id=thread_id,
                            payload=trace_event(
                                context,
                                "project_tracking",
                                message="Scheda dell'incarico aggiornata.",
                                payload={"projects": updated_projects},
                            ).model_dump(),
                        )
                    )

            enqueue(
                AgentStreamEvent(
                    type="trace",
                    request_id=context.request_id,
                    trace_id=context.trace_id,
                    thread_id=thread_id,
                    payload=trace_event(context, "request_end", message="Agent stream completed.").model_dump(),
                )
            )
        except Exception as exc:
            error = ApiError(
                code="agent_stream_failed",
                message="Errore durante l'esecuzione dell'agente.",
                detail=str(exc),
                request_id=context.request_id,
                trace_id=context.trace_id,
                origin="agent",
                retryable=False,
            )
            enqueue(
                AgentStreamEvent(
                    type="error",
                    request_id=context.request_id,
                    trace_id=context.trace_id,
                    thread_id=thread_id,
                    error=error,
                )
            )
            enqueue(
                AgentStreamEvent(
                    type="trace",
                    request_id=context.request_id,
                    trace_id=context.trace_id,
                    thread_id=thread_id,
                    payload=trace_event(
                        context,
                        "error",
                        status="error",
                        message=error.message,
                        payload=error.model_dump(),
                    ).model_dump(),
                )
            )
        finally:
            # La spesa entra nel registro qui e non sul percorso felice: un turno
            # che fallisce a meta' ha gia' pagato i token che ha consumato, ed e'
            # proprio la spesa che si vuole vedere - quella senza un risultato in
            # mano. Non solleva: la contabilita' non rovina un turno.
            for node, usage in unstreamed_meter.usage_by_node.items():
                merge_usage_metadata(usage_by_node.setdefault(node, {}), usage)
            record_turn_usage(
                usage_by_node,
                model=selected_model,
                elapsed_seconds=time.monotonic() - started_at,
                # Nel registro il livello come l'ha ricevuto il fornitore.
                reasoning_effort=PROVIDER_REASONING_EFFORT.get(reasoning_effort),
                context_fingerprint=latest_context_fingerprint(),
            )
            thread_lock.release()
            output_queue.put(None)

    # Il turno di chat e' un punto d'ingresso: la spesa dell'agente e di ogni
    # strumento che chiama dentro il turno appartiene a questa operazione.
    # Si costruisce qui, dove il tenant e lo scope della richiesta ci sono, e si
    # adotta nel thread: `stream_agent_events` e' un generatore, e legare un
    # ContextVar dentro un generatore lo lascia visibile al chiamante finche'
    # qualcuno non lo chiude. Il lavoro sta comunque tutto nel thread.
    turn = new_operation(
        OperationKind.CHAT_TURN,
        project_id=fields["project_id"],
        process_id=fields["process_id"],
    )

    def run_agent_stream_in_turn() -> None:
        # Il raccoglitore delle impronte del contesto vive quanto il turno: la
        # riga di consumo, scritta alla fine, porta l'ultima.
        try:
            with adopt(turn), collect_context_fingerprints():
                run_agent_stream()
        finally:
            if place is not None:
                place.release()

    worker = Thread(
        target=run_agent_stream_in_turn,
        name=f"delir-agent-stream-{context.request_id}",
        daemon=True,
    )
    # Il posto dell'account resta preso finche' l'agente lavora, anche se il client chiude.
    place = current_place.get()
    if place is not None:
        place.hold()
    worker.start()

    if emit_activity:
        # Il primo aggiornamento parte subito e senza modello: prima si vedeva
        # comparire il progresso solo se il narratore LLM rispondeva in tempo, e
        # spesso il turno finiva prima.
        initial_activity = progress_event(
            context=context,
            thread_id=thread_id,
            payload=narrator.enter(UNDERSTANDING),
        )
        if initial_activity is not None:
            yield initial_activity

    last_emitted = time.monotonic()
    try:
        while True:
            try:
                queued = output_queue.get(timeout=QUEUE_POLL_SECONDS)
            except Empty:
                if not worker.is_alive() and output_queue.empty():
                    break
                if time.monotonic() - last_emitted >= KEEPALIVE_SECONDS:
                    # Un proxy davanti all'app (Cloudflare chiude dopo 100s
                    # senza byte) taglia la risposta mentre l'agente lavora
                    # ancora. Il client ignora gli eventi che non conosce.
                    last_emitted = time.monotonic()
                    yield AgentStreamEvent(
                        type="trace",
                        request_id=context.request_id,
                        trace_id=context.trace_id,
                        thread_id=thread_id,
                        payload={"keepalive": True},
                    )
                continue

            if queued is None:
                break
            last_emitted = time.monotonic()
            yield queued
    finally:
        # Vale sia per la fine normale sia per il `GeneratorExit` di un client
        # che ha chiuso la connessione. Nel primo caso il worker ha gia' finito e
        # il flag non cambia niente; nel secondo e' cio' che gli dice di smettere.
        consumer_gone.set()

    worker.join(timeout=1)

    if worker.is_alive():
        yield AgentStreamEvent(
            type="warning",
            request_id=context.request_id,
            trace_id=context.trace_id,
            thread_id=thread_id,
            message="Agent stream worker still shutting down.",
        )


def stream_agent_deltas(
    *,
    thread_id: str,
    model_name: str | None,
    messages: list[dict],
    scope: ChatScope | None = None,
    chat_mode: ChatMode | None = None,
    posture: str = "auto",
    attachments: list[ChatAttachment] | None = None,
    reasoning_effort: ReasoningEffort = DEFAULT_REASONING_EFFORT,
) -> Iterator[str]:
    """
    Stream text deltas from an agent execution.
    
    Args:
        thread_id: Untrusted thread identifier used for checkpoint isolation.
        model_name: Untrusted model name, or `None` to use the default model.
        messages: Untrusted chat messages supplied to the agent.
        scope: Optional scope used to identify the execution context.
        chat_mode: Optional chat mode for the execution.
        attachments: Untrusted attachments associated with the chat request.
    
    Yields:
        Text content from each streamed agent delta.
    
    Raises:
        RuntimeError: If the agent emits an execution error.
    
    Side Effects:
        Runs the agent and may update its checkpoint state.
    """
    for event in stream_agent_events(
        thread_id=thread_id,
        model_name=model_name,
        messages=messages,
        scope=scope,
        chat_mode=chat_mode,
        posture=posture,
        attachments=attachments,
        reasoning_effort=reasoning_effort,
        emit_activity=False,
    ):
        if event.type == "delta" and event.content:
            yield event.content
        elif event.type == "error" and event.error:
            raise RuntimeError(event.error.message)


def stream_agent_text(
    *,
    thread_id: str,
    model_name: str | None,
    messages: list[dict],
    scope: ChatScope | None = None,
    chat_mode: ChatMode | None = None,
    posture: str = "auto",
    attachments: list[ChatAttachment] | None = None,
    reasoning_effort: ReasoningEffort = DEFAULT_REASONING_EFFORT,
) -> str:
    """Collect the agent's streamed text deltas into a complete response.
    
    Args:
        thread_id: (Untrusted input.) Identifier for the conversation thread.
        model_name: (Untrusted input.) Optional model name used for agent execution.
        messages: (Untrusted input.) Messages supplied to the agent.
        scope: Optional scope used for checkpoint isolation and execution context.
        chat_mode: Optional chat mode for the agent request.
        attachments: (Untrusted input.) Optional attachments associated with the request.
    
    Returns:
        The concatenated text emitted by the agent.
    
    Raises:
        RuntimeError: If the agent emits a streamed execution error.
    
    Side Effects:
        Executes the agent and may update its checkpoint state.
    """
    return "".join(
        stream_agent_deltas(
            thread_id=thread_id,
            model_name=model_name,
            messages=messages,
            scope=scope,
            chat_mode=chat_mode,
            posture=posture,
            attachments=attachments,
            reasoning_effort=reasoning_effort,
        )
    )
