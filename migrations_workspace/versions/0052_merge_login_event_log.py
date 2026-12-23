"""Riunisce le due migrazioni 0051 in una testa sola

Revision ID: 0052_merge_login_event_log
Revises: 0051_event_log_origin, 0051_login_sessions
Create Date: 2026-12-23

L'origine dei log (M4) e le sessioni di accesso (SEC-27) sono arrivate su main lo
stesso giorno, tutte e due dopo la 0050: `alembic upgrade head` si rifiuta di
scegliere. Nessuna modifica allo schema: chi ha gia' una delle due riceve l'altra.
"""

from __future__ import annotations

revision = "0052_merge_login_event_log"
down_revision = ("0051_event_log_origin", "0051_login_sessions")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
