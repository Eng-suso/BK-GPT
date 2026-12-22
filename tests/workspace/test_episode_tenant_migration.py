"""La 0045 assegna un episodio solo a un proprietario dimostrato (SEC-01).

Gira in uno schema temporaneo dentro una transazione annullata: niente tocca le
tabelle vere.
"""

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

from tests.workspace_owner import owner_engine  # noqa: E402

_FILE = (
    Path(__file__).resolve().parents[2] / "migrations_workspace/versions/0045_episode_tenant.py"
)
_ACCOUNT = "acct-00000000-0000-0000-0000-000000000001"


def _migration():
    spec = importlib.util.spec_from_file_location("episode_tenant_migration", _FILE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_backfill_assigns_only_proven_owners() -> None:
    episodes = [
        # id, project, process, created_at, proprietario atteso
        ("by-project", "p-acct", None, "2026-12-01T10:00:00+00:00", _ACCOUNT),
        ("by-process", None, "pr-acct", "2026-12-01T10:00:00+00:00", _ACCOUNT),
        ("shared-old", "p-local", None, "2026-09-01T10:00:00+00:00", "local"),
        # l'id del progetto e' stato riusato da un account nato dopo l'episodio
        ("reused-id", "p-acct", None, "2026-09-01T10:00:00+00:00", None),
        ("no-project", None, None, "2026-12-01T10:00:00+00:00", None),
        ("project-gone", "p-gone", "pr-acct", "2026-12-01T10:00:00+00:00", None),
    ]
    with owner_engine().connect() as conn:
        transaction = conn.begin()
        try:
            conn.execute(text("CREATE SCHEMA migration_0045"))
            conn.execute(text("SET LOCAL search_path TO migration_0045"))
            for ddl in (
                "CREATE TABLE workspace_projects (id text PRIMARY KEY, tenant_id text)",
                "CREATE TABLE workspace_processes (id text PRIMARY KEY, tenant_id text)",
                "CREATE TABLE episodes (episode_id text PRIMARY KEY, project text,"
                " process_id text, created_at text)",
                "CREATE TABLE sources (source_id text PRIMARY KEY, episode_id text)",
            ):
                conn.execute(text(ddl))
            for statement in (
                "INSERT INTO workspace_projects VALUES ('p-acct', :a), ('p-local', 'local')",
                "INSERT INTO workspace_processes VALUES ('pr-acct', :a)",
            ):
                conn.execute(text(statement), {"a": _ACCOUNT})
            for episode_id, project, process_id, created_at, _ in episodes:
                conn.execute(
                    text("INSERT INTO episodes VALUES (:e, :p, :r, :c)"),
                    {"e": episode_id, "p": project, "r": process_id, "c": created_at},
                )

            migration = _migration()
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                conn.execute(text("SELECT set_config('app.current_tenant_id', '', true)"))
                # Senza tenant la RLS nasconde tutto, anche al proprietario delle tabelle.
                assert conn.execute(text("SELECT count(*) FROM episodes")).scalar_one() == 0
                conn.execute(text("ALTER TABLE episodes NO FORCE ROW LEVEL SECURITY"))
                owners = dict(
                    conn.execute(text("SELECT episode_id, tenant_id FROM episodes")).all()
                )
                assert owners == {row[0]: row[4] for row in episodes}
                migration.downgrade()
            assert conn.execute(text("SELECT count(*) FROM episodes")).scalar_one() == len(episodes)
        finally:
            transaction.rollback()
