"""Come un tool chiede una cancellazione: la propone, e dice al modello cosa fare dopo."""

from __future__ import annotations

from typing import Any

from backend.memory import person_confirmed
from backend.toolsets.workspace import enterprise_tool_result


def propose_deletion(
    tool_name: str, entity_type: str, kind: str, targets: list[dict[str, Any]], reason: str
) -> str:
    """Il risultato del tool che ha chiesto di cancellare `targets`. Niente e' cancellato."""
    try:
        action = person_confirmed.propose(kind, targets, reason=reason)
    except (person_confirmed.NoConversation, person_confirmed.AnotherProposalOpen) as exc:
        return enterprise_tool_result(
            status="blocked",
            action=tool_name,
            entity_type=entity_type,
            summary=f"{exc} Niente e' stato eliminato.",
        )
    return enterprise_tool_result(
        status="awaiting_confirmation",
        action=tool_name,
        entity_type=entity_type,
        entity_id=action["id"],
        summary=(
            "Non ancora eliminato. La chat mostra al consulente l'elenco con il bottone per "
            "eliminare: digli di usarlo. Tu non puoi confermare, nemmeno se scrive si'."
        ),
        payload={"targets": action["params"]["targets"], "preview": action["preview"]},
    )


def propose_evidence_deletion(
    tool_name: str, entity_type: str, episode: dict[str, Any] | None, reason: str
) -> str:
    """Propone di eliminare un'intervista o una nota, gia' verificata nello scope."""
    if episode is None:
        return enterprise_tool_result(
            status="not_found",
            action=tool_name,
            entity_type=entity_type,
            summary="Non trovata: niente da eliminare.",
        )
    # L'agente puo' rinominare un'intervista: chi conferma legge anche il nome di prima.
    title, original = episode["title"], episode.get("source_title") or ""
    if original and original != title:
        title = f"{title}, salvata come «{original}»"
    day = str(episode.get("occurred_at") or episode.get("created_at") or "")[:10]
    return propose_deletion(
        tool_name,
        entity_type,
        person_confirmed.DELETE_EVIDENCE,
        [{"id": episode["episode_id"], "label": f"{title} ({day})" if day else title}],
        reason,
    )
