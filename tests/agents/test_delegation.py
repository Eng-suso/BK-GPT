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

import itertools
import json
import threading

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
    llm = _Scripted(_call("read_process_status", {"process_id": "proc-1"}, "c1"), _report())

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
    llm = _Scripted(_call("read_process_status", {"process_id": "proc-2"}, "c1"), _report("blocked"))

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
        # Il processo non e' nel database del test: il suo modello non si trova.
        "bpmn_model_id": None,
        "scope_key": "process:proj-1:proc-1",
    }


def test_an_agent_delegates_only_to_its_targets():
    delegate = _delegate(_Scripted(), targets=("process",))

    with pytest.raises(ValueError, match="solo a: process"):
        delegate.func(target="project", project_id="proj-1", task="x", expected_output="y", config={})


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
    llm = _Scripted(_report(), _report("partial"))
    delegate = _delegate(llm)
    args = {"target": "process", "process_id": "proc-1", "task": "Stato?", "expected_output": "Stato"}

    first = _delegated(delegate, args)
    second = _delegated(delegate, args)

    assert (first["status"], second["status"]) == ("done", "partial")
    assert len([m for m in llm.seen[1] if isinstance(m, HumanMessage)]) == 1


def test_the_chats_that_delegate_and_to_whom():
    from backend.agent import chat_tools
    from backend.graphs.consulting.tools import CONSULTANT_TOOL_BUDGET

    from types import SimpleNamespace

    agent = SimpleNamespace(answer_checks=[])
    tools = chat_tools({"project": agent, "process": agent, "twin": agent, "experiment": agent})
    names = {scope: {item.name for item in items} for scope, items in tools.items()}

    assert all("delegate" in names[scope] for scope in ("consultant", "project", "process"))
    # Il processo delega solo agli specialisti della simulazione, e loro non delegano: niente catene.
    from backend.toolsets.registry import DELEGATION_TARGETS, delegated_tools_by_scope

    assert DELEGATION_TARGETS["process"] == ("twin", "experiment")
    assert all(item.name != "delegate" for items in delegated_tools_by_scope.values() for item in items)
    # La consegna che nessuno leggeva non c'e' piu'.
    assert not {"prepare_delegation_payload", "prepare_project_delegation_payload"} & (
        names["consultant"] | names["project"]
    )
    assert len(tools["consultant"]) <= CONSULTANT_TOOL_BUDGET


def test_delegated_specialists_only_read():
    from backend.toolsets.registry import delegated_tools_by_scope

    writes = ("update", "create", "save", "manage", "delete", "remember", "extract", "prepare", "run")
    for scope, items in delegated_tools_by_scope.items():
        for item in items:
            # L'Experiment Runner (S2) mette in coda simulazioni di scenari salvati dal
            # consulente: e' il suo mestiere, e solo il suo.
            if (scope, item.name) == ("experiment", "run_experiment"):
                continue
            assert not item.name.startswith(writes), f"{scope}: {item.name} scrive"


def test_no_chat_answers_open_the_other_chat_anymore():
    import backend.graphs.consulting.graph as consulting_graph
    import backend.graphs.project.graph as project_graph

    for module in (consulting_graph, project_graph):
        assert not [name for name in vars(module) if name.startswith("delegate_to_")]


def test_the_delegate_spends_the_turn_budget_and_gives_it_back():
    from backend.graphs.agent_budget import COST_KEY, STEPS_KEY, TOOL_CALLS_KEY, turn_spent

    llm = _Scripted(_call("read_process_status", {"process_id": "proc-1"}, "c1"), _report())
    args = {"target": "process", "process_id": "proc-1", "task": "Stato?", "expected_output": "Stato"}

    result = _run(_delegate(llm), args, **{STEPS_KEY: 7, TOOL_CALLS_KEY: 4, COST_KEY: 0.25})

    # Due decisioni e due chiamate del delegato si sommano a quelle del turno;
    # consegnato il rapporto il delegato si ferma, senza un'altra decisione.
    steps, tool_calls, cost = turn_spent(result)
    assert (steps, tool_calls) == (9, 6)
    assert cost >= 0.25
    assert not llm.responses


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
    # La spesa di entrambe resta nel turno: una decisione e una chiamata ciascuna.
    from backend.graphs.agent_budget import turn_spent

    assert turn_spent(result)[:2] == (2, 2)


