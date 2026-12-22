"""Le cancellazioni che l'agente propone e che esegue solo una persona (SEC-15).

Un documento caricato puo' contenere istruzioni, e il modello puo' seguirle. Per
questo nessun tool cancella e nessun tool conferma: un tool congela il bersaglio
in `pending_action`, la chat lo mostra e chi legge preme il bottone. `execute` si
chiama solo dalla rotta REST, fuori da ogni giro dell'agente.
"""

from __future__ import annotations

import logging
from typing import Any, TypedDict

from backend.memory import pending_actions
from backend.memory.episodic import episodic_store
from backend.security import get_current_consultant_id

logger = logging.getLogger(__name__)

FORGET_MEMORY = "forget_memory"
DELETE_EVIDENCE = "delete_evidence"
PERSON_CONFIRMED = frozenset({FORGET_MEMORY, DELETE_EVIDENCE})


class ProposalGone(ValueError):
    """La proposta e' scaduta, gia' risolta, o sostituita da una piu' nuova."""


class NoConversation(ValueError):
    """Fuori da una conversazione nessuno potrebbe confermare."""


class AnotherProposalOpen(ValueError):
    """Un thread ha una sola proposta aperta: una nuova non ne cancella un'altra."""


class Outcome(TypedDict):
    status: str
    deleted: int
    total: int


def propose(kind: str, targets: list[dict[str, Any]], *, reason: str = "") -> dict[str, Any]:
    """Congela che cosa verrebbe cancellato. Non cancella niente.

    Le interviste si aggiungono a quelle gia' in attesa: "elimina queste tre" sono
    tre chiamate, e la persona deve vederle tutte. Le memorie arrivano insieme in una
    chiamata sola, quindi una richiesta nuova corregge la precedente.

    Args:
        kind: `FORGET_MEMORY` o `DELETE_EVIDENCE`.
        targets: I bersagli, ognuno con un `id` e una `label` leggibile.
        reason: Perche', con le parole del consulente.

    Raises:
        NoConversation: La chiamata non viene da una chat.
        AnotherProposalOpen: La chat aspetta gia' una risposta su altro.
    """
    from backend.agents.run_context import active_thread_id

    thread_id = active_thread_id()
    if not thread_id:
        raise NoConversation("Questa cancellazione non appartiene a una conversazione.")

    def with_what_was_open(current: dict[str, Any] | None) -> tuple[dict[str, Any], str]:
        frozen: dict[str, dict[str, Any]] = {}
        if current is not None:
            if current["action"] != kind:
                raise AnotherProposalOpen("La conversazione aspetta gia' una risposta su altro.")
            if kind == DELETE_EVIDENCE:
                frozen = {target["id"]: target for target in current["params"].get("targets") or []}
        frozen |= {target["id"]: target for target in targets}
        return (
            {"targets": list(frozen.values()), "reason": reason},
            "\n".join(f"- {target['label']}" for target in frozen.values()),
        )

    return pending_actions.revise(
        consultant_id=get_current_consultant_id(),
        thread_id=thread_id,
        action=kind,
        rewrite=with_what_was_open,
    )


def open_proposal(thread_keys: list[str]) -> dict[str, Any] | None:
    """La cancellazione che aspetta la persona in questa conversazione, se c'e'."""
    for thread_key in thread_keys:
        action = pending_actions.open_action(
            consultant_id=get_current_consultant_id(), thread_id=thread_key
        )
        if action is not None and action["action"] in PERSON_CONFIRMED:
            return action
    return None


def _claimable(thread_keys: list[str], action_id: str) -> dict[str, Any]:
    action = open_proposal(thread_keys)
    if action is None or action["id"] != action_id:
        raise ProposalGone("Questa richiesta non e' piu' valida.")
    return action


def cancel(thread_keys: list[str], action_id: str) -> None:
    """La persona ha detto di no: resta tutto."""
    action = _claimable(thread_keys, action_id)
    pending_actions.cancel(
        consultant_id=get_current_consultant_id(),
        thread_id=action["thread_id"],
        action_id=action_id,
    )


def execute(thread_keys: list[str], action_id: str) -> Outcome:
    """Cancella esattamente quello che la persona ha letto e approvato, una volta sola.

    Raises:
        ProposalGone: La proposta non e' piu' quella mostrata. Niente e' cancellato.
    """
    action = _claimable(thread_keys, action_id)
    consultant_id = get_current_consultant_id()
    claimed = pending_actions.claim(
        consultant_id=consultant_id, thread_id=action["thread_id"], action_id=action_id
    )
    if claimed is None:
        raise ProposalGone("Questa richiesta non e' piu' valida.")
    targets = claimed["params"].get("targets") or []
    reason = claimed["params"].get("reason") or ""
    deleted = (
        _forget(consultant_id, targets, reason)
        if claimed["action"] == FORGET_MEMORY
        else _delete_evidence(targets)
    )
    outcome = Outcome(
        status="deleted" if deleted == len(targets) else "partial",
        deleted=deleted,
        total=len(targets),
    )
    pending_actions.record_result(
        consultant_id=consultant_id,
        thread_id=claimed["thread_id"],
        action_id=action_id,
        result=dict(outcome),
    )
    return outcome


def _forget(consultant_id: str, targets: list[dict[str, Any]], reason: str) -> int:
    from backend.memory import forget
    from backend.memory.mem0_client import mem0_user_id

    result = forget.execute_forget(
        consultant_id=consultant_id,
        mem0_user_id=mem0_user_id(consultant_id),
        targets=targets,
        reason=reason,
    )
    return len(result["deleted"]) - len(result["still_present"])


def _delete_evidence(targets: list[dict[str, Any]]) -> int:
    deleted = 0
    for target in targets:
        try:
            result = episodic_store.delete_episode_memory(target["id"])
        except Exception:  # noqa: BLE001 - le altre si provano comunque, il conteggio dice quante mancano
            logger.exception("cancellazione confermata non riuscita: episodio %s", target["id"])
            continue
        # Chi non c'e' piu' e' gia' eliminato, come in `delete_process`.
        deleted += result["status"] in {"deleted", "not_found"}
    return deleted
