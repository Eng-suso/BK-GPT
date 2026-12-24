"""La 0059 da' alle suddivisioni gia' fatte gli stessi collegamenti di una fatta oggi. In una transazione annullata."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from tests.eventlog.test_eventlog_api import _tenant  # noqa: E402
from tests.workspace.test_macro_processes import client  # noqa: E402, F401
from tests.workspace.test_process_split_api import Big, no_model  # noqa: E402, F401
from tests.workspace_owner import owner_engine  # noqa: E402

_FILE = Path(__file__).resolve().parents[2] / "migrations_workspace/versions/0059_split_handoffs.py"
_ROWS = text(
    "SELECT from_process_id, to_process_id, state, origin, goes_back, events_json"
    " FROM workspace_process_handoffs WHERE tenant_id = :tenant ORDER BY 1, 2"
)


def test_a_split_made_before_gets_its_links_and_keeps_the_decisions(client) -> None:  # noqa: F811
    spec = importlib.util.spec_from_file_location("split_handoffs_migration", _FILE)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    big = Big(client, _tenant())
    big.decide()
    tenant = {"tenant": big.tenant}
    with owner_engine().connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("SELECT set_config('app.across_tenants', 'on', true)"))
            today = [tuple(row) for row in connection.execute(_ROWS, tenant)]
            connection.execute(text("DELETE FROM workspace_process_handoffs WHERE tenant_id = :tenant"), tenant)
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
                assert [tuple(row) for row in connection.execute(_ROWS, tenant)] == today != []
                connection.execute(
                    text("UPDATE workspace_process_handoffs SET state = 'rejected' WHERE tenant_id = :tenant"), tenant
                )
                migration.upgrade()
            assert {row[2] for row in connection.execute(_ROWS, tenant)} == {"rejected"}
        finally:
            transaction.rollback()
