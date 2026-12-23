"""Il piano del compito e la verifica prima di chiudere.

Un agente delle chat finiva quando il modello smetteva di chiedere tool: nessuno
sapeva quali passi avesse in mente, quali avesse fatto e quali avesse lasciato
indietro, e "ho finito" era la sua parola contro quella del consulente
(docs/agents/ANALISI_HARNESS_AGENTI.md, H1.1).

Qui ci sono due pezzi del kernel:

- **il piano** (`plan_update`): l'agente scrive i passi del compito e li spunta.
  Il piano vive nello stato del turno, rientra nel prompt a ogni decisione e il
  runtime lo manda alla UI: e' il contratto fra agente e consulente su cosa sta
  succedendo;
- **la verifica**: quando l'agente vuole chiudere, i verificatori del runtime
  (deterministici, non il modello) dicono se puo'. Se no, l'agente riceve i
  problemi e ha ancora un giro per risolverli; se dopo quel giro restano, il
  turno si chiude dicendo cosa non e' verificato, invece di raccontarlo come
  fatto.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Annotated, Literal

from langchain_core.messages import ToolMessage
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.types import Command
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

PLAN_KEY = "agent_plan"
VERIFY_ROUNDS_KEY = "agent_verify_rounds"
VERIFY_FEEDBACK_KEY = "agent_verify_feedback"

PLAN_TOOL_NAME = "plan_update"
# Il nome del messaggio con la nota della verifica: chi legge il transcript
# (la delega) distingue la nota del runtime dalla risposta dell'agente.
NOTE_MESSAGE_NAME = "verification_note"
MAX_PLAN_STEPS = 12
# Quanti giri di correzione dopo una verifica fallita. Uno: chi non risolve con
# l'elenco dei problemi davanti non risolvera' al terzo tentativo, e ogni giro
# costa un compito intero di contesto.
MAX_VERIFY_ROUNDS = 1

StepStatus = Literal["pending", "in_progress", "done", "blocked"]
CLOSED_STATUSES = {"done", "blocked"}
STATUS_LABELS = {
    "pending": "da fare",
    "in_progress": "in corso",
    "done": "fatto",
    "blocked": "bloccato",
}

# Un verificatore legge lo stato del turno e dice cosa impedisce di chiudere.
Verifier = Callable[[dict], list[str]]
# Un controllo della risposta legge la chiusura gia' scritta (e lo stato): la
# risposta e' arrivata al consulente, quindi non la ferma, ma quello che trova
# finisce nella nota su cosa non e' verificato.
AnswerCheck = Callable[[dict, str], list[str]]


class PlanStep(BaseModel):
    title: str = Field(min_length=1, max_length=200, description="Il passo, in parole del consulente.")
    status: StepStatus = Field(description="pending, in_progress, done o blocked.")
    note: str = Field(
        default="",
        max_length=400,
        description="Per un passo blocked: perche' e cosa serve per sbloccarlo.",
    )


class PlanUpdateInput(BaseModel):
    steps: list[PlanStep] = Field(
        min_length=1,
        max_length=MAX_PLAN_STEPS,
        description="Il piano intero, aggiornato: ogni chiamata sostituisce il precedente.",
    )


def plan_problems(steps: list[PlanStep]) -> list[str]:
    """Cosa non va nella forma del piano (non nel lavoro)."""
    problems = []
    if sum(step.status == "in_progress" for step in steps) > 1:
        problems.append("Un solo passo alla volta puo' essere in_progress.")
    for step in steps:
        if step.status == "blocked" and not step.note.strip():
            problems.append(f"Il passo bloccato \"{step.title}\" non dice perche'.")
    return problems


@tool(PLAN_TOOL_NAME, args_schema=PlanUpdateInput)
def plan_update(steps: list[PlanStep], tool_call_id: Annotated[str, InjectedToolCallId] = "") -> Command:
    """Scrive o aggiorna il piano del compito, visibile al consulente.

    Usalo per un lavoro vero di piu' passi con i tool (leggere piu' fonti,
    poi scrivere, poi verificare); ricevere materiale dal consulente,
    salvarlo e rispondere non e' un compito. Prima di cominciare scrivi i
    passi, poi aggiorna gli stati mentre lavori (un solo passo
    in_progress alla volta). Chiudi il compito solo con ogni passo done, o
    blocked con il motivo nella nota. Il runtime controlla il piano prima che
    tu chiuda.
    """
    problems = plan_problems(steps)
    if problems:
        # Lo trasforma in esito per il modello il gestore comune dei tool
        # (`graphs/tool_errors.py`), come per gli argomenti fuori schema.
        raise ValueError("Piano non salvato: " + " ".join(problems))
    done, total = plan_progress([step.model_dump() for step in steps])
    return Command(
        update={
            PLAN_KEY: [step.model_dump() for step in steps],
            "messages": [
                ToolMessage(
                    content=f"Piano salvato: {done} passi fatti su {total}.",
                    tool_call_id=tool_call_id,
                    name=PLAN_TOOL_NAME,
                )
            ],
        }
    )


def plan_progress(plan: list[dict]) -> tuple[int, int]:
    """Passi fatti e passi totali di un piano."""
    return sum(step.get("status") == "done" for step in plan), len(plan)


def with_planning(tools: list) -> list:
    """I tool di un agente che lavora con un piano: i suoi, piu' `plan_update`."""
    return [*tools, plan_update]


