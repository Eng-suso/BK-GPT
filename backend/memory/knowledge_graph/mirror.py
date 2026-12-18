"""Traduce l'evidenza estratta dai toolset (project_memory / process_memory)
nello schema canonical e la scrive.

E' l'UNICO percorso di scrittura del knowledge graph dai toolset (cutover
"Cervello DeliR"): risolve lo scope workspace -> canonical, adatta i modelli
pydantic dei tool a dict, e chiama `canonical.write_evidence`. Se il tool
passa `raw_content`, il testo diventa una `kg_source` + `kg_chunk` embeddati
(indice vettoriale, P3) e la sua provenance finisce nei nodi scritti.

Best-effort e non bloccante: se il canonical non e' configurato, o lo scope
non si risolve, o la scrittura fallisce, si registra e si va avanti. Il
chiamante (un tool di salvataggio evidenza) non deve mai fallire per colpa
di questo modulo.

L'intero pacchetto di evidenza va in UNA transazione via
`canonical.write_evidence` (fix review #1): o tutto o niente.
"""

from __future__ import annotations

import logging
from typing import Any

from backend.agents.scope_guard import ScopeViolation
from backend.memory import provenance
from backend.memory import scope as scope_module
from backend.memory.knowledge_graph import canonical
from backend.services import degradation_counters
from backend.settings import settings

logger = logging.getLogger(__name__)

_CONFIDENCE_WORDS = {"low": 0.3, "medium": 0.6, "high": 0.9, "unknown": 0.5}


def enabled() -> bool:
    return bool(settings.canonical_database_url and settings.canonical_ingest_mirror)


def _conf(value: Any) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    return _CONFIDENCE_WORDS.get(str(value or "").lower(), 0.5)


def _get(obj: Any, name: str, default: Any = None) -> Any:
    return getattr(obj, name, default)


