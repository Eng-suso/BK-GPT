"""S2: l'Experiment Runner e il `ComparisonVerdict` con seed accoppiati.

Meta di S2 (docs/agents/SIMULAZIONE_MULTI_AGENTE.md): su un caso con effetto
noto (una risorsa in piu' sul collo di bottiglia) il verdetto e' `migliora` con
un intervallo che esclude lo zero; su un effetto nullo `non distinguibile`. Qui
con un motore finto in cui l'effetto e' scritto: il passo collo di bottiglia
dura in proporzione inversa al personale, con un rumore che dipende dal seed.
Sul motore vero la stessa meta si misura in `test_simulation_ir_engine.py`.
"""

from __future__ import annotations

import asyncio
import random
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from backend.simulation.experiment import (
    MAX_REPLICATIONS,
    TARGET_RELATIVE_HALF,
    compare_groups,
    delta_interval,
    kpi_value,
    replications_needed,
)
from backend.simulation.student_t import t_cdf, t_quantile

# --------------------------------------------------------------------------- #
# La statistica: le stesse regole del pannello
# --------------------------------------------------------------------------- #


def _run(run_id: int, seed: int | None, cycle: float, *, status: str = "completed") -> dict:
    return {
        "id": run_id,
        "status": status,
        "request": {"seed": seed},
        "summary": {
            "cycle": {"avg": cycle},
            "waiting": {"avg": cycle / 2},
            "cost": {"perCase": cycle / 100},
            "throughputPerHour": 3600 / cycle,
        },
    }


def test_the_t_of_the_backend_is_the_table_of_the_panel():
    assert t_quantile(0.975, 1) == pytest.approx(12.706, abs=1e-3)
    assert t_quantile(0.975, 19) == pytest.approx(2.093, abs=1e-3)
    assert t_cdf(2.086, 20) == pytest.approx(0.975, abs=1e-4)


def test_a_paired_gain_bigger_than_the_noise_improves_with_an_interval_that_excludes_zero():
    noise = [random.Random(seed).uniform(0.7, 1.3) for seed in range(5)]
    baseline = [_run(i, 100 + i, 3600 * n) for i, n in enumerate(noise)]
    alternative = [_run(10 + i, 100 + i, 3600 * n * 0.8) for i, n in enumerate(noise)]

    verdict = compare_groups(baseline, alternative)

    assert verdict.method == "coppie"
    assert verdict.outcome == "migliora"
    assert verdict.primary.high < 0  # tempo: meno e' meglio, l'intervallo sta tutto sotto lo zero
    assert verdict.seeds == [100, 101, 102, 103, 104]
    throughput = next(item for item in verdict.kpis if item.kpi == "throughput")
    assert throughput.outcome == "migliora" and throughput.low > 0


def test_the_same_alternative_is_not_distinguishable():
    baseline = [_run(i, i, 3600 + 60 * i) for i in range(4)]
    alternative = [_run(10 + i, i, 3600 + 60 * i) for i in range(4)]

    verdict = compare_groups(baseline, alternative)

    assert verdict.outcome == "non_distinguibile"
    assert verdict.outcome_label == "non distinguibile dal caso"


def test_pairs_remove_the_noise_that_two_groups_keep():
    noise = [1.0, 1.3, 0.7, 1.2, 0.8]
    a = [3600 * n for n in noise]
    b = [value * 0.97 for value in a]

    paired = delta_interval("cycle", a, b, paired=True)
    welch = delta_interval("cycle", a, b, paired=False)

    assert paired.outcome == "migliora"
    assert welch.outcome == "non_distinguibile"
    assert paired.half < welch.half


def test_without_the_same_seeds_the_groups_are_compared_with_welch_and_it_is_said():
    baseline = [_run(i, i, 3600 + 100 * i) for i in range(3)]
    alternative = [_run(10 + i, 50 + i, 1800 + 100 * i) for i in range(3)]

    verdict = compare_groups(baseline, alternative)

    assert verdict.method == "welch"
    assert verdict.notes and "seed" in verdict.notes[0]


