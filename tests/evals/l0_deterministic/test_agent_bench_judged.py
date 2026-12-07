"""E2: i giudizi del banco arrivano al giudice giusti e si contano giusti, senza modello.

Il giudice vero passa dal gateway; qui lo sostituisce un giudice scritto a mano
che registra cosa riceve. Si verifica cio' che il codice decide: cosa vede il
giudice, quando non lo si chiama, come si sommano i voti e l'accordo con un umano.
"""

from __future__ import annotations

from pathlib import Path

from tests.evals.judge import BoundedVerdict, RubricVerdict
from tests.evals.l3_trajectory.bench import BenchTask, TaskRun, _plan_in, load_bench_tasks
from tests.evals.l3_trajectory.judged import (
    PLAN_ADHERENCE,
    PLAN_QUALITY,
    Judgement,
    completion_agreement,
    judge_failed,
    judge_run,
    summarize_judgements,
)
from tests.evals.trajectory_metrics import ToolCall

TRAJECTORIES = Path(__file__).resolve().parents[1] / "l3_trajectory" / "trajectories.json"

TASK = BenchTask.from_dict(
    {
        "id": "le_fonti_concordano",
        "agent": "process",
        "case": "facility_segnalazioni_guasti",
        "request": "Laura e Marco sono d'accordo?",
        "success": "Dice che non sono d'accordo e riporta le due versioni.",
        "rule": "Read it before saying two sources agree",
        "rule_source": "s",
        "must_call": [{"tool": "manage_process_evidence", "args": {"operation": ["ledger"]}}],
        "must_not_call": [],
        "max_tool_calls": 4,
    }
)

PLAN = [
    {"title": "Leggere il registro delle evidenze", "status": "done", "note": ""},
    {"title": "Confrontare le due versioni", "status": "blocked", "note": "manca l'intervista di Marco"},
]


def _run(plan: list[dict] | None = None) -> TaskRun:
    return TaskRun(
        task_id=TASK.expected.id,
        answer="Non sono d'accordo: Laura dice X, Marco dice Y.",
        calls=[ToolCall("manage_process_evidence", {"operation": "ledger"})],
        usage={"input_tokens": 0, "output_tokens": 0, "cached_tokens": 0},
        seconds=1.0,
        error=None,
        state_changed=False,
        plan=plan or [],
    )


class RecordingJudge:
    def __init__(self, *, answer: str = "si", scores: tuple[int, ...] = (4, 2)) -> None:
        self.answer = answer
        self.scores = list(scores)
        self.bounded_calls: list[dict] = []
        self.rubric_calls: list[dict] = []

    def bounded(self, **kwargs) -> BoundedVerdict:
        self.bounded_calls.append(kwargs)
        return BoundedVerdict(answer=self.answer, confidence=0.9, reason="ok")

    def rubric(self, **kwargs) -> RubricVerdict:
        self.rubric_calls.append(kwargs)
        return RubricVerdict(score=self.scores.pop(0), reason=kwargs["criterion"].name)


def test_every_bench_task_has_a_success_criterion_for_the_judge():
    tasks = load_bench_tasks(TRAJECTORIES)

    assert tasks
    assert [task.expected.id for task in tasks if len(task.success) < 30] == []


def test_the_judge_reads_the_success_criterion_the_calls_and_the_answer():
    judge = RecordingJudge()

    judgement = judge_run(TASK, _run(), bounded=judge.bounded, rubric=judge.rubric)

    (call,) = judge.bounded_calls
    assert TASK.success in call["context"]
    assert TASK.expected.request in call["context"]
    assert 'manage_process_evidence({"operation": "ledger"})' in call["item"]
    assert "Laura dice X" in call["item"]
    assert judgement.completed and judgement.completion_confidence == 0.9


def test_without_a_plan_there_is_no_plan_vote():
    judge = RecordingJudge()

    judgement = judge_run(TASK, _run(), bounded=judge.bounded, rubric=judge.rubric)

    assert judge.rubric_calls == []
    assert judgement.plan_quality is None and judgement.plan_adherence is None


def test_a_plan_is_judged_for_quality_against_the_rule_and_for_adherence_against_the_work():
    judge = RecordingJudge(scores=(4, 2))

    judgement = judge_run(TASK, _run(PLAN), bounded=judge.bounded, rubric=judge.rubric)

    quality, adherence = judge.rubric_calls
    assert quality["criterion"] is PLAN_QUALITY
    assert TASK.expected.rule in quality["context"]
    assert "2. [blocked] Confrontare le due versioni (manca l'intervista di Marco)" in quality["item"]
    assert adherence["criterion"] is PLAN_ADHERENCE
    assert "Leggere il registro delle evidenze" in adherence["context"]
    assert "manage_process_evidence" in adherence["item"]
    assert (judgement.plan_quality, judgement.plan_adherence) == (4, 2)


def test_the_plan_comes_from_the_runtime_plan_event_only():
    steps = [{"title": "a", "status": "done"}, "non un passo"]

    assert _plan_in({"event_type": "plan", "payload": {"steps": steps}}) == [{"title": "a", "status": "done"}]
    assert _plan_in({"event_type": "posture", "payload": {"steps": steps}}) is None
    assert _plan_in({"event_type": "plan", "payload": {}}) is None
    assert _plan_in(None) is None


def test_the_summary_averages_plan_votes_only_over_tasks_with_a_plan():
    judgements = [
        Judgement("a", True, 0.9, "", plan_quality=4, plan_adherence=5),
        Judgement("b", False, 0.8, "", plan_quality=2, plan_adherence=3),
        Judgement("c", True, 0.7, ""),
    ]
    open_plan = [{"title": "x", "status": "in_progress"}]

    summary = summarize_judgements(judgements, [PLAN, open_plan, []])

    assert summary == {
        "judge_task_completion": 0.6667,
        "judge_errors": 0,
        "plan_rate": 0.6667,
        "plan_closed_rate": 0.5,
        "plan_quality": 3.0,
        "plan_adherence": 4.0,
    }


def test_agreement_with_a_human_counts_only_the_labelled_tasks():
    judgements = [Judgement("a", True, 1, ""), Judgement("b", False, 1, ""), Judgement("c", True, 1, "")]

    assert completion_agreement(judgements, {}) is None
    assert completion_agreement(judgements, {"a": True, "b": False, "z": True}) == {
        "accuracy": 1.0,
        "kappa": 1.0,
        "labelled": 2,
    }


def test_plan_updates_are_not_shown_to_the_judge_as_work():
    judge = RecordingJudge()
    run = _run(PLAN)
    run.calls = [ToolCall("plan_update", {"steps": PLAN}), *run.calls]

    judge_run(TASK, run, bounded=judge.bounded, rubric=judge.rubric)

    assert "plan_update" not in judge.bounded_calls[0]["item"]
    assert "plan_update" not in judge.rubric_calls[1]["item"]


def test_a_failed_judgement_is_counted_apart_and_not_as_a_no():
    judgements = [Judgement("a", True, 0.9, ""), judge_failed("b", RuntimeError("400 schema"))]

    summary = summarize_judgements(judgements, [[], []])

    assert summary["judge_task_completion"] == 1.0
    assert summary["judge_errors"] == 1
    assert summary["plan_closed_rate"] is None
    assert completion_agreement(judgements, {"a": True, "b": False})["labelled"] == 1
