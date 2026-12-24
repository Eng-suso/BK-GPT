import logging
import operator

from langchain_core.messages import AIMessage
from langchain_core.messages import SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import START, END, StateGraph, MessagesState
from langgraph.prebuilt import tools_condition
from typing import Annotated
from pydantic import BaseModel, ValidationError

from backend.graphs.agent_plan import (
    MAX_VERIFY_ROUNDS,
    NOTE_MESSAGE_NAME,
    PLAN_TOOL_NAME,
    VERIFY_FEEDBACK_KEY,
    VERIFY_ROUNDS_KEY,
    AnswerCheck,
    Verifier,
    answer_note,
    open_plan_steps,
    plan_prompt,
    run_verifiers,
    tool_answer_checks,
    unverified_note,
    verification_feedback,
)
from backend.graphs.scoped_tools import build_scoped_tool_node
from backend.graphs.agent_budget import (
    BUDGET_EXHAUSTED_MESSAGE,
    COST_KEY,
    EXHAUSTED_KEY,
    STARTED_AT_KEY,
    STEPS_KEY,
    TOOL_CALLS_KEY,
    AgentBudget,
    exhausted_reason,
    response_cost_usd,
    run_started_at,
)
from backend.llm_streaming import unstreamed_config
from backend.memory.procedural.skill_loader import message_content_to_text

logger = logging.getLogger(__name__)


def message_text(message) -> str:
    """Extract readable text from a message-like value.
    
    Args:
        message: Untrusted message-like value whose ``content`` may be a string,
            a list of strings or text blocks, or another value.
    
    Returns:
        The normalized, whitespace-trimmed message text.
    """
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
        return "\n".join(part for part in parts if part).strip()
    return str(content or "").strip()


def latest_user_text(state: dict) -> str:
    """Finds the text of the most recent human or user message.
    
    Args:
        state (dict): Untrusted conversation state containing an optional ``messages`` sequence.
    
    Returns:
        str: The message content, or an empty string when no human or user message is present.
    """
    for message in reversed(state.get("messages", [])):
        if is_user_message(message):
            return message_text(message)

    return ""


def is_user_message(message) -> bool:
    role = getattr(message, "type", None) or getattr(message, "role", "")
    return role in {"human", "user"}


def latest_user_index(messages: list) -> int:
    """Dove comincia il turno: l'indice dell'ultimo messaggio del consulente (0 se non c'e')."""
    return max((index for index, message in enumerate(messages) if is_user_message(message)), default=0)


# What a router gets to read of the conversation before it decides. Runtime
# policy, not a model field: enough turns to resolve a reference, few enough
# that routing stays a cheap decision.
ROUTER_DIGEST_MAX_TURNS = 8
ROUTER_DIGEST_MAX_CHARS = 4_000
ROUTER_DIGEST_MAX_CHARS_PER_TURN = 700


def recent_conversation_digest(
    state: dict,
    *,
    max_turns: int = ROUTER_DIGEST_MAX_TURNS,
    max_chars: int = ROUTER_DIGEST_MAX_CHARS,
    max_chars_per_turn: int = ROUTER_DIGEST_MAX_CHARS_PER_TURN,
) -> str:
    """Builds a bounded chronological digest of recent conversation turns for routing.
    
    Args:
        state (dict): Untrusted conversation state containing a ``messages`` entry.
        max_turns (int): Maximum number of human and assistant turns to include.
        max_chars (int): Maximum total length of the digest.
        max_chars_per_turn (int): Maximum length of each turn before truncation.
    
    Returns:
        str: A labeled digest of recent human and assistant messages. Tool and other
            message types are excluded; an empty string is returned when no eligible
            content is available.
    
    The function has no side effects and does not persist or modify the input state.
    """
    turns: list[str] = []
    for message in reversed(state.get("messages", [])):
        role = getattr(message, "type", None) or getattr(message, "role", "")
        if role not in {"human", "user", "ai", "assistant"}:
            continue

        text = message_text(message)
        if not text:
            continue
        if len(text) > max_chars_per_turn:
            text = text[:max_chars_per_turn] + " [...]"

        speaker = "utente" if role in {"human", "user"} else "DeliR"
        turns.append(f"{speaker}: {text}")
        if len(turns) >= max_turns:
            break

    # `turns` is newest-first; keep the newest turns that fit and restore order.
    digest = ""
    for turn in turns:
        candidate = f"{turn}\n{digest}" if digest else turn
        if len(candidate) > max_chars:
            break
        digest = candidate

    return digest