def test_a_failed_replication_drops_its_pair_not_the_pairs_and_is_named():
    noise = [1.0, 1.3, 0.7, 1.2, 0.8]
    baseline = [_run(i, i, 3600 * n) for i, n in enumerate(noise)]
    alternative = [_run(10 + i, i, 3600 * n * 0.97) for i, n in enumerate(noise)]
    alternative[2] = {**alternative[2], "status": "failed", "summary": None}

    verdict = compare_groups(baseline, alternative)

    assert verdict.method == "coppie" and verdict.replications == 4
    assert verdict.seeds == [0, 1, 3, 4]
    assert 2 not in verdict.baseline_run_ids
    assert verdict.outcome == "migliora"
    assert any("#12" in note for note in verdict.notes)


def test_more_alternatives_together_widen_the_interval():
    a = [3600.0, 3700.0, 3500.0, 3650.0]
    b = [3400.0, 3550.0, 3380.0, 3470.0]

    assert delta_interval("cycle", a, b, paired=True, comparisons=4).half > delta_interval("cycle", a, b, paired=True).half


def test_no_verdict_without_an_interval():
    with pytest.raises(ValueError, match="almeno due ripetizioni"):
        compare_groups([_run(1, 1, 3600)], [_run(2, 1, 1800)])
    with pytest.raises(ValueError, match="almeno due ripetizioni"):
        compare_groups(
            [_run(1, 1, 3600), _run(2, 2, 3600, status="pending")], [_run(3, 1, 1800), _run(4, 2, 1800)]
        )


def test_a_wide_interval_asks_for_more_replications_up_to_the_budget():
    assert replications_needed(5, TARGET_RELATIVE_HALF) is None
    assert replications_needed(5, TARGET_RELATIVE_HALF * 2) == 20
    assert replications_needed(4, TARGET_RELATIVE_HALF * 1.2) == 6
    assert replications_needed(5, TARGET_RELATIVE_HALF * 10) == MAX_REPLICATIONS

    noise = [0.5, 1.5]
    baseline = [_run(i, i, 3600 * n) for i, n in enumerate(noise)]
    alternative = [_run(10 + i, i, 3600 * n * 0.9) for i, n in enumerate(noise)]
    verdict = compare_groups(baseline, alternative)
    assert not verdict.precise_enough
    assert verdict.replications_suggested is not None and verdict.replications_suggested > 2


def test_kpi_values_are_read_from_the_summary_like_the_panel():
    summary = _run(1, 1, 7200)["summary"]

    assert kpi_value(summary, "cycle") == 7200
    assert kpi_value(summary, "costPerCase") == 72
    assert kpi_value(summary, "throughput") == 0.5
    assert kpi_value({}, "cycle") is None
    assert kpi_value({"cycle": {"avg": True}}, "cycle") is None


# --------------------------------------------------------------------------- #
# L'esperimento sul workspace: effetto noto e effetto nullo (meta di S2)
# --------------------------------------------------------------------------- #

BPMN = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Defs">
  <bpmn:process id="P2P" isExecutable="false">
    <bpmn:startEvent id="Start" />
    <bpmn:task id="T1" name="Ricevi richiesta" />
    <bpmn:task id="T2" name="Approvazione ordine" />
    <bpmn:endEvent id="End" />
    <bpmn:sequenceFlow id="F0" sourceRef="Start" targetRef="T1" />
    <bpmn:sequenceFlow id="F1" sourceRef="T1" targetRef="T2" />
    <bpmn:sequenceFlow id="F2" sourceRef="T2" targetRef="End" />
  </bpmn:process>
