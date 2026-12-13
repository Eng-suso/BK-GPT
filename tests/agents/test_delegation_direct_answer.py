"""P2: lo specialista risponde lui al consulente, chi ha delegato non riscrive.

Il contratto:
- con `answer_directly` lo specialista lavora nel suo scope e la sua chiusura
  entra nei messaggi di chi ha delegato, dopo il risultato del tool;
- i suoi token vanno nello stream: e' la risposta che il consulente legge;
- chi ha delegato chiude il giro li', senza un'altra chiamata al modello;
- un piano con passi aperti, o altre chiamate nello stesso passo, tengono la
  delega con rapporto: la risposta diretta salterebbe la verifica del piano o
  darebbe al consulente due risposte;
- se lo specialista non chiude con una risposta, chi ha delegato lo sa e
  continua lui.
"""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool

import backend.graphs.scoped_tools as scoped_tools_module
from backend.graphs.agent_plan import PLAN_KEY
from backend.graphs.common import ConversationState, answered_by_tool, build_tool_chat_subgraph
from backend.graphs.delegation import (
    REPORT_TOOL_NAME,
    build_delegate_tool,
    build_delegated_agents,
    final_answer,
)


class _Scripted:
    """Un modello con risposte fisse che registra cosa ha letto."""

    def __init__(self, *responses: AIMessage) -> None:
        self.responses = list(responses)
        self.seen: list[list] = []
        self.tags: list[list] = []

    def bind_tools(self, tools):
        return self

    def stream(self, messages, config=None):
        self.seen.append(list(messages))
        self.tags.append(list((config or {}).get("tags") or []))
        yield self.responses.pop(0)


@tool
def read_process_status(process_id: str) -> str:
    """Legge lo stato del processo."""
    return f"Processo {process_id}: discovery al 60%, manca l'intervista al credito."


def _call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def _context(state: dict) -> list:
    return [SystemMessage(content=f"scope={state.get('scope_type')}:{state.get('process_id')}"), *state["messages"]]


@pytest.fixture(autouse=True)
def _tenant_owners(monkeypatch):
    owners = {"proc-1": {"project_id": "proj-1", "process_id": "proc-1"}}
    monkeypatch.setattr(scoped_tools_module, "_owners", lambda kind, row_id: owners.get(row_id))


def _delegate(specialist):
    agents = build_delegated_agents(specialist, _context, {"project": [], "process": [read_process_status]})
    return build_delegate_tool(agents, targets=("project", "process"))


ASK = {
    "target": "process",
    "process_id": "proc-1",
    "task": "A che punto e' la discovery del processo crediti?",
    "expected_output": "Stato e lacune, per il consulente",
}
ANSWER = "La discovery e' al 60%: manca ancora l'intervista al credito."


def _caller(delegate, caller_llm):
    """Una chat che delega, costruita come quelle vere."""
    return build_tool_chat_subgraph(
        state_schema=ConversationState,
        tools=[delegate],
        llm_with_tools=caller_llm,
        build_context_messages=lambda state: [SystemMessage(content="chat"), *state["messages"]],
    )


def test_the_specialist_answers_the_consultant_and_the_caller_does_not_rewrite():
    specialist = _Scripted(_call("read_process_status", {"process_id": "proc-1"}, "c1"), AIMessage(content=ANSWER))
    caller = _Scripted(_call("delegate", {**ASK, "answer_directly": True}, "d1"))

    result = _caller(_delegate(specialist), caller).invoke({"messages": [HumanMessage(content="A che punto e'?")]})

    # Chi ha delegato ha deciso una volta sola: nessuna riscrittura dopo la delega.
    assert len(caller.seen) == 1
    tool_message, answer = result["messages"][-2:]
    assert isinstance(tool_message, ToolMessage) and tool_message.name == "delegate"
    assert json.loads(tool_message.content[tool_message.content.index("{") :])["status"] == "done"
    assert isinstance(answer, AIMessage) and answer.content == ANSWER
    # E' la risposta al consulente: i token dello specialista vanno nello stream.
    assert all("nostream" not in tags for tags in specialist.tags)
    # Lo specialista non ha il rapporto: risponde, non consegna.
    assert all(REPORT_TOOL_NAME not in str(message) for message in specialist.seen[0][:1])


