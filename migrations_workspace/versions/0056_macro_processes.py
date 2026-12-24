"""I macroprocessi diventano oggetti, con padre, responsabile e ordine (ADR-002, F1).

Revision ID: 0056_macro_processes
Revises: 0055_project_tracking
Create Date: 2026-12-23

Prima erano etichette dentro ogni processo (0050): le stesse etichette, nello stesso
cliente, diventano un macroprocesso solo. Come ogni tabella del workspace, le righe le
vede solo il loro proprietario (0047).
"""

import json
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0056_macro_processes"
down_revision = "0055_project_tracking"
branch_labels = None
depends_on = None

_MACROS = "workspace_macro_processes"
_MEMBERS = "workspace_macro_process_members"
_LABELS = "macro_processes_json"
_OWNER = (
    "tenant_id = current_setting('app.current_tenant_id', true) "
    "OR current_setting('app.across_tenants', true) = 'on'"
)


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    # La revision di base crea le tabelle dai modelli: su un database nuovo ci sono gia'.
    present = inspector.get_table_names()
    if _MACROS not in present:
        op.create_table(
            _MACROS,
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("tenant_id", sa.String(), nullable=False, index=True),
            sa.Column("client_id", sa.String(), sa.ForeignKey("workspace_clients.id", ondelete="CASCADE"), nullable=False),
            sa.Column("parent_id", sa.String(), sa.ForeignKey(f"{_MACROS}.id", ondelete="SET NULL"), index=True),
            sa.Column("name", sa.String(), nullable=False),
            sa.Column("name_key", sa.String(), nullable=False),
            sa.Column("owner", sa.String(), nullable=False),
            sa.Column("framework_code", sa.String()),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.UniqueConstraint("client_id", "name_key", name="uq_macro_process_client_name"),
        )
    if _MEMBERS not in present:
        op.create_table(
            _MEMBERS,
            sa.Column("macro_process_id", sa.String(), sa.ForeignKey(f"{_MACROS}.id", ondelete="CASCADE"), primary_key=True),
            sa.Column(
                "process_id", sa.String(), sa.ForeignKey("workspace_processes.id", ondelete="CASCADE"),
                primary_key=True, index=True,
            ),
            sa.Column("tenant_id", sa.String(), nullable=False, index=True),
            sa.Column("position", sa.Integer(), nullable=False),
        )
    for table in (_MACROS, _MEMBERS):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING ({_OWNER}) WITH CHECK ({_OWNER})")
    if _LABELS in {column["name"] for column in inspector.get_columns("workspace_processes")}:
        _labels_to_rows()
        op.drop_column("workspace_processes", _LABELS)


def _labels_to_rows() -> None:
    bind = op.get_bind()
    placed = bind.execute(sa.text(
        f"SELECT p.id, p.tenant_id, j.client_id, p.{_LABELS} FROM workspace_processes p "
        f"JOIN workspace_projects j ON j.id = p.project_id WHERE p.{_LABELS} IS NOT NULL ORDER BY p.name, p.id"
    )).all()
    macros: dict[tuple[str, str], str] = {}
    sizes: dict[str, int] = {}
    for process_id, tenant_id, client_id, labels in placed:
        for label in json.loads(labels or "[]"):
            name = " ".join(str(label).split())
            key = (client_id, name.casefold())
            if not name:
                continue
            if key not in macros:
                macros[key] = f"macro-{uuid.uuid4().hex}"
                bind.execute(sa.text(
                    f"INSERT INTO {_MACROS} (id, tenant_id, client_id, name, name_key, owner, position) "
                    "VALUES (:id, :tenant, :client, :name, :key, '', :position)"
                ), {"id": macros[key], "tenant": tenant_id, "client": client_id, "name": name, "key": key[1],
                    "position": sum(1 for client, _ in macros if client == client_id) - 1})
            macro_id = macros[key]
            added = bind.execute(sa.text(
                f"INSERT INTO {_MEMBERS} (macro_process_id, process_id, tenant_id, position) "
                "VALUES (:macro, :process, :tenant, :position) ON CONFLICT DO NOTHING"
            ), {"macro": macro_id, "process": process_id, "tenant": tenant_id, "position": sizes.get(macro_id, 0)})
            sizes[macro_id] = sizes.get(macro_id, 0) + added.rowcount


def downgrade() -> None:
    op.add_column("workspace_processes", sa.Column(_LABELS, sa.Text(), nullable=True))
    op.execute(
        f"UPDATE workspace_processes p SET {_LABELS} = found.labels FROM ("
        f"  SELECT m.process_id, json_agg(c.name ORDER BY c.position, c.name)::text AS labels"
        f"  FROM {_MEMBERS} m JOIN {_MACROS} c ON c.id = m.macro_process_id GROUP BY m.process_id"
        ") found WHERE found.process_id = p.id"
    )
    op.drop_table(_MEMBERS)
    op.drop_table(_MACROS)
