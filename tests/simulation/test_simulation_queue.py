"""P0.3: la coda delle simulazioni su Postgres.

Oltre il massimo di run insieme una richiesta non viene piu' rifiutata: aspetta
il suo turno, e il consulente vede la posizione. Chi prende un run lo fa in modo
esclusivo, batte finche' gira, e un run il cui esecutore muore torna in coda.
"""

import asyncio
import contextlib
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from backend.local_store import across_tenants
from backend.schemas.simulation import CreateSimulationRunRequest
from backend.schemas.workspace import BpmnModelResponse
from backend.settings import settings
from backend.simulation import queue
from backend.simulation.models import ProsimosSimulationResult
from backend.simulation.prosimos_adapter import ProsimosError
from backend.simulation.service import SimulationCapacityError, drain_simulation_queue, prepare_simulation_run
from backend.simulation.storage import complete_simulation_run, get_simulation_run
from backend.workers.simulation_worker import serve_simulation_queue, wake_simulation_worker
from backend.workspace_storage import WorkspaceSimulationRun, workspace_connection

BPMN = (Path(__file__).resolve().parents[2] / "ops" / "prosimos" / "spike" / "p2p_mini.bpmn").read_text(encoding="utf-8")


@pytest.fixture()
def model(new_bpmn_model) -> BpmnModelResponse:
    return BpmnModelResponse(id=new_bpmn_model(), process_id="p", name="Coda", xml=BPMN)


def _enqueue(model: BpmnModelResponse, seed: int) -> dict:
    run, scenario, _ = prepare_simulation_run(
        bpmn_model=model, request=CreateSimulationRunRequest(total_cases=5, seed=seed, current_bpmn_xml=BPMN)
    )
    assert scenario is not None
    return run


def _row(run_id: int) -> WorkspaceSimulationRun:
    with workspace_connection() as session:
        return session.get(WorkspaceSimulationRun, run_id)


def _age_heartbeat(run_id: int, seconds: float) -> None:
    with workspace_connection() as session:
        row = session.get(WorkspaceSimulationRun, run_id)
        row.heartbeat_at = (datetime.now(UTC) - timedelta(seconds=seconds)).isoformat()


def test_a_run_waits_its_turn_and_shows_its_position(model, monkeypatch):
    monkeypatch.setattr(settings, "simulation_max_concurrent_runs", 1)
    first, second, third = (_enqueue(model, seed) for seed in (1, 2, 3))

    assert second["queue"] == {"state": "queued", "position": 2}
    claimed = queue.claim_next_run("w1")
    assert claimed is not None and claimed.run_id == first["id"]
    # Il motore e' pieno: nessun altro lo prende, e la coda si accorcia di uno.
    assert queue.claim_next_run("w2") is None
    assert get_simulation_run(first["id"])["queue"] == {"state": "running", "position": None}
    assert get_simulation_run(third["id"])["queue"] == {"state": "queued", "position": 2}
    # Il run porta con se' cio' che serve per eseguirlo, senza la richiesta HTTP.
    assert claimed.bpmn_xml and claimed.scenario.payload["task_resource_distribution"]
    assert (claimed.total_cases, claimed.seed) == (5, 1)


def test_the_drain_runs_the_queue_in_order(model, fake_engine, monkeypatch):
    monkeypatch.setattr(settings, "simulation_max_concurrent_runs", 1)
    runs = [_enqueue(model, seed) for seed in (1, 2, 3)]

    assert asyncio.run(drain_simulation_queue("w1")) == 3
    assert [request.seed for request in fake_engine] == [1, 2, 3]
    assert all(get_simulation_run(run["id"])["status"] == "completed" for run in runs)
    assert get_simulation_run(runs[0]["id"])["queue"] is None


def test_a_run_request_wakes_the_queue_round_at_once(monkeypatch):
    """B6: il giro riempie i posti liberi subito, non dopo il suo intervallo."""
    monkeypatch.setattr(settings, "simulation_max_concurrent_runs", 2)
    started: list[str] = []

    async def drain(worker_id: str) -> int:
        started.append(worker_id)
        return 0

    async def round_trip() -> tuple[int, int]:
        task = asyncio.create_task(serve_simulation_queue(drain, lambda: "w", every=60))
        await asyncio.sleep(0.05)
        first = len(started)
        wake_simulation_worker()
        await asyncio.sleep(0.05)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return first, len(started)

    assert asyncio.run(round_trip()) == (2, 4)


