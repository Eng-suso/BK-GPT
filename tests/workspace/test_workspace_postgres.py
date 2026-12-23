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


def test_company_process_landscape_reuses_processes_across_macroprocesses():
    tenant = f"t-{uuid.uuid4().hex[:8]}"
    token = set_current_tenant_id(tenant)
    try:
        company = wd.create_client(name="Company landscape")
        other = wd.create_client(name="Other company")
        procurement = wd.create_project(client_id=company["id"], name="Procurement")
        finance = wd.create_project(client_id=company["id"], name="Finance")
        other_project = wd.create_project(client_id=other["id"], name="Other")
        supplier = wd.create_process(
            procurement["id"], "Verify supplier", process_area=" Procurement ",
            macro_processes=["Procure to pay", "Supplier onboarding", " procure to pay "],
        )
        invoice = wd.create_process(finance["id"], "Register invoice", process_area="Finance", macro_processes=["Procure to pay"])
        intake = wd.create_process(procurement["id"], "Receive request")
        wd.create_process(other_project["id"], "Other company process", process_area="Finance")
        result = {item["id"]: item for item in wd.list_client_processes(company["id"])}
        assert set(result) == {supplier["id"], invoice["id"], intake["id"]}
        assert result[supplier["id"]]["macro_processes"] == ["Procure to pay", "Supplier onboarding"]
        assert result[invoice["id"]]["project_name"] == "Finance"
        assert result[intake["id"]]["process_area"] == ""
        wd.update_process(supplier["id"], name="Confirm supplier")
        assert len(wd.get_process(supplier["id"])["macro_processes"]) == 2
        wd.update_process(supplier["id"], process_area="", macro_processes=[])
        assert wd.get_process(supplier["id"])["macro_processes"] == []
        assert wd.get_process(supplier["id"])["bpmn_model_id"] == supplier["bpmn_model_id"]
        foreign = set_current_tenant_id(f"t-{uuid.uuid4().hex[:8]}")
        try:
            assert wd.list_client_processes(company["id"]) == []
        finally:
            reset_current_tenant_id(foreign)
    finally:
        wd.reset_workspace()
        reset_current_tenant_id(token)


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