def current_plan(state: dict) -> list[dict]:
    plan = state.get(PLAN_KEY)
    return [step for step in plan if isinstance(step, dict)] if isinstance(plan, list) else []


def plan_prompt(state: dict) -> str | None:
    """Il piano come lo legge il modello a ogni decisione, se c'e'."""
    plan = current_plan(state)
    if not plan:
        return None
    lines = []
    for index, step in enumerate(plan, start=1):
        label = STATUS_LABELS.get(str(step.get("status")), str(step.get("status")))
        note = f" - {step['note']}" if step.get("note") else ""
        lines.append(f"{index}. [{label}] {step.get('title')}{note}")
    return (
        "Piano di questo compito (lo aggiorni con plan_update; chiudi solo con ogni passo "
        "fatto o bloccato con il motivo):\n" + "\n".join(lines)
    )


def open_plan_steps(state: dict) -> list[str]:
    """Verificatore comune: un compito con passi aperti non e' finito."""
    return [
        f"Il passo \"{step.get('title')}\" e' ancora {STATUS_LABELS.get(str(step.get('status')), 'aperto')}."
        for step in current_plan(state)
        if step.get("status") not in CLOSED_STATUSES
    ]


def verification_feedback(problems: list[str]) -> str:
    return (
        "Verifica del runtime: il compito non si puo' ancora chiudere.\n"
        + "\n".join(f"- {problem}" for problem in problems)
        + "\nRisolvi questi punti con i tool, oppure segna il passo blocked con il motivo; "
        "poi rispondi al consulente."
    )


def unverified_note(problems: list[str]) -> str:
    # Comincia staccata: il consulente la legge dopo la risposta dell'agente.
    return (
        "\n\nMi fermo qui, ma non tutto e' verificato:\n"
        + "\n".join(f"- {problem}" for problem in problems)
        + "\nQuello che e' salvato resta salvato; questi punti restano aperti."
    )


def answer_note(problems: list[str]) -> str:
    # La risposta e' completa: la nota non dice "mi fermo qui", dice cosa verificare.
    return "\n\nDa verificare:\n" + "\n".join(f"- {problem}" for problem in problems)


ANSWER_CHECK_METADATA_KEY = "answer_check"


def tool_answer_checks(tools: list) -> list[AnswerCheck]:
    """I controlli della risposta che i tool portano con se' (`metadata`).

    Un tool che fa citare i suoi numeri porta il controllo che li verifica:
    ogni chat che riceve il tool riceve anche il controllo. Un controllo
    portato da piu' tool compare una volta.
    """
    checks: list[AnswerCheck] = []
    for item in tools:
        # Un tool porta una lista di controlli; due tool con lo stesso controllo
        # lo fanno girare una volta, non due (stesso problema detto due volte).
        for check in (getattr(item, "metadata", None) or {}).get(ANSWER_CHECK_METADATA_KEY) or []:
            if check not in checks:
                checks.append(check)
    return checks


def run_verifiers(verifiers: list[Verifier] | list[AnswerCheck], state: dict, *answer: str) -> list[str]:
    """I problemi trovati da tutti i verificatori; uno che si rompe e' un problema.

    Con la risposta (`answer`) girano i controlli della risposta.
    """
    problems: list[str] = []
    for verifier in verifiers:
        try:
            problems.extend(verifier(state, *answer))
        except Exception:  # noqa: BLE001 - una verifica che non gira non e' superata
            logger.warning("verificatore %s fallito", getattr(verifier, "__name__", verifier), exc_info=True)
            # Il nome del controllo e l'eccezione restano nel log: il consulente
            # legge una frase sua.
            problems.append("Un controllo automatico del lavoro non e' riuscito a girare.")
    return problems
