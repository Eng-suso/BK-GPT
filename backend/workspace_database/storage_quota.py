"""Quanto spazio occupano i file di un account, e quando non ce n'e' piu'.

Il disco e' uno per tutti: senza un tetto per account, uno solo che carica file
di continuo lo riempirebbe e fermerebbe anche il database.
"""

from __future__ import annotations

from sqlalchemy import func, select

from backend.settings import settings
from backend.workspace_database._common import tenant_id
from backend.workspace_storage import WorkspaceEventLog, WorkspaceSource, workspace_connection

_GB = 1024 * 1024 * 1024


class StorageQuotaExceeded(RuntimeError):
    """Il file e' a posto, lo spazio dell'account no (413)."""


def used_storage_bytes() -> int:
    """I byte dei file caricati nello spazio di lavoro corrente, fonti ed event log.

    Di un event log contano i byte compressi, quelli che stanno sul disco. Lo stesso file in piu' progetti sta sul disco una volta sola e conta una volta.
    """
    with workspace_connection() as session:
        files = (
            select(func.max(WorkspaceSource.byte_size).label("size"))
            .where(WorkspaceSource.tenant_id == tenant_id())
            .where(WorkspaceSource.storage_key.is_not(None))
            .group_by(WorkspaceSource.storage_key)
            .subquery()
        )
        sources = session.execute(select(func.coalesce(func.sum(files.c.size), 0))).scalar_one()
        logs = session.execute(
            select(func.coalesce(func.sum(WorkspaceEventLog.stored_size), 0)).where(
                WorkspaceEventLog.tenant_id == tenant_id()
            )
        ).scalar_one()
    return int(sources) + int(logs)


def _already_stored(content_hash: str, log_of_process: str | None) -> bool:
    """Se questo file c'e' gia', e ricaricarlo non occupa altro spazio."""
    if log_of_process is None:
        same = (
            select(WorkspaceSource.id)
            .where(WorkspaceSource.tenant_id == tenant_id())
            .where(WorkspaceSource.storage_key.is_not(None))
            .where(WorkspaceSource.content_hash == content_hash)
        )
    else:
        same = (
            select(WorkspaceEventLog.id)
            .where(WorkspaceEventLog.tenant_id == tenant_id())
            .where(WorkspaceEventLog.process_id == log_of_process)
            .where(WorkspaceEventLog.content_hash == content_hash)
        )
    with workspace_connection() as session:
        return session.execute(same.limit(1)).first() is not None


def ensure_storage_room(byte_size: int, *, content_hash: str, log_of_process: str | None = None) -> None:
    """Prima di conservare un file: ci sta?

    Due caricamenti insieme possono superare il tetto di un file: e' un argine per
    il disco, non una fattura. Ricaricare un file gia' conservato (per rileggerlo,
    o con un altro separatore) passa sempre.

    Args:
        log_of_process: Il processo, se il file e' un event log; altrimenti e' una fonte.

    Raises:
        StorageQuotaExceeded: con il file si supererebbe `account_storage_max_bytes`.
    """
    limit = settings.account_storage_max_bytes
    if limit <= 0 or used_storage_bytes() + byte_size <= limit or _already_stored(content_hash, log_of_process):
        return
    size = f"{limit / _GB:.1f}".removesuffix(".0").replace(".", ",")
    raise StorageQuotaExceeded(
        f"Lo spazio per i tuoi file è finito: sono {size} GB. Per liberarlo elimina un progetto, un processo o dei dati "
        "di esecuzione che non usi più. Se ti servono tutti, chiedi più spazio a chi gestisce DeliR."
    )
