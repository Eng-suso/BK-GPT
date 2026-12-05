"""S1: `assess_twin` per gli agenti, l'artefatto intatto e il controllo dello stato."""

from __future__ import annotations

import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from backend.graphs.agent_plan import ANSWER_CHECK_METADATA_KEY, tool_answer_checks
from backend.simulation.twin import STATUS_LABELS, TwinBaseline, TwinFidelity, TwinGap, TwinParameter, TwinReport
from backend.toolsets import simulation_twin
from backend.toolsets.simulation_read import read_simulation, simulation_figures_have_a_source
from backend.toolsets.simulation_twin import (
    assess_twin,
    latest_twin_report,
    twin_payload,
    twin_status_is_the_codes,
)


def twin_answer_is_the_codes(state: dict, answer: str) -> list[str]:
    return [problem for check in tool_answer_checks([assess_twin]) for problem in check(state, answer)]


def _report(status: str = "da_calibrare") -> TwinReport:
    return TwinReport(
        bpmn_model_id="m1",
        status=status,
        status_label=STATUS_LABELS[status],
        reasons=["Il tempo medio di un caso simulato si allontana dal reale."],
        baseline=TwinBaseline(run_ids=[7, 8, 9], current_revision=True),
        parameters=[TwinParameter(kind="durata", element_id="T1", name="Ricevi", source="inserito dal consulente", origin="manual")],
        fidelity=TwinFidelity(
            event_log_id="log", run_ids=[7, 8, 9], replications=3, reference_cases=40,
            cycle_real_s=10800, cycle_simulated_s=5400, cycle_ci95_half_s=0.0, cycle_error=0.5,
            path_distance=0.0, path_distance_ci95_half=0.0,
        ),
        gaps=[TwinGap(what="Durata: Paga", why="Nessuna fonte.", element_id="T3", weight=0.333)],
        gap_order="euristica",
    )


def _state(report: TwinReport, *, content: str | None = None) -> dict:
    content = content or json.dumps({"payload": twin_payload(report)})
    return {
        "messages": [
            HumanMessage(content="Quanto e' affidabile il gemello?"),
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "assess_twin", "args": {"bpmn_model_id": "m1"}}]),
            ToolMessage(content=content, tool_call_id="c1", name="assess_twin", artifact=report.model_dump()),
        ]
    }


def test_the_tool_returns_the_code_report_as_artifact_and_words_for_the_agent(monkeypatch):
    report = _report()
    monkeypatch.setattr(simulation_twin, "assess_twin_report", lambda _id: report)

    message = assess_twin.invoke(
        {"type": "tool_call", "id": "c1", "name": "assess_twin", "args": {"bpmn_model_id": "m1"}}
    )

    assert isinstance(message, ToolMessage)
    assert message.artifact == report.model_dump()
    text = message.content
    body = json.loads(text[text.index("{") : text.rindex("}") + 1])
    assert body["payload"]["stato"] == "da calibrare"
    assert body["payload"]["fedelta"]["tempo_medio_di_un_caso_reale"] == "3 h 0 min"
    assert body["payload"]["lacune"][0]["peso_nel_tempo_dei_casi"] == "33%"


def test_the_tool_carries_its_answer_checks_and_the_figure_check_runs_once():
    assert assess_twin.metadata[ANSWER_CHECK_METADATA_KEY] == [twin_status_is_the_codes, simulation_figures_have_a_source]
    # Il gemello legge anche la simulazione: il controllo delle cifre non si ripete.
    assert tool_answer_checks([assess_twin, read_simulation]) == [twin_status_is_the_codes, simulation_figures_have_a_source]


def test_the_latest_report_is_read_from_the_artifact():
    report = _report()
    assert latest_twin_report(_state(report)["messages"]) == report
    assert latest_twin_report([HumanMessage(content="ciao")]) is None


def test_an_answer_that_promotes_the_twin_to_validated_is_flagged():
    state = _state(_report("da_calibrare"))
    problems = twin_status_is_the_codes(state, "Il gemello e' validato: possiamo usarlo per le previsioni.")
    assert any("validato" in problem and "da calibrare" in problem for problem in problems)


def test_saying_not_validated_is_not_a_promotion():
    state = _state(_report("da_calibrare"))
    for answer in (
        "Il gemello e' da calibrare: non e' validato, i tempi simulati sono la meta' dei reali.",
        "Il gemello e' da calibrare e non ancora validato.",
        "Il gemello e' da calibrare: non puo' ancora essere considerato validato.",
        "Il gemello e' da calibrare e non e' ancora stato validato.",
        "Il gemello e' da calibrare: per essere validato servono piu' casi.",
    ):
        assert twin_status_is_the_codes(state, answer) == [], answer


def test_the_answer_must_say_the_status_the_code_decided():
    state = _state(_report("da_fonti"))
    assert twin_status_is_the_codes(state, "Il gemello va bene.") == [
        f"La risposta non dice lo stato del gemello: {STATUS_LABELS['da_fonti']}."
    ]
    assert twin_status_is_the_codes(state, "Il gemello e' costruito solo dalle fonti.") == []


def test_a_negation_in_another_clause_does_not_hide_a_promotion():
    state = _state(_report("da_calibrare"))
    answer = "Non serve altro lavoro: il gemello e' da calibrare ma e' validato per le previsioni."
    assert any("presenta il gemello come validato" in problem for problem in twin_status_is_the_codes(state, answer))


def test_a_faithful_paraphrase_of_the_status_is_accepted():
    assert twin_status_is_the_codes(_state(_report("da_fonti")), "Il gemello e' costruito dalle sole fonti.") == []
    assert twin_status_is_the_codes(_state(_report("da_calibrare")), "Il gemello va calibrato.") == []


def test_the_report_that_comes_back_from_a_delegation_is_checked_in_the_chat_that_delegated():
    report = _report("da_calibrare")
    state = {
        "messages": [
            ToolMessage(
                content="rapporto",
                tool_call_id="d1",
                name="delegate",
                artifact={"report": {}, "artifacts": {"assess_twin": report.model_dump()}},
            )
        ]
    }
    assert latest_twin_report(state["messages"]) == report
    assert twin_status_is_the_codes(state, "Il gemello e' validato.")


def test_a_validated_twin_can_be_called_validated():
    assert twin_status_is_the_codes(_state(_report("validato")), "Il gemello e' validato.") == []


def test_figures_of_the_twin_are_traced_to_its_reading():
    state = _state(_report())
    traced = "Il gemello e' da calibrare: un caso dura 3 h 0 min nel reale e 1 h 30 min simulato."
    assert twin_answer_is_the_codes(state, traced) == []
    invented = "Il gemello e' da calibrare: lo scarto e' del 72%."
    assert any("72%" in problem for problem in twin_answer_is_the_codes(state, invented))


def test_without_a_twin_reading_the_check_says_nothing():
    state = {"messages": [HumanMessage(content="ciao")]}
    assert twin_answer_is_the_codes(state, "Il gemello e' validato al 90%.") == []
