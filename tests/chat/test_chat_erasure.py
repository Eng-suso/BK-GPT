"""Cancellare una conversazione toglie anche la memoria dell'agente (SEC-03, SEC-04).

Il checkpointer LangGraph vive nello stesso database ma fuori dalle tabelle della
chat: restava tutto, e un processo ricreato con lo stesso nome ritrovava le chat
di quello eliminato.
"""

from __future__ import annotations

import importlib.util
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import database as chat_db  # noqa: E402
from backend import workspace_database as wd  # noqa: E402
from backend.agent_checkpoint import agent_checkpoint_thread_id, get_checkpointer  # noqa: E402
from backend.local_store import local_engine  # noqa: E402
from backend.security import reset_current_tenant_id, set_current_tenant_id  # noqa: E402
from backend.services.thread_lock import get_thread_lock  # noqa: E402

TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


@pytest.fixture()
def tenant() -> Iterator[str]:
    name = f"t-{uuid.uuid4().hex[:8]}"
    token = set_current_tenant_id(name)
    try:
        yield name
        chat_db.delete_all_chat_sessions()
        wd.reset_workspace()
    finally:
        reset_current_tenant_id(token)


def _remember(key: str) -> None:
    """Una riga in ognuna delle tre tabelle del checkpointer."""
    get_checkpointer()
    with local_engine().begin() as conn:
        for statement in (
            "INSERT INTO checkpoints (thread_id, checkpoint_id, checkpoint) VALUES (:t, 'c', '{}')",
            "INSERT INTO checkpoint_blobs (thread_id, channel, version, type, blob)"
            " VALUES (:t, 'messages', '1', 'x', 'segreto')",
            "INSERT INTO checkpoint_writes (thread_id, checkpoint_id, task_id, idx, channel, blob)"
            " VALUES (:t, 'c', 'k', 0, 'messages', 'segreto')",
        ):
            conn.execute(text(statement), {"t": key})


def _chat(thread_id: str, scope_key: str = "consultant", **scope: str) -> str:
    """Una conversazione con un messaggio e la memoria dell'agente. Torna la chiave."""
    chat_db.append_chat_message(thread_id, "user", "ciao", scope_key=scope_key, **scope)
    key = agent_checkpoint_thread_id(thread_id, scope_key)
    _remember(key)
    return key


def _remembered(key: str) -> int:
    with local_engine().connect() as conn:
        return sum(
            conn.execute(text(f"SELECT count(*) FROM {t} WHERE thread_id = :k"), {"k": key}).scalar_one()
            for t in TABLES
        )


def test_every_workspace_has_its_own_agent_memory() -> None:
    keys = set()
    for name in ("pilot", "acme", f"acct-{uuid.uuid4()}"):
        token = set_current_tenant_id(name)
        try:
            keys.add(agent_checkpoint_thread_id("stesso-thread", None))
        finally:
            reset_current_tenant_id(token)
    assert len(keys) == 3


def test_deleting_a_chat_deletes_what_the_agent_remembers(tenant: str) -> None:
    gone, other_scope, kept = _chat("t1"), agent_checkpoint_thread_id("t1", "project:p"), _chat("t2")
    _remember(other_scope)  # lo stesso thread, usato una volta con un altro scope

    chat_db.delete_chat_session("t1")

    assert (_remembered(gone), _remembered(other_scope), _remembered(kept)) == (0, 0, 3)


def test_another_workspace_with_the_same_thread_keeps_its_memory(tenant: str) -> None:
    mine = _chat("condiviso")
    foreign = f"altro-{uuid.uuid4().hex[:6]}:consultant:condiviso"
    _remember(foreign)

    chat_db.delete_all_chat_sessions()

    assert (_remembered(mine), _remembered(foreign)) == (0, 3)


