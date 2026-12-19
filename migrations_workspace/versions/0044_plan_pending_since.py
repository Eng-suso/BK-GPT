"""Plan rebuild queue: since when a request waits, and the worker lease apart."""

import sqlalchemy as sa
from alembic import op

revision = "0044_plan_pending_since"
down_revision = "0043_consulting_plan"
branch_labels = None
depends_on = None

_TABLE = "workspace_plan_materializations"
_COLUMNS = ("pending_since", "leased_until")


def upgrade() -> None:
    present = {c["name"] for c in sa.inspect(op.get_bind()).get_columns(_TABLE)}
    for name in _COLUMNS:
        if name not in present:
            op.add_column(_TABLE, sa.Column(name, sa.String(), nullable=True))


def downgrade() -> None:
    for name in _COLUMNS:
        op.drop_column(_TABLE, name)
