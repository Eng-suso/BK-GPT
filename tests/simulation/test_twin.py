"""S1: il gemello AS-IS, il suo stato deciso dal codice e la fonte di ogni parametro.

Meta di S1 (docs/agents/SIMULAZIONE_MULTI_AGENTE.md): su 3 processi il
`TwinReport` coincide con lo stato calcolato dal codice, e ogni parametro ha
fonte. I tre processi qui sono costruiti per stare uno per stato: senza log
(`da_fonti`), con un log uguale alla simulazione (`validato`), con un log dove i
casi durano il doppio (`da_calibrare`).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from backend.simulation.ir.model import Provenance, SourceRef
from backend.simulation.twin import (
    DEFAULT_SOURCE,
    MAX_CYCLE_ERROR,
    MIN_REFERENCE_CASES,
    MIN_REPLICATIONS,
    TwinFidelity,
    TwinGap,
    TwinParameter,
    activity_weights,
    parameter_gaps,
    ranked,
    twin_status,
)

BPMN = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Defs">
  <bpmn:process id="P2P" isExecutable="false">
    <bpmn:startEvent id="Start" />
    <bpmn:task id="T1" name="Ricevi richiesta" />
    <bpmn:task id="T2" name="Approvazione ordine" />
    <bpmn:task id="T3" name="Paga fornitore" />
    <bpmn:endEvent id="End" />
    <bpmn:sequenceFlow id="F0" sourceRef="Start" targetRef="T1" />
    <bpmn:sequenceFlow id="F1" sourceRef="T1" targetRef="T2" />
    <bpmn:sequenceFlow id="F2" sourceRef="T2" targetRef="T3" />
    <bpmn:sequenceFlow id="F3" sourceRef="T3" targetRef="End" />
  </bpmn:process>
</bpmn:definitions>
"""
STEPS = (("Ricevi richiesta", 20), ("Approvazione ordine", 40), ("Paga fornitore", 30))
CASES = 40
START = datetime(2026, 1, 5, 9, tzinfo=UTC)


def _cases(scale: float = 1.0):
    """Ogni caso fa i tre passi uno dopo l'altro; un caso parte ogni ora."""
    for case in range(CASES):
        at = START + timedelta(hours=case)
        for activity, minutes in STEPS:
            end = at + timedelta(minutes=minutes * scale)
            yield case, activity, at, end
            at = end


def engine_log() -> str:
    rows = ["case_id,activity,enable_time,start_time,end_time,resource"]
    stamp = "%Y-%m-%d %H:%M:%S.%f+00:00"
    for case, activity, start, end in _cases():
        rows.append(f"{case},{activity},{start.strftime(stamp)},{start.strftime(stamp)},{end.strftime(stamp)},R_0")
    return "\n".join(rows) + "\n"


def real_log(scale: float) -> bytes:
    rows = ["caso,attivita,inizio,fine"]
    for case, activity, start, end in _cases(scale):
        rows.append(f"C{case},{activity},{start:%Y-%m-%d %H:%M:%S},{end:%Y-%m-%d %H:%M:%S}")
    return ("\n".join(rows) + "\n").encode()


MAPPING = {
    "case_id": ["caso"],
    "activity": ["attivita"],
    "start": "inizio",
    "end": "fine",
    "timestamps": {"pattern": "%Y-%m-%d %H:%M:%S"},
}


def _fidelity(**changes) -> TwinFidelity:
    values = dict(
        event_log_id="log",
        run_ids=[1, 2, 3],
        replications=MIN_REPLICATIONS,
        reference_cases=MIN_REFERENCE_CASES,
        cycle_real_s=3600.0,
        cycle_simulated_s=3600.0,
        cycle_ci95_half_s=0.0,
        path_distance=0.0,
        path_distance_ci95_half=0.0,
    )
    values.update(changes)
    return TwinFidelity(**values)


# --------------------------------------------------------------------------- #
# Lo stato: regole del codice
# --------------------------------------------------------------------------- #


