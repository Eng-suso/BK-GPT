"""L'app legge le sue code come `delir_app`, senza vedere quelle degli altri (SEC-11).

Database vero. Tutto con la DSN del worker tolta dall'app, come in produzione.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from backend.settings import settings

if not (settings.canonical_database_url and settings.canonical_worker_url):
    pytest.skip("servono CANONICAL_DATABASE_URL e CANONICAL_WORKER_URL", allow_module_level=True)

from backend.db import canonical_session  # noqa: E402
from backend.memory import projection_queues as queues  # noqa: E402

_VIEWS = ("v_app_graph_outbox", "v_app_graph_dead_letter", "v_app_graph_state", "v_app_mem0_log")


@dataclass(frozen=True)
class Owner:
    consultant: str
    client: str
    memory: str


@pytest.fixture()
def owner(monkeypatch: pytest.MonkeyPatch) -> Iterator[Owner]:
    """Un consulente con una riga in ogni coda, una messa da parte e un grafo guasto."""
    worker = create_engine(str(settings.canonical_worker_url), future=True)
    monkeypatch.setattr(settings, "canonical_worker_url", None)
    me = Owner(*(str(uuid.uuid4()) for _ in range(3)))
    params = {"co": me.consultant, "cl": me.client, "m": me.memory, "k": uuid.uuid4().hex}
    with canonical_session(me.consultant) as session:
        session.execute(
            text("INSERT INTO client (id, consultant_id, name) VALUES (:cl, :co, :k)"), params
        )
        session.execute(
            text(
                "INSERT INTO graph_outbox (aggregate_type, aggregate_id, consultant_id, client_id, op,"
                " payload, dedupe_key) VALUES ('t', :cl, :co, :cl, 'upsert',"
                " '{\"kind\": \"node\"}', :k)"
            ),
            params,
        )
        session.execute(
            text(
                "INSERT INTO mem0_projection_log (memory_kind, memory_id, consultant_id, op,"
                " mem0_payload, mem0_memory_id) VALUES ('semantic', :m, :co, 'add', '{}', 'mem0-1')"
            ),
            params,
        )
    with worker.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO graph_outbox_dead_letter (id, aggregate_type, aggregate_id, consultant_id,"
                " client_id, op, payload, dedupe_key, created_at, attempts, reason)"
                " VALUES (-(random() * 1e15)::bigint, 't', :cl, :co, :cl, 'upsert', '{}', :k, now(), 5, 'prova')"
            ),
            params,
        )
        conn.execute(
            text(
                "INSERT INTO graph_projection_state (client_id, projector_version, corrupt_since,"
                " corrupt_reason) VALUES (:cl, '1', now(), 'prova')"
            ),
            params,
        )
    yield me
    with worker.begin() as conn:
        conn.execute(text("DELETE FROM graph_outbox WHERE consultant_id = :co"), params)
        conn.execute(text("DELETE FROM mem0_projection_log WHERE consultant_id = :co"), params)
    worker.dispose()
    with canonical_session(me.consultant) as session:
        session.execute(text("DELETE FROM client WHERE id = :cl"), params)


def test_the_owner_sees_their_queues_without_the_worker_password(owner: Owner) -> None:
    me = owner.consultant
    for stats in (queues.my_graph_stats(me), queues.my_graph_stats(me, owner.client)):
        assert (stats["pending"], stats["stuck"], stats["dead_letter"]) == (1, 0, 1)
    assert queues.my_mem0_stats(me) == {"pending": 1, "stuck": 0}
    assert queues.my_ingest_stats(me) == {"pending": 0, "stuck": 0}
    assert queues.my_mem0_ids(me, [owner.memory]) == {owner.memory: ["mem0-1"]}
    state = queues.my_graph_state(me, owner.client)
    assert state is not None and state.corrupt


def test_another_consultant_sees_nothing_even_knowing_the_ids(owner: Owner) -> None:
    other = str(uuid.uuid4())
    stats = queues.my_graph_stats(other, owner.client)
    assert (stats["pending"], stats["stuck"], stats["dead_letter"]) == (0, 0, 0)
    assert queues.my_mem0_stats(other)["pending"] == 0
    assert queues.my_mem0_ids(other, [owner.memory]) == {}
    assert queues.my_graph_state(other, owner.client) is None


@pytest.mark.parametrize("view", _VIEWS)
def test_without_a_consultant_a_view_is_empty_and_never_writable(owner: Owner, view: str) -> None:
    engine = create_engine(str(settings.canonical_database_url), future=True)
    try:
        with engine.connect() as conn:
            assert conn.execute(text(f"SELECT count(*) FROM {view}")).scalar_one() == 0
            assert not conn.execute(
                text("SELECT has_table_privilege(:v, 'INSERT, UPDATE, DELETE')"), {"v": view}
            ).scalar_one()
    finally:
        engine.dispose()


@pytest.mark.parametrize("table", ["graph_outbox", "mem0_projection_log", "graph_outbox_dead_letter"])
def test_the_app_still_cannot_read_the_payloads(owner: Owner, table: str) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        with canonical_session(owner.consultant) as session:
            session.execute(text(f"SELECT * FROM {table}"))


def test_no_table_is_readable_by_the_app_without_rls(owner: Owner) -> None:
    """Una tabella nuova nasce leggibile da `delir_app` (0001): o ha la RLS, o si toglie il permesso."""
    with canonical_session(owner.consultant) as session:
        open_tables = session.execute(
            text(
                "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace "
                "AND relkind IN ('r', 'p') AND NOT relrowsecurity AND has_table_privilege(oid, 'SELECT')"
            )
        ).scalars().all()
    # Nessuna delle due porta dati di un consulente.
    assert sorted(open_tables) == ["alembic_version", "worker_status"]


def test_an_old_projection_loses_its_text_but_not_the_way_to_delete_it(owner: Owner, monkeypatch) -> None:
    """Dopo la potatura una cancellazione deve ancora trovare la copia in Mem0 (SEC-04)."""
    import os

    from backend.workers import mem0_worker

    monkeypatch.setattr(settings, "canonical_worker_url", os.environ["CANONICAL_WORKER_URL"])
    mem0_worker._engine.cache_clear()
    params = {"co": owner.consultant}
    with mem0_worker._engine().begin() as conn:
        conn.execute(
            text(
                "UPDATE mem0_projection_log SET mem0_payload = '{\"text\": \"riservato\"}', "
                "applied_at = now() - interval '9999 days' WHERE consultant_id = :co"
            ),
            params,
        )
    assert mem0_worker.prune(older_than_days=9000) >= 1
    with mem0_worker._engine().connect() as conn:
        payload = conn.execute(
            text("SELECT mem0_payload FROM mem0_projection_log WHERE consultant_id = :co"), params
        ).scalar_one()
    assert payload == {}
    assert queues.my_mem0_ids(owner.consultant, [owner.memory]) == {owner.memory: ["mem0-1"]}