def test_without_answer_directly_the_caller_reads_the_report_and_answers():
    report = _call(
        REPORT_TOOL_NAME,
        {"status": "done", "answer": ANSWER, "facts": [], "open_points": []},
        "r1",
    )
    specialist = _Scripted(report)
    caller = _Scripted(_call("delegate", ASK, "d1"), AIMessage(content="Ecco: " + ANSWER))

    result = _caller(_delegate(specialist), caller).invoke({"messages": [HumanMessage(content="A che punto e'?")]})

    assert len(caller.seen) == 2
    assert result["messages"][-1].content == "Ecco: " + ANSWER
    assert all("nostream" in tags for tags in specialist.tags)


def test_an_open_plan_keeps_the_report_so_the_caller_closes_its_plan():
    report = _call(REPORT_TOOL_NAME, {"status": "done", "answer": ANSWER, "facts": [], "open_points": []}, "r1")
    specialist = _Scripted(report)
    delegate = _delegate(specialist)
    state = {
        "messages": [_call("delegate", {**ASK, "answer_directly": True}, "d1")],
        PLAN_KEY: [{"id": "1", "title": "Leggere il processo", "status": "in_progress"}],
    }

    result = _invoke(delegate, state)

    assert [type(message) for message in result] == [ToolMessage]
    assert json.loads(result[0].content[result[0].content.index("{") :])["summary"] == ANSWER


def test_another_call_in_the_same_step_keeps_the_report():
    report = _call(REPORT_TOOL_NAME, {"status": "done", "answer": ANSWER, "facts": [], "open_points": []}, "r1")
    specialist = _Scripted(report)
    two_calls = AIMessage(
        content="",
        tool_calls=[
            {"name": "delegate", "args": {**ASK, "answer_directly": True}, "id": "d1"},
            {"name": "plan_update", "args": {"steps": []}, "id": "p1"},
        ],
    )

    result = _invoke(_delegate(specialist), {"messages": [two_calls]})

    # Il rapporto torna a chi ha delegato; nessuna risposta al consulente dal tool.
    assert not any(isinstance(message, AIMessage) for message in result)
    delegated = next(m for m in result if m.name == "delegate")
    assert json.loads(delegated.content[delegated.content.index("{") :])["summary"] == ANSWER


def test_a_specialist_that_does_not_answer_leaves_the_turn_to_the_caller():
    specialist = _Scripted(AIMessage(content=""))
    caller = _Scripted(
        _call("delegate", {**ASK, "answer_directly": True}, "d1"),
        AIMessage(content="Non ho una risposta dallo specialista: ecco cosa so."),
    )

    result = _caller(_delegate(specialist), caller).invoke({"messages": [HumanMessage(content="A che punto e'?")]})

    tool_message = next(m for m in result["messages"] if isinstance(m, ToolMessage))
    assert json.loads(tool_message.content[tool_message.content.index("{") :])["status"] == "blocked"
    assert len(caller.seen) == 2
    assert result["messages"][-1].content.startswith("Non ho una risposta")


def test_answered_by_tool_reads_only_an_answer_after_the_tools():
    tool_result = ToolMessage(content="ok", tool_call_id="t1", name="delegate")
    assert answered_by_tool({"messages": [tool_result, AIMessage(content=ANSWER)]})
    assert not answered_by_tool({"messages": [AIMessage(content=ANSWER), tool_result]})
    assert not answered_by_tool({"messages": [tool_result, _call("delegate", ASK, "d2")]})
    assert not answered_by_tool({"messages": []})


def test_final_answer_is_the_closing_text_after_the_last_tool():
    tool_result = ToolMessage(content="ok", tool_call_id="c1", name="read_process_status")
    closing = AIMessage(content=ANSWER)
    note = AIMessage(content="Da verificare: la cifra senza fonte.")

    assert final_answer([_call("read_process_status", {}, "c1"), tool_result, closing, note]) == [closing, note]
    assert final_answer([_call("read_process_status", {}, "c1"), tool_result]) == []
    assert final_answer([tool_result, AIMessage(content="  ")]) == []


def _invoke(delegate, state: dict) -> list:
    """Esegue una chiamata a `delegate` con lo stato dato, come il nodo dei tool di una chat."""
    from langgraph.graph import END, START, StateGraph
    from langgraph.prebuilt import ToolNode

    class _State(ConversationState):
        agent_plan: list

    graph = StateGraph(_State)
    graph.add_node("tools", ToolNode([delegate]))
    graph.add_edge(START, "tools")
    graph.add_edge("tools", END)
    before = len(state["messages"])
    result = graph.compile().invoke(state)
    return result["messages"][before:]
