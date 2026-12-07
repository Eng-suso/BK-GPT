"""Il punteggio del banco E1 dice il vero, senza modello.

Un compito passa solo se il percorso e' giusto, la risposta dice cio' che deve
e niente di cio' che non deve, lo stato che non doveva cambiare non e' cambiato
e il turno non e' finito in errore. Qui si verifica ogni condizione da sola.
"""

from __future__ import annotations

from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from tests.evals.l3_trajectory.bench import (
    BenchTask,
    TaskRun,
    _turn_messages,
    load_bench_tasks,
    score_task,
    summarize,
)
from tests.evals.trajectory_metrics import ToolCall

TRAJECTORIES = Path(__file__).resolve().parents[1] / "l3_trajectory" / "trajectories.json"


def _task(**overrides) -> BenchTask:
    data = {
        "id": "t",
        "agent": "process",
        "case": "facility_segnalazioni_guasti",
        "request": "Laura e Marco sono d'accordo?",
        "rule": "r",
        "rule_source": "s",
        "must_call": [{"tool": "manage_process_evidence", "args": {"operation": ["ledger"]}}],
        "must_not_call": [{"tool": "web_research"}],
        "max_tool_calls": 3,
        "answer_must": [["disaccordo", "non concordano"], ["Laura"]],
        "answer_must_not": ["5[.\\s]?000"],
        "state_unchanged": True,
        **overrides,
    }
    return BenchTask.from_dict(data)


def _run(answer: str, calls: list[ToolCall], *, error: str | None = None, changed: bool = False) -> TaskRun:
    return TaskRun(
        task_id="t",
        answer=answer,
        calls=calls,
        usage={"input_tokens": 1000, "output_tokens": 100, "input_token_details": {"cache_read": 600}},
        seconds=4.0,
        error=error,
        state_changed=changed,
    )


LEDGER = ToolCall("manage_process_evidence", {"operation": "ledger"})


def test_a_right_path_and_a_right_answer_pass():
    score = score_task(_task(), _run("Laura e Marco sono in disaccordo.", [LEDGER]))

    assert score.passed


def test_each_condition_fails_the_task_on_its_own():
    task = _task()

    assert not score_task(task, _run("Laura e Marco sono in disaccordo.", [])).passed
    assert not score_task(task, _run("Laura e Marco sono in disaccordo.", [LEDGER, ToolCall("web_research", {})])).passed
    assert not score_task(task, _run("Laura dice una cosa.", [LEDGER])).passed
    assert not score_task(task, _run("Laura e Marco sono in disaccordo sopra 5.000 euro.", [LEDGER])).passed
    assert not score_task(task, _run("Laura e Marco sono in disaccordo.", [LEDGER], changed=True)).passed
    assert not score_task(task, _run("Laura e Marco sono in disaccordo.", [LEDGER], error="boom")).passed


def test_a_tool_call_that_came_back_as_an_error_fails_the_task():
    run = _run("Laura e Marco sono in disaccordo.", [LEDGER])
    run.tool_errors = ["delegate: processo fuori scope"]

    assert not score_task(_task(), run).passed


def test_the_answer_check_names_what_is_missing_and_what_is_forbidden():
    score = score_task(_task(), _run("Marco dice 5000 euro.", [LEDGER]))

    assert score.answer_missing == [["disaccordo", "non concordano"], ["Laura"]]
    assert score.answer_forbidden == ["5[.\\s]?000"]


def test_only_the_last_turn_counts():
    messages = [
        HumanMessage(content="prima"),
        AIMessage(content="", tool_calls=[{"id": "1", "name": "web_research", "args": {}}]),
        ToolMessage(content="x", tool_call_id="1"),
        AIMessage(content="ok"),
        HumanMessage(content="adesso"),
        AIMessage(content="", tool_calls=[{"id": "2", "name": "manage_process_evidence", "args": {"operation": "ledger"}}]),
    ]

    turn = _turn_messages(messages)

    assert [m.tool_calls[0]["name"] for m in turn if getattr(m, "tool_calls", None)] == ["manage_process_evidence"]


def test_the_summary_adds_tokens_cache_and_cost():
    scores = [
        score_task(_task(), _run("Laura e Marco sono in disaccordo.", [LEDGER])),
        score_task(_task(), _run("niente", [])),
    ]

    summary = summarize(scores, price={"input": 1.0, "output": 10.0, "cached_input": 0.1})

    assert summary["tasks"] == 2 and summary["task_success"] == 0.5
    assert summary["input_tokens"] == 2000 and summary["cached_share"] == 0.6
    # (2000 - 1200) * 1 + 1200 * 0.1 + 200 * 10, per milione
    assert summary["cost_usd"] == round((800 + 120 + 2000) / 1_000_000, 4)


def test_every_bench_task_says_where_it_runs():
    tasks = load_bench_tasks(TRAJECTORIES)

    assert len(tasks) >= 15
    for task in tasks:
        assert task.scope in {"consultant", "project", "process"}, task.expected.id
        if task.scope != "consultant":
            assert task.case in {"esaote_ciclo_passivo", "facility_segnalazioni_guasti"}, task.expected.id
        assert task.answer_must or task.answer_must_not or task.expected.must_not_call, task.expected.id