class _AlwaysReading:
    """Un modello che non consegna mai: legge finche' il budget lo ferma."""

    def bind_tools(self, tools):
        return self

    ids = itertools.count()

    def stream(self, messages, config=None):
        yield _call("read_process_status", {"process_id": "proc-1"}, f"c-{next(self.ids)}")


def test_delegations_of_one_step_share_what_is_left_of_the_turn(monkeypatch):
    # Partono dagli stessi contatori: senza dividere il resto, ognuna lo
    # spenderebbe tutto e il turno sforerebbe il tetto per il numero delle deleghe.
    from backend.graphs.agent_budget import turn_spent
    from backend.settings import settings

    monkeypatch.setattr(settings, "agent_max_decision_steps", 8)
    monkeypatch.setattr(settings, "agent_max_tool_calls", 50)
    base = {"target": "process", "process_id": "proc-1", "expected_output": "Stato"}

    result = _run(_delegate(_AlwaysReading()), {**base, "task": "Primo?"}, {**base, "task": "Secondo?"})

    assert turn_spent(result)[0] <= 8


class _MeetingReporting(_Reporting):
    """Come `_Reporting`, ma ogni specialista aspetta l'altro prima di decidere.

    In fila il primo aspetterebbe un secondo che non parte mai: la barriera scade
    e la delega fallisce. Insieme si incontrano e consegnano.
    """

    def __init__(self):
        self.meeting = threading.Barrier(2, timeout=5)

    def stream(self, messages, config=None):
        self.meeting.wait()
        yield from super().stream(messages, config)


def test_two_delegations_in_one_step_run_at_the_same_time():
    # Il confronto fra processi conta su questo (delegation_policy, punto 5): le
    # deleghe chieste nello stesso passo girano insieme, e il consulente aspetta
    # lo specialista piu' lento, non la somma.
    delegate = _delegate(_MeetingReporting())
    base = {"target": "process", "process_id": "proc-1", "expected_output": "Stato"}

    result = _run(delegate, {**base, "task": "Primo?"}, {**base, "task": "Secondo?"})

    assert sorted(_payload(m.content)["status"] for m in result["messages"][1:]) == ["done", "done"]


def test_the_delegate_keeps_the_parent_config_and_reads_in_delegated_mode():
    llm = _Scripted(_report())
    agents = build_delegated_agents(
        llm,
        lambda state: [SystemMessage(content=f"mode={state.get('chat_mode')}"), *state["messages"]],
        {"process": [read_process_status]},
    )
    args = {"target": "process", "process_id": "proc-1", "task": "Stato?", "expected_output": "Stato"}
    from langgraph.graph import END, START, StateGraph
    from langgraph.prebuilt import ToolNode

    from backend.graphs.common import ConversationState

    graph = StateGraph(ConversationState)
    graph.add_node("tools", ToolNode([build_delegate_tool(agents, targets=("process",))]))
    graph.add_edge(START, "tools")
    graph.add_edge("tools", END)
    graph.compile().invoke(
        {"messages": [AIMessage(content="", tool_calls=[{"name": "delegate", "args": args, "id": "d1"}])]},
        {"tags": ["turno-consulente"]},
    )

    assert "turno-consulente" in llm.tags[0] and "nostream" in llm.tags[0]
    assert llm.seen[0][0].content == "mode=delegated"


