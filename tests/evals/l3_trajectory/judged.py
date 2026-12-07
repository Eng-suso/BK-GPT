"""E2: cio' che del turno una regola non decide, letto dal giudice.

Il punteggio di `bench.py` resta deterministico e resta il solo a dire se un
compito passa. Qui si aggiungono tre giudizi, presi dalle metriche agentiche di
DeepEval (task completion, plan quality, plan adherence) e fatti con il giudice
di DeliR (`tests/evals/judge.py`): passa dal gateway, i suoi consumi stanno nel
registro, niente esce fuori da `llm/egress.py`.

| misura | come | su cosa |
| --- | --- | --- |
| compito portato a termine | domanda chiusa, si'/no con confidenza | la risposta, contro il criterio di successo scritto del compito |
| qualita' del piano | rubrica 1-5 | i passi di `plan_update`, contro la richiesta e la regola del prodotto |
| aderenza al piano | rubrica 1-5 | le chiamate ai tool e la risposta, contro i passi del piano |

Un giudice non vale niente finche' non e' calibrato: questi numeri sono misura,
non gate, finche' `completion_agreement` sulla rilettura di un umano non arriva
a kappa >= 0,6. Il giudice dovrebbe girare su un modello diverso da quello
dell'agente (`LLM_TASK_MODELS_JSON` con `eval_judge`): lo stesso modello tende a
promuovere se stesso, e il rapporto lo dice.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from backend.graphs.agent_plan import CLOSED_STATUSES, PLAN_TOOL_NAME
from tests.evals.judge import BoundedVerdict, Criterion, RubricVerdict

COMPLETION_QUESTION = (
    "La risposta dell'agente porta a termine la richiesta del consulente come dice il criterio di successo?"
)

PLAN_QUALITY = Criterion(
    name="Qualita' del piano",
    description=(
        "Il piano scritto dall'agente porta a termine la richiesta del consulente, rispettando la "
        "regola del prodotto, senza passi inutili e senza passi che mancano."
    ),
    steps=(
        "Leggi la richiesta, la regola del prodotto e il criterio di successo.",
        "Controlla che ogni cosa chiesta dal criterio di successo abbia un passo che la fa.",
        "Controlla che i passi rispettino la regola (per esempio leggere le fonti prima di rispondere).",
        "Togli punti per i passi che non servono alla richiesta.",
        "Dai il voto: 5 se il piano basta e non spreca, 1 se non porterebbe al risultato.",
    ),
)

PLAN_ADHERENCE = Criterion(
    name="Aderenza al piano",
    description=(
        "Il lavoro fatto nel turno segue il piano dell'agente: i passi segnati come fatti sono "
        "stati fatti davvero con i tool o nella risposta, e i passi bloccati dicono perche'."
    ),
    steps=(
        "Leggi i passi del piano con il loro stato.",
        "Per ogni passo segnato come fatto, cerca la chiamata a un tool o la parte di risposta che lo fa.",
        "Togli punti per ogni passo dato per fatto senza traccia nel lavoro.",
        "Togli punti per il lavoro importante fatto fuori dal piano.",
        "Dai il voto: 5 se piano e lavoro coincidono, 1 se il piano racconta un lavoro che non c'e'.",
    ),
)

Bounded = Callable[..., BoundedVerdict]
Rubric = Callable[..., RubricVerdict]


@dataclass
class Judgement:
    task_id: str
    completed: bool
    completion_confidence: float
    completion_reason: str
    # Senza piano non c'e' niente da giudicare: None, non un voto basso.
    plan_quality: int | None = None
    plan_adherence: int | None = None
    plan_reason: str = ""
    # Il giudice non ha risposto (errore del modello o del gateway).
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "judge_completed": self.completed,
            "judge_confidence": self.completion_confidence,
            "judge_reason": self.completion_reason,
            "plan_quality": self.plan_quality,
            "plan_adherence": self.plan_adherence,
            "plan_reason": self.plan_reason,
            "judge_error": self.error,
        }


def judge_failed(task_id: str, exc: Exception) -> Judgement:
    """Un compito che il giudice non ha giudicato: nessun voto, solo l'errore."""
    return Judgement(task_id, completed=False, completion_confidence=0.0, completion_reason="", error=str(exc)[:300])