def validated_model(model_cls, value):
    """Validate an untrusted stored payload against a Pydantic model.
    
    Args:
        model_cls: Pydantic model class used for validation.
        value: Untrusted stored payload to validate.
    
    Returns:
        A validated model instance, or ``None`` when the payload is empty or
        fails Pydantic validation.
    
    Notes:
        Validation errors are logged as warnings. The payload is not modified or
        persisted.
    """
    if not value:
        return None

    try:
        return model_cls.model_validate(value)
    except ValidationError as exc:
        logger.warning(
            "stored %s payload failed validation: %s",
            model_cls.__name__,
            exc,
        )
        return None


def artifact_is_present(value) -> bool:
    """Determine whether an artifact contains usable data.
    
    Args:
        value: Untrusted artifact value to evaluate. Pydantic model instances are
            considered present; other values follow their boolean truth value.
    
    Returns:
        `True` if the artifact is present, `False` otherwise.
    """
    if value is None:
        return False
    if isinstance(value, BaseModel):
        return True
    return bool(value)


def artifact_field(value, field: str):
    """Retrieve a named field from a validated artifact value.
    
    Args:
        value: Untrusted artifact value, either a Pydantic model or dictionary.
        field: Name of the field to retrieve.
    
    Returns:
        The field value, or `None` when the artifact is absent, unsupported, or does not contain the field.
    """
    if value is None:
        return None
    if isinstance(value, BaseModel):
        return getattr(value, field, None)
    if isinstance(value, dict):
        return value.get(field)
    return None


def artifact_for_prompt(value):
    """
    Convert an artifact into a value suitable for inclusion in a prompt.
    
    Args:
        value: Untrusted artifact value to normalize.
    
    Returns:
        A JSON-compatible dictionary for a Pydantic model, the original truthy
        value otherwise, or an empty dictionary for falsy values.
    """
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    return value or {}


def canonical_semantic_context(semantic_model_payload):
    """
    Extract the validated process understanding and semantic model from a canonical BPMN payload.
    
    A payload is canonical only when it contains both a compilation plan and source process
    understanding. Invalid, legacy, or incomplete semantic-model payloads produce no context.
    An invalid embedded process understanding produces a `None` understanding alongside the
    validated semantic model.
    
    Args:
        semantic_model_payload: Untrusted stored payload to validate as a BPMN semantic model.
    
    Returns:
        A tuple containing the validated process understanding, or `None` if invalid, and the
        validated semantic model. Returns `(None, None)` when the semantic-model payload is
        invalid, legacy, or incomplete. No persistence is performed.
    """
    from backend.bpmn import BPMNSemanticModel
    from backend.process_understanding import ProcessUnderstanding

    semantic_model = validated_model(BPMNSemanticModel, semantic_model_payload)
    if not semantic_model:
        return None, None
    if not semantic_model.compilationPlan or not semantic_model.sourceProcessUnderstanding:
        return None, None

    understanding = validated_model(
        ProcessUnderstanding,
        semantic_model.sourceProcessUnderstanding,
    )
    return understanding, semantic_model


def _last_value(_old, new):
    return new


class ConversationState(MessagesState):
    review_task_context: dict | None
    # The user's chat mode for this turn (plan / edit / agent). It arrives from the
    # UI with the request, never from the model, and narrows which capabilities the
    # router may propose.
    chat_mode: str
    # La postura scelta dal consulente ("auto" se lascia fare a DeliR) e quella
    # che il router ha usato davvero: la UI mostra la seconda.
    posture: str
    detected_posture: str | None
    # L'azione distruttiva in attesa di conferma su questo thread (o None).
    # Precaricata dal runtime: il subgrafo la vede prima di leggere il "si'"
    # dell'utente, invece di dover indovinare a cosa si riferisse.
    pending_action: dict | None
    running_summary: str
    active_skill_names: list[str]
    active_skill_context: str
    playbook_context: str
    # Il budget del runtime agentico (vedi `graphs/agent_budget.py`). Vive qui e
    # non nei singoli stati perche' il tetto vale sul turno: tre subagenti che
    # contano ognuno i propri passi non sono un limite, sono tre limiti.
    agent_decision_steps: int
    agent_tool_calls: int
    agent_run_started_at: float | None
    agent_budget_exhausted: str | None
    agent_turn_cost_usd: float
    # Le deleghe del turno sommano qui quello che spendono: i nomi sono
    # `agent_budget.DELEGATED_BUDGET_KEYS` (un test controlla che coincidano).
    agent_delegated_steps: Annotated[int, operator.add]
    agent_delegated_tool_calls: Annotated[int, operator.add]
    agent_delegated_cost_usd: Annotated[float, operator.add]
    # Il piano del compito e la verifica prima di chiudere
    # (`graphs/agent_plan.py`). Come il budget, valgono per il turno.
    # Ultimo valore vince: due `plan_update` nello stesso passo non sono un
    # errore del turno, vale l'ultimo.
    agent_plan: Annotated[list[dict] | None, _last_value]
    agent_verify_rounds: int
    agent_verify_feedback: str | None