</bpmn:definitions>
"""
START = datetime(2026, 1, 5, 9, tzinfo=UTC)
DRAFT = {
    "arrivalIntervalMinutes": 60,
    "tasks": {
        "T1": {"resourceId": "ufficio", "distribution": "fixed", "meanMinutes": 10},
        "T2": {"resourceId": "approvatori", "distribution": "fixed", "meanMinutes": 60},
    },
    "resources": [
        {"id": "ufficio", "name": "Ufficio acquisti", "costPerHour": 30, "amount": 3},
        {"id": "approvatori", "name": "Approvatori", "costPerHour": 60, "amount": 1},
    ],
}


def _staff(payload: dict, resource: str) -> int:
    return sum(
        int(item.get("amount") or 0)
        for profile in payload.get("resource_profiles") or []
        for item in profile.get("resource_list") or []
        if str(item.get("id", "")).startswith(resource) or str(item.get("name", "")).startswith("Approvatori")
    )


def engine_log(seed: int, approvers: int) -> str:
    """Il collo di bottiglia dura in proporzione inversa agli approvatori; il rumore viene dal seed."""
    rng = random.Random(seed)
    stamp = "%Y-%m-%d %H:%M:%S.%f+00:00"
    rows = ["case_id,activity,enable_time,start_time,end_time,resource"]
    for case in range(20):
        at = START + timedelta(hours=case)
        for activity, minutes in (("Ricevi richiesta", 10), ("Approvazione ordine", 120 / max(1, approvers))):
            end = at + timedelta(minutes=minutes * rng.uniform(0.6, 1.4))
            rows.append(f"{case},{activity},{at.strftime(stamp)},{at.strftime(stamp)},{end.strftime(stamp)},R_0")
            at = end
    return "\n".join(rows) + "\n"


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.app import app
    from backend.simulation.models import ProsimosSimulationResult

    async def engine(request):
        log = engine_log(request.seed or 0, _staff(request.scenario.payload, "approvatori"))
        return ProsimosSimulationResult(payload={"statsFile": "s.csv", "logFile": "e.csv"}, event_log_csv=log)

    monkeypatch.setattr("backend.simulation.service.run_prosimos_simulation", engine)
    with TestClient(app) as test_client:
        yield test_client


def _workspace(client, headers, alternatives: dict[str, list[dict]]) -> tuple[str, dict[str, int]]:
    client_id = client.post("/v1/workspace/clients", json={"name": "Esperimenti Spa"}, headers=headers).json()["id"]
    project_id = client.post(
        "/v1/workspace/projects", json={"client_id": client_id, "name": "S2"}, headers=headers
    ).json()["id"]
    process = client.post(
        f"/v1/workspace/projects/{project_id}/processes", json={"name": "Acquisti"}, headers=headers
    ).json()
    model_id = process["bpmn_model_id"]
    assert client.put(f"/v1/workspace/bpmn-models/{model_id}", json={"xml": BPMN}, headers=headers).status_code == 200
    saved = client.put(
        f"/v1/workspace/bpmn-models/{model_id}/simulation-scenarios/baseline",
        json={"name": "AS-IS", "draft": DRAFT, "seed": 1000},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    ids = {}
    for name, patch in alternatives.items():
        created = client.post(
            f"/v1/workspace/bpmn-models/{model_id}/simulation-scenarios",
            json={"name": name, "patch": patch},
            headers=headers,
        )
        assert created.status_code in (200, 201), created.text
        ids[name] = next(item["id"] for item in created.json()["alternatives"] if item["name"] == name)
    return model_id, ids


def _as_tenant(headers, call, *args, **kwargs):
    from backend.security import reset_current_tenant_id, set_current_tenant_id

    token = set_current_tenant_id(headers["X-DeliR-Tenant-ID"])
    try:
        return call(*args, **kwargs)
    finally:
        reset_current_tenant_id(token)


def _drain() -> None:
    from backend.simulation.service import drain_simulation_queue

    asyncio.run(drain_simulation_queue())


ONE_MORE_APPROVER = [{"op": "set", "path": ["resources", {"id": "approvatori"}, "amount"], "value": 2}]
# Cambia il costo, non il tempo: sul tempo di un caso l'effetto e' nullo.
SAME_TIME = [{"op": "set", "path": ["resources", {"id": "approvatori"}, "costPerHour"], "value": 65}]


@pytest.mark.parametrize(
    ("patch", "expected"),
    [(ONE_MORE_APPROVER, "migliora"), (SAME_TIME, "non_distinguibile")],
    ids=["un-approvatore-in-piu", "effetto-nullo"],
)
def test_the_verdict_on_a_known_effect_and_on_a_null_one(client, patch, expected):
    from backend.simulation.experiment_runner import scenario_verdict, start_experiment

    headers = {"X-DeliR-Tenant-ID": f"s2-{uuid.uuid4().hex[:8]}"}
    model_id, ids = _workspace(client, headers, {"Alternativa": patch})

    started = _as_tenant(headers, start_experiment, model_id, ids["Alternativa"], 5)
    assert started.seed == 1000 and started.pending == 10
    _drain()
    verdict = _as_tenant(headers, scenario_verdict, model_id, ids["Alternativa"])

    assert verdict.method == "coppie"
    assert verdict.seeds == [1000, 1001, 1002, 1003, 1004]
    assert verdict.outcome == expected
    if expected == "migliora":
        assert verdict.primary.high < 0
    else:
        assert verdict.primary.low <= 0 <= verdict.primary.high
    assert verdict.baseline_run_ids == sorted(started.baseline_run_ids)


def test_launching_the_same_experiment_again_does_not_simulate_twice(client):
    from backend.simulation.experiment_runner import start_experiment

    headers = {"X-DeliR-Tenant-ID": f"s2-{uuid.uuid4().hex[:8]}"}
    model_id, ids = _workspace(client, headers, {"Alternativa": ONE_MORE_APPROVER})

    first = _as_tenant(headers, start_experiment, model_id, ids["Alternativa"], 3)
    _drain()
    again = _as_tenant(headers, start_experiment, model_id, ids["Alternativa"], 3)

    assert again.baseline_run_ids == first.baseline_run_ids
    assert again.alternative_run_ids == first.alternative_run_ids
    assert again.pending == 0


def test_before_the_runs_end_the_verdict_says_they_are_in_progress(client):
    from backend.simulation.experiment_runner import ExperimentNotReady, scenario_verdict, start_experiment

    headers = {"X-DeliR-Tenant-ID": f"s2-{uuid.uuid4().hex[:8]}"}
    model_id, ids = _workspace(client, headers, {"Alternativa": ONE_MORE_APPROVER})

    with pytest.raises(ExperimentNotReady, match="va lanciato"):
        _as_tenant(headers, scenario_verdict, model_id, ids["Alternativa"])
    _as_tenant(headers, start_experiment, model_id, ids["Alternativa"], 3)
    with pytest.raises(ExperimentNotReady, match="in corso"):
        _as_tenant(headers, scenario_verdict, model_id, ids["Alternativa"])


def test_with_two_alternatives_the_interval_counts_both(client):
    from backend.simulation.experiment_runner import scenario_verdict, start_experiment

    headers = {"X-DeliR-Tenant-ID": f"s2-{uuid.uuid4().hex[:8]}"}
    model_id, ids = _workspace(client, headers, {"Piu' approvatori": ONE_MORE_APPROVER, "Costo": SAME_TIME})

    for scenario_id in ids.values():
        _as_tenant(headers, start_experiment, model_id, scenario_id, 3)
    _drain()

    assert _as_tenant(headers, scenario_verdict, model_id, ids["Piu' approvatori"]).comparisons == 2


def test_an_unknown_alternative_or_a_budget_beyond_the_cap_is_refused(client):
    from backend.simulation.experiment_runner import ExperimentNotReady, start_experiment

    headers = {"X-DeliR-Tenant-ID": f"s2-{uuid.uuid4().hex[:8]}"}
    model_id, ids = _workspace(client, headers, {"Alternativa": ONE_MORE_APPROVER})

    with pytest.raises(ExperimentNotReady, match="non c'e'"):
        _as_tenant(headers, start_experiment, model_id, 999_999, 3)
    with pytest.raises(ValueError, match="da 2 a"):
        _as_tenant(headers, start_experiment, model_id, ids["Alternativa"], MAX_REPLICATIONS + 1)
