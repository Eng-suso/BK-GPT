"""La memoria dell'agente di una conversazione porta lo spazio di lavoro.

Revision ID: 0046_checkpoint_owner
Revises: 0045_episode_tenant
Create Date: 2026-12-22

La chiave del checkpointer era `<scope>:<thread>` negli spazi condivisi e
`<tenant>:<scope>:<thread>` negli account personali: due spazi condivisi con lo
stesso id di thread leggevano la stessa memoria (SEC-03). Ora la porta sempre.

Le conversazioni gia' salvate si rinominano con il proprietario scritto nella
loro riga di `chat_sessions`. Una memoria senza conversazione (la chat e' stata
cancellata prima che la cancellazione togliesse anche la memoria, SEC-04) non ha
un proprietario dimostrabile: resta com'e', irraggiungibile. Come si toglie:
`docs/deployment-and-tenancy.md`.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0046_checkpoint_owner"
down_revision = "0045_episode_tenant"
branch_labels = None
depends_on = None

_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")
_OLD = "coalesce(s.scope_key, 'consultant') || ':' || s.thread_id"
_SHARED = "s.tenant_id NOT LIKE 'acct-%'"


def _rename(old: str, new: str) -> None:
    # Le tabelle le crea il checkpointer al primo turno: un database nuovo non le ha.
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    for table in _TABLES:
        if table in existing:
            op.execute(
                f"UPDATE {table} c SET thread_id = {new} FROM chat_sessions s "
                f"WHERE {_SHARED} AND c.thread_id = {old}"
            )


def upgrade() -> None:
    _rename(_OLD, f"s.tenant_id || ':' || {_OLD}")


def downgrade() -> None:
    _rename(f"s.tenant_id || ':' || {_OLD}", _OLD)
