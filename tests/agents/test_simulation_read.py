"""S0: la simulazione letta dalla chat, con ogni cifra tracciata.

Il contratto: il tool legge senza cambiare niente, una simulazione di un altro
modello non si legge, ogni KPI arriva con un id [K#] e il valore formattato dal
codice, e `untraced_figures` trova i numeri di una risposta che non vengono da
un risultato di tool.
"""

from __future__ import annotations

import json

import pytest

from backend.simulation import advisor as advisor_module
from backend.simulation import storage as storage_module
from backend.simulation.advisor import Experiment, ExperimentEstimate, ExperimentReport
from backend.toolsets.simulation_read import (
    duration_label,
    read_simulation,
    run_facts,
    untraced_figures,
)

SUMMARY = {
    "casesCompleted": 120,
    "cycle": {"avg": 8_100, "p90": 14_400},
    "waiting": {"avg": 5_400, "share": 0.6667},
    "processing": {"avg": 2_700},
    "cost": {"perCase": 42.5},
    "throughputPerHour": 3.75,
    "byResource": [
        {"id": "r1", "name": "Back office", "utilizationPct": 64},
        {"id": "r2", "name": "Credito", "utilizationPct": 97},
    ],
    "bottleneck": {
        "el": "Task_1",
        "name": "Verifica documenti",
        "score": 0.8,
        "factors": {"waitingContribution": 0.55, "utilization": 0.97},
    },
}

RUN = {
    "id": 7,
    "bpmn_model_id": "bpmn-1",
    "scenario_name": "AS-IS",
    "status": "completed",
    "created_at": "2026-12-01T10:00:00",
    "summary": SUMMARY,
    "scenario": {"pools": []},
    "request": {"seed": 11},
    "error": None,
}


def _payload(result: str) -> dict:
    start = result.index("{")
    return json.loads(result[start : result.rindex("}") + 1])


@pytest.fixture
def stored_run(monkeypatch):
    monkeypatch.setattr(storage_module, "get_simulation_run", lambda run_id: dict(RUN) if run_id == 7 else None)
    sensitivity = {**RUN, "id": 8, "request": {"sensitivity": {"param": "arrivi"}}}
    monkeypatch.setattr(
        storage_module,
        "list_simulation_runs",
        lambda model_id, limit=None: [dict(sensitivity), dict(RUN)] if model_id == "bpmn-1" else [],
    )
    monkeypatch.setattr(
        advisor_module,
        "suggest_experiments",
        lambda summary, scenario, request=None: ExperimentReport(
            experiments=[
                Experiment(
                    kind="add_resource",
                    pool_id="p1",
                    pool_name="Credito",
                    from_amount=2,
                    to_amount=3,
                    rationale="La coda si forma sulla verifica.",
                    estimate=ExperimentEstimate(cycle_pct=-0.42, cost_pct=0.08),
                    target_el="Task_1",
                    target_name="Verifica documenti",
                )
            ]
        ),
    )


def test_durations_read_like_a_consultant_writes_them():
    assert duration_label(35) == "35 s"
    assert duration_label(2_400) == "40 min"
    assert duration_label(8_100) == "2 h 15 min"
    assert duration_label(90_000) == "1 g 1 h"
    assert duration_label(None) == "n/d"


def test_every_kpi_has_an_id_and_a_formatted_value():
    facts = run_facts(SUMMARY)

    assert [fact["id"] for fact in facts] == [f"K{index}" for index in range(1, len(facts) + 1)]
    values = {fact["kpi"]: fact["valore"] for fact in facts}
    assert values["Tempo medio di un caso"] == "2 h 15 min"
    assert values["Quota del tempo passata in attesa"] == "67%"
    assert values["Costo per caso"] == "42,5"
    # Le risorse piu' cariche prima: e' li' che si guarda.
    assert [fact["kpi"] for fact in facts if fact["kpi"].startswith("Utilizzo")][0] == "Utilizzo di Credito"
    assert values["Quota dell'attesa totale che si forma su Verifica documenti"] == "55%"
    assert run_facts(None) == []


def test_the_run_view_gives_kpis_bottleneck_and_heuristic_experiments(stored_run):
    payload = _payload(read_simulation.invoke({"view": "run", "bpmn_model_id": "bpmn-1", "run_id": 7}))

    assert payload["status"] == "ok"
    body = payload["payload"]
    assert body["collo_di_bottiglia"] == "Verifica documenti"
    assert body["kpi"][0] == {"id": "K1", "kpi": "Casi completati", "valore": "120"}
    assert body["esperimenti_proposti"][0]["stima_tempo_di_un_caso"] == "-42%"
    assert body["seed"] == 11


