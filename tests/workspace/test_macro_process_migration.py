"""La 0055 trasforma le etichette dei processi in macroprocessi, senza perderne nessuna, e torna indietro.

Gira in uno schema temporaneo dentro una transazione annullata: niente tocca le tabelle vere.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from tests.workspace_owner import owner_engine  # noqa: E402

_FILE = Path(__file__).resolve().parents[2] / "migrations_workspace/versions/0055_macro_processes.py"
_PROCESSES = [
    # id, cliente, etichette
    ("fornitore", "rossi", ["Dalla richiesta al pagamento", "Qualità"]),
    ("fattura", "rossi", ["dalla richiesta  al PAGAMENTO"]),
    ("accessi", "rossi", None),
    ("vendita", "verdi", ["Qualità"]),
]


def _migration():
    spec = importlib.util.spec_from_file_location("macro_process_migration", _FILE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_labels_become_one_macroprocess_per_company_and_back() -> None:
    migration = _migration()
    with owner_engine().connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("CREATE SCHEMA migration_0055"))
            connection.execute(text("SET LOCAL search_path TO migration_0055"))
            connection.execute(text("SELECT set_config('app.across_tenants', 'on', true)"))
            for ddl in (
                "CREATE TABLE workspace_clients (id text PRIMARY KEY)",
                "CREATE TABLE workspace_projects (id text PRIMARY KEY, client_id text)",
                "CREATE TABLE workspace_processes (id text PRIMARY KEY, tenant_id text, project_id text,"
                " name text, macro_processes_json text)",
                "INSERT INTO workspace_clients VALUES ('rossi'), ('verdi')",
                "INSERT INTO workspace_projects VALUES ('rossi', 'rossi'), ('verdi', 'verdi')",
            ):
                connection.execute(text(ddl))
            for process_id, client, labels in _PROCESSES:
                connection.execute(
                    text("INSERT INTO workspace_processes VALUES (:id, :tenant, :client, :id, :labels)"),
                    {"id": process_id, "tenant": f"t-{client}", "client": client,
                     "labels": None if labels is None else json.dumps(labels)},
                )
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
                found = connection.execute(text(
                    "SELECT c.client_id, c.tenant_id, c.name, array_agg(m.process_id ORDER BY m.position)"
                    " FROM workspace_macro_processes c JOIN workspace_macro_process_members m ON m.macro_process_id = c.id"
                    " GROUP BY c.id ORDER BY c.client_id, c.position"
                )).all()
                migration.downgrade()
            back = dict(connection.execute(text("SELECT id, macro_processes_json FROM workspace_processes")).all())
        finally:
            transaction.rollback()

    # I processi si leggono per nome: vince la scrittura del primo, «fattura».
    assert [tuple(row) for row in found] == [
        ("rossi", "t-rossi", "dalla richiesta al PAGAMENTO", ["fattura", "fornitore"]),
        ("rossi", "t-rossi", "Qualità", ["fornitore"]),
        ("verdi", "t-verdi", "Qualità", ["vendita"]),
    ]
    assert json.loads(back["fornitore"]) == ["dalla richiesta al PAGAMENTO", "Qualità"]
    assert back["accessi"] is None
