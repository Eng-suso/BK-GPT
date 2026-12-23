"""M7: una proposta To-Be disegnata diventa uno scenario simulato, con le regole ricontrollate. Via API."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4
from xml.etree import ElementTree

import pytest

from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.bpmn.canvas_layout import apply_enterprise_layout
from backend.schemas.simulation import ScenarioTemplateResponse
from backend.simulation.draft_request import expected_request_body
from backend.simulation.drawing_effects import _counted_ids
from backend.simulation.drawings import new_elements, template_of, unanswered
from backend.simulation.experiment_runner import ExperimentNotReady, scenario_verdict, start_experiment
from backend.simulation.models import ProsimosSimulationResult
from backend.simulation.unfold import BPMN
from backend.simulation.service import drain_simulation_queue
from tests.plan.big_process import purchase_to_pay
from tests.simulation.test_simulation_ir_contract import MINIMAL_BPMN
from tests.simulation.test_simulation_scenarios import AS_IS, TENANT_B, _url, _with_baseline

# «Rifiuta» non c'e' piu'; prima di «Approva» entra «Controllo automatico».
TO_BE = apply_enterprise_layout(
    MINIMAL_BPMN
    .replace('<bpmn:task id="Task_C" name="Rifiuta" />', '<bpmn:task id="Task_D" name="Controllo automatico" />')
    .replace('targetRef="Task_C"', 'targetRef="Task_D"').replace('sourceRef="Task_C" targetRef="EndEvent_1"', 'sourceRef="Task_D" targetRef="Task_B"')
)
CHECK = {"op": "set", "path": ["tasks", "Task_D"],
         "value": {"meanMinutes": 5, "distribution": "fixed", "resourceId": "approver", "assignmentSource": "manual"}}


def _log(*cases: str) -> str:
    """Un caso per parola, un passo per lettera, ognuno di un'ora."""
    names = {"A": "Ricevi richiesta", "B": "Approva", "C": "Rifiuta", "D": "Controllo automatico"}
    lines = ["case_id,activity,enable_time,start_time,end_time,resource"]
    for case, steps in enumerate(cases):
        for hour, step in enumerate(steps):
            start, end = (f"2026-01-05 {9 + at:02}:00:00.000000+00:00" for at in (hour, hour + 1))
            lines.append(f"{case},{names[step]},{start},{start},{end},R_0")
    return "\n".join(lines) + "\n"


@pytest.fixture()
def engine(monkeypatch) -> list:
    """Il motore: oggi un caso su due e' rifiutato, nella proposta tutti passano dal controllo o vanno dritti."""
    sent: list = []

    async def run(request):
        sent.append(request)
        log = _log(*["AB", "ADB"] * 20) if "Task_D" in request.bpmn_xml else _log(*["AB", "AC"] * 20)
        return ProsimosSimulationResult(payload={"statsFile": "s.csv", "logFile": "e.csv"}, event_log_csv=log)

    monkeypatch.setattr("backend.simulation.service.run_prosimos_simulation", run)
    return sent


def _model(api, new_bpmn_model) -> tuple[str, str]:
    model_id = new_bpmn_model()
    assert api.put(f"/v1/workspace/bpmn-models/{model_id}", json={"xml": MINIMAL_BPMN}).status_code == 200
    _with_baseline(api, model_id)
    return model_id, api.get(f"/v1/workspace/bpmn-models/{model_id}").json()["process_id"]


def _propose(api, process_id: str, *, xml: str | None = TO_BE, kind: str = "candidate") -> str:
    review = f"/v1/workspace/processes/{process_id}/impact-review"
    proposal = str(uuid4())
    response = api.post(f"{review}/actions", json={
        "id": proposal, "node_id": "Task_C", "base_revision": api.get(review).json()["base_revision"],
        "kind": kind, "title": "Un controllo automatico", "detail": "Al posto del rifiuto.", "proposal_xml": xml,
    })
    assert response.status_code == 201, response.text
    return proposal


def _create(api, model_id: str, proposal: str, patch=(CHECK,), **options):
    return api.post(_url(model_id), json={"name": "Controllo automatico", "proposal_id": proposal, "patch": list(patch)}, **options)