def test_a_run_of_another_model_is_not_read(stored_run):
    with pytest.raises(ValueError, match="non e' di questo modello"):
        read_simulation.func(view="run", bpmn_model_id="bpmn-2", run_id=7)
    with pytest.raises(ValueError, match="non e' di questo modello"):
        read_simulation.func(view="run", bpmn_model_id="bpmn-1", run_id=99)
    with pytest.raises(ValueError, match="serve run_id"):
        read_simulation.func(view="run", bpmn_model_id="bpmn-1")


def test_the_runs_view_lists_the_latest(stored_run):
    body = _payload(read_simulation.invoke({"view": "runs", "bpmn_model_id": "bpmn-1"}))

    # La variante di sensitivita' non e' un risultato del processo: non si elenca.
    assert body["summary"] == "Le ultime 1 simulazioni di questo modello, la piu' recente prima."
    assert [line["run_id"] for line in body["payload"]["simulazioni"]] == [7]
    assert body["payload"]["simulazioni"][0]["run_id"] == 7
    assert body["payload"]["simulazioni"][0]["tempo_medio_di_un_caso"] == "2 h 15 min"
    empty = _payload(read_simulation.invoke({"view": "runs", "bpmn_model_id": "bpmn-2"}))
    assert empty["summary"] == "Nessuna simulazione per questo modello."


def test_an_answer_that_cites_the_tool_has_no_untraced_figures(stored_run):
    result = read_simulation.invoke({"view": "run", "bpmn_model_id": "bpmn-1", "run_id": 7})
    answer = (
        "Un caso dura in media 2 h 15 min [K2]; il 67% [K5] del tempo e' attesa, "
        "soprattutto su Verifica documenti (55%) [K12]."
    )

    assert untraced_figures(answer, [result]) == set()


def test_an_invented_or_recomputed_figure_is_caught(stored_run):
    result = read_simulation.invoke({"view": "run", "bpmn_model_id": "bpmn-1", "run_id": 7})

    # 2,25 h e' 2 h 15 min ricalcolato; 30% non c'e' (il 30 di "1 h 30 min" e' un'altra cosa).
    assert untraced_figures("Un caso dura 2,25 h [K2] e si puo' tagliare del 30%.", [result]) == {"2,25", "30%"}


def test_the_tool_only_reads():
    assert read_simulation.name == "read_simulation"
    assert set(read_simulation.args_schema.model_json_schema()["properties"]["view"]["enum"]) == {
        "runs",
        "run",
        "scenarios",
        "readiness",
    }


def test_the_scenarios_view_counts_changes_and_stale_edits(monkeypatch):
    from types import SimpleNamespace

    from backend.simulation import scenarios as scenarios_module

    def scenario(name, label, patch, conflicts):
        return SimpleNamespace(name=name, label=label, revision=2, patch=patch, conflicts=conflicts, outcome=None)

    workspace = SimpleNamespace(
        baseline=scenario("AS-IS", "as_is", [], []),
        alternatives=[scenario("Piu' credito", "b", [{"op": "set"}, {"op": "set"}], [{"op": "set"}])],
    )
    monkeypatch.setattr(scenarios_module, "get_scenario_workspace", lambda model_id: workspace)

    body = _payload(read_simulation.invoke({"view": "scenarios", "bpmn_model_id": "bpmn-1"}))

    assert body["summary"] == "AS-IS salvato, 1 alternative."
    alternative = body["payload"]["alternative"][0]
    assert alternative["modifiche_rispetto_ad_as_is"] == 2
    assert alternative["modifiche_che_non_si_applicano_piu"] == 1


def _turn(result: str, question: str = "Com'e' andata l'ultima simulazione?") -> dict:
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    return {
        "messages": [
            HumanMessage(content="Domanda vecchia con 30% dentro."),
            AIMessage(content="Risposta vecchia."),
            HumanMessage(content=question),
            AIMessage(content="", tool_calls=[{"name": "read_simulation", "args": {}, "id": "c1"}]),
            ToolMessage(content=result, tool_call_id="c1", name="read_simulation"),
        ]
    }


