"""Il processo che lavora le code del canonical, separato dall'app (SEC-11)."""

from __future__ import annotations

import asyncio
import os
import signal
import uuid

import pytest
from sqlalchemy import create_engine, text

from backend.services import degradation_counters
from backend.settings import settings
from backend.workers import canonical_worker, heartbeat, supervisor


def test_it_refuses_to_start_without_its_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "canonical_worker_url", None)
    with pytest.raises(RuntimeError, match="CANONICAL_WORKER_URL"):
        asyncio.run(canonical_worker.main())


def test_it_drains_the_three_queues_and_stops_on_sigterm(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.workers import graph_worker, ingest_worker, mem0_worker

    drained: set[str] = set()
    for worker in (ingest_worker, graph_worker, mem0_worker):
        name = worker.__name__

        def drain(name: str = name) -> int:
            drained.add(name)
            if len(drained) == 3:
                os.kill(os.getpid(), signal.SIGTERM)
            return 0

        monkeypatch.setattr(worker, "drain_once", drain)
        monkeypatch.setattr(worker, "queue_stats", lambda: {"pending": 0, "stuck": 0})
    monkeypatch.setattr(settings, "canonical_worker_url", "postgresql+psycopg://w@h/db")
    monkeypatch.setattr(heartbeat, "beat", lambda *_a, **_k: None)
    monkeypatch.setattr(canonical_worker, "assert_egress_is_defensible", lambda: None)
    monkeypatch.setattr(supervisor.spend_cap, "tripped", lambda: False)

    asyncio.run(asyncio.wait_for(canonical_worker.main(), timeout=10))

    assert len(drained) == 3


@pytest.mark.skipif(
    not (settings.canonical_worker_url and settings.canonical_database_url),
    reason="servono CANONICAL_DATABASE_URL e CANONICAL_WORKER_URL",
)
def test_the_app_sees_what_goes_wrong_in_the_worker(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    engine = create_engine(str(settings.canonical_worker_url), future=True)
    alive = tmp_path / "alive"
    consultant = str(uuid.uuid4())
    # Un nome suo: la riga vera di uno stack acceso non si tocca.
    monkeypatch.setattr(heartbeat, "NAME", f"prova-{uuid.uuid4().hex[:8]}")
    name = heartbeat.NAME
    monkeypatch.setattr(degradation_counters, "snapshot", lambda: {"kg_ingest_worker:prova": 3})
    try:
        # L'app che drena da se' non guarda altrove.
        assert heartbeat.remote_counters(consultant) == {}
        monkeypatch.setattr(settings, "canonical_worker_url", None)
        monkeypatch.setattr(settings, "workers_in_process", True)
        assert heartbeat.remote_counters(consultant) == {f"{name}:stopped": 1}

        heartbeat.beat(engine, stalled=True, alive_file=alive)
        assert heartbeat.remote_counters(consultant) == {"kg_ingest_worker:prova": 3, f"{name}:stalled": 1}
        assert not alive.exists()

        heartbeat.beat(engine, stalled=False, alive_file=alive)
        assert heartbeat.remote_counters(consultant) == {"kg_ingest_worker:prova": 3}
        assert alive.exists()

        with engine.begin() as conn:
            conn.execute(text("UPDATE worker_status SET beat_at = now() - interval '1 hour' WHERE name = :n"), {"n": name})
        assert heartbeat.remote_counters(consultant)[f"{name}:stopped"] == 1
    finally:
        engine.dispose()
        migrator = create_engine(str(settings.canonical_migrator_url), future=True)
        with migrator.begin() as conn:
            conn.execute(text("DELETE FROM worker_status WHERE name = :n"), {"n": name})
        migrator.dispose()
