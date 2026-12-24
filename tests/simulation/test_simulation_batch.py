"""CORE-M7: un'attivita' che parte a lotti, dal pannello alla sezione che il runner applica."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from backend.schemas.simulation import CreateSimulationRunRequest
from backend.simulation.models import ProsimosScenario, ProsimosSimulationRequest
from backend.simulation.prosimos_adapter import ProsimosError, run_prosimos_simulation
from backend.simulation.scenario_builder import build_prosimos_scenario

BPMN = (Path(__file__).resolve().parents[2] / "ops" / "prosimos" / "spike" / "p2p_mini.bpmn").read_text(encoding="utf-8")
FRIDAY = {"days": ["FRIDAY"], "time": "17:00"}


def _request(approve: dict, **overrides) -> CreateSimulationRunRequest:
    return CreateSimulationRunRequest(total_cases=20, tasks=[
        {"element_id": "T_receive", "mean_seconds": 600},
        {"element_id": "T_approve", "mean_seconds": 600, **approve},
        {"element_id": "T_pay", "mean_seconds": 600},
    ], **overrides)


def test_the_batch_reaches_the_model_and_the_runner_section():
    scenario = build_prosimos_scenario(bpmn_xml=BPMN, request=_request({"batch": FRIDAY}))
    approve = next(a for a in scenario.model["activities"] if a["element_id"] == "T_approve")
    assert approve["batch"]["provenance"]["origin"] == "manual"
    [(task, batch)] = scenario.payload["delir_batch_schedules"].items()
    assert task == "T_approve" and batch["days"] == ["FRIDAY"] and batch["time"].startswith("17:00:00")
    assert "delir_batch_schedules" not in build_prosimos_scenario(bpmn_xml=BPMN, request=_request({})).payload


def test_every_copy_of_a_duration_by_category_waits_for_the_batch():
    scenario = build_prosimos_scenario(bpmn_xml=BPMN, request=_request(
        {"batch": FRIDAY, "duration_by": {"attribute": "tipo", "variants": [{"value": "premium", "mean_seconds": 300}]}},
        model_patch={"case_attributes": [{"name": "tipo", "options": [{"value": "premium", "probability": 0.4}, {"value": "altro", "probability": 0.6}]}]},
    ))
    assert len(scenario.payload["delir_batch_schedules"]) == 2


@pytest.mark.parametrize("batch", [{"days": [], "time": "17:00"}, {"days": ["MOON"], "time": "17:00"}, {"days": ["FRIDAY"], "time": "25:00"}])
def test_a_batch_that_does_not_make_sense_is_refused(batch):
    with pytest.raises(ValidationError):
        _request({"batch": batch})


def test_an_engine_that_ignores_the_batches_is_refused(monkeypatch):
    async def ignores(*_args, **_kwargs):
        return httpx.Response(200, content=json.dumps({"EngineVersion": "2.1.0"}), request=httpx.Request("POST", "http://engine"))

    monkeypatch.setattr(httpx.AsyncClient, "post", ignores)
    scenario = build_prosimos_scenario(bpmn_xml=BPMN, request=_request({"batch": FRIDAY}))
    with pytest.raises(ProsimosError, match="partenze a lotti"):
        asyncio.run(run_prosimos_simulation(ProsimosSimulationRequest(
            bpmn_xml=BPMN, scenario=ProsimosScenario(payload=scenario.payload, task_count=3, gateway_count=1), total_cases=3)))