def test_a_run_request_wakes_the_queue_round(api_client, model, monkeypatch):
    woken: list[bool] = []
    monkeypatch.setattr("backend.api.routes.simulation.drain_simulation_queue", lambda: None)
    monkeypatch.setattr("backend.api.routes.simulation.wake_simulation_worker", lambda: woken.append(True))
    response = api_client.post(f"/v1/workspace/bpmn-models/{model.id}/simulation-runs",
                               json={"total_cases": 5, "replications": 3, "current_bpmn_xml": BPMN})
    assert response.status_code == 200, response.text
    assert woken == [True]


def test_every_run_writes_the_time_of_its_phases_even_when_it_fails(model, fake_engine, monkeypatch, caplog):
    """B6: una riga per run con le fasi a cui e' arrivato."""
    import logging

    caplog.set_level(logging.INFO, logger="backend.simulation.service")
    monkeypatch.setattr(settings, "simulation_max_concurrent_runs", 1)
    done = _enqueue(model, 1)
    asyncio.run(drain_simulation_queue("w1"))

    async def broken(_request):
        raise ProsimosError("motore spento")

    monkeypatch.setattr("backend.simulation.service.run_prosimos_simulation", broken)
    failed = _enqueue(model, 2)
    asyncio.run(drain_simulation_queue("w1"))

    lines = {r.getMessage().split(":")[0]: r.getMessage() for r in caplog.records if r.getMessage().endswith(" s")}
    assert all(f" {phase} " in lines[f"simulazione {done['id']}"] for phase in ("in coda", "motore", "analisi", "salvataggio"))
    assert "motore" in lines[f"simulazione {failed['id']}"]
    assert "analisi" not in lines[f"simulazione {failed['id']}"]


def test_a_run_is_completed_only_together_with_its_kpis_and_log(model, monkeypatch):
    """B6: chi vede "completed" trova anche il log; se il log non si scrive, il run non e' completato."""
    from tests.simulation.engine_log import ENGINE_LOG

    run = _enqueue(model, 1)
    claimed = queue.claim_next_run("w1")

    def broken(*_args, **_kwargs):
        raise OSError("disco pieno")

    monkeypatch.setattr("backend.simulation.storage._write_simulation_log", broken)
    with pytest.raises(OSError):
        complete_simulation_run(
            run_id=run["id"], result=ProsimosSimulationResult(payload={}, event_log_csv=ENGINE_LOG),
            summary={"cycle": {}}, replay={}, log_csv=ENGINE_LOG, worker_id=claimed.worker_id,
        )
    after = get_simulation_run(run["id"])
    assert after["status"] == "pending"
    assert after["summary"] is None


def test_a_full_queue_is_a_429_with_the_reason(api_client, model, monkeypatch):
    monkeypatch.setattr(settings, "simulation_max_queued_runs", 1)
    monkeypatch.setattr("backend.api.routes.simulation.drain_simulation_queue", lambda: None)
    _enqueue(model, 1)

    with pytest.raises(SimulationCapacityError, match="1 simulazioni in attesa"):
        _enqueue(model, 2)
    response = api_client.post(
        f"/v1/workspace/bpmn-models/{model.id}/simulation-runs",
        json={"total_cases": 5, "seed": 3, "current_bpmn_xml": BPMN},
    )
    assert response.status_code == 429
    assert "in attesa" in response.json()["error"]["message"]


def test_a_run_whose_worker_stops_beating_goes_back_in_the_queue(model):
    run = _enqueue(model, 1)
    assert queue.claim_next_run("dead").run_id == run["id"]

    _age_heartbeat(run["id"], settings.simulation_heartbeat_seconds * queue.MISSED_BEATS + 5)
    retaken = queue.claim_next_run("alive")
    assert retaken is not None and retaken.run_id == run["id"]
    assert _row(run["id"]).attempts == 2

    # Il vecchio esecutore torna in vita e consegna: e' tardi, il run e' di un altro.
    late = complete_simulation_run(run_id=run["id"], result=ProsimosSimulationResult(), worker_id="dead")
    assert late["status"] == "pending"


def test_after_the_last_attempt_the_run_fails_and_says_why(model):
    run = _enqueue(model, 1)
    for worker in ("w1", "w2"):
        assert queue.claim_next_run(worker).run_id == run["id"]
        _age_heartbeat(run["id"], settings.simulation_heartbeat_seconds * queue.MISSED_BEATS + 5)

    closed = get_simulation_run(run["id"])
    assert closed["status"] == "failed"
    assert closed["error"] == queue.STALE_RUN_ERROR
    assert queue.claim_next_run("w3") is None