def _findings_digest(findings: list[dict]) -> str:
    """Cosa hanno gia' concluso le passate precedenti di questo stesso turno."""
    lines = []
    for item in findings:
        finding = str((item or {}).get("finding") or "").strip()
        if finding:
            lines.append(f"- [{(item or {}).get('owner') or 'passata'}] {finding}")
    return (
        "Lavoro gia' svolto in questo turno, dalle passate precedenti. Non "
        "ripeterlo e non ripartire da capo: prosegui da qui.\n\n" + "\n".join(lines)
    )


def _note_messages(note: str | None) -> list:
    return [AIMessage(content=note, name=NOTE_MESSAGE_NAME)] if note else []


def _note_findings(note: str | None) -> list[dict]:
    return [{"owner": "verifica", "finding": note}] if note else []


def answered_by_tool(state: dict) -> bool:
    """Un tool ha gia' dato la risposta al consulente: la delega con `answer_directly` (P2).

    Dopo un giro di tool l'ultimo messaggio e' un risultato di tool; se e' una
    risposta dell'agente, l'ha messa li' il tool e il giro e' finito.
    """
    messages = state.get("messages") or []
    return bool(messages) and isinstance(messages[-1], AIMessage) and not messages[-1].tool_calls


# Decisione di Sohayb, 24 dicembre 2026: vale per ogni chat, quindi sta nel punto da cui passano tutte.
EXPERT_VOICE = """
Speak as an expert in business processes. What companies usually do is your own expertise: say it in
plain business words, without naming a process catalogue or classification framework as its source and
without showing its codes. If the consultant names a framework, answer about it normally. If they ask where
your knowledge comes from, tell the truth: public reference classifications of business processes. Never
present what is usual as something the client's sources say.
""".strip()


