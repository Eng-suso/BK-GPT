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
    """I byte dei file caricati nello spazio di lavoro corrente, fonti ed event log."""
    with workspace_connection() as session:
        sources = session.execute(
            select(func.coalesce(func.sum(WorkspaceSource.byte_size), 0))
            .where(WorkspaceSource.tenant_id == tenant_id())
            .where(WorkspaceSource.storage_key.is_not(None))
        ).scalar_one()
        logs = session.execute(
            select(func.coalesce(func.sum(WorkspaceEventLog.byte_size), 0)).where(
                WorkspaceEventLog.tenant_id == tenant_id()
            )
        ).scalar_one()
    return int(sources) + int(logs)


def ensure_storage_room(byte_size: int) -> None:
    """Prima di conservare un file: ci sta?

    Due caricamenti insieme possono superare il tetto di un file: e' un argine per
    il disco, non una fattura.

    Raises:
        StorageQuotaExceeded: con il file si supererebbe `account_storage_max_bytes`.
    """
    limit = settings.account_storage_max_bytes
    if limit <= 0 or used_storage_bytes() + byte_size <= limit:
        return
    size = f"{limit / _GB:.1f}".removesuffix(".0").replace(".", ",")
    raise StorageQuotaExceeded(
        f"Lo spazio per i tuoi file e' finito: sono {size} GB. Elimina le fonti o i dati che non usi piu', poi ricarica il file."
    )
