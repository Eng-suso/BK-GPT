"""Il file di un event log conservato compresso, e il foglio scelto di un Excel.

Revision ID: 0062_event_log_compact
Revises: 0061_event_log_objects
Create Date: 2026-12-25

I file gia' conservati restano com'erano (`compression` vuota) e si leggono come prima.
"""

import sqlalchemy as sa
from alembic import op

revision = "0062_event_log_compact"
down_revision = "0061_event_log_objects"
branch_labels = None
depends_on = None

_LOGS = "workspace_event_logs"
_FILES = "workspace_event_log_payloads"


def upgrade() -> None:
    # La revision di base crea le tabelle dai modelli: su un database nuovo le colonne ci sono gia'.
    if "stored_size" not in _columns(_LOGS):
        op.add_column(_LOGS, sa.Column("stored_size", sa.Integer(), nullable=True))
        op.execute(f"UPDATE {_LOGS} SET stored_size = byte_size")
        op.alter_column(_LOGS, "stored_size", nullable=False)
        op.add_column(_LOGS, sa.Column("sheet", sa.Text(), nullable=True))
        op.add_column(_FILES, sa.Column("compression", sa.String(), nullable=True))
    # Il file arriva gia' compresso: Postgres non deve riprovarci.
    op.execute(f"ALTER TABLE {_FILES} ALTER COLUMN payload SET STORAGE EXTERNAL")


def downgrade() -> None:
    compact = op.get_bind().execute(sa.text(f"SELECT 1 FROM {_FILES} WHERE compression IS NOT NULL LIMIT 1")).first()
    if compact is not None:
        raise RuntimeError("Ci sono file conservati compressi: la versione precedente non saprebbe leggerli.")
    op.execute(f"ALTER TABLE {_FILES} ALTER COLUMN payload SET STORAGE EXTENDED")
    op.drop_column(_FILES, "compression")
    op.drop_column(_LOGS, "sheet")
    op.drop_column(_LOGS, "stored_size")


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}
