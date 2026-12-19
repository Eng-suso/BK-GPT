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
from dataclasses import dataclass
from typing import Any

from tests.evals.conversation_metrics import Scenario, TurnScore, conversation_passed, score_conversation
from tests.evals.l3_trajectory.bench import read_turn, tenant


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


@dataclass(frozen=True)
class TurnResult:
    reply: str = ""
    planned: bool = False
    seconds: float = 0.0
    error: str | None = None


NOT_SENT = TurnResult(error="turno non inviato: errore in un turno precedente")


def run_conversation(
    scenario: Scenario,
    world: ConversationWorld,
    *,
    model_name: str | None = None,
    reasoning_effort: str | None = None,
) -> list[TurnResult]:
    """Manda i turni dello scenario nello stesso thread e raccoglie le risposte."""
    from backend.schemas.chat import ProjectChatScope
    from backend.services.agent_runtime import stream_agent_events

    if scenario.scope != "project":
        raise ValueError(f"scope non supportato dal runner: {scenario.scope}")
    scope = ProjectChatScope(type="project", project_id=world.project_id)
    thread_id = f"voice-{scenario.id}-{uuid.uuid4().hex[:6]}"
    results: list[TurnResult] = []
    with tenant(world.tenant_id):
        for turn in scenario.turns:
            started = time.monotonic()
            streamed = read_turn(
                stream_agent_events(
                    thread_id=thread_id,
                    model_name=model_name,
                    messages=[{"role": "user", "content": turn.message}],
                    scope=scope,
                    emit_activity=False,
                    **({"reasoning_effort": reasoning_effort} if reasoning_effort else {}),
                ),
                started,
            )
            results.append(TurnResult(
                reply=streamed.answer,
                planned=bool(streamed.plan),
                seconds=round(time.monotonic() - started, 1),
                error=streamed.error,
            ))
            if streamed.error:
                # I turni dopo girerebbero su una storia senza risposta: la
                # conversazione misurata non sarebbe piu' quella dello scenario.
                break
    return results + [NOT_SENT] * (len(scenario.turns) - len(results))


def score_run(scenario: Scenario, results: list[TurnResult]) -> list[TurnScore]:
    return score_conversation(
        scenario, [result.reply for result in results], planned=[result.planned for result in results]
    )


def run_report(scenario: Scenario, results: list[TurnResult], scores: list[TurnScore]) -> dict[str, Any]:
    errors = [result.error for result in results if result.error]
    return {
        "scenario": scenario.id,
        "passed": conversation_passed(scores) and not errors,
        "errors": errors,
        "turns": [
            score.as_dict() | {"seconds": result.seconds, "reply": result.reply}
            for score, result in zip(scores, results, strict=True)
        ],
    }