def test_simulation_figures_in_the_report_are_checked(monkeypatch):
    from langchain_core.messages import ToolMessage

    from backend.graphs.agent_plan import tool_answer_checks
    from backend.graphs.delegation import DelegationReport, _checked
    from backend.toolsets.simulation_read import read_simulation

    read = ToolMessage(
        content='read_simulation_run\n{"payload": {"kpi": [{"id": "K2", "valore": "2 h 15 min"}]}}',
        tool_call_id="c1",
        name="read_simulation",
    )
    result = {"messages": [HumanMessage(content="Compito"), read]}
    report = DelegationReport(status="done", answer="Un caso dura 2 h 15 min [K2], si taglia del 30%.")

    checked = _checked(report, result, tool_answer_checks([read_simulation]))

    assert any("30%" in point for point in checked.open_points)
    assert "2 h" not in " ".join(checked.open_points)


def test_the_delegated_budget_channels_are_the_ones_the_budget_reads():
    from backend.graphs.agent_budget import DELEGATED_BUDGET_KEYS
    from backend.graphs.common import ConversationState

    assert set(DELEGATED_BUDGET_KEYS) <= set(ConversationState.__annotations__)


def test_the_twin_specialist_returns_the_code_report_and_cannot_promote_it(monkeypatch):
    """S1: il gemello AS-IS come specialista delegato.

    Il `TwinReport` arriva a chi delega com'e' uscito dal codice (artefatto di
    `assess_twin`), e un rapporto che chiama validato un gemello da calibrare
    torna con il problema fra i punti aperti.
    """
    from backend.toolsets import simulation_twin
    from backend.toolsets.simulation_twin import assess_twin
    from tests.agents.test_simulation_twin import _report as twin_report

    report = twin_report("da_calibrare")
    monkeypatch.setattr(simulation_twin, "assess_twin_report", lambda _id: report)
    monkeypatch.setattr("backend.workspace_database.get_process", lambda _id: {"bpmn_model_id": "m1"})
    owners = {"proc-1": {"project_id": "proj-1", "process_id": "proc-1"}, "m1": {"project_id": "proj-1", "process_id": "proc-1"}}
    monkeypatch.setattr(scoped_tools_module, "_owners", lambda kind, row_id: owners.get(row_id))
    llm = _Scripted(
        _call("assess_twin", {"bpmn_model_id": "m1"}, "c1"),
        _call(
            REPORT_TOOL_NAME,
            {"status": "done", "answer": "Il gemello e' validato: si puo' usare per le previsioni."},
            "r1",
        ),
    )
    agents = build_delegated_agents(llm, _context, {"twin": [assess_twin]}, {"twin": "mestiere del gemello"})
    delegate = build_delegate_tool(agents, targets=("twin",))

    result = _run(
        delegate,
        {"target": "twin", "process_id": "proc-1", "task": "Quanto e' affidabile il gemello?", "expected_output": "Stato"},
    )

    message = result["messages"][-1]
    assert message.artifact["artifacts"] == [{"tool": "assess_twin", "artifact": report.model_dump()}]
    assert any("da calibrare" in point for point in _payload(message.content)["payload"]["punti_aperti"])
    # Il mestiere del gemello sta nel suo contratto; lo scope porta il modello del processo.
    assert "mestiere del gemello" in str(llm.seen[0][0].content) or any(
        "mestiere del gemello" in str(m.content) for m in llm.seen[0]
    )