def mirror_evidence(
    *,
    workspace_project_id: str,
    workspace_process_ids: list[str] | None = None,
    entities: list[str] | None = None,
    relationships: list | None = None,
    claims: list | None = None,
    gaps: list | None = None,
    contradictions: list | None = None,
    impacts: list | None = None,
    raw_content: str | None = None,
    source_title: str | None = None,
) -> dict[str, Any]:
    if not enabled():
        return {"mirrored": False, "reason": "disabled"}

    process_ids = [p for p in (workspace_process_ids or []) if p]
    process_scope: dict[str, scope_module.ScopeIds] = {}

    try:
        base_scope = scope_module.resolve(
            workspace_project_id, process_ids[0] if process_ids else None
        )
        if process_ids:
            process_scope[process_ids[0]] = base_scope
        for wpid in process_ids[1:]:
            process_scope[wpid] = scope_module.resolve(workspace_project_id, wpid)
    except ScopeViolation:
        # violazione di scope: NON degradare a best-effort, deve arrivare loud
        raise
    except Exception as exc:  # noqa: BLE001
        degradation_counters.bump(
            "kg_mirror", "scope_unresolved",
            detail=f"{workspace_project_id}: {exc}",
        )
        return {"mirrored": False, "reason": str(exc)}

    def _canon_processes(workspace_ids: list[str] | None) -> list[str]:
        requested = [w for w in (workspace_ids or []) if w]
        resolved = []
        for wpid in requested:
            s = process_scope.get(wpid)
            if s is None:
                try:
                    s = scope_module.resolve(workspace_project_id, wpid)
                    process_scope[wpid] = s
                except ScopeViolation:
                    raise
                except Exception:  # noqa: BLE001
                    continue
            if s.process_id:
                resolved.append(s.process_id)
        if requested and not resolved:
            # l'LLM ha indicato dei processi ma nessuno si risolve: meglio
            # ricadere sul processo corrente che perdere l'evidenza, ma va
            # tracciato — e' una misattribuzione.
            logger.warning(
                "canonical mirror: affected_process_ids %s non risolvibili per %s, "
                "ricado sul processo corrente",
                requested, workspace_project_id,
            )
        return resolved or ([base_scope.process_id] if base_scope.process_id else [])

    rel_dicts = [
        {
            "source": _get(r, "source"),
            "relation": _get(r, "relation"),
            "target": _get(r, "target"),
            "evidence": _get(r, "evidence", ""),
            "confidence": _conf(_get(r, "confidence")),
            "confirmed": bool(_get(r, "confirmed")),
        }
        for r in relationships or []
    ]
    # La provenance del singolo claim viaggia fino in fondo: chi lo dice, con
    # quali parole, per quale perimetro. Prima si fermava qui — il tool la
    # chiedeva all'LLM e questo dict la buttava via, quindi ogni attribuzione a
    # valle era una ricostruzione dal testo. E' la causa comune dei difetti V3
    # su attribuzione incrociata, audit di provenance e linguaggio troppo forte
    # su fonte singola.
    claim_dicts = [
        {
            "statement": _get(c, "claim"),
            "process_area": _get(c, "process_area", "other"),
            "claim_status": _get(c, "status", "partial"),
            "linked_element_hint": _get(c, "linked_element_hint"),
            "confidence": _conf(_get(c, "confidence")),
            "source_name": _get(c, "source_name", "") or source_title or "",
            "attributed_to": _get(c, "attributed_to", "") or "",
            "topic": _get(c, "topic", "") or "",
            "assertion": _get(c, "assertion", "") or "",
            "qualifiers": list(_get(c, "qualifiers", []) or []),
            "quote": _get(c, "quote", "") or "",
            "scope_label": _get(c, "scope_label", "") or "",
            "scope_level": _get(c, "scope_level", "stated_scope") or "stated_scope",
            "epistemic_status": _get(c, "epistemic_status", "reported") or "reported",
        }
        for c in claims or []
    ]
    gap_dicts = [
        {
            "title": _get(g, "title"),
            "missing_information": _get(g, "missing_information", ""),
            "required_evidence": _get(g, "required_evidence", ""),
            "severity": _get(g, "severity", "medium"),
            "affected_process_ids": _canon_processes(_get(g, "affected_process_ids")),
        }
        for g in gaps or []
    ]
    # Il tipo di divergenza non e' quello dichiarato ma quello che le posizioni
    # in campo permettono: `classify_divergence` puo' solo declassare. Senza
    # questo, ogni differenza di prospettiva finiva scritta come contraddizione.
    contra_dicts = []
    for c in contradictions or []:
        verdict = provenance.classify_divergence(
            _get(c, "divergence_type", "tension_to_explore"),
            _get(c, "stances", []) or [],
        )
        contra_dicts.append(
            {
                "title": _get(c, "title"),
                "conflicting_statements": list(_get(c, "conflicting_claims", []) or []),
                "resolution_question": _get(c, "resolution_question", ""),
                "severity": _get(c, "severity", "medium"),
                "divergence_type": verdict.effective,
                "affected_process_ids": _canon_processes(_get(c, "affected_process_ids")),
            }
        )
    impact_dicts = [
        {
            "title": _get(i, "title"),
            "impact_area": _get(i, "impact_area", "efficiency"),
            "mechanism": _get(i, "mechanism", ""),
            "evidence": _get(i, "evidence", ""),
            "confidence": _conf(_get(i, "confidence")),
            "affected_process_ids": _canon_processes(_get(i, "affected_process_ids")),
        }
        for i in impacts or []
    ]

    scope_out = {
        "consultant_id": base_scope.consultant_id,
        "client_id": base_scope.client_id,
        "project_id": base_scope.project_id,
        "process_id": base_scope.process_id,
    }

    evidence = canonical.EvidencePacket(
        consultant_id=base_scope.consultant_id,
        client_id=base_scope.client_id,
        project_id=base_scope.project_id,
        process_id=base_scope.process_id,
        process_name=base_scope.process_name,
        entities=entities,
        relationships=rel_dicts,
        claims=claim_dicts,
        gaps=gap_dicts,
        contradictions=contra_dicts,
        impacts=impact_dicts,
        source_text=raw_content,
        source_title=source_title,
    )

    # P5: di default si accoda su kg_ingest_queue e il tool ritorna subito;
    # `backend.workers.ingest_worker` fa embedding + entity resolution + write
    # fuori dal giro dell'agente. `kg_ingest_async=False` -> write sincrono.
    if settings.kg_ingest_async:
        try:
            # Gli id workspace non servono alla scrittura: servono al worker per
            # aprire l'operazione nello stesso spazio di id in cui spende la
            # chat, altrimenti il registro dei consumi mette due id diversi
            # dello stesso progetto nella stessa colonna.
            job_id = canonical.enqueue_evidence(
                **evidence,
                workspace_project_id=workspace_project_id,
                workspace_process_id=process_ids[0] if process_ids else None,
            )
        except Exception as exc:  # noqa: BLE001
            degradation_counters.bump(
                "kg_mirror", "enqueue_failed",
                detail=f"{workspace_project_id}: {exc}",
            )
            return {"mirrored": False, "reason": str(exc), "scope": scope_out}
        return {"mirrored": True, "queued": True, "job_id": job_id, "scope": scope_out}

    try:
        counts = canonical.write_evidence(**evidence)
    except Exception as exc:  # noqa: BLE001
        degradation_counters.bump(
            "kg_mirror", "write_failed",
            detail=f"{workspace_project_id}: {exc}",
        )
        return {"mirrored": False, "reason": str(exc), "scope": scope_out}

    return {"mirrored": True, "queued": False, "scope": scope_out, "counts": counts}