def _run(api, model_id: str, scenario: dict, xml: str, baseline_revision: int = 1):
    template = api.post(f"/v1/workspace/bpmn-models/{model_id}/simulation-template", json={"current_bpmn_xml": xml}).json()
    name = scenario["name"] if scenario["kind"] == "baseline" else f"{scenario['label']} · {scenario['name']}"
    return api.post(f"/v1/workspace/bpmn-models/{model_id}/simulation-runs", json={
        **expected_request_body(scenario["draft"], name, ScenarioTemplateResponse.model_validate(template)),
        "seed": api.get(_url(model_id)).json()["seed"], "current_bpmn_xml": xml,
        "workspace_scenario": {"id": scenario["id"], "revision": scenario["revision"], "baseline_revision": baseline_revision},
    })


def test_the_proposal_becomes_a_scenario_with_its_own_drawing(api_client, new_bpmn_model, engine):
    model_id, process_id = _model(api_client, new_bpmn_model)
    proposal = _propose(api_client, process_id)

    created = _create(api_client, model_id, proposal)

    assert created.status_code == 200, created.text
    workspace = created.json()
    [scenario] = workspace["alternatives"]
    assert scenario["drawing"]["proposal_id"] == proposal
    assert 'id="Task_D"' in scenario["drawing"]["bpmn_xml"]
    assert scenario["drawing"]["base_fingerprint"] == workspace["bpmn_fingerprint"] != scenario["drawing"]["fingerprint"]
    # I passi rimasti tengono i valori di oggi.
    assert scenario["draft"]["tasks"]["Task_A"] == AS_IS["tasks"]["Task_A"]
    assert workspace["baseline"]["drawing"] is None

    run = _run(api_client, model_id, scenario, scenario["drawing"]["bpmn_xml"])
    assert run.status_code == 200, run.text
    assert run.json()["request"]["bpmn_fingerprint"] == scenario["drawing"]["fingerprint"]
    assert _run(api_client, model_id, scenario, MINIMAL_BPMN).status_code == 400


def test_what_does_not_exist_today_must_be_answered(api_client, new_bpmn_model):
    model_id, process_id = _model(api_client, new_bpmn_model)
    proposal = _propose(api_client, process_id)

    refused = _create(api_client, model_id, proposal, patch=())
    assert refused.status_code == 400
    assert "«Controllo automatico»" in refused.json()["error"]["message"]
    assert api_client.get(_url(model_id)).json()["alternatives"] == []

    [scenario] = _create(api_client, model_id, proposal).json()["alternatives"]
    emptied = api_client.patch(_url(model_id, f"/{scenario['id']}"), json={"patch": [], "revision": 1})
    assert emptied.status_code == 400


def test_a_new_wait_without_a_duration_is_asked_too():
    wait = '<bpmn:intermediateCatchEvent id="Wait_1" name="Attesa del fornitore">{}</bpmn:intermediateCatchEvent>'
    drawn = MINIMAL_BPMN.replace('<bpmn:task id="Task_C" name="Rifiuta" />', '<bpmn:task id="Task_C" name="Rifiuta" />' + wait.format("<bpmn:messageEventDefinition />"))
    drawn = drawn.replace('targetRef="Task_A"', 'targetRef="Wait_1"').replace("</bpmn:process>", '<bpmn:sequenceFlow id="Flow_9" sourceRef="Wait_1" targetRef="Task_A" /></bpmn:process>')
    new = new_elements(template_of(MINIMAL_BPMN), template_of(drawn))

    assert unanswered(new, AS_IS) == ["Attesa del fornitore"]
    assert unanswered(new, {**AS_IS, "waits": {"Wait_1": {"meanMinutes": 60, "distribution": "fixed"}}}) == []