def test_an_element_simulated_differently_makes_the_twin_insufficient_before_anything_else():
    status, reasons = twin_status(kpi_affecting=2, has_event_log=True, fidelity=_fidelity())
    assert status == "insufficiente"
    assert "2 elementi" in reasons[0]


def test_without_an_event_log_the_twin_comes_from_the_sources_and_says_so():
    status, reasons = twin_status(kpi_affecting=0, has_event_log=False, fidelity=None)
    assert status == "da_fonti"
    assert "event log" in reasons[0]


def test_a_log_without_a_measure_is_insufficient_with_the_reason_given():
    status, reasons = twin_status(
        kpi_affecting=0, has_event_log=True, fidelity=None, unmeasured_reason="Va simulata la baseline."
    )
    assert (status, reasons) == ("insufficiente", ["Va simulata la baseline."])


@pytest.mark.parametrize(
    "changes",
    [{"replications": MIN_REPLICATIONS - 1}, {"reference_cases": MIN_REFERENCE_CASES - 1}],
)
def test_too_few_replications_or_cases_cannot_validate(changes):
    status, _ = twin_status(kpi_affecting=0, has_event_log=True, fidelity=_fidelity(**changes))
    assert status == "insufficiente"


def test_within_the_thresholds_the_twin_is_validated():
    # 5% di scarto piu' 4% di mezzo intervallo: dentro il 10%.
    near = _fidelity(cycle_simulated_s=3600 * 1.05, cycle_ci95_half_s=3600 * 0.04)
    assert near.cycle_error < MAX_CYCLE_ERROR
    assert twin_status(kpi_affecting=0, has_event_log=True, fidelity=near)[0] == "validato"


def test_the_interval_of_the_case_time_counts_in_the_error():
    # Media vicina, intervallo largo: fuori.
    wide = _fidelity(cycle_simulated_s=3600 * 1.05, cycle_ci95_half_s=3600 * 0.2)
    assert twin_status(kpi_affecting=0, has_event_log=True, fidelity=wide)[0] == "da_calibrare"


def test_the_interval_counts_a_close_mean_with_a_wide_interval_is_not_validated():
    # cycle_error contiene gia' il mezzo intervallo; per i percorsi lo somma lo stato.
    status, reasons = twin_status(
        kpi_affecting=0, has_event_log=True, fidelity=_fidelity(path_distance=0.15, path_distance_ci95_half=0.1)
    )
    assert status == "da_calibrare"
    assert "percorsi" in reasons[0]


# --------------------------------------------------------------------------- #
# Parametri e lacune
# --------------------------------------------------------------------------- #


def test_every_parameter_says_where_it_comes_from_and_defaults_are_gaps():
    from backend.simulation.ir import model_from_request
    from backend.simulation.scenario_builder import parse_bpmn_for_simulation
    from backend.schemas.simulation import CreateSimulationRunRequest
    from backend.simulation.twin import twin_parameters

    tasks, gateways = parse_bpmn_for_simulation(BPMN)
    request = CreateSimulationRunRequest(
        tasks=[{"element_id": "T2", "distribution": "fixed", "mean_seconds": 2400}],
    )
    parameters = twin_parameters(model_from_request(request, tasks, gateways))

    assert all(parameter.source for parameter in parameters)
    by_id = {parameter.element_id: parameter for parameter in parameters}
    assert by_id["T2"].origin == "manual"
    assert by_id["T1"].source == DEFAULT_SOURCE
    gaps = parameter_gaps(parameters, {"T1": 0.2, "T3": 0.5})
    assert [gap.element_id for gap in ranked(gaps)][:2] == ["T3", "T1"]


def test_a_parameter_proposed_by_the_ai_is_a_gap_with_its_reference_kept():
    from backend.simulation.twin import _parameter

    parameter = _parameter(
        "durata", "T1", "Ricevi", Provenance(origin="estimated", sources=(SourceRef(kind="document", id="d1", label="Manuale"),))
    )
    assert parameter.references == ["Manuale"]
    assert parameter_gaps([parameter], {})[0].why.startswith("Il valore e' una proposta")


