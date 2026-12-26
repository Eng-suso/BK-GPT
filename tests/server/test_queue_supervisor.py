"""Supervisore in-process delle code + endpoint di health.

Il loop di drain e' testato puro (callable finti). `queue_stats` e l'endpoint
sul path reale sono gated sul canonical.
"""

from __future__ import annotations

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from backend.settings import settings
from backend.workers import supervisor


def test_drain_loop_survives_errors_and_stops_on_cancel():
    calls = {"n": 0}

    def drain() -> int:
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("passata storta")
        return 1 if calls["n"] < 4 else 0

    async def run() -> None:
        task = asyncio.create_task(
            supervisor._drain_loop("t", drain, lambda: {"pending": 0, "stuck": 0}, 0.01)
        )
        # Si aspetta che le passate ci siano state, non un tempo fisso: le
        # passate girano sul pool di thread condiviso, e sotto il carico della
        # suite intera 100 ms non bastavano per quattro.
        deadline = asyncio.get_running_loop().time() + 5
        while calls["n"] < 4 and asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert calls["n"] >= 4  # ha continuato dopo l'errore alla 2a passata


def test_run_queue_workers_noop_without_canonical(monkeypatch):
    monkeypatch.setattr(settings, "canonical_worker_url", None)
    # non deve sollevare ne' restare appeso
    asyncio.run(asyncio.wait_for(supervisor.run_queue_workers(), timeout=2))


def test_the_source_reader_runs_alone_when_the_other_workers_are_off(monkeypatch):
    """In sviluppo i worker sono spenti (mem0 spende token); il lettore delle
    fonti no, e senza di lui un PDF caricato resta "In lettura" per sempre."""
    from backend.workers import source_worker

    calls: list[str] = []

    def drain(name: str):
        # Un riordino che dura non ferma chi legge i file appena caricati.
        return lambda: calls.append(name) or (time.sleep(0.15) if name == "drain_tidy_once" else None) or 0

    queues = ("drain_reads_once", "drain_analysis_once", "drain_tidy_once")
    for name in queues:
        monkeypatch.setattr(source_worker, name, drain(name))
    monkeypatch.setattr(source_worker, "queue_stats", lambda: {"pending": 0})

    async def run() -> None:
        task = asyncio.create_task(supervisor._until_cancelled(supervisor._source_tasks()))
        await asyncio.sleep(0.2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert set(calls) == set(queues)
    assert settings.source_worker_in_process is True


@pytest.mark.parametrize("source_on", [True, False])
def test_with_the_workers_off_only_the_source_reader_starts_and_only_if_on(monkeypatch, source_on):
    import sys

    started = {"source": 0}

    def fake_tasks() -> list:
        started["source"] += 1
        return [asyncio.create_task(asyncio.sleep(0))]

    # run_queue_workers non parte sotto pytest: qui serve che parta.
    monkeypatch.delitem(sys.modules, "pytest")
    monkeypatch.setattr(settings, "workers_in_process", False)
    monkeypatch.setattr(settings, "source_worker_in_process", source_on)
    monkeypatch.setattr(supervisor, "_source_tasks", fake_tasks)

    asyncio.run(asyncio.wait_for(supervisor.run_queue_workers(), timeout=2))

    assert started["source"] == (1 if source_on else 0)


def test_queues_endpoint_reports_status():
    from backend.app import app

    with TestClient(app) as client:
        body = client.get("/v1/observability/queues").json()

    if not settings.canonical_database_url:
        assert body["status"] == "not_configured"
    else:
        assert body["status"] == "ok"
        assert set(body["graph_outbox"]) >= {"pending", "stuck"}
        assert set(body["mem0_projection_log"]) >= {"pending", "stuck"}


@pytest.mark.skipif(
    not settings.canonical_worker_url, reason="serve CANONICAL_WORKER_URL"
)
def test_queue_stats_and_prune_against_real_db():
    from backend.workers import graph_worker, mem0_worker

    for stats in (graph_worker.queue_stats(), mem0_worker.queue_stats()):
        assert set(stats) >= {"pending", "stuck"}
        assert stats["pending"] >= 0 and stats["stuck"] >= 0

    # `stuck` (guasto che puo' passare) e `dead_letter` (payload che non passera'
    # mai) sono due allarmi diversi e vanno contati separatamente.
    assert graph_worker.queue_stats()["dead_letter"] >= 0

    # prune non tocca le righe pendenti (older_than futuro impossibile -> 0)
    assert graph_worker.prune(older_than_days=36500) == 0
    assert mem0_worker.prune(older_than_days=36500) == 0
