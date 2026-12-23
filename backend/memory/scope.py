"""Ponte tra gli id stringa del workspace e le righe canonical.

La workspace (Postgres, database `workspace`) tiene id stringa tipo
"project-1" / "proc-1"; l'ingestion li mappa a `client` / `project` /
`process` canonical (uuid) con un upsert idempotente su `workspace_id`
(migration 0007).

Consulente = quello dello spazio di lavoro corrente (`get_current_consultant_id`).
Cliente = derivato dal campo `client` del progetto workspace.

Se il canonical non e' configurato o il workspace non conosce l'id, `resolve`
solleva: i chiamanti (best-effort mirror) la catturano.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from sqlalchemy import text

from backend import workspace_database
from backend.db import canonical_session
from backend.private_logs import Plain
from backend.settings import settings
from backend.security import get_current_consultant_id

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScopeIds:
    consultant_id: str
    client_id: str
    # Vuoto per lo scope di un cliente (`resolve_client`).
    project_id: str | None
    process_id: str | None
    process_name: str | None = None


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-") or "sconosciuto"


_UPSERT_TABLES = frozenset({"client", "project", "process"})


def _upsert(session, table: str, workspace_id: str, name: str, extra_cols: dict) -> str:
    if table not in _UPSERT_TABLES:
        raise ValueError(f"tabella non ammessa per _upsert: {table!r}")
    cols = ["workspace_id", "name", *extra_cols]
    placeholders = ", ".join(f":{c}" for c in cols)
    params = {"workspace_id": workspace_id, "name": name, **extra_cols}
    # GR-13: l'id workspace e' lo slug del nome, e uno slug si riusa. Se la riga
    # che lo porta appartiene a un altro progetto (processo) o a un altro cliente
    # (progetto), non e' la stessa cosa: la si stacca dallo slug, e sotto se ne
    # crea una nuova. Senza, il processo nuovo ereditava l'evidenza del vecchio.
    owner = {"process": "project_id", "project": "client_id"}.get(table)
    if owner:
        detached = session.execute(
            text(
                f"UPDATE {table} SET workspace_id = NULL "
                "WHERE consultant_id = :consultant_id AND workspace_id = :workspace_id "
                f"  AND {owner} IS DISTINCT FROM CAST(:{owner} AS uuid)"
            ),
            params,
        ).rowcount
        if detached:
            logger.warning(
                "scope: %s %r era di un altro %s, staccato dallo slug",
                Plain(table), workspace_id, Plain(owner.removesuffix("_id")),
            )
    row = session.execute(
        text(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders}) "
            "ON CONFLICT (consultant_id, workspace_id) WHERE workspace_id IS NOT NULL "
            f"DO UPDATE SET name = EXCLUDED.name "
            f"RETURNING id"
        ),
        params,
    ).one()
    return str(row.id)


def resolve_client_id(workspace_project_id: str) -> str | None:
    """Solo lettura: workspace project id -> `client_id` canonical.

    `None` se il canonical non e' configurato, o il progetto / cliente non
    sono ancora stati materializzati. Non crea righe (a differenza di
    `resolve`): serve ai path di lettura (recall Mem0 client-scoped).
    """
    if not settings.canonical_database_url:
        return None
    try:
        project = workspace_database.get_project(workspace_project_id)
        if project is None:
            return None
        client_name = str(project.get("client") or "").strip()
        if not client_name:
            return None
        client_ws = f"client:{_slug(client_name)}"
        with canonical_session(get_current_consultant_id()) as session:
            row = session.execute(
                text(
                    "SELECT id FROM client "
                    "WHERE consultant_id = :c AND workspace_id = :w"
                ),
                {"c": get_current_consultant_id(), "w": client_ws},
            ).first()
        return str(row.id) if row else None
    except Exception:  # noqa: BLE001 — la lettura non deve far fallire il chiamante
        # Distinta da "nessun cliente": qui il canonical e' configurato ma il
        # lookup e' fallito (infra). Il chiamante degrada a recall consultant-only.
        logger.warning(
            "resolve_client_id: lookup fallito per %s (degrado a scope consultant)",
            workspace_project_id,
            exc_info=True,
        )
        return None


def resolve_client(workspace_client_id: str) -> ScopeIds:
    """Lo scope canonical di un cliente, senza progetto (P1.16).

    Per le fonti caricate per tutto il cliente: entrano nel grafo a livello
    cliente, visibili a ogni suo progetto. Il cliente canonical e' lo stesso di
    `resolve`: `client:<slug del nome>`.

    Returns:
        Uno `ScopeIds` con `project_id` e `process_id` vuoti.
    """
    if not settings.canonical_database_url:
        raise RuntimeError("canonical_database_url non configurata")
    client_name = str(workspace_database.get_client_name(workspace_client_id) or "").strip()
    if not client_name:
        raise RuntimeError(f"cliente workspace sconosciuto: {workspace_client_id}")
    consultant_id = get_current_consultant_id()
    with canonical_session(consultant_id) as session:
        client_id = _upsert(
            session, "client", f"client:{_slug(client_name)}", client_name,
            {"consultant_id": consultant_id},
        )
    return ScopeIds(consultant_id, client_id, None, None, None)


def resolve(workspace_project_id: str, workspace_process_id: str | None = None) -> ScopeIds:
    if not settings.canonical_database_url:
        raise RuntimeError("canonical_database_url non configurata")

    # G3: se c'e' un agent run vincolato, il project_id deve essere quello
    # autorizzato per il thread (non uno scelto dall'LLM). No-op fuori da un run.
    from backend.agents.scope_guard import assert_project_in_scope

    assert_project_in_scope(workspace_project_id)

    project = workspace_database.get_project(workspace_project_id)
    if project is None:
        raise RuntimeError(f"progetto workspace sconosciuto: {workspace_project_id}")

    consultant_id = get_current_consultant_id()
    client_name = str(project.get("client") or "").strip()
    if not client_name:
        # Fail loud: senza cliente ogni progetto finirebbe nello stesso bucket
        # canonical `client:sconosciuto` e i loro KG/memoria si fonderebbero
        # (tenant isolation). Il progetto deve avere un cliente assegnato.
        raise RuntimeError(
            f"progetto workspace {workspace_project_id} senza cliente: "
            "impossibile risolvere lo scope canonical (tenant isolation)"
        )
    client_ws = f"client:{_slug(client_name)}"

    process_name = None
    if workspace_process_id:
        process = workspace_database.get_process(workspace_process_id)
        if process is not None:
            process_name = str(process.get("name") or workspace_process_id)

    # tutti gli upsert in un unico contesto consultant-only: la policy
    # strict-client permette la scrittura quando app_client_id() IS NULL.
    with canonical_session(consultant_id) as session:
        client_id = _upsert(
            session, "client", client_ws, client_name,
            {"consultant_id": consultant_id},
        )
        project_id = _upsert(
            session, "project", workspace_project_id,
            str(project.get("name") or workspace_project_id),
            {"consultant_id": consultant_id, "client_id": client_id},
        )
        process_id = None
        if workspace_process_id:
            process_id = _upsert(
                session, "process", workspace_process_id,
                process_name or workspace_process_id,
                {
                    "consultant_id": consultant_id,
                    "client_id": client_id,
                    "project_id": project_id,
                },
            )

    return ScopeIds(consultant_id, client_id, project_id, process_id, process_name)
