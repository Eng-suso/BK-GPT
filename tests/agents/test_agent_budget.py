"""Il runtime ferma l'agente, anche quando l'agente non si ferma da solo.

Il ciclo agente -> tool -> agente non aveva nessun tetto: finiva quando il
modello smetteva di chiedere tool. Un modello che continua a chiedere - per un
difetto di prompt, per un tool che risponde sempre "riprova", o semplicemente
perche' il lavoro e' piu' grande della finestra - girava finche' qualcuno
chiudeva la pagina.

Qui si verifica la garanzia di terminazione, che e' del runtime e non del
modello: tre limiti, e un turno che si ferma dicendo perche' invece di
dichiararsi finito.
"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool

from backend.graphs.agent_budget import (
    BUDGET_EXHAUSTED_MESSAGE,
    EXHAUSTED_KEY,
    STARTED_AT_KEY,
    STEPS_KEY,
    TOOL_CALLS_KEY,
    AgentBudget,
    exhausted_reason,
)
from backend.graphs.common import ConversationState, build_tool_chat_subgraph
from backend.settings import settings


BUDGET = AgentBudget(max_decision_steps=3, max_tool_calls=10, deadline_seconds=60.0)


@tool
def always_more_work(note: str) -> str:
    """Un tool che non conclude mai: risponde e invita a continuare."""
    return f"{note}: servono altri accertamenti."


class _NeverFinishes:
    """Un modello che chiede sempre un altro tool. Esiste, e non e' un'ipotesi."""

    def __init__(self) -> None:
        self.calls = 0

    def stream(self, messages, config=None):  # noqa: ARG002 - firma del runtime
        self.calls += 1
        yield AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "always_more_work",
                    "args": {"note": f"giro {self.calls}"},
                    "id": f"call_{self.calls}",
                }
            ],
        )


def test_steps_budget_stops_the_loop(monkeypatch):
    """Un agente che chiede tool all'infinito viene fermato dal runtime."""
    monkeypatch.setattr(settings, "agent_max_decision_steps", 3)
    monkeypatch.setattr(settings, "agent_max_tool_calls", 50)
    monkeypatch.setattr(settings, "agent_run_deadline_seconds", 60.0)

    llm = _NeverFinishes()
    graph = build_tool_chat_subgraph(
        state_schema=ConversationState,
        tools=[always_more_work],
        llm_with_tools=llm,
        build_context_messages=lambda state: list(state["messages"]),
        agent_node_name="test_agent",
        tool_node_name="test_tools",
    )

    result = graph.invoke({"messages": [HumanMessage(content="vai")]})

    assert llm.calls == 3, "il modello non deve essere invocato oltre il budget di passi"
    assert result[EXHAUSTED_KEY], "lo stop deve restare dichiarato in stato"
    assert result["messages"][-1].content == BUDGET_EXHAUSTED_MESSAGE
    # Il transcript resta coerente: l'ultimo messaggio non e' una tool call
    # rimasta senza risposta, che al turno dopo il provider rifiuterebbe.
    assert not getattr(result["messages"][-1], "tool_calls", None)


def test_tool_call_budget_stops_the_loop(monkeypatch):
    """Leggere all'infinito senza concludere e' l'altro modo di non finire."""
    monkeypatch.setattr(settings, "agent_max_decision_steps", 50)
    monkeypatch.setattr(settings, "agent_max_tool_calls", 2)
    monkeypatch.setattr(settings, "agent_run_deadline_seconds", 60.0)

    llm = _NeverFinishes()
    graph = build_tool_chat_subgraph(
        state_schema=ConversationState,
        tools=[always_more_work],
        llm_with_tools=llm,
        build_context_messages=lambda state: list(state["messages"]),
        agent_node_name="test_agent",
        tool_node_name="test_tools",
    )

    result = graph.invoke({"messages": [HumanMessage(content="vai")]})

    assert llm.calls == 2
    assert "strumenti" in result[EXHAUSTED_KEY]


def test_deadline_is_measured_from_the_start_of_the_run():
    """La scadenza si misura dall'inizio del run, non dall'ultimo passo.

    Rifissare l'istante di partenza a ogni giro renderebbe la scadenza sempre
    lontana, cioe' inesistente.
    """
    state = {STARTED_AT_KEY: 1_000.0, STEPS_KEY: 1, TOOL_CALLS_KEY: 1}

    assert exhausted_reason(state, BUDGET, now=1_030.0) is None
    reason = exhausted_reason(state, BUDGET, now=1_061.0)
    assert reason and "Tempo massimo" in reason