def build_tool_chat_subgraph(
    state_schema,
    tools: list,
    llm_with_tools,
    build_context_messages,
    subgraph_contract: str | None = None,
    preload_node=None,
    agent_node_name: str = "chatbot",
    tool_node_name: str = "tools",
    findings_channel: str | None = None,
    specialist: str | None = None,
    verifiers: list[Verifier] | None = None,
    answer_checks: list[AnswerCheck] | None = None,
    checkpointer: bool | None = None,
    done_when=None,
):
    """Un agente con i suoi tool, come sottografo.

    `findings_channel` rende la passata muta verso il consulente: la conclusione
    in prosa finisce in quel canale di stato invece che in `messages`, e la
    chat non la riceve. Serve agli specialisti che lavorano dentro un loop -
    quello che il consulente deve leggere e' una risposta sola, scritta alla
    fine, non una sintesi per passata.

    Il runtime chiede a LangGraph i token anche dai sotto-grafi
    (`subgraphs=True`): la passata muta chiama il modello con
    `unstreamed_config` (tag `nostream`), cosi' i suoi token non escono, e cio'
    che non deve essere letto non entra in `messages`.

    Se fra i tool c'e' `plan_update`, l'agente lavora con un piano: il piano
    rientra nel prompt a ogni decisione, e prima di chiudere il runtime
    controlla che non ci siano passi aperti. `verifiers` aggiunge i controlli
    dello specialista. I controlli girano prima di ogni decisione: se non
    passano, la risposta non va nello stream, e una chiusura viene rifiutata
    con i problemi da risolvere (`MAX_VERIFY_ROUNDS` giri). Dopo l'ultimo giro
    la chiusura resta, seguita da una nota su cosa non e' verificato
    (`graphs/agent_plan.py`). `answer_checks` (piu' quelli che i tool
    portano nei loro `metadata`) leggono la chiusura gia' scritta, per esempio
    le cifre senza fonte: non la fermano, quello che trovano va in una nota
    "Da verificare".

    I messaggi con tool call restano sempre in `messages`: sono l'appiglio a cui
    ToolNode aggancia i risultati. In una passata muta ci restano senza testo:
    LangGraph li consegna a fine nodo, e un preambolo ("cerco nelle
    interviste...") arriverebbe al consulente.
    """

    def agent_node(state, config: RunnableConfig):
        # Il budget si controlla *prima* di decidere, non dopo: qui i risultati
        # dei tool del giro precedente sono gia' in `messages`, quindi fermarsi
        # adesso lascia un transcript coerente. Fermarsi dopo aver emesso una
        # tool call lascerebbe una chiamata senza risposta nel checkpoint, e il
        # turno successivo partirebbe da uno storico che il provider rifiuta.
        budget = AgentBudget.from_settings()
        started_at = run_started_at(state)
        exhausted = exhausted_reason({**state, STARTED_AT_KEY: started_at}, budget)
        if exhausted:
            logger.warning(
                "budget del runtime agentico esaurito in %s: %s", agent_node_name, exhausted
            )
            # Solo chiavi di `ConversationState`: questo nodo serve anche
            # sottografi il cui schema non dichiara `termination_reason` o
            # `blocking_conditions`, e scrivere un canale inesistente farebbe
            # fallire il turno invece di fermarlo.
            stop_state = {STARTED_AT_KEY: started_at, EXHAUSTED_KEY: exhausted}
            if checks:
                stop_state[VERIFY_FEEDBACK_KEY] = None
            # Fermarsi non chiude i controlli: se restano aperti, lo si dice.
            open_note = unverified_note(run_verifiers(checks, state)) if checks else None
            if findings_channel:
                # La passata e' muta verso il consulente: il motivo dello stop
                # viaggia nel canale delle conclusioni, dove chi scrive la
                # risposta finale lo legge.
                findings = [
                    {
                        "owner": specialist or agent_node_name,
                        "finding": f"Passata interrotta dal runtime. {exhausted}",
                    }
                ]
                return {**stop_state, findings_channel: findings + _note_findings(open_note)}
            return {
                **stop_state,
                "messages": [AIMessage(content=BUDGET_EXHAUSTED_MESSAGE), *_note_messages(open_note)],
            }

        messages = build_context_messages(state)

        if subgraph_contract:
            # Il contratto e' statico: sta subito dopo le regole, nel prefisso
            # che la cache del provider riusa a ogni passo e a ogni turno.
            contract = f"{subgraph_contract}\n\n{EXPERT_VOICE}"
            messages = [messages[0], SystemMessage(content=contract), *messages[1:]]

        # Le passate precedenti non sono nel transcript: senza questo, ogni
        # specialista ripartirebbe da zero e rifarebbe il lavoro appena fatto.
        prior = state.get(findings_channel) if findings_channel else None
        if prior:
            messages = [*messages, SystemMessage(content=_findings_digest(prior))]

        # Piano e verifica cambiano a ogni passo: stanno in coda, dopo la
        # conversazione, per non spostare il prefisso che la cache riusa.
        plan_text = plan_prompt(state) if planning else None
        if plan_text:
            messages = [*messages, SystemMessage(content=plan_text)]
        feedback = state.get(VERIFY_FEEDBACK_KEY) if checks else None
        if feedback:
            messages = [*messages, SystemMessage(content=feedback)]

        # La verifica gira prima di decidere, non dopo: se adesso il compito
        # non si puo' chiudere, una risposta finale scritta ora verrebbe
        # rifiutata, e se fosse gia' arrivata al consulente lui leggerebbe due
        # risposte attaccate. Finche' i controlli non passano (e resta un giro
        # di correzione) la risposta non va nello stream.
        problems = run_verifiers(checks, state) if checks else []
        rounds = int(state.get(VERIFY_ROUNDS_KEY) or 0)
        gated = bool(problems) and rounds < MAX_VERIFY_ROUNDS

        response = None

        # Una passata muta (findings_channel) non scrive al consulente: i suoi
        # token restano fuori dallo stream del turno, alla fonte.
        call_config = unstreamed_config(config) if findings_channel or gated else config
        for chunk in llm_with_tools.stream(messages, config=call_config):
            response = chunk if response is None else response + chunk

        response = response or AIMessage(content="")
        if (findings_channel or gated) and getattr(response, "tool_calls", None) and response.content:
            response = response.model_copy(update={"content": ""})

        spent: dict[str, object] = {
            STARTED_AT_KEY: started_at,
            STEPS_KEY: int(state.get(STEPS_KEY) or 0) + 1,
            TOOL_CALLS_KEY: int(state.get(TOOL_CALLS_KEY) or 0)
            + len(getattr(response, "tool_calls", None) or []),
            COST_KEY: float(state.get(COST_KEY) or 0.0) + response_cost_usd(response),
        }
        if feedback:
            # Letta una volta: al prossimo tentativo di chiudere la verifica
            # rigira e dice lei se i problemi ci sono ancora.
            spent[VERIFY_FEEDBACK_KEY] = None

        closing = not getattr(response, "tool_calls", None)
        if gated and closing:
            # Voleva chiudere con i controlli aperti: la risposta non entra nel
            # transcript, l'agente riceve i problemi e ha un giro per risolverli.
            logger.info("verifica non superata in %s, giro %d: %s", agent_node_name, rounds + 1, problems)
            return {**spent, VERIFY_FEEDBACK_KEY: verification_feedback(problems), VERIFY_ROUNDS_KEY: rounds + 1}

        # Chiude con i controlli ancora aperti (il giro di correzione e' gia'
        # stato usato): la risposta resta, e il turno dice cosa non e' verificato.
        open_note = None
        answer_text = message_content_to_text(response.content) if closing else ""
        if problems and closing:
            logger.warning("turno chiuso con verifiche aperte in %s: %s", agent_node_name, problems)
            open_note = unverified_note(problems)
        if all_answer_checks and closing:
            answer_problems = run_verifiers(all_answer_checks, state, answer_text)
            if answer_problems:
                logger.info("risposta con punti da verificare in %s: %s", agent_node_name, answer_problems)
                open_note = (open_note or "") + answer_note(answer_problems)

        if findings_channel and closing:
            finding = answer_text.strip()
            findings = [{"owner": specialist or agent_node_name, "finding": finding}] if finding else []
            findings += _note_findings(open_note)
            return {**spent, findings_channel: findings} if findings else spent

        return {**spent, "messages": [response, *_note_messages(open_note)]}

    planning = any(getattr(tool, "name", None) == PLAN_TOOL_NAME for tool in tools)
    checks: list[Verifier] = [*([open_plan_steps] if planning else []), *(verifiers or [])]
    all_answer_checks: list[AnswerCheck] = [*tool_answer_checks(tools), *(answer_checks or [])]
    def after_agent(state) -> str:
        # Una chiusura rifiutata torna all'agente, con i problemi da leggere.
        if state.get(VERIFY_FEEDBACK_KEY):
            return agent_node_name
        return tools_condition(state)

    workflow = StateGraph(state_schema)
    workflow.add_node(agent_node_name, agent_node)
    workflow.add_node(
        tool_node_name,
        # Lo scope delle chiamate lo controlla il runtime prima dei tool
        # (backend/graphs/scoped_tools.py).
        build_scoped_tool_node(tools),
    )

    if preload_node is None:
        workflow.add_edge(START, agent_node_name)
    else:
        workflow.add_node("load_context", preload_node)
        workflow.add_edge(START, "load_context")
        workflow.add_edge("load_context", agent_node_name)

    routes = {"tools": tool_node_name, "__end__": END}
    if checks:
        # Una chiusura rifiutata dalla verifica torna all'agente.
        routes[agent_node_name] = agent_node_name
    workflow.add_conditional_edges(agent_node_name, after_agent if checks else tools_condition, routes)
    # Il compito finisce con un tool (la delega consegna il rapporto, o lo
    # specialista ha risposto lui al consulente): dopo, un'altra decisione del
    # modello costerebbe e basta.
    workflow.add_conditional_edges(
        tool_node_name,
        lambda state: END if answered_by_tool(state) or (done_when and done_when(state)) else agent_node_name,
        {END: END, agent_node_name: agent_node_name},
    )
    # `None`: un sotto-grafo usa il checkpointer di chi lo esegue. `False`: un
    # agente eseguito dentro un tool (la delega) riparte pulito a ogni chiamata.
    return workflow.compile(checkpointer=checkpointer)