def test_activity_weights_are_the_share_of_case_time():
    summary = {
        "byActivity": [
            {"el": "T1", "count": 10, "wait": {"avg": 0}, "processing": {"avg": 60}},
            {"el": "T2", "count": 10, "wait": {"avg": 60}, "processing": {"avg": 120}},
            {"el": None, "count": 5, "wait": {"avg": 1}, "processing": {"avg": 1}},
        ]
    }
    assert activity_weights(summary) == {"T1": 0.25, "T2": 0.75}
    assert ranked([TwinGap(what="a", why="", weight=None), TwinGap(what="b", why="", weight=0.1)])[0].what == "b"


def test_a_parameter_without_a_source_is_refused_by_the_schema():
    with pytest.raises(ValueError):
        TwinParameter(kind="durata", element_id="T1", name="x", source="")


# --------------------------------------------------------------------------- #
# Tre processi, uno per stato: il rapporto e' quello del codice (meta di S1)
# --------------------------------------------------------------------------- #


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.app import app
    from backend.simulation.models import ProsimosSimulationResult

    log = engine_log()

    async def engine(request):
        return ProsimosSimulationResult(payload={"statsFile": "s.csv", "logFile": "e.csv"}, event_log_csv=log)

    monkeypatch.setattr("backend.simulation.service.run_prosimos_simulation", engine)
    with TestClient(app) as test_client:
        yield test_client


def _process(client, headers, *, real: bytes | None, simulate: bool = True) -> tuple[str, str]:
    client_id = client.post("/v1/workspace/clients", json={"name": "Twin Spa"}, headers=headers).json()["id"]
    project_id = client.post(
        "/v1/workspace/projects", json={"client_id": client_id, "name": "Twin"}, headers=headers
    ).json()["id"]
    process = client.post(
        f"/v1/workspace/projects/{project_id}/processes", json={"name": "Acquisti"}, headers=headers
    ).json()
    model_id = process["bpmn_model_id"]
    assert client.put(f"/v1/workspace/bpmn-models/{model_id}", json={"xml": BPMN}, headers=headers).status_code == 200
    if real is not None:
        uploaded = client.post(
            f"/v1/workspace/processes/{process['id']}/event-logs",
            files={"file": ("reale.csv", real, "text/csv")},
            headers=headers,
        )
        assert uploaded.status_code == 201, uploaded.text
        mapped = client.post(
            f"/v1/workspace/event-logs/{uploaded.json()['id']}/mapping", json={"mapping": MAPPING}, headers=headers
        )
        assert mapped.status_code == 200, mapped.text
    if simulate:
        runs = client.post(
            f"/v1/workspace/bpmn-models/{model_id}/simulation-runs",
            json={
                "total_cases": CASES,
                "replications": MIN_REPLICATIONS,
                "start_date": START.isoformat(),
                "tasks": [{"element_id": "T2", "distribution": "fixed", "mean_seconds": 2400}],
            },
            headers=headers,
        )
        assert runs.status_code in (200, 201, 202), runs.text
    return process["id"], model_id


def _report(model_id: str, headers: dict[str, str]):
    from backend.security import reset_current_tenant_id, set_current_tenant_id
    from backend.simulation.twin import assess_twin

    token = set_current_tenant_id(headers["X-DeliR-Tenant-ID"])
    try:
        return assess_twin(model_id)
    finally:
        reset_current_tenant_id(token)


