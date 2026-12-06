"""S2: l'Experiment Runner per gli agenti, il verdetto come artefatto e il controllo dell'esito."""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from backend.graphs.agent_plan import ANSWER_CHECK_METADATA_KEY
from backend.simulation.experiment import compare_groups
from backend.simulation.experiment_runner import ExperimentNotReady, ExperimentStart
from backend.toolsets import simulation_experiment as tools
from backend.toolsets.simulation_read import simulation_figures_have_a_source


def _run(run_id: int, seed: int, cycle: float) -> dict:
    return {
        "id": run_id,
        "status": "completed",
        "request": {"seed": seed},
        "summary": {"cycle": {"avg": cycle}, "waiting": {"avg": cycle / 3}, "cost": {"perCase": 40.0}, "throughputPerHour": 2.0},
    }


def _verdict(factor: float, *, noise=(1.0, 1.2, 0.9, 1.1, 0.8)):
    baseline = [_run(i, 50 + i, 7200 * n) for i, n in enumerate(noise)]
    alternative = [_run(10 + i, 50 + i, 7200 * n * factor) for i, n in enumerate(noise)]
    return compare_groups(
        baseline, alternative, baseline_scenario="AS-IS", alternative_scenario="B · Due approvatori", scenario_id=7
    )


def _payload(content: str) -> dict:
    return json.loads(content[content.index("{") : content.rindex("}") + 1])


def test_compare_scenario_gives_the_text_with_the_figures_and_the_verdict_as_artifact(monkeypatch):
    verdict = _verdict(0.7)
    monkeypatch.setattr(tools, "scenario_verdict", lambda model, scenario: verdict)

    message = tools.compare_scenario.invoke(
        {"type": "tool_call", "id": "c1", "name": "compare_scenario", "args": {"bpmn_model_id": "m-1", "scenario_id": 7}}
    )

    assert message.artifact == verdict.model_dump()
    assert "migliora" in message.content
    body = json.dumps(_payload(message.content), ensure_ascii=False)
    assert "tempo medio di un caso" in body and "livello_degli_intervalli" in body
    # Con poche ripetizioni la certezza non c'e': mai "100%", come nel pannello.
    assert "100%" not in body and "> 99%" in body


def test_without_simulations_there_is_no_verdict_and_no_artifact(monkeypatch):
    def not_ready(model, scenario):
        raise ExperimentNotReady("«B» non ha simulazioni sulla versione di oggi: va lanciato l'esperimento.")

    monkeypatch.setattr(tools, "scenario_verdict", not_ready)

    message = tools.compare_scenario.invoke(
        {"type": "tool_call", "id": "c1", "name": "compare_scenario", "args": {"bpmn_model_id": "m-1", "scenario_id": 7}}
    )

    assert message.artifact is None
    assert "va lanciato" in message.content


def _started(pending: int) -> ExperimentStart:
    return ExperimentStart(
        scenario_id=7, baseline_scenario="AS-IS", alternative_scenario="B", replications=5, seed=50,
        baseline_run_ids=[1, 2], alternative_run_ids=[3, 4], pending=pending,
    )


def test_run_experiment_queues_and_says_where_the_verdict_will_be(monkeypatch):
    monkeypatch.setattr(tools, "start_experiment", lambda model, scenario, n: _started(10))

    message = tools.run_experiment.invoke(
        {"type": "tool_call", "id": "c1", "name": "run_experiment", "args": {"bpmn_model_id": "m-1", "scenario_id": 7}}
    )

    assert message.artifact is None
    assert "in coda" in message.content and "compare_scenario" in message.content


def test_run_experiment_already_done_gives_the_verdict(monkeypatch):
    verdict = _verdict(1.0)
    monkeypatch.setattr(tools, "start_experiment", lambda model, scenario, n: _started(0))
    monkeypatch.setattr(tools, "scenario_verdict", lambda model, scenario: verdict)

    message = tools.run_experiment.invoke(
        {"type": "tool_call", "id": "c1", "name": "run_experiment", "args": {"bpmn_model_id": "m-1", "scenario_id": 7}}
    )

    assert message.artifact == verdict.model_dump()
    assert "non distinguibile dal caso" in message.content


def _state(verdict, *, delegated: bool = False) -> dict:
    if delegated:
        tool = ToolMessage(
            content="rapporto",
            tool_call_id="d1",
            name="delegate",
            artifact={"report": {}, "artifacts": [{"tool": "compare_scenario", "artifact": verdict.model_dump()}]},
        )
    else:
        tool = ToolMessage(content="verdetto", tool_call_id="c1", name="compare_scenario", artifact=verdict.model_dump())
    return {"messages": [HumanMessage(content="B e' meglio?"), AIMessage(content=""), tool]}


def test_an_alternative_not_distinguishable_cannot_be_presented_as_an_improvement():
    state = _state(_verdict(1.0))

    problems = tools.verdict_is_the_codes(state, "Con B il processo migliora: conviene farlo.")

    assert problems and "non distinguibile" in problems[0]


