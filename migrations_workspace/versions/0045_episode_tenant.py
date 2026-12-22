"""Un episodio appartiene a uno spazio di lavoro, e lo garantisce il database.

Revision ID: 0045_episode_tenant
Revises: 0044_plan_pending_since
Create Date: 2026-12-22

`episodes` e `sources` non avevano un proprietario: un account autenticato poteva
elencare, leggere, cambiare e cancellare le interviste di un altro (SEC-01).

Il proprietario degli episodi gia' salvati si ricava solo dal loro progetto o, se
il progetto non c'e', dal processo. Gli id sono unici ma si riusano dopo una
cancellazione: un episodio piu' vecchio degli account personali non puo' essere di
uno di loro, anche se il suo progetto oggi lo e'. Dove il proprietario non e'
dimostrato (nessun progetto, progetto cancellato, id riusato) resta NULL:
l'episodio e' in quarantena, nessuno lo vede e nessun dato si perde.
Come si assegna a mano: `docs/deployment-and-tenancy.md`.

RLS con FORCE perche' `delir_workspace`, il ruolo dell'app, possiede le tabelle.
`sources` non ripete il tenant: una fonte e' visibile se lo e' il suo episodio.
Una migration futura che legge o scrive queste righe non ne vede nessuna: deve
prima sospendere la policy (`NO FORCE`) e poi rimetterla.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0045_episode_tenant"
down_revision = "0044_plan_pending_since"
branch_labels = None
depends_on = None

_INDEX = "ix_episodes_tenant_id"
# Il giorno in cui sono nati gli account personali (`acct-<sub>`).
_PROVEN = "(p.tenant_id NOT LIKE 'acct-%' OR e.created_at >= '2026-11-27')"
_POLICIES = {
    "episodes": "tenant_id = current_setting('app.current_tenant_id', true)",
    # La sottoquery passa a sua volta dalla policy di `episodes`.
    "sources": "EXISTS (SELECT 1 FROM episodes e WHERE e.episode_id = sources.episode_id)",
}


def upgrade() -> None:
    # Un database nuovo ha gia' colonna e indice: 0001 crea le tabelle dai modelli.
    inspector = sa.inspect(op.get_bind())
    if "tenant_id" not in {column["name"] for column in inspector.get_columns("episodes")}:
        op.add_column("episodes", sa.Column("tenant_id", sa.String(), nullable=True))
    if _INDEX not in {index["name"] for index in inspector.get_indexes("episodes")}:
        op.create_index(_INDEX, "episodes", ["tenant_id"])

    op.execute(
        "UPDATE episodes e SET tenant_id = p.tenant_id FROM workspace_projects p "
        f"WHERE e.tenant_id IS NULL AND e.project = p.id AND {_PROVEN}"
    )
    op.execute(
        "UPDATE episodes e SET tenant_id = p.tenant_id FROM workspace_processes p "
        f"WHERE e.tenant_id IS NULL AND e.project IS NULL AND e.process_id = p.id AND {_PROVEN}"
    )

    for table, condition in _POLICIES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} "
            f"USING ({condition}) WITH CHECK ({condition})"
        )


def downgrade() -> None:
    for table in reversed(_POLICIES):
        op.execute(f"DROP POLICY {table}_tenant ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.drop_index(_INDEX, table_name="episodes")
    op.drop_column("episodes", "tenant_id")