@pytest.mark.parametrize(
    ("real", "expected"),
    [(None, "da_fonti"), (real_log(1.0), "validato"), (real_log(2.0), "da_calibrare")],
    ids=["senza-log", "log-uguale", "casi-lunghi-il-doppio"],
)
def test_on_three_processes_the_report_is_the_status_the_code_computes(client, real, expected):
    headers = {"X-DeliR-Tenant-ID": f"twin-{uuid.uuid4().hex[:8]}"}
    _, model_id = _process(client, headers, real=real)

    report = _report(model_id, headers)

    assert report.status == expected, report.reasons
    assert report.parameters and all(parameter.source for parameter in report.parameters)
    assert report.baseline.current_revision is True
    assert len(report.baseline.run_ids) == MIN_REPLICATIONS
    origins = {p.element_id: p.origin for p in report.parameters}
    assert origins["T2"] == "manual"
    # Gli arrivi lasciati al valore di partenza non sono "inseriti dal consulente".
    assert origins["arrival"] is None
    if expected == "da_fonti":
        assert report.fidelity is None
        assert report.gaps[0].what == "Event log del processo" or report.gaps[0].weight == 1.0
    else:
        assert report.fidelity is not None and report.fidelity.reference_cases == CASES


def test_a_log_without_a_simulated_baseline_asks_for_the_simulation(client):
    headers = {"X-DeliR-Tenant-ID": f"twin-{uuid.uuid4().hex[:8]}"}
    _, model_id = _process(client, headers, real=real_log(1.0), simulate=False)

    report = _report(model_id, headers)

    assert report.status == "insufficiente"
    assert "simulata" in report.reasons[0]
    assert any(gap.what == "Confronto con il log reale" for gap in report.gaps)


def test_a_parameter_with_several_parts_is_as_strong_as_its_weakest():
    from backend.simulation.twin import weakest

    observed, manual = Provenance(origin="observed"), Provenance(origin="manual")
    assert weakest([observed, manual]) == manual
    assert weakest([observed, None]) is None
    assert weakest([]) is None


def test_with_a_saved_as_is_only_its_runs_are_the_baseline():
    from backend.simulation.twin import _baseline_group

    def run(run_id, scenario_id=None, group=None):
        request = {"replication_group": group}
        if scenario_id is not None:
            request["workspace_scenario"] = {"id": scenario_id, "revision": 1, "baseline_revision": 1}
        return {"id": run_id, "status": "completed", "request": request}

    runs = [run(9), run(8, 5, "g"), run(7, 5, "g"), run(6, 3, "h")]
    assert [r["id"] for r in _baseline_group(runs, 5)] == [7, 8]
    # Senza AS-IS salvato, il run del pannello e' la baseline.
    assert [r["id"] for r in _baseline_group(runs, None)] == [9]
    assert _baseline_group([{"id": 1, "status": "completed", "request": None}], None)[0]["id"] == 1


def test_a_real_log_with_zero_long_cases_cannot_be_compared():
    from backend.simulation.twin import twin_fidelity

    measured = {"kpis": {"cycle": {"real": 0.0, "mean": 10.0, "ci95Half": 1.0}}, "distances": {"ngd": {"mean": 0.0}},
                "runIds": [1], "replications": 1, "referenceCases": 1}
    with pytest.raises(ValueError, match="durano zero"):
        twin_fidelity("log", measured)


def test_an_as_is_draft_not_yet_simulated_gives_its_parameters_their_source(client):
    headers = {"X-DeliR-Tenant-ID": f"twin-{uuid.uuid4().hex[:8]}"}
    _, model_id = _process(client, headers, real=None, simulate=False)
    draft = {
        "arrivalIntervalMinutes": 45,
        "tasks": {
            "T1": {"resourceId": "ufficio", "distribution": "fixed", "meanMinutes": 20},
            "T2": {"resourceId": "ufficio", "distribution": "fixed", "meanMinutes": 40},
            "T3": {"resourceId": "ufficio", "distribution": "fixed", "meanMinutes": 30},
        },
        "resources": [{"id": "ufficio", "name": "Ufficio acquisti", "costPerHour": 30, "amount": 2}],
    }
    saved = client.put(
        f"/v1/workspace/bpmn-models/{model_id}/simulation-scenarios/baseline",
        json={"name": "AS-IS", "draft": draft},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text

    report = _report(model_id, headers)

    origins = {p.element_id: p.origin for p in report.parameters}
    assert origins["arrival"] == "manual"
    assert origins["T2"] == "manual"
    assert report.baseline.run_ids == []