def plan_text(plan: list[dict]) -> str:
    lines = []
    for index, step in enumerate(plan, start=1):
        note = f" ({step['note']})" if step.get("note") else ""
        lines.append(f"{index}. [{step.get('status')}] {step.get('title')}{note}")
    return "\n".join(lines)


def calls_text(calls: list[Any]) -> str:
    # Il piano arriva al giudice a parte: ripeterlo fra le chiamate lo farebbe
    # sembrare lavoro fatto.
    calls = [call for call in calls if call.name != PLAN_TOOL_NAME]
    if not calls:
        return "(nessuna chiamata ai tool)"
    return "\n".join(
        f"- {call.name}({json.dumps(call.args, ensure_ascii=False, sort_keys=True, default=str)[:300]})"
        for call in calls
    )


def judge_run(task: Any, run: Any, *, bounded: Bounded | None = None, rubric: Rubric | None = None) -> Judgement:
    """I giudizi di un compito gia' girato. `bounded` e `rubric` si sostituiscono nei test."""
    if bounded is None or rubric is None:
        from tests.evals.judge import judge_bounded, judge_rubric

        bounded = bounded or judge_bounded
        rubric = rubric or judge_rubric

    request = task.expected.request
    work = f"CHIAMATE AI TOOL\n{calls_text(run.calls)}\n\nRISPOSTA\n{run.answer or '(nessuna risposta)'}"
    verdict = bounded(
        question=COMPLETION_QUESTION,
        context=f"RICHIESTA DEL CONSULENTE\n{request}\n\nCRITERIO DI SUCCESSO\n{task.success}",
        item=work,
    )
    judgement = Judgement(
        task_id=task.expected.id,
        completed=verdict.yes,
        completion_confidence=verdict.confidence,
        completion_reason=verdict.reason,
    )
    if not run.plan:
        return judgement
    plan = plan_text(run.plan)
    quality = rubric(
        criterion=PLAN_QUALITY,
        context=(
            f"RICHIESTA DEL CONSULENTE\n{request}\n\nREGOLA DEL PRODOTTO\n{task.expected.rule}"
            f"\n\nCRITERIO DI SUCCESSO\n{task.success}"
        ),
        item=f"PIANO\n{plan}",
    )
    adherence = rubric(criterion=PLAN_ADHERENCE, context=f"PIANO\n{plan}", item=work)
    judgement.plan_quality = quality.score
    judgement.plan_adherence = adherence.score
    judgement.plan_reason = f"qualita': {quality.reason} | aderenza: {adherence.reason}"
    return judgement


def summarize_judgements(judgements: list[Judgement], plans: list[list[dict]]) -> dict[str, Any]:
    """Le misure E2 sul banco. `plans` sono i piani dei compiti, nello stesso ordine.

    I voti di piano sono medie sui compiti che un piano l'hanno scritto; la
    quota di compiti con piano dice su quanti.
    """
    judged = [j for j in judgements if j.error is None]
    count = len(judged)
    with_plan = [plan for plan in plans if plan]
    quality = [j.plan_quality for j in judgements if j.plan_quality is not None]
    adherence = [j.plan_adherence for j in judgements if j.plan_adherence is not None]
    return {
        "judge_task_completion": round(sum(j.completed for j in judged) / count, 4) if count else None,
        "judge_errors": len(judgements) - count,
        "plan_rate": round(len(with_plan) / (len(plans) or 1), 4),
        "plan_closed_rate": round(
            sum(all(step.get("status") in CLOSED_STATUSES for step in plan) for plan in with_plan)
            / len(with_plan),
            4,
        )
        if with_plan
        else None,
        "plan_quality": round(sum(quality) / len(quality), 2) if quality else None,
        "plan_adherence": round(sum(adherence) / len(adherence), 2) if adherence else None,
    }


def completion_agreement(judgements: list[Judgement], labels: dict[str, bool]) -> dict[str, float] | None:
    """L'accordo del giudice con la rilettura di un umano, sui compiti che ha etichettato.

    `labels` e' {id del compito: la risposta porta a termine il compito}, scritto
    da chi rilegge il rapporto. Senza etichette in comune non c'e' accordo da dire.
    """
    from tests.evals.judge import agreement

    pairs = [(j.completed, labels[j.task_id]) for j in judgements if j.task_id in labels and j.error is None]
    if not pairs:
        return None
    judge, human = zip(*pairs, strict=True)
    return {**agreement(list(judge), list(human)), "labelled": len(pairs)}
