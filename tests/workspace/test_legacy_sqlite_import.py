"""L'import dei vecchi file SQLite copia le righe di ogni spazio, anche con la RLS (SEC-06)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select, text

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend.database import Base, ChatMessage, ChatSession, chat_connection  # noqa: E402
from backend.local_store import across_tenants  # noqa: E402
from tests.workspace_owner import owner_engine  # noqa: E402
from scripts.migrate_local_sqlite_to_pg import _copy_table, _reset_sequence  # noqa: E402


def test_rows_of_every_workspace_arrive_and_new_ids_do_not_collide(tmp_path: Path) -> None:
    threads = {f"import-{uuid.uuid4().hex}": tenant for tenant in ("spazio-a", "spazio-b")}
    with chat_connection() as session, across_tenants(session):
        first = (session.scalar(select(func.max(ChatMessage.id))) or 0) + 100
    src = create_engine(f"sqlite:///{(tmp_path / 'chat.db').as_posix()}")
    Base.metadata.create_all(src)
    stamp = "2026-01-01T00:00:00+00:00"
    with src.begin() as legacy:
        for offset, (thread, tenant) in enumerate(threads.items()):
            legacy.execute(ChatSession.__table__.insert().values(
                thread_id=thread, tenant_id=tenant, title="t", created_at=stamp, updated_at=stamp))
            legacy.execute(ChatMessage.__table__.insert().values(
                id=first + offset, thread_id=thread, tenant_id=tenant, role="user", content="c", created_at=stamp))

    # Come lo script: un engine suo, senza il proprietario impostato da `local_engine`.
    dst = owner_engine()
    try:
        assert _copy_table(src, dst, "chat_sessions", False) == (2, 0)
        assert _copy_table(src, dst, "chat_messages", False) == (2, 0)
        _reset_sequence(dst, "chat_messages", "id")
        with dst.connect() as connection:
            following = connection.execute(
                text("SELECT nextval(pg_get_serial_sequence('chat_messages', 'id'))")
            ).scalar_one()
        assert following > first + 1
    finally:
        dst.dispose()
        with chat_connection() as session, across_tenants(session):
            for thread in threads:
                if row := session.get(ChatSession, thread):
                    session.delete(row)