@pytest.mark.parametrize("level", ["process", "project", "client", "workspace"])
def test_deleting_a_record_deletes_its_chats(tenant: str, level: str) -> None:
    client = wd.create_client(name=f"Alfa {uuid.uuid4().hex[:6]}")["id"]
    project = wd.create_project(client_id=client, name=f"Incarico {uuid.uuid4().hex[:6]}")["id"]
    process = wd.create_process(project_id=project, name="Ordini")["id"]
    scope_key = f"process:{project}:{process}"
    key = _chat("lavoro", scope_key, scope_type="process", project_id=project, process_id=process)
    general = _chat("generale")

    {
        "process": lambda: wd.delete_process(process),
        "project": lambda: wd.delete_project(project),
        "client": lambda: wd.delete_client(client),
        "workspace": wd.reset_workspace,
    }[level]()

    assert chat_db.list_chat_sessions(scope_key=scope_key) == []
    assert (_remembered(key), _remembered(general)) == (0, 3)


@pytest.mark.parametrize("turn_scope", ["consultant", "project:p"])
def test_a_chat_is_not_deleted_while_the_agent_answers(tenant: str, turn_scope: str) -> None:
    key = _chat("occupata")
    if turn_scope != "consultant":  # il turno usa lo stesso thread con un altro scope
        key = agent_checkpoint_thread_id("occupata", turn_scope)
        _remember(key)
    lock = get_thread_lock(key)
    assert lock.acquire(timeout=1)
    try:
        with pytest.raises(chat_db.ChatSessionBusy, match="sta ancora rispondendo"):
            chat_db.delete_chat_session("occupata")
        assert _remembered(key) == 3
    finally:
        lock.release()
    chat_db.delete_chat_session("occupata")
    assert _remembered(key) == 0


def test_emptying_the_workspace_removes_the_interviews(
    tenant: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.memory.episodic import episodic_store

    monkeypatch.setattr(episodic_store, "SOURCES_DIR", tmp_path)
    monkeypatch.setattr(episodic_store, "add_mem0_memory_with_id", lambda *a, **k: ("ok", None))
    monkeypatch.setattr(episodic_store, "mirror_episodic_to_canonical", lambda **k: None)
    client = wd.create_client(name=f"Alfa {uuid.uuid4().hex[:6]}")["id"]
    project = wd.create_project(client_id=client, name=f"Incarico {uuid.uuid4().hex[:6]}")["id"]
    episodic_store.save_episode_memory(
        episode_type="interview", title="Laura", raw_content="segreto", project=project
    )

    wd.reset_workspace()

    assert episodic_store.list_episode_memory(project=project, status="any") == []
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


def test_a_late_answer_does_not_bring_a_deleted_chat_back(tenant: str) -> None:
    _chat("chiusa")
    chat_db.delete_chat_session("chiusa")

    chat_db.append_chat_message("chiusa", "assistant", "risposta in ritardo")

    assert chat_db.get_chat_session("chiusa") is None


def test_the_migration_gives_old_memories_to_their_owner(tenant: str) -> None:
    file = Path(__file__).resolve().parents[2] / "migrations_workspace/versions/0046_checkpoint_owner.py"
    spec = importlib.util.spec_from_file_location("checkpoint_owner_migration", file)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    chat_db.append_chat_message("vecchia", "user", "ciao", scope_key="consultant")
    orphan = f"consultant:orfana-{uuid.uuid4().hex}"
    _remember("consultant:vecchia")
    _remember(orphan)
    owned = agent_checkpoint_thread_id("vecchia", None)
    try:
        for step, expected in ((migration.upgrade, 3), (migration.downgrade, 0), (migration.upgrade, 3)):
            with local_engine().begin() as conn, Operations.context(MigrationContext.configure(conn)):
                step()
            assert _remembered(owned) == expected
        assert _remembered(orphan) == 3
    finally:
        with local_engine().begin() as conn:
            for table in TABLES:
                conn.execute(text(f"DELETE FROM {table} WHERE thread_id = :k"), {"k": orphan})