def test_a_beating_run_is_never_taken_away(model):
    run = _enqueue(model, 1)
    claimed = queue.claim_next_run("w1")
    _age_heartbeat(run["id"], settings.simulation_heartbeat_seconds)  # un battito di ritardo, non tre
    assert queue.beat(claimed.run_id, "w1") is True
    assert queue.claim_next_run("w2") is None
    assert queue.beat(claimed.run_id, "w2") is False


def test_a_run_from_before_the_queue_is_closed_like_before(model):
    run = _enqueue(model, 1)
    old = (datetime.now(UTC) - timedelta(seconds=settings.prosimos_timeout_seconds + 300)).isoformat()
    with workspace_connection() as session:
        row = session.get(WorkspaceSimulationRun, run["id"])
        # Come la 0034 lascia un run pending gia' presente: avviato, senza battito ne' BPMN.
        row.started_at, row.heartbeat_at, row.bpmn_xml = old, None, None

    closed = get_simulation_run(run["id"])
    assert closed["status"] == "failed"
    assert closed["error"] == queue.LEGACY_STALE_RUN_ERROR


def test_the_api_returns_the_queue_state_of_a_waiting_run(api_client, model, monkeypatch):
    monkeypatch.setattr("backend.api.routes.simulation.drain_simulation_queue", lambda: None)
    created = api_client.post(
        f"/v1/workspace/bpmn-models/{model.id}/simulation-runs",
        json={"total_cases": 5, "seed": 9, "current_bpmn_xml": BPMN},
    )
    assert created.status_code == 200, created.text
    assert created.json()["queue"]["state"] == "queued"
    listed = api_client.get(f"/v1/workspace/bpmn-models/{model.id}/simulation-runs").json()
    assert listed[0]["queue"]["state"] == "queued"


def test_concurrent_claims_never_take_the_same_run(model, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr(settings, "simulation_max_concurrent_runs", 3)
    for seed in range(1, 6):
        _enqueue(model, seed)

    with ThreadPoolExecutor(max_workers=8) as pool:
        claimed = [c for c in pool.map(lambda i: queue.claim_next_run(f"w{i}"), range(8)) if c is not None]

    ids = [c.run_id for c in claimed]
    assert len(ids) == len(set(ids)) == 3


def test_concurrent_admissions_respect_the_queue_limit(model, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr(settings, "simulation_max_queued_runs", 3)

    def attempt(seed: int) -> bool:
        try:
            _enqueue(model, seed)
        except SimulationCapacityError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=6) as pool:
        admitted = list(pool.map(attempt, range(10, 16)))

    assert sum(admitted) == 3


def test_one_account_cannot_fill_the_queue(model, monkeypatch):
    monkeypatch.setattr(settings, "simulation_max_queued_runs_per_account", 2)
    _enqueue(model, 1)
    _enqueue(model, 2)
    with pytest.raises(SimulationCapacityError, match="Hai 2 simulazioni in attesa"):
        _enqueue(model, 3)


@pytest.fixture()
def give_away() -> Iterator[Callable[[int], None]]:
    """Mette un run nelle mani di un altro account, e alla fine lo toglie dalla coda."""
    moved: list[int] = []

    def move(run_id: int) -> None:
        with workspace_connection() as session, across_tenants(session):
            session.get(WorkspaceSimulationRun, run_id).tenant_id = "acct-altro"
        moved.append(run_id)

    yield move
    with workspace_connection() as session, across_tenants(session):
        for run_id in moved:
            session.delete(session.get(WorkspaceSimulationRun, run_id))


def test_who_asks_one_run_does_not_wait_behind_who_asked_many(model, monkeypatch, give_away):
    monkeypatch.setattr(settings, "simulation_max_concurrent_runs", 3)
    many = [_enqueue(model, seed)["id"] for seed in range(1, 4)]
    one = _enqueue(model, 9)["id"]
    give_away(one)

    # La posizione mostrata e' quella vera: il secondo di `many` parte per terzo.
    assert [get_simulation_run(run)["queue"]["position"] for run in many] == [1, 3, 4]
    taken = [queue.claim_next_run("w").run_id for _ in range(3)]
    assert taken == [many[0], one, many[1]]
    assert get_simulation_run(many[2])["queue"]["position"] == 1


def test_two_scenarios_with_twenty_repetitions_fit_in_the_queue():
    from backend.settings import Settings

    fields = Settings.model_fields
    alone = fields["simulation_max_queued_runs_per_account"].default
    assert 40 <= alone < fields["simulation_max_queued_runs"].default
