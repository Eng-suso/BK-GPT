"""Il processo che lavora le code del canonical, separato dall'app (SEC-11)."""

from __future__ import annotations

import asyncio
import os
import signal

import pytest

from backend.settings import settings
from backend.workers import canonical_worker, supervisor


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
    monkeypatch.setattr(canonical_worker, "assert_egress_is_defensible", lambda: None)
    monkeypatch.setattr(supervisor.spend_cap, "tripped", lambda: False)

    asyncio.run(asyncio.wait_for(canonical_worker.main(), timeout=10))

    assert len(drained) == 3
