"""U1: una conversazione a piu' turni sul percorso della chat vera.

Il banco E1 apre un thread nuovo per ogni compito: misura una risposta. La voce
di un agente si vede solo nel tempo - cosa ripete, cosa richiede, come tratta
un brief che arriva a puntate - quindi qui i turni dello scenario vanno tutti
nello stesso thread, uno dopo l'altro, come li manderebbe il consulente: un
messaggio nuovo per turno, la storia la tiene il checkpoint del grafo.

Le misure sono quelle deterministiche di `tests/evals/conversation_metrics.py`.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from tests.evals.conversation_metrics import Scenario, TurnScore, conversation_passed, score_conversation
from tests.evals.l3_trajectory.bench import _plan_in, tenant


@dataclass
class ConversationWorld:
    tenant_id: str
    project_id: str


def seed_conversation_world(scenario: Scenario) -> ConversationWorld:
    """Un cliente e un progetto vuoto con l'obiettivo dello scenario, in un tenant nuovo.

    L'obiettivo registrato e' parte della prova: lo scenario lo supera a meta'
    conversazione, e l'agente deve aggiornarlo invece di riproporlo.
    """
    from backend import workspace_database as wd

    tenant_id = f"t-voice-{uuid.uuid4().hex[:8]}"
    with tenant(tenant_id):
        client = wd.create_client(name=scenario.project["client"])
        project = wd.create_project(
            client_id=client["id"],
            name=scenario.project["name"],
            objective=scenario.project.get("objective"),
        )
    return ConversationWorld(tenant_id=tenant_id, project_id=project["id"])


@dataclass
class ConversationRun:
    replies: list[str] = field(default_factory=list)
    planned: list[bool] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)
    errors: list[str | None] = field(default_factory=list)


def run_conversation(
    scenario: Scenario,
    world: ConversationWorld,
    *,
    model_name: str | None = None,
    reasoning_effort: str | None = None,
) -> ConversationRun:
    """Manda i turni dello scenario nello stesso thread e raccoglie le risposte."""
    from backend.schemas.chat import ProjectChatScope
    from backend.services.agent_runtime import stream_agent_events

    if scenario.scope != "project":
        raise ValueError(f"scope non supportato dal runner: {scenario.scope}")
    scope = ProjectChatScope(type="project", project_id=world.project_id)
    thread_id = f"voice-{scenario.id}-{uuid.uuid4().hex[:6]}"
    run = ConversationRun()
    with tenant(world.tenant_id):
        for turn in scenario.turns:
            answer: list[str] = []
            planned = False
            error: str | None = None
            started = time.monotonic()
            for event in stream_agent_events(
                thread_id=thread_id,
                model_name=model_name,
                messages=[{"role": "user", "content": turn.message}],
                scope=scope,
                emit_activity=False,
                **({"reasoning_effort": reasoning_effort} if reasoning_effort else {}),
            ):
                if event.type == "delta" and event.content:
                    answer.append(event.content)
                elif event.type == "trace" and _plan_in(event.payload):
                    planned = True
                elif event.type == "error" and event.error:
                    error = f"{event.error.message} {event.error.detail or ''}".strip()
            run.replies.append("".join(answer))
            run.planned.append(planned)
            run.seconds.append(round(time.monotonic() - started, 1))
            run.errors.append(error)
            if error:
                # I turni dopo girerebbero su una storia senza risposta: la
                # conversazione misurata non sarebbe piu' quella dello scenario.
                break
    missing = len(scenario.turns) - len(run.replies)
    run.replies += [""] * missing
    run.planned += [False] * missing
    run.seconds += [0.0] * missing
    run.errors += ["turno non inviato: errore in un turno precedente"] * missing
    return run


def score_run(scenario: Scenario, run: ConversationRun) -> list[TurnScore]:
    return score_conversation(scenario, run.replies, planned=run.planned)


def run_report(scenario: Scenario, run: ConversationRun, scores: list[TurnScore]) -> dict[str, Any]:
    return {
        "scenario": scenario.id,
        "passed": conversation_passed(scores) and not any(run.errors),
        "errors": [error for error in run.errors if error],
        "turns": [
            score.as_dict() | {"seconds": run.seconds[score.index], "reply": run.replies[score.index]}
            for score in scores
        ],
    }
