"""Lo stato operativo (workspace / chat / indice episodico) gira su Postgres.

Nessun fallback SQLite: senza `WORKSPACE_DATABASE_URL` l'app non parte, quindi
questi test o girano su Postgres o si skippano.
"""

from __future__ import annotations

import uuid

import pytest

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import database as chat_db  # noqa: E402
from backend import workspace_database as wd  # noqa: E402
from backend import workspace_storage  # noqa: E402
from backend.memory.episodic import episodic_store  # noqa: E402
from backend.security import reset_current_tenant_id, set_current_tenant_id  # noqa: E402


def test_engines_are_postgres():
    assert workspace_storage.workspace_engine.dialect.name == "postgresql"
    assert chat_db.engine.dialect.name == "postgresql"
    assert episodic_store.engine.dialect.name == "postgresql"
    # un solo engine condiviso dai tre moduli
    assert chat_db.engine is workspace_storage.workspace_engine
    assert episodic_store.engine is workspace_storage.workspace_engine


def test_workspace_round_trip_and_tenant_isolation():
    tenant_a = f"t-{uuid.uuid4().hex[:8]}"
    tenant_b = f"t-{uuid.uuid4().hex[:8]}"

    tok = set_current_tenant_id(tenant_a)
    try:
        client = wd.create_client(name="Acme PG")
        project = wd.create_project(client_id=client["id"], name="Mapping PG")
        process = wd.create_process(project_id=project["id"], name="Order to Cash PG")
        assert wd.get_process(process["id"])["name"] == "Order to Cash PG"
        assert project["id"] in {p["id"] for p in wd.list_projects()}
    finally:
        reset_current_tenant_id(tok)

    tok = set_current_tenant_id(tenant_b)
    try:
        # tenant B non vede i progetti di A
        assert project["id"] not in {p["id"] for p in wd.list_projects()}
    finally:
        reset_current_tenant_id(tok)

    tok = set_current_tenant_id(tenant_a)
    try:
        wd.reset_workspace()
        assert wd.list_projects() == []
    finally:
        reset_current_tenant_id(tok)


def test_langgraph_checkpointer_is_postgres():
    from backend.agent_checkpoint import create_checkpoint_tables, get_checkpointer

    # Le tabelle le crea la migrazione, a ogni giro: ripeterla non deve sollevare.
    create_checkpoint_tables(settings.workspace_owner_url)
    saver = get_checkpointer()
    assert type(saver).__name__ == "PostgresSaver"
    cfg = {"configurable": {"thread_id": f"ck-{uuid.uuid4().hex[:8]}"}}
    assert saver.get(cfg) is None  # thread nuovo, nessun checkpoint


def test_workspace_schema_is_at_head():
    """Il DB e' alla head di `migrations_workspace`, qualunque essa sia.

    La revision era scritta a mano nel test, quindi ogni migrazione nuova lo
    faceva fallire per costruzione: rossa la CI, e il test non diceva piu' nulla
    sullo schema. La proprieta' da verificare e' "il DB e' aggiornato", non
    "la head si chiama cosi'".
    """
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from sqlalchemy import text

    expected = ScriptDirectory.from_config(Config("alembic_workspace.ini")).get_current_head()

    with workspace_storage.workspace_engine.connect() as conn:
        applied = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()

    assert applied == expected


def test_episode_raw_text_lives_in_the_db(tmp_path, monkeypatch):
    # forza la custodia disco in una dir usa-e-getta: il testo deve tornare
    # comunque, letto da `sources.content`
    monkeypatch.setattr(episodic_store, "SOURCES_DIR", tmp_path)
    tok = set_current_tenant_id(f"t-{uuid.uuid4().hex[:8]}")
    try:
        marker = uuid.uuid4().hex[:8]
        res = episodic_store.save_episode_memory(
            episode_type="note",
            title=f"Nota {marker}",
            raw_content=f"contenuto grezzo {marker} che deve stare nel DB",
        )
        eid = res.split("episode_id: ")[1].split("]")[0]
        # cancella la cache su disco: il testo deve venire dal DB
        for p in tmp_path.rglob("*.md"):
            p.unlink()
        got = episodic_store.get_episode_memory(episode_id=eid, include_source_text=True)
        assert marker in got["source_text"]
    finally:
        reset_current_tenant_id(tok)


def test_chat_history_round_trip_on_postgres():
    tenant = f"t-{uuid.uuid4().hex[:8]}"
    tok = set_current_tenant_id(tenant)
    try:
        thread = f"thr-{uuid.uuid4().hex[:8]}"
        chat_db.append_chat_message(thread, "user", "ciao")
        chat_db.append_chat_message(thread, "assistant", "ciao a te")
        session = chat_db.get_chat_session(thread)
        assert [m["role"] for m in session["messages"]] == ["user", "assistant"]
        chat_db.delete_chat_session(thread)
        assert chat_db.get_chat_session(thread) is None
    finally:
        reset_current_tenant_id(tok)
