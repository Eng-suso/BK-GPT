"""H1.1: l'agente lavora con un piano, e il runtime verifica prima che chiuda.

Prima un agente finiva quando smetteva di chiedere tool: "ho finito" era la sua
parola. Qui si verifica il contratto del kernel:

- il piano scritto con `plan_update` resta nello stato e rientra nel prompt;
- chiudere con passi aperti non chiude: l'agente riceve i problemi e ha un giro;
- se dopo quel giro restano, il turno lo dice invece di raccontarlo come fatto;
- i verificatori dello specialista valgono come quello del piano.
"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from backend.graphs.agent_plan import (
    PLAN_KEY,
    VERIFY_ROUNDS_KEY,
    PlanStep,
    open_plan_steps,
    plan_problems,
    plan_prompt,
    plan_update,
    run_verifiers,
    with_planning,
)
from backend.graphs.common import ConversationState, build_tool_chat_subgraph


def _plan_call(call_id: str, *statuses: str) -> AIMessage:
    steps = [{"title": f"Passo {index}", "status": status} for index, status in enumerate(statuses, 1)]
    return AIMessage(content="", tool_calls=[{"name": "plan_update", "args": {"steps": steps}, "id": call_id}])


class _Scripted:
    """Un modello che risponde con una sequenza fissa e registra cosa ha letto."""

    def __init__(self, *responses: AIMessage) -> None:
        self.responses = list(responses)
        self.seen: list[list] = []
        self.tags: list[list] = []

    def stream(self, messages, config=None):
        self.seen.append(list(messages))
        self.tags.append(list((config or {}).get("tags") or []))
        yield self.responses.pop(0)


def _graph(llm, tools=None, verifiers=None):
    return build_tool_chat_subgraph(
        state_schema=ConversationState,
        tools=with_planning(tools or []),
        llm_with_tools=llm,
        build_context_messages=lambda state: [SystemMessage(content="regole"), *state["messages"]],
        agent_node_name="test_agent",
        tool_node_name="test_tools",
        verifiers=verifiers,
    )


def _system_texts(messages) -> list[str]:
    return [m.content for m in messages if isinstance(m, SystemMessage)]


def test_the_plan_is_saved_and_read_back_at_every_decision():
    llm = _Scripted(_plan_call("c1", "done", "done"), AIMessage(content="Fatto."))

    result = _graph(llm).invoke({"messages": [HumanMessage(content="vai")]})

    assert [step["status"] for step in result[PLAN_KEY]] == ["done", "done"]
    assert any("Piano di questo compito" in text for text in _system_texts(llm.seen[1]))
    assert result["messages"][-1].content == "Fatto."


def test_closing_with_open_steps_gets_one_more_round():
    llm = _Scripted(
        _plan_call("c1", "done", "pending"),
        AIMessage(content="Ho finito."),
        _plan_call("c2", "done", "done"),
        AIMessage(content="Ora ho finito davvero."),
    )

    result = _graph(llm).invoke({"messages": [HumanMessage(content="vai")]})

    assert not llm.responses, "il runtime ha rimandato l'agente al lavoro"
    # La chiusura rifiutata non arriva al consulente: niente stream, niente transcript.
    assert "nostream" in llm.tags[1]
    assert "Ho finito." not in [m.content for m in result["messages"]]
    assert "nostream" not in llm.tags[3]
    feedback = [text for text in _system_texts(llm.seen[2]) if text.startswith("Verifica del runtime")]
    assert feedback and "Passo 2" in feedback[0]
    assert result[VERIFY_ROUNDS_KEY] == 1
    assert result["messages"][-1].content == "Ora ho finito davvero."


def test_the_feedback_is_read_once():
    llm = _Scripted(
        _plan_call("c1", "pending"),
        AIMessage(content="Ho finito."),
        _plan_call("c2", "done"),
        AIMessage(content="Fatto."),
    )

    _graph(llm).invoke({"messages": [HumanMessage(content="vai")]})

    assert not any(text.startswith("Verifica del runtime") for text in _system_texts(llm.seen[3]))


def test_after_the_round_the_turn_says_what_is_still_open():
    llm = _Scripted(
        _plan_call("c1", "pending"),
        AIMessage(content="Ho finito."),
        AIMessage(content="Ho finito, giuro."),
    )

    result = _graph(llm).invoke({"messages": [HumanMessage(content="vai")]})

    last = result["messages"][-1]
    assert last.content.lstrip().startswith("Mi fermo qui, ma non tutto e' verificato")
    assert "Passo 1" in last.content


def test_a_blocked_step_with_a_reason_closes_the_task():
    blocked = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "plan_update",
                "args": {"steps": [{"title": "Leggi il contratto", "status": "blocked", "note": "manca il file"}]},
                "id": "c1",
            }
        ],
    )
    llm = _Scripted(blocked, AIMessage(content="Bloccato sul contratto."))

    result = _graph(llm).invoke({"messages": [HumanMessage(content="vai")]})

    assert result["messages"][-1].content == "Bloccato sul contratto."
    assert not result.get(VERIFY_ROUNDS_KEY)


def test_a_malformed_plan_is_refused_and_not_saved():
    llm = _Scripted(
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "plan_update",
                    "args": {"steps": [{"title": "A", "status": "blocked"}]},
                    "id": "c1",
                }
            ],
        ),
        AIMessage(content="Ok."),
    )

    result = _graph(llm).invoke({"messages": [HumanMessage(content="vai")]})

    refusal = next(m for m in result["messages"] if getattr(m, "tool_call_id", None) == "c1")
    assert refusal.status == "error" and "non dice perche'" in refusal.content
    assert not result.get(PLAN_KEY)


def test_a_specialist_verifier_gates_the_close_like_the_plan():
    state_seen: list[dict] = []

    def bpmn_is_valid(state: dict) -> list[str]:
        state_seen.append(state)
        return [] if len(state_seen) > 1 else ["Il BPMN ha un gateway senza uscita."]

    llm = _Scripted(AIMessage(content="Fatto."), AIMessage(content="Corretto e fatto."))

    result = _graph(llm, verifiers=[bpmn_is_valid]).invoke({"messages": [HumanMessage(content="vai")]})

    assert result["messages"][-1].content == "Corretto e fatto."
    assert any("gateway senza uscita" in text for text in _system_texts(llm.seen[1]))


def test_a_broken_verifier_does_not_pass_the_check():
    def broken(state: dict) -> list[str]:
        raise RuntimeError("giu'")

    # Non superata, e detta al consulente senza nomi interni.
    assert run_verifiers([broken], {}) == ["Un controllo automatico del lavoro non e' riuscito a girare."]


def test_without_plan_or_verifiers_the_loop_is_unchanged():
    llm = _Scripted(AIMessage(content="Ciao."))
    graph = build_tool_chat_subgraph(
        state_schema=ConversationState,
        tools=[],
        llm_with_tools=llm,
        build_context_messages=lambda state: list(state["messages"]),
        agent_node_name="test_agent",
        tool_node_name="test_tools",
    )

    assert "test_agent_verify" not in graph.get_graph().nodes
    assert graph.invoke({"messages": [HumanMessage(content="ciao")]})["messages"][-1].content == "Ciao."


def test_plan_helpers():
    steps = [PlanStep(title="A", status="in_progress"), PlanStep(title="B", status="in_progress")]
    assert plan_problems(steps) == ["Un solo passo alla volta puo' essere in_progress."]
    state = {PLAN_KEY: [{"title": "A", "status": "done"}, {"title": "B", "status": "pending", "note": ""}]}
    assert open_plan_steps(state) == ["Il passo \"B\" e' ancora da fare."]
    assert "2. [da fare] B" in plan_prompt(state)
    assert plan_prompt({}) is None
    assert plan_update.name == "plan_update"


def test_the_runtime_finds_the_plan_in_a_tool_node_update():
    from backend.services.agent_runtime import plan_in_update

    steps = [{"title": "A", "status": "done", "note": ""}]
    assert plan_in_update({"process_macro_tools": {PLAN_KEY: steps, "messages": []}}) == steps
    # Con piu' scritture nello stesso passo l'update e' una lista di parziali.
    assert plan_in_update({"process_macro_tools": [{PLAN_KEY: steps}, {"messages": []}]}) == steps
    # Un sotto-grafo che ritorna porta il suo stato intero: non e' un piano nuovo.
    assert plan_in_update({"process_subgraph": {PLAN_KEY: steps}}) is None
    assert plan_in_update({"process_macro_tools": {"messages": []}}) is None
    assert plan_in_update(["non un dict"]) is None


def test_the_plan_is_a_known_trace_event():
    from typing import get_args

    from backend.schemas.api import TraceEventType

    assert "plan" in get_args(TraceEventType)


def test_two_plan_updates_in_one_step_keep_the_last():
    both = AIMessage(
        content="",
        tool_calls=[
            {"name": "plan_update", "args": {"steps": [{"title": "A", "status": "pending"}]}, "id": "c1"},
            {"name": "plan_update", "args": {"steps": [{"title": "A", "status": "done"}]}, "id": "c2"},
        ],
    )
    llm = _Scripted(both, AIMessage(content="Fatto."))

    result = _graph(llm).invoke({"messages": [HumanMessage(content="vai")]})

    assert len(result[PLAN_KEY]) == 1
    assert result["messages"][-1].content == "Fatto."


def test_an_answer_check_reads_the_close_and_adds_to_the_note():
    from backend.graphs.common import build_tool_chat_subgraph as build

    seen: list[str] = []

    def no_invented_numbers(state: dict, answer: str) -> list[str]:
        seen.append(answer)
        return ["La cifra 30% non ha fonte."] if "30%" in answer else []

    llm = _Scripted(AIMessage(content="Si taglia del 30%."))
    graph = build(
        state_schema=ConversationState,
        tools=[],
        llm_with_tools=llm,
        build_context_messages=lambda state: list(state["messages"]),
        agent_node_name="test_agent",
        tool_node_name="test_tools",
        answer_checks=[no_invented_numbers],
    )

    result = graph.invoke({"messages": [HumanMessage(content="vai")]})

    assert seen == ["Si taglia del 30%."]
    # La risposta e' gia' arrivata: resta, e la nota dice cosa non e' verificato.
    assert result["messages"][-2].content == "Si taglia del 30%."
    note = result["messages"][-1].content
    assert note.lstrip().startswith("Da verificare:") and "La cifra 30% non ha fonte." in note
    assert "Mi fermo qui" not in note