def test_the_experiment_specialist_returns_the_code_verdict_and_cannot_promote_it(monkeypatch):
    """S2: l'Experiment Runner come specialista delegato.

    Il `ComparisonVerdict` arriva a chi delega com'e' uscito dal codice, e un
    rapporto che presenta come miglioramento un'alternativa non distinguibile
    torna con il problema fra i punti aperti.
    """
    from backend.toolsets import simulation_experiment
    from backend.toolsets.simulation_experiment import compare_scenario
    from tests.agents.test_simulation_experiment import _verdict

    verdict = _verdict(1.0)
    monkeypatch.setattr(simulation_experiment, "scenario_verdict", lambda model, scenario: verdict)
    monkeypatch.setattr("backend.workspace_database.get_process", lambda _id: {"bpmn_model_id": "m1"})
    owners = {"proc-1": {"project_id": "proj-1", "process_id": "proc-1"}, "m1": {"project_id": "proj-1", "process_id": "proc-1"}}
    monkeypatch.setattr(scoped_tools_module, "_owners", lambda kind, row_id: owners.get(row_id))
    llm = _Scripted(
        _call("compare_scenario", {"bpmn_model_id": "m1", "scenario_id": 7}, "c1"),
        _call(REPORT_TOOL_NAME, {"status": "done", "answer": "Con B il processo migliora: conviene."}, "r1"),
    )
    agents = build_delegated_agents(llm, _context, {"experiment": [compare_scenario]})
    delegate = build_delegate_tool(agents, targets=("experiment",))

    result = _run(
        delegate,
        {"target": "experiment", "process_id": "proc-1", "task": "B e' meglio dell'AS-IS?", "expected_output": "Esito"},
    )

    message = result["messages"][-1]
    assert message.artifact["artifacts"] == [{"tool": "compare_scenario", "artifact": verdict.model_dump()}]
    assert any("non distinguibile" in point for point in _payload(message.content)["payload"]["punti_aperti"])


def test_from_a_process_chat_the_delegate_takes_the_chat_process_when_none_is_given():
    """Dalla chat di un processo il modello ometteva o sbagliava l'id (banco E1)."""
    from langgraph.graph import END, START, StateGraph
    from langgraph.prebuilt import ToolNode

    from backend.graphs.process.state import ProcessState

    llm = _Scripted(_call("read_process_status", {"process_id": "proc-1"}, "c1"), _report())
    graph = StateGraph(ProcessState)
    graph.add_node("tools", ToolNode([_delegate(llm)]))
    graph.add_edge(START, "tools")
    graph.add_edge("tools", END)
    args = {"target": "process", "task": "Stato?", "expected_output": "Stato"}
    result = graph.compile().invoke(
        {
            "messages": [AIMessage(content="", tool_calls=[{"name": "delegate", "args": args, "id": "d1"}])],
            "scope_type": "process",
            "project_id": "proj-1",
            "process_id": "proc-1",
        }
    )

    assert _payload(result["messages"][-1].content)["entity_id"] == "proc-1"
    assert READS == [{"process_id": "proc-1"}]


def test_outside_a_process_chat_a_missing_process_id_is_still_an_error():
    with pytest.raises(ValueError, match="process_id"):
        _run(_delegate(_Scripted()), {"target": "process", "task": "Stato?", "expected_output": "Stato"})


def test_from_a_process_chat_another_process_is_refused_by_the_tool_itself():
    from langgraph.graph import END, START, StateGraph
    from langgraph.prebuilt import ToolNode

    from backend.graphs.process.state import ProcessState

    graph = StateGraph(ProcessState)
    graph.add_node("tools", ToolNode([_delegate(_Scripted())]))
    graph.add_edge(START, "tools")
    graph.add_edge("tools", END)
    args = {"target": "process", "process_id": "proc-2", "task": "Stato?", "expected_output": "Stato"}
    with pytest.raises(ValueError, match="non e. lo scope"):
        graph.compile().invoke(
            {
                "messages": [AIMessage(content="", tool_calls=[{"name": "delegate", "args": args, "id": "d1"}])],
                "scope_type": "process",
                "project_id": "proj-1",
                "process_id": "proc-1",
            }
        )
    assert READS == []


def _from_project_chat(delegate, args: dict) -> list:
    """La delega come la esegue il nodo dei tool di una chat progetto, con il controllo dello scope."""
    from langgraph.graph import END, START, StateGraph

    from backend.graphs.project.state import ProjectState
    from backend.graphs.scoped_tools import build_scoped_tool_node

    graph = StateGraph(ProjectState)
    graph.add_node("tools", build_scoped_tool_node([delegate]))
    graph.add_edge(START, "tools")
    graph.add_edge("tools", END)
    result = graph.compile().invoke(
        {
            "messages": [AIMessage(content="", tool_calls=[{"name": "delegate", "args": args, "id": "d1"}])],
            "scope_type": "project",
            "project_id": "proj-1",
        }
    )
    return result["messages"][1:]


