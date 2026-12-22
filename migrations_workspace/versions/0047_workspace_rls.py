"""Il database separa gli spazi di lavoro su ogni tabella, non solo sugli episodi.

Revision ID: 0047_workspace_rls
Revises: 0046_checkpoint_owner
Create Date: 2026-12-22

Fuori da `episodes` e `sources` l'isolamento stava solo nei filtri `tenant_id`
scritti in Python: una query che ne dimenticava uno mostrava i dati di un altro
cliente (SEC-06). Ora una query senza filtro vede solo le righe di chi la fa, e una
senza proprietario non ne vede nessuna.

Il proprietario lo imposta `backend.local_store` a ogni transazione. Chi deve
guardare fra tutti (code, link pubblici, migration) lo dichiara con
`app.across_tenants`, che vale per la transazione. FORCE perche' `delir_workspace`,
il ruolo dell'app, possiede le tabelle.
"""

from __future__ import annotations

from alembic import op

revision = "0047_workspace_rls"
down_revision = "0046_checkpoint_owner"
branch_labels = None
depends_on = None

_MINE = "tenant_id = current_setting('app.current_tenant_id', true)"
_ACROSS = "current_setting('app.across_tenants', true) = 'on'"
_EPISODES = {
    "episodes": _MINE,
    # La sottoquery passa a sua volta dalla policy di `episodes`.
    "sources": "EXISTS (SELECT 1 FROM episodes e WHERE e.episode_id = sources.episode_id)",
}
TABLES = (
    "chat_messages",
    "chat_sessions",
    "workspace_bpmn_models",
    "workspace_bpmn_review_versions",
    "workspace_bpmn_reviews",
    "workspace_bpmn_versions",
    "workspace_claim_relations",
    "workspace_clients",
    "workspace_decisions",
    "workspace_event_log_payloads",
    "workspace_event_log_templates",
    "workspace_event_logs",
    "workspace_evidence_segments",
    "workspace_impact_review_actions",
    "workspace_llm_usage",
    "workspace_notification_reads",
    "workspace_owner_dashboard_links",
    "workspace_plan_extractions",
    "workspace_plan_materializations",
    "workspace_processes",
    "workspace_projects",
    "workspace_simulation_run_artifacts",
    "workspace_simulation_run_logs",
    "workspace_simulation_runs",
    "workspace_simulation_scenarios",
    "workspace_source_audits",
    "workspace_source_claims",
    "workspace_source_evidence",
    "workspace_sources",
    "workspace_usage_plans",
)


def _policy(table: str, condition: str) -> None:
    op.execute(f"CREATE POLICY {table}_tenant ON {table} USING ({condition}) WITH CHECK ({condition})")


def upgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        _policy(table, f"{_MINE} OR {_ACROSS}")
    for table, condition in _EPISODES.items():
        op.execute(f"DROP POLICY {table}_tenant ON {table}")
        _policy(table, f"{condition} OR {_ACROSS}")


def downgrade() -> None:
    for table, condition in _EPISODES.items():
        op.execute(f"DROP POLICY {table}_tenant ON {table}")
        _policy(table, condition)
    for table in reversed(TABLES):
        op.execute(f"DROP POLICY {table}_tenant ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
