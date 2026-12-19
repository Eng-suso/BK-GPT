"""Since when a plan rebuild has been waiting, to cap the quiet time."""

import sqlalchemy as sa
from alembic import op

revision = "0044_plan_pending_since"
down_revision = "0043_consulting_plan"
branch_labels = None
depends_on = None

_TABLE = "workspace_plan_materializations"
_COLUMN = "pending_since"


def upgrade() -> None:
    present = {c["name"] for c in sa.inspect(op.get_bind()).get_columns(_TABLE)}
    if _COLUMN not in present:
        op.add_column(_TABLE, sa.Column(_COLUMN, sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column(_TABLE, _COLUMN)