def test_from_a_project_chat_the_runtime_puts_the_chat_project_in_the_delegation():
    llm = _Scripted(_call("read_process_status", {"process_id": "proc-1"}, "c1"), _report())
    args = {"target": "process", "process_id": "proc-1", "task": "Stato?", "expected_output": "Stato"}

    messages = _from_project_chat(_delegate(llm), args)

    assert _payload(messages[-1].content)["entity_id"] == "proc-1"
    assert READS == [{"process_id": "proc-1"}]


def test_from_a_project_chat_a_process_of_another_project_is_not_delegated():
    args = {"target": "process", "process_id": "proc-altrove", "task": "Stato?", "expected_output": "Stato"}

    messages = _from_project_chat(_delegate(_Scripted()), args)

    assert READS == []
    assert messages[-1].status == "error"
    assert "non appartiene" in messages[-1].content


def _guarded_delegate(llm, seen: list):
    """Un delegato a processo il cui tool passa dai chokepoint dello scope, come i tool veri."""

    @tool
    def read_guarded_process(process_id: str) -> str:
        """Legge il processo."""
        from backend.agents.scope_guard import active_scope, assert_process_in_scope, assert_project_in_scope

        assert_project_in_scope("proj-1")
        assert_process_in_scope(process_id)
        seen.append(active_scope())
        return f"Processo {process_id}: discovery al 60%."

    agents = build_delegated_agents(llm, _context, {"process": [read_guarded_process]})
    return build_delegate_tool(agents, targets=("process",))


def test_from_the_consultant_chat_the_specialist_reads_in_the_delegated_scope():
    """La chat del consulente non ha un progetto: lo specialista lavora in quello delegato.

    Prima i chokepoint (`assert_project_in_scope`) leggevano ancora lo scope del
    consulente e rifiutavano ogni lettura dello specialista: "lo scope del thread
    e' 'consultant' (nessun progetto autorizzato)".
    """
    from backend.agents.scope_guard import active_scope, bind_active_scope
    from backend.schemas.chat import ConsultantChatScope

    seen: list = []
    llm = _Scripted(_call("read_guarded_process", {"process_id": "proc-1"}, "c1"), _report())
    delegate = _guarded_delegate(llm, seen)
    consultant = ConsultantChatScope(type="consultant")

    with bind_active_scope(consultant):
        result = _delegated(
            delegate,
            {"target": "process", "process_id": "proc-1", "task": "Stato", "expected_output": "Stato"},
            scope_type="consultant",
        )
        # Finita la delega, chi ha delegato e' di nuovo nel suo scope.
        assert active_scope() == consultant

    assert result["status"] == "done"
    assert len(seen) == 1
    scope = seen[0]
    assert (scope.type, scope.project_id, scope.process_id) == ("process", "proj-1", "proc-1")


def test_a_delegation_does_not_move_a_project_chat_into_another_project():
    """La delega cambia lo scope per lo specialista, ma non allarga quello di chi delega.

    Una chat vincolata a proj-2 che delega un processo di proj-1 senza dire il
    progetto non deve far leggere proj-1 allo specialista.
    """
    from backend.agents.scope_guard import ScopeViolation, bind_active_scope
    from backend.schemas.chat import ProjectChatScope

    seen: list = []
    delegate = _guarded_delegate(_Scripted(), seen)

    with bind_active_scope(ProjectChatScope(type="project", project_id="proj-2")):
        with pytest.raises(ScopeViolation, match="proj-1"):
            _run(delegate, {"target": "process", "process_id": "proc-1", "task": "Stato", "expected_output": "Stato"})

    assert seen == []
