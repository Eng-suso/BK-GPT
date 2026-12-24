"""Un processo grande si divide in altri processi: la scelta, e da dove vengono i loro estratti.

Revision ID: 0057_process_split
Revises: 0056_macro_processes
Create Date: 2026-12-24

La scelta sta sulla riga del processo di partenza, e le stesse policy la proteggono. Un
estratto e' le parole di una fonte che riguardano un processo solo: se la fonte viene
eliminata, i suoi estratti vanno con lei.
"""

import sqlalchemy as sa
from alembic import op

revision = "0057_process_split"
down_revision = "0056_macro_processes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    # La revision di base crea le tabelle dai modelli: su un database nuovo ci sono gia'.
    if "split_json" not in {column["name"] for column in inspector.get_columns("workspace_processes")}:
        op.add_column("workspace_processes", sa.Column("split_json", sa.Text()))
    if "extract_of" not in {column["name"] for column in inspector.get_columns("workspace_sources")}:
        op.add_column("workspace_sources", sa.Column("extract_of", sa.String()))
        op.create_foreign_key(
            "fk_workspace_sources_extract_of", "workspace_sources", "workspace_sources",
            ["extract_of"], ["id"], ondelete="CASCADE",
        )
        op.create_index("ix_workspace_sources_extract_of", "workspace_sources", ["extract_of"])


def downgrade() -> None:
    op.drop_column("workspace_sources", "extract_of")
    op.drop_column("workspace_processes", "split_json")
