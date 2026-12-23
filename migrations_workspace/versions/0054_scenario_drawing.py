"""Uno scenario puo' avere il disegno di una proposta To-Be al posto di quello di oggi.

Revision ID: 0054_scenario_drawing
Revises: 0053_event_log_links
Create Date: 2026-12-23

Il disegno si copia nello scenario: e' quello che i suoi run simulano. Accanto resta
l'impronta del disegno di oggi da cui la proposta e' partita, per dire quando i due
non si possono piu' confrontare.
"""

import sqlalchemy as sa
from alembic import op

revision = "0054_scenario_drawing"
down_revision = "0053_event_log_links"
branch_labels = None
depends_on = None

_TABLE = "workspace_simulation_scenarios"
_COLUMNS = ("proposal_id", "bpmn_xml", "base_fingerprint")


def upgrade() -> None:
    present = {column["name"] for column in sa.inspect(op.get_bind()).get_columns(_TABLE)}
    for name in _COLUMNS:
        if name not in present:
            op.add_column(_TABLE, sa.Column(name, sa.Text(), nullable=True))


def downgrade() -> None:
    for name in reversed(_COLUMNS):
        op.drop_column(_TABLE, name)
