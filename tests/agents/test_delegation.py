"""H1.3: la delega vera fra agenti.

Il contratto:
- chi delega manda un compito e riceve un rapporto tipizzato, non prosa;
- il delegato lavora nel suo scope, con i suoi tool di lettura, e non vede la
  conversazione di chi delega;
- un processo che non c'e' o non e' del progetto indicato non si delega;
- senza rapporto il delegato ha un giro per consegnarlo; poi il risultato e'
  "parziale" e lo dice;
- due deleghe non si ritrovano lo stato l'una dell'altra.
"""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool

import backend.graphs.scoped_tools as scoped_tools_module
from backend.graphs.delegation import (
    REPORT_TOOL_NAME,
    build_delegate_tool,
    build_delegated_agents,
    resolve_target,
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


READS: list[dict] = []


@tool
def read_process_status(process_id: str) -> str:
    """Legge lo stato del processo."""
    READS.append({"process_id": process_id})
    return f"Processo {process_id}: discovery al 60%, manca l'intervista al credito."


def _call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def _report(status: str = "done") -> AIMessage:
    return _call(
        REPORT_TOOL_NAME,
        {
            "status": status,
            "answer": "La discovery e' al 60%; manca l'intervista al credito.",
            "facts": [{"claim": "Discovery al 60%", "source": "read_process_status"}],
            "open_points": ["Intervista al credito da fare"],
        },
        "r1",
    )


def _context(state: dict) -> list:
    return [SystemMessage(content=f"scope={state.get('scope_type')}:{state.get('process_id')}"), *state["messages"]]


@pytest.fixture(autouse=True)
def _tenant_owners(monkeypatch):
    READS.clear()
    owners = {"proc-1": {"project_id": "proj-1", "process_id": "proc-1"}}
    monkeypatch.setattr(scoped_tools_module, "_owners", lambda kind, row_id: owners.get(row_id))


def _delegate(llm, targets=("project", "process")):
    agents = build_delegated_agents(llm, _context, {"project": [], "process": [read_process_status]})
    return build_delegate_tool(agents, targets=targets)


def _payload(result: str) -> dict:
    return json.loads(result[result.index("{") : result.rindex("}") + 1])


def _run(delegate, *calls: dict, **state) -> dict:
    """Esegue le chiamate a `delegate` come le esegue il nodo dei tool di una chat."""
    from langgraph.graph import END, START, StateGraph
    from langgraph.prebuilt import ToolNode

    from backend.graphs.common import ConversationState

    graph = StateGraph(ConversationState)
    graph.add_node("tools", ToolNode([delegate]))
    graph.add_edge(START, "tools")
    graph.add_edge("tools", END)
    tool_calls = [{"name": "delegate", "args": args, "id": f"d{index}"} for index, args in enumerate(calls)]
    return graph.compile().invoke({"messages": [AIMessage(content="", tool_calls=tool_calls)], **state})


def _delegated(delegate, args: dict, **state) -> dict:
    result = _run(delegate, args, **state)
    return _payload(result["messages"][-1].content)


def test_the_delegate_works_in_its_scope_and_returns_a_typed_report():
    llm = _Scripted(
        _call("read_process_status", {"process_id": "proc-1"}, "c1"),
        _report(),
        AIMessage(content="Consegnato."),
    )

    result = _delegated(
        _delegate(llm),
        {
            "target": "process",
            "process_id": "proc-1",
            "task": "A che punto e' la discovery del processo crediti?",
            "expected_output": "Stato e lacune",
        },
    )

    assert result["status"] == "done"
    assert result["entity_id"] == "proc-1"
    assert result["summary"].startswith("La discovery e' al 60%")
    assert result["payload"]["fatti"] == [{"claim": "Discovery al 60%", "source": "read_process_status"}]
    assert result["payload"]["punti_aperti"] == ["Intervista al credito da fare"]
    assert READS == [{"process_id": "proc-1"}]
    # Il delegato parte pulito: vede il suo scope e il compito, non la chat di chi delega.
    first = llm.seen[0]
    assert first[0].content == "scope=process:proc-1"
    asked = [m.content for m in first if isinstance(m, HumanMessage)]
    assert len(asked) == 1 and "discovery del processo crediti" in asked[0]
    # I token del delegato non vanno nello stream del consulente.
    assert all("nostream" in tags for tags in llm.tags)


def test_the_delegate_cannot_read_outside_its_scope():
    llm = _Scripted(
        _call("read_process_status", {"process_id": "proc-2"}, "c1"),
        _report("blocked"),
        AIMessage(content="Fatto."),
    )

    _delegated(
        _delegate(llm),
        {"target": "process", "process_id": "proc-1", "task": "Leggi l'altro processo", "expected_output": "Stato"},
    )

    # La chiamata su un altro processo e' rifiutata dal runtime prima del tool.
    assert READS == []
    refusal = [m for m in llm.seen[1] if getattr(m, "tool_call_id", None) == "c1"]
    assert refusal and "proc-2" in str(refusal[0].content)


def test_a_process_that_does_not_exist_or_belongs_elsewhere_is_not_delegated():
    with pytest.raises(ValueError, match="non esiste"):
        resolve_target("process", None, "proc-9")
    with pytest.raises(ValueError, match="non e' del progetto"):
        resolve_target("process", "proj-2", "proc-1")
    with pytest.raises(ValueError, match="serve process_id"):
        resolve_target("process", None, None)
    assert resolve_target("process", None, "proc-1") == {
        "scope_type": "process",
        "project_id": "proj-1",
        "process_id": "proc-1",
        "scope_key": "process:proj-1:proc-1",
    }


def test_an_agent_delegates_only_to_its_targets():
    delegate = _delegate(_Scripted(), targets=("process",))

    with pytest.raises(ValueError, match="solo a: process"):
        delegate.func(target="project", project_id="proj-1", task="x", expected_output="y")


def test_without_a_report_the_delegate_gets_one_round_then_the_result_is_partial():
    llm = _Scripted(
        AIMessage(content="Ho guardato, e' al 60%."),
        AIMessage(content="Te l'ho detto: al 60%."),
    )

    result = _delegated(
        _delegate(llm), {"target": "process", "process_id": "proc-1", "task": "Stato?", "expected_output": "Stato"}
    )

    assert not llm.responses, "il delegato ha avuto il giro per consegnare"
    assert any(
        isinstance(m, SystemMessage) and REPORT_TOOL_NAME in m.content for m in llm.seen[1]
    ), "il giro dice cosa manca"
    assert result["status"] == "partial"
    assert "60%" in result["summary"]
    assert any("non e' stato consegnato" in point for point in result["payload"]["punti_aperti"])


def test_two_delegations_start_clean():
    llm = _Scripted(_report(), AIMessage(content="Ok."), _report("partial"), AIMessage(content="Ok."))
    delegate = _delegate(llm)
    args = {"target": "process", "process_id": "proc-1", "task": "Stato?", "expected_output": "Stato"}

    first = _delegated(delegate, args)
    second = _delegated(delegate, args)

    assert (first["status"], second["status"]) == ("done", "partial")
    assert len([m for m in llm.seen[2] if isinstance(m, HumanMessage)]) == 1


def test_the_chats_that_delegate_and_to_whom():
    from backend.agent import chat_tools
    from backend.graphs.consulting.tools import CONSULTANT_TOOL_BUDGET

    tools = chat_tools({"project": object(), "process": object()})
    names = {scope: {item.name for item in items} for scope, items in tools.items()}

    assert "delegate" in names["consultant"] and "delegate" in names["project"]
    # Il processo non delega: niente catene di specialisti.
    assert "delegate" not in names["process"]
    # La consegna che nessuno leggeva non c'e' piu'.
    assert not {"prepare_delegation_payload", "prepare_project_delegation_payload"} & (
        names["consultant"] | names["project"]
    )
    assert len(tools["consultant"]) <= CONSULTANT_TOOL_BUDGET


def test_delegated_specialists_only_read():
    from backend.toolsets.registry import delegated_tools_by_scope

    writes = ("update", "create", "save", "manage", "delete", "remember", "extract", "prepare")
    for scope, items in delegated_tools_by_scope.items():
        for item in items:
            assert not item.name.startswith(writes), f"{scope}: {item.name} scrive"


def test_no_chat_answers_open_the_other_chat_anymore():
    import backend.graphs.consulting.graph as consulting_graph
    import backend.graphs.project.graph as project_graph

    for module in (consulting_graph, project_graph):
        assert not [name for name in vars(module) if name.startswith("delegate_to_")]


def test_the_delegate_spends_the_turn_budget_and_gives_it_back():
    from backend.graphs.agent_budget import COST_KEY, STEPS_KEY, TOOL_CALLS_KEY

    llm = _Scripted(
        _call("read_process_status", {"process_id": "proc-1"}, "c1"),
        _report(),
        AIMessage(content="Ok."),
    )
    args = {"target": "process", "process_id": "proc-1", "task": "Stato?", "expected_output": "Stato"}

    result = _run(_delegate(llm), args, **{STEPS_KEY: 7, TOOL_CALLS_KEY: 4, COST_KEY: 0.25})

    # Tre decisioni e due chiamate del delegato si sommano a quelle del turno.
    assert result[STEPS_KEY] == 10
    assert result[TOOL_CALLS_KEY] == 6
    assert result[COST_KEY] >= 0.25


class _Reporting:
    """Un modello senza stato: consegna il rapporto, poi chiude. Regge le chiamate in parallelo."""

    def bind_tools(self, tools):
        return self

    def stream(self, messages, config=None):
        from langchain_core.messages import ToolMessage

        if any(isinstance(m, ToolMessage) and m.name == REPORT_TOOL_NAME for m in messages):
            yield AIMessage(content="Ok.")
            return
        task = next(m.content for m in messages if isinstance(m, HumanMessage))
        yield _report("partial" if "parziale" in task else "done")


def test_two_delegations_in_one_step_do_not_collide():
    delegate = _delegate(_Reporting())
    base = {"target": "process", "process_id": "proc-1", "expected_output": "Stato"}

    result = _run(delegate, {**base, "task": "Stato completo?"}, {**base, "task": "Stato parziale?"})

    statuses = sorted(_payload(m.content)["status"] for m in result["messages"][1:])
    assert statuses == ["done", "partial"]