def test_the_runtime_flags_figures_without_a_source(stored_run):
    from backend.toolsets.simulation_read import simulation_figures_have_a_source

    result = read_simulation.invoke({"view": "run", "bpmn_model_id": "bpmn-1", "run_id": 7})

    assert simulation_figures_have_a_source(_turn(result), "Dura 2 h 15 min [K2], nel 67% [K5] e' attesa.") == []
    # Una cifra di un turno vecchio non fa da fonte; contare (3 alternative) non e' un KPI.
    problems = simulation_figures_have_a_source(_turn(result), "Con 3 alternative si taglia del 30%.")
    assert problems == [
        "Queste cifre della risposta non vengono dalla simulazione letta: 30%. Prendile come non verificate."
    ]
    # La cifra scritta dal consulente nella domanda e' una fonte.
    assert simulation_figures_have_a_source(_turn(result, "E se tagliassi del 30%?"), "Tagliare del 30% ...") == []


def test_without_a_simulation_read_the_check_stays_quiet():
    from langchain_core.messages import HumanMessage

    from backend.toolsets.simulation_read import simulation_figures_have_a_source

    assert simulation_figures_have_a_source({"messages": [HumanMessage(content="ciao")]}, "Fatturato 1.200.000") == []


def test_a_run_that_did_not_finish_gives_no_kpis(monkeypatch, stored_run):
    failed = {**RUN, "status": "failed", "error": "motore giu'"}
    monkeypatch.setattr(storage_module, "get_simulation_run", lambda run_id: dict(failed))

    body = _payload(read_simulation.invoke({"view": "run", "bpmn_model_id": "bpmn-1", "run_id": 7}))

    assert body["payload"]["kpi"] == [] and body["payload"]["esperimenti_proposti"] == []
    assert "non riuscita" in body["warnings"][0]


def test_ids_seed_and_dates_are_not_sources(stored_run):
    result = read_simulation.invoke({"view": "run", "bpmn_model_id": "bpmn-1", "run_id": 7})

    # 2026 e 11 sono la data e il seed del run, non cifre da citare.
    assert untraced_figures("Nel 2026 si risparmiano 11 ore.", [result]) == {"2026", "11"}
    # Lo spazio separa le migliaia solo davanti a tre cifre.
    assert untraced_figures("Il passo 2 3 volte, 1 200 casi.", ["1 200"]) == {"2", "3"}


def test_a_kpi_read_in_an_earlier_turn_is_a_source(stored_run):
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from backend.toolsets.simulation_read import simulation_figures_have_a_source

    run = read_simulation.invoke({"view": "run", "bpmn_model_id": "bpmn-1", "run_id": 7})
    scenarios_failed = "Errore: modello non trovato."
    state = {
        "messages": [
            HumanMessage(content="Com'e' andata?"),
            AIMessage(content="", tool_calls=[{"name": "read_simulation", "args": {}, "id": "c1"}]),
            ToolMessage(content=run, tool_call_id="c1", name="read_simulation"),
            AIMessage(content="Dura 2 h 15 min."),
            HumanMessage(content="E le alternative?"),
            AIMessage(content="", tool_calls=[{"name": "read_simulation", "args": {}, "id": "c2"}]),
            ToolMessage(content=scenarios_failed, tool_call_id="c2", name="read_simulation", status="error"),
        ]
    }

    # La sola lettura del turno e' fallita: il controllo non parte.
    assert simulation_figures_have_a_source(state, "Non so, forse il 45%.") == []
    ok = ToolMessage(content="AS-IS salvato, 2 alternative.", tool_call_id="c2", name="read_simulation")
    state["messages"][-1] = ok
    # Il 67% letto al turno prima resta una fonte; il 45% no.
    assert simulation_figures_have_a_source(state, "Attesa al 67% [K5]; forse il 45%.") == [
        "Queste cifre della risposta non vengono dalla simulazione letta: 45%. Prendile come non verificate."
    ]


def test_the_tool_brings_its_figure_check_to_every_chat():
    from backend.graphs.agent_plan import tool_answer_checks
    from backend.graphs.consulting.tools import consultant_tools
    from backend.graphs.process.tools import process_tools
    from backend.toolsets.simulation_read import simulation_figures_have_a_source

    assert tool_answer_checks(process_tools) == [simulation_figures_have_a_source]
    assert tool_answer_checks(consultant_tools) == [simulation_figures_have_a_source]