def test_a_fresh_state_has_a_full_budget():
    """Un turno che comincia non e' un turno gia' scaduto."""
    assert exhausted_reason({}, BUDGET) is None


def test_budget_reads_server_policy(monkeypatch):
    monkeypatch.setattr(settings, "agent_max_decision_steps", 7)
    monkeypatch.setattr(settings, "agent_max_tool_calls", 9)
    monkeypatch.setattr(settings, "agent_run_deadline_seconds", 42.0)

    budget = AgentBudget.from_settings()

    assert (budget.max_decision_steps, budget.max_tool_calls, budget.deadline_seconds) == (
        7,
        9,
        42.0,
    )


def test_the_cost_cap_stops_the_task():
    from backend.graphs.agent_budget import COST_KEY

    budget = AgentBudget(max_decision_steps=50, max_tool_calls=50, deadline_seconds=600.0, max_cost_usd=1.0)

    assert exhausted_reason({COST_KEY: 0.99}, budget) is None
    reason = exhausted_reason({COST_KEY: 1.0}, budget)
    assert reason is not None and "spesa" in reason


def test_without_a_cost_cap_cost_never_stops_the_task():
    from backend.graphs.agent_budget import COST_KEY

    assert exhausted_reason({COST_KEY: 1_000.0}, BUDGET) is None


def test_the_cost_cap_reads_server_policy(monkeypatch):
    monkeypatch.setattr(settings, "agent_max_turn_cost_usd", 1.0)
    assert AgentBudget.from_settings().max_cost_usd == 1.0

    monkeypatch.setattr(settings, "agent_max_turn_cost_usd", 0.0)
    assert AgentBudget.from_settings().max_cost_usd is None


def test_response_cost_uses_the_price_list(monkeypatch):
    from backend.graphs.agent_budget import response_cost_usd

    monkeypatch.setattr(settings, "llm_prices_json", '{"gpt-test": {"input": 1.0, "output": 2.0}}')
    response = AIMessage(
        content="ok",
        usage_metadata={"input_tokens": 1_000_000, "output_tokens": 500_000, "total_tokens": 1_500_000},
        response_metadata={"model_name": "gpt-test"},
    )

    assert response_cost_usd(response) == 2.0


def test_a_dated_snapshot_is_priced_as_the_configured_model(monkeypatch):
    from backend.graphs.agent_budget import response_cost_usd

    monkeypatch.setattr(settings, "llm_prices_json", '{"gpt-test": {"input": 1.0, "output": 2.0}}')
    monkeypatch.setattr(settings, "openai_model", "gpt-test")
    monkeypatch.setattr("backend.llm.tasks.chat_model", lambda: None)
    response = AIMessage(
        content="ok",
        usage_metadata={"input_tokens": 1_000_000, "output_tokens": 0, "total_tokens": 1_000_000},
        response_metadata={"model_name": "gpt-test-2026-05-01"},
    )

    assert response_cost_usd(response) == 1.0


def test_without_any_price_the_cap_does_not_invent_a_cost(monkeypatch):
    from backend.graphs.agent_budget import response_cost_usd

    monkeypatch.setattr(settings, "llm_prices_json", "")
    response = AIMessage(
        content="ok",
        usage_metadata={"input_tokens": 100_000, "output_tokens": 0, "total_tokens": 100_000},
        response_metadata={"model_name": "modello-senza-prezzo"},
    )

    assert response_cost_usd(response) == 0.0


def test_no_usage_means_no_cost():
    from backend.graphs.agent_budget import response_cost_usd

    assert response_cost_usd(AIMessage(content="ok")) == 0.0


def test_delegations_of_one_step_split_what_is_left():
    from backend.graphs.agent_budget import AgentBudget, shared_start

    budget = AgentBudget(max_decision_steps=10, max_tool_calls=20, deadline_seconds=60.0, max_cost_usd=1.0)

    assert shared_start((2, 4, 0.2), budget, 1) == (2, 4, 0.2)
    steps, tool_calls, cost = shared_start((2, 4, 0.2), budget, 2)
    # Ognuna ha meta' del resto: 4 passi, 8 chiamate, 0,40 dollari.
    assert (steps, tool_calls) == (6, 12)
    assert abs(cost - 0.6) < 1e-9
    # Un resto piu' piccolo delle deleghe lascia comunque un passo a testa.
    assert shared_start((9, 4, 0.2), budget, 3)[0] == 9