def test_only_a_fresh_proposal_of_this_process_with_a_drawing(api_client, new_bpmn_model):
    model_id, process_id = _model(api_client, new_bpmn_model)
    other_model, _ = _model(api_client, new_bpmn_model)
    proposal = _propose(api_client, process_id)

    assert _create(api_client, model_id, _propose(api_client, process_id, xml=None)).status_code == 400
    assert _create(api_client, model_id, _propose(api_client, process_id, kind="as_is_proposal")).status_code == 400
    assert _create(api_client, model_id, str(uuid4())).status_code == 400
    assert _create(api_client, other_model, proposal).status_code == 400
    assert _create(api_client, model_id, proposal, headers=TENANT_B).status_code == 404

    edited = MINIMAL_BPMN.replace('name="Approva"', 'name="Approva la richiesta"')
    assert api_client.put(f"/v1/workspace/bpmn-models/{model_id}", json={"xml": edited}).status_code == 200
    stale = _create(api_client, model_id, proposal)
    assert stale.status_code == 400
    assert "è cambiato" in stale.json()["error"]["message"]


def test_the_rules_are_checked_again_on_the_simulated_cases(api_client, new_bpmn_model, engine):
    model_id, process_id = _model(api_client, new_bpmn_model)
    [scenario] = _create(api_client, model_id, _propose(api_client, process_id)).json()["alternatives"]
    baseline = api_client.get(_url(model_id)).json()["baseline"]
    today = _run(api_client, model_id, baseline, MINIMAL_BPMN).json()["id"]
    proposed = _run(api_client, model_id, scenario, scenario["drawing"]["bpmn_xml"]).json()["id"]
    rules = _url(model_id, f"/{scenario['id']}/rules")
    ask = {"today_run_id": today, "run_id": proposed}

    assert api_client.get(rules, params=ask).json() == {"rules": []}

    saved = api_client.put(f"/v1/workspace/processes/{process_id}/compliance-rules", json={"revision": 0, "rules": [
        {"id": "reject", "rule": {"kind": "must_not_happen", "step": "Rifiuta"}},
        {"id": "end", "rule": {"kind": "after", "step": "Ricevi richiesta", "other": "Rifiuta"}},
        {"id": "approve", "rule": {"kind": "must_happen", "step": "Approva"}},
        {"id": "unknown", "rule": {"kind": "must_happen", "step": "Archivia"}},
    ]})
    assert saved.status_code == 200, saved.text

    found = {rule["id"]: rule for rule in api_client.get(rules, params=ask).json()["rules"]}
    assert {key: rule["status"] for key, rule in found.items()} == {
        "reject": "kept", "end": "broken", "approve": "kept", "unknown": "not_drawn",
    }
    # Nell'ordine in cui vanno guardate: prima quello che la proposta rompe.
    assert next(iter(found)) == "end"
    assert [found["end"][key] for key in ("today_violated", "today_cases", "proposed_violated", "proposed_cases")] == [20, 40, 40, 40]
    assert [found["approve"][key] for key in ("today_violated", "proposed_violated")] == [20, 0]

    swapped = api_client.get(rules, params={"today_run_id": proposed, "run_id": today})
    assert swapped.status_code == 400
    assert api_client.get(rules, params=ask, headers=TENANT_B).status_code == 404


def test_a_process_with_no_linked_data_has_nothing_downstream(api_client, new_bpmn_model):
    model_id, _ = _model(api_client, new_bpmn_model)
    assert api_client.get(f"/v1/workspace/bpmn-models/{model_id}/downstream-processes").json() == {"processes": []}