@pytest.mark.parametrize(
    "answer",
    [
        "La differenza di B non e' distinguibile dal caso: non migliora, con queste ripetizioni.",
        "B non si distingue dall'AS-IS; senza un intervallo che esclude lo zero non si puo' dire che sia meglio.",
    ],
)
def test_a_negated_improvement_with_the_outcome_said_passes(answer):
    assert tools.verdict_is_the_codes(_state(_verdict(1.0)), answer) == []


def test_an_improvement_said_as_the_code_decided_passes_and_one_left_unsaid_is_flagged():
    state = _state(_verdict(0.7))

    assert tools.verdict_is_the_codes(state, "B migliora il tempo medio di un caso.") == []
    assert tools.verdict_is_the_codes(state, "Ho guardato B.")


def test_the_verdict_arrived_with_a_delegation_is_checked_too():
    state = _state(_verdict(1.0), delegated=True)

    assert tools.verdict_is_the_codes(state, "B e' migliore dell'AS-IS.")


def test_without_a_verdict_in_the_turn_nothing_is_checked():
    assert tools.verdict_is_the_codes({"messages": [HumanMessage(content="ciao")]}, "B migliora.") == []


def test_the_tools_carry_the_outcome_check_and_the_figure_check():
    for tool in (tools.compare_scenario, tools.run_experiment):
        checks = tool.metadata[ANSWER_CHECK_METADATA_KEY]
        assert tools.verdict_is_the_codes in checks and simulation_figures_have_a_source in checks


def test_figures_quoted_from_the_verdict_have_a_source(monkeypatch):
    verdict = _verdict(0.7)
    monkeypatch.setattr(tools, "scenario_verdict", lambda model, scenario: verdict)
    message = tools.compare_scenario.invoke(
        {"type": "tool_call", "id": "c1", "name": "compare_scenario", "args": {"bpmn_model_id": "m-1", "scenario_id": 7}}
    )
    line = _payload(message.content)["payload"]["kpi"][0]
    state = {"messages": [HumanMessage(content="B e' meglio?"), AIMessage(content=""), message]}

    answer = f"B migliora: il tempo medio di un caso passa da {line['as_is']} a {line['alternativa']}."

    assert simulation_figures_have_a_source(state, answer) == []
    assert simulation_figures_have_a_source(state, "B migliora: il tempo scende a 17 ore e 3 minuti.")


def test_counting_per_part_does_not_hide_an_unfounded_improvement():
    state = _state(_verdict(1.0))

    assert tools.verdict_is_the_codes(state, "Con 5 ripetizioni per parte l'alternativa migliora il tempo.")


def test_an_improvement_of_a_kpi_that_the_code_found_improving_passes():
    noise = (1.0, 1.2, 0.9, 1.1, 0.8)
    baseline = [_run(i, 50 + i, 7200 * n) for i, n in enumerate(noise)]
    alternative = [
        {**_run(10 + i, 50 + i, 7200 * n), "summary": {**_run(0, 0, 7200 * n)["summary"], "cost": {"perCase": 30.0 + i}}}
        for i, n in enumerate(noise)
    ]
    verdict = compare_groups(baseline, alternative, alternative_scenario="C", scenario_id=8)
    assert verdict.outcome == "non_distinguibile"

    answer = "Sul tempo C non si distingue dall'AS-IS; il costo per caso migliora."

    assert tools.verdict_is_the_codes(_state(verdict), answer) == []
    assert tools.verdict_is_the_codes(_state(verdict), "Meglio aspettare: C non si distingue dal caso.") == []


def test_every_verdict_of_a_delegation_reaches_the_check():
    a, b = _verdict(0.7), _verdict(1.0).model_copy(update={"scenario_id": 8, "alternative_scenario": "C"})
    message = ToolMessage(
        content="rapporto",
        tool_call_id="d1",
        name="delegate",
        artifact={"report": {}, "artifacts": [
            {"tool": "compare_scenario", "artifact": a.model_dump()},
            {"tool": "compare_scenario", "artifact": b.model_dump()},
        ]},
    )

    assert [v.scenario_id for v in tools.latest_verdicts([message])] == [7, 8]
    assert tools.verdict_is_the_codes({"messages": [message]}, "B migliora; C non si distingue dal caso.") == []


def test_with_several_alternatives_the_interval_level_is_said(monkeypatch):
    verdict = _verdict(0.7).model_copy(update={"comparisons": 3})
    monkeypatch.setattr(tools, "scenario_verdict", lambda model, scenario: verdict)

    message = tools.compare_scenario.invoke(
        {"type": "tool_call", "id": "c1", "name": "compare_scenario", "args": {"bpmn_model_id": "m-1", "scenario_id": 7}}
    )

    assert _payload(message.content)["payload"]["livello_degli_intervalli"] == "98%"


def test_a_full_queue_is_said_not_raised(monkeypatch):
    from backend.simulation.service import SimulationCapacityError

    def full(model, scenario, n):
        raise SimulationCapacityError("La coda delle simulazioni e' piena: riprova fra qualche minuto.")

    monkeypatch.setattr(tools, "start_experiment", full)

    message = tools.run_experiment.invoke(
        {"type": "tool_call", "id": "c1", "name": "run_experiment", "args": {"bpmn_model_id": "m-1", "scenario_id": 7}}
    )

    assert message.status != "error" and "piena" in message.content
