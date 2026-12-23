"""Chi ha deciso stato, fase, avanzamento e prossimo passo; la disposizione della mappa.

Revision ID: 0055_project_tracking
Revises: 0054_scenario_drawing
Create Date: 2026-12-23

`tracking_json` dice, campo per campo, se il valore l'ha scelto il consulente o
DeliR e perche': DeliR aggiorna da solo cio' che il consulente non ha fissato.
`map_layout_json` conserva dove il consulente ha messo i riquadri della mappa.
"""

import sqlalchemy as sa
from alembic import op

revision = "0055_project_tracking"
down_revision = "0054_scenario_drawing"
branch_labels = None
depends_on = None

COLUMNS = (("workspace_projects", "tracking_json"), ("workspace_clients", "map_layout_json"))


def upgrade() -> None:
    # La revision di base crea le tabelle dai modelli: su un database nuovo ci sono gia'.
    inspector = sa.inspect(op.get_bind())
    for table, name in COLUMNS:
        if name not in {column["name"] for column in inspector.get_columns(table)}:
            op.add_column(table, sa.Column(name, sa.Text(), nullable=True))


def downgrade() -> None:
    for table, name in COLUMNS:
        op.drop_column(table, name)