def test_two_steps_with_the_same_name_count_together_in_a_rule(api_client, new_bpmn_model, engine):
    """Una regola chiama i passi per nome: il doppione disegnato prima dell'originale non deve nascondere il passo di oggi."""
    twin = MINIMAL_BPMN.replace('<bpmn:task id="Task_A"', '<bpmn:task id="Task_0" name="Ricevi richiesta" /><bpmn:task id="Task_A"')
    twin = twin.replace('targetRef="Task_A"', 'targetRef="Task_0"').replace(
        "</bpmn:process>", '<bpmn:sequenceFlow id="Flow_0" sourceRef="Task_0" targetRef="Task_A" /></bpmn:process>')
    model_id, process_id = _model(api_client, new_bpmn_model)
    answer = {**CHECK, "path": ["tasks", "Task_0"]}
    [scenario] = _create(api_client, model_id, _propose(api_client, process_id, xml=apply_enterprise_layout(twin)), patch=(answer,)).json()["alternatives"]
    baseline = api_client.get(_url(model_id)).json()["baseline"]
    ask = {
        "today_run_id": _run(api_client, model_id, baseline, MINIMAL_BPMN).json()["id"],
        "run_id": _run(api_client, model_id, scenario, scenario["drawing"]["bpmn_xml"]).json()["id"],
    }
    api_client.put(f"/v1/workspace/processes/{process_id}/compliance-rules", json={"revision": 0, "rules": [
        {"id": "always", "rule": {"kind": "must_happen", "step": "Ricevi richiesta"}},
        {"id": "never", "rule": {"kind": "must_not_happen", "step": "Ricevi richiesta"}},
    ]})

    found = {rule["id"]: rule for rule in api_client.get(_url(model_id, f"/{scenario['id']}/rules"), params=ask).json()["rules"]}

    assert (found["always"]["status"], found["always"]["proposed_violated"]) == ("kept", 0)
    assert (found["never"]["status"], found["never"]["proposed_violated"]) == ("as_today", 40)


def test_same_name_steps_stay_apart_only_when_the_real_log_tells_them_apart():
    drawn = SimpleNamespace(tasks=[SimpleNamespace(name="Approva", element_id=element) for element in ("A", "B")])

    assert _counted_ids(drawn, set()) == _counted_ids(drawn, {"B"}) == {"A": "A", "B": "A"}
    assert _counted_ids(drawn, {"A", "B"}) == {"A": "A", "B": "B"}


def test_the_agent_compares_a_drawn_proposal_with_today(api_client, new_bpmn_model, engine):
    model_id, process_id = _model(api_client, new_bpmn_model)
    [scenario] = _create(api_client, model_id, _propose(api_client, process_id)).json()["alternatives"]

    started = start_experiment(model_id, scenario["id"], 3)
    asyncio.run(drain_simulation_queue())
    verdict = scenario_verdict(model_id, scenario["id"])

    assert len(started.baseline_run_ids) == len(started.alternative_run_ids) == 3
    assert ["Task_D" in request.bpmn_xml for request in engine].count(True) == 3
    assert (verdict.scenario_id, verdict.comparisons, verdict.method) == (scenario["id"], 1, "coppie")

    edited = MINIMAL_BPMN.replace('name="Approva"', 'name="Approva la richiesta"')
    api_client.put(f"/v1/workspace/bpmn-models/{model_id}", json={"xml": edited})
    with pytest.raises(ExperimentNotReady, match="aggiornata la proposta"):
        start_experiment(model_id, scenario["id"], 3)


def test_a_step_added_inside_a_phase_is_the_only_new_thing():
    """Un processo grande e' diviso in fasi: si chiede il passo nuovo, non quello che c'era gia'."""
    model = build_bpmn_semantic_model(process_id="p", process_name="Acquisti", process=purchase_to_pay())
    today = semantic_model_to_bpmn_xml(model)
    drawing = ElementTree.fromstring(today)
    phases = drawing.findall(f".//{{{BPMN}}}subProcess")
    assert len(phases) > 1
    phase = phases[1]
    tasks = {node.get("id") for node in phase if node.tag.endswith("Task")}
    flow = next(
        flow for flow in phase.findall(f"{{{BPMN}}}sequenceFlow") if {flow.get("sourceRef"), flow.get("targetRef")} <= tasks
    )
    ElementTree.SubElement(phase, f"{{{BPMN}}}userTask", id="nuovo", name="Controllare il listino")
    ElementTree.SubElement(
        phase, f"{{{BPMN}}}sequenceFlow", id="dopo_nuovo", sourceRef="nuovo", targetRef=flow.get("targetRef", "")
    )
    flow.set("targetRef", "nuovo")
    proposed = ElementTree.tostring(drawing, encoding="unicode")

    before, after = template_of(today), template_of(proposed)
    new = new_elements(before, after)
    assert len(before.tasks) == 33 and len(after.tasks) == 34
    assert [task.name for task in new.tasks] == ["Controllare il listino"]
    assert not new.gateways and not new.waits
    assert unanswered(new_elements(before, before), {}) == []
