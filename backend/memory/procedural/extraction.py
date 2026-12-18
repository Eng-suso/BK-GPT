"""Pattern extraction: da episodi ricorrenti a un playbook candidate (L2 / P7.2).

Prende N `episodic_memory` recenti dello stesso progetto/tema e chiede a un LLM
di estrarre un metodo riutilizzabile — quando si applica, i passi, cosa evitare.
Il risultato e' un `procedural_memory` candidate (scope 'client' di default,
`derived_from` = gli id degli episodi). NON diventa 'active': serve la
promozione col guardrail (P7.1).

Il giudizio lo chiede il gateway, che sceglie il modello dal profilo del compito
e registra la spesa. L'LLM resta **iniettabile** perche' i test restino ermetici:
un runnable passato a mano bypassa il gateway ed e' l'unico modo di provare
l'estrazione senza di lui.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from backend.llm import LlmTask, OperationNotOpen
from backend.llm import run as llm_run
from backend.llm.prompts import prompt_version, schema_part
from backend.llm_streaming import stream_to_final
from backend.settings import settings

logger = logging.getLogger(__name__)

_MIN_EPISODES = 2
_MAX_EPISODES = 12
_KINDS = {"playbook", "heuristic", "checklist"}


class ExtractedPlaybook(BaseModel):
    kind: str = Field(default="playbook", description="playbook | heuristic | checklist")
    title: str = Field(description="Titolo breve del metodo")
    applies_when: str = Field(default="", description="Quando si applica")
    body: str = Field(description="Il metodo: quando si applica, i passi, cosa evitare")
    confidence: float = Field(default=0.4, ge=0.0, le=1.0)


class GeneralizedPlaybook(BaseModel):
    title: str = Field(description="Titolo generico del metodo")
    applies_when: str = Field(default="", description="Quando si applica, senza riferimenti cliente")
    body: str = Field(description="Il metodo generalizzato, senza nomi cliente ne' dati riservati")


def _format_episodes(episodes: list[dict[str, Any]]) -> str:
    lines = []
    for ep in episodes[:_MAX_EPISODES]:
        lines.append(
            f"- [{ep.get('episode_type') or 'episode'}] "
            f"{ep.get('title') or '(senza titolo)'}"
            + (f" ({ep['occurred_at']})" if ep.get("occurred_at") else "")
            + (f"\n  {ep['summary']}" if ep.get("summary") else "")
        )
    return "\n".join(lines)


# Le parti stabili dei due prompt, separate dai dati: sono quelle che si
# versionano per il registro dei consumi (L5).
_SISTEMA_ESTRAZIONE = (
    "Sei l'analista di metodo di un consulente di processo. Ti do una "
    "serie di episodi (interviste, decisioni, note, feedback) di uno "
    "stesso progetto. Estrai UN metodo riutilizzabile, non un riassunto "
    "degli episodi. Scrivi in italiano. Il campo body deve dire: quando "
    "si applica, i passi in ordine, e cosa evitare. Se gli episodi non "
    "contengono un metodo generalizzabile lascia title e body vuoti. "
    "Restituisci solo lo schema strutturato richiesto."
)

# Il segnaposto resta dentro il template: i nomi cliente cambiano a ogni
# chiamata, e versionare il testo gia' riempito darebbe una versione diversa per
# ogni cliente invece che per ogni modifica del prompt.
_SISTEMA_GENERALIZZAZIONE = (
    "Sei l'analista di metodo di un consulente. Ti do un playbook nato "
    "per un singolo cliente. Riscrivilo come metodo GENERICO, riutilizzabile "
    "con qualsiasi cliente: togli i nomi dei clienti, i nomi di persona, i "
    "numeri riservati (importi, percentuali contrattuali, tempi specifici), "
    "i dettagli non trasferibili. Mantieni i passi e la logica. Non "
    "reintrodurre questi nomi cliente: {names}. Se non resta un metodo "
    "generalizzabile lascia title e body vuoti. Restituisci solo lo schema "
    "strutturato richiesto."
)


def _build_prompt(episodes: list[dict[str, Any]]) -> list:
    from langchain_core.messages import HumanMessage, SystemMessage

    return [
        SystemMessage(content=_SISTEMA_ESTRAZIONE),
        HumanMessage(content=_format_episodes(episodes)[:6000]),
    ]


def extract_playbook_from_episodes(
    episodes: list[dict[str, Any]],
    *,
    llm: Any | None = None,
) -> ExtractedPlaybook | None:
    """`ExtractedPlaybook` se gli episodi contengono un metodo, altrimenti None.

    `None` anche se gli episodi sono meno di `_MIN_EPISODES` o se l'LLM non e'
    disponibile / risponde male.
    """
    episodes = [e for e in (episodes or []) if e]
    if len(episodes) < _MIN_EPISODES:
        return None

    # Senza un modello passato si passa dal gateway, che vuole la chiave.
    if llm is None and not settings.openai_api_key:
        return None

    prompt = _build_prompt(episodes)
    try:
        if llm is None:
            result: Any = llm_run(
                task=LlmTask.PLAYBOOK_EXTRACTION,
                messages=prompt,
                output=ExtractedPlaybook,
                prompt_version=prompt_version(
                    LlmTask.PLAYBOOK_EXTRACTION.value,
                    _SISTEMA_ESTRAZIONE,
                    schema_part(ExtractedPlaybook),
                ),
            )
        else:
            result = stream_to_final(llm, prompt)
    except OperationNotOpen:
        # Non si degrada: e' un punto d'ingresso che non ha dichiarato il lavoro,
        # e inghiottirlo qui spegnerebbe l'apprendimento in silenzio.
        raise
    except Exception:  # noqa: BLE001 — l'estrazione e' best-effort
        logger.warning("extraction: giudizio LLM fallito", exc_info=True)
        return None

    if not isinstance(result, ExtractedPlaybook):
        return None

    title = (result.title or "").strip()
    body = (result.body or "").strip()
    if not title or not body:
        return None

    kind = (result.kind or "playbook").strip().lower()
    if kind not in _KINDS:
        kind = "playbook"

    # `confidence` e' gia' in [0, 1]: lo garantisce lo schema Pydantic validato
    # da `with_structured_output`.
    return ExtractedPlaybook(
        kind=kind,
        title=title,
        applies_when=(result.applies_when or "").strip(),
        body=body,
        confidence=result.confidence,
    )


def _build_generalize_prompt(playbook: dict[str, Any], client_names: list[str]) -> list:
    from langchain_core.messages import HumanMessage, SystemMessage

    names = ", ".join(n for n in client_names if n) or "(nessuno noto)"
    source = "\n".join(
        part
        for part in (
            f"Titolo: {playbook.get('title') or ''}",
            f"Si applica quando: {playbook.get('applies_when') or ''}",
            f"Corpo:\n{playbook.get('body') or ''}",
        )
        if part
    )
    return [
        SystemMessage(content=_SISTEMA_GENERALIZZAZIONE.format(names=names)),
        HumanMessage(content=source[:6000]),
    ]


def generalize_playbook_body(
    playbook: dict[str, Any],
    client_names: list[str],
    *,
    llm: Any | None = None,
) -> GeneralizedPlaybook | None:
    """Riscrive un playbook client-scoped come metodo generico (P7.3).

    `None` se l'LLM non e' disponibile o non resta un metodo. Il verdetto finale
    su "abbastanza generico" resta al guardrail in fase di promote.
    """
    # Senza un modello passato si passa dal gateway, che vuole la chiave.
    if llm is None and not settings.openai_api_key:
        return None

    prompt = _build_generalize_prompt(playbook, client_names)
    try:
        if llm is None:
            result: Any = llm_run(
                task=LlmTask.PLAYBOOK_GENERALIZATION,
                messages=prompt,
                output=GeneralizedPlaybook,
                prompt_version=prompt_version(
                    LlmTask.PLAYBOOK_GENERALIZATION.value,
                    _SISTEMA_GENERALIZZAZIONE,
                    schema_part(GeneralizedPlaybook),
                ),
            )
        else:
            result = stream_to_final(llm, prompt)
    except OperationNotOpen:
        raise
    except Exception:  # noqa: BLE001
        logger.warning("generalize: giudizio LLM fallito", exc_info=True)
        return None

    if not isinstance(result, GeneralizedPlaybook):
        return None

    title = (result.title or "").strip()
    body = (result.body or "").strip()
    if not title or not body:
        return None
    return GeneralizedPlaybook(
        title=title,
        applies_when=(result.applies_when or "").strip(),
        body=body,
    )
