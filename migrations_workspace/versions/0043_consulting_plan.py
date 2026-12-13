"""Private process plan and separate client feedback."""

import sqlalchemy as sa
from alembic import op

revision = "0043_consulting_plan"
down_revision = "0042_delivery_run"
branch_labels = None
depends_on = None

_COLUMNS = ("consulting_plan_json", "client_replies_json")


def upgrade() -> None:
    present = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("workspace_processes")}
    for name in _COLUMNS:
        if name not in present:
            op.add_column("workspace_processes", sa.Column(name, sa.Text(), nullable=True))


def downgrade() -> None:
    for name in _COLUMNS:
        op.drop_column("workspace_processes", name)
