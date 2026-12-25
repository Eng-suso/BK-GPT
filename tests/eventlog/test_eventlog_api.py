"""API di import degli event log: upload, anteprima, mapping, template, tenant."""

import json
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from backend.eventlog import questions
from backend.eventlog.ocel_reading import read_ocel
from backend.security import acting_as
from backend.workspace_storage import workspace_connection
from tests.eventlog.test_eventlog_import import ERP_CSV

BPMN = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Defs">
  <bpmn:process id="P2P" isExecutable="false">
    <bpmn:laneSet id="Lanes">
      <bpmn:lane id="Lane_Anna" name="Anna">
        <bpmn:flowNodeRef>T1</bpmn:flowNodeRef>
        <bpmn:flowNodeRef>T3</bpmn:flowNodeRef>
      </bpmn:lane>
      <bpmn:lane id="Lane_Dir" name="Direzione">
        <bpmn:flowNodeRef>T2</bpmn:flowNodeRef>
      </bpmn:lane>
    </bpmn:laneSet>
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

MAPPING = {
    "keep_identical": False,
    "case_id": ["Ordine", "Riga"],
    "activity": ["Attivita"],
    "start": "Inizio",
    "end": "Fine",
    "resource": "Utente",
    "case_attributes": [
        {"column": "Importo", "name": "importo", "type": "number"},
        {"column": "Paese", "name": "paese", "type": "category"},
    ],
    "timestamps": {"pattern": "%d/%m/%Y %H:%M"},
    "numbers": {"decimal": ",", "thousands": "."},
}

XES = b"""<?xml version="1.0" encoding="UTF-8"?>
<log xmlns="http://www.xes-standard.org/">
  <trace><string key="concept:name" value="C1"/>
    <event><string key="concept:name" value="Ricevi richiesta"/>
      <date key="time:timestamp" value="2026-01-05T09:10:00+01:00"/></event>
  </trace>
</log>
"""


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def _tenant() -> dict[str, str]:
    return {"X-DeliR-Tenant-ID": f"elog-{uuid.uuid4().hex[:8]}"}


def _process(client: TestClient, headers: dict[str, str], *, bpmn: str | None = BPMN) -> str:
    client_id = client.post("/v1/workspace/clients", json={"name": "ERP Spa"}, headers=headers).json()["id"]
    project_id = client.post(
        "/v1/workspace/projects", json={"client_id": client_id, "name": "P2P"}, headers=headers
    ).json()["id"]
    process = client.post(
        f"/v1/workspace/projects/{project_id}/processes", json={"name": "Purchase to pay"}, headers=headers
    ).json()
    if bpmn is not None:
        saved = client.put(f"/v1/workspace/bpmn-models/{process['bpmn_model_id']}", json={"xml": bpmn}, headers=headers)
        assert saved.status_code == 200, saved.text
    return process["id"]


def _upload(client, headers, process_id, payload=ERP_CSV.encode(), name="erp.csv", **form):
    return client.post(
        f"/v1/workspace/processes/{process_id}/event-logs",
        files={"file": (name, payload, "text/csv")},
        data=form,
        headers=headers,
    )


def test_upload_recognises_the_separator_and_previews_the_columns(client):
    headers = _tenant()
    process_id = _process(client, headers)

    response = _upload(client, headers, process_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["created"] is True
    assert body["status"] == "uploaded"
    assert body["delimiter"] == ";"
    assert body["format"] == "csv"
    assert body["row_count"] == 9
    assert body["columns"][:3] == ["Ordine", "Riga", "Attivita"]
    assert body["preview"]["sample_rows"][0][:3] == ["PO-1", "1", "Ricevi richiesta"]
    listed = client.get(f"/v1/workspace/processes/{process_id}/event-logs", headers=headers).json()
    assert [log["id"] for log in listed] == [body["id"]]


def test_the_same_file_uploaded_again_finds_its_log(client):
    headers = _tenant()
    process_id = _process(client, headers)
    first = _upload(client, headers, process_id).json()

    again = _upload(client, headers, process_id)

    assert again.status_code == 200
    assert again.json()["id"] == first["id"]
    assert again.json()["created"] is False


def test_a_chosen_separator_is_kept_when_the_file_comes_back(client):
    headers = _tenant()
    process_id = _process(client, headers)
    payload = "caso|attivita|fine\nC1|Ricevi|2026-01-05T09:00:00\n".encode()
    first = _upload(client, headers, process_id, payload, delimiter="|").json()
    client.post(
        f"/v1/workspace/event-logs/{first['id']}/mapping",
        json={"mapping": {"case_id": ["caso"], "activity": ["attivita"], "end": "fine"}},
        headers=headers,
    )

    again = _upload(client, headers, process_id, payload).json()

    assert again["delimiter"] == "|"
    assert again["status"] == "mapped"
    changed = _upload(client, headers, process_id, payload, delimiter=";")
    assert changed.status_code == 415  # una sola colonna con il punto e virgola


def test_a_different_separator_previews_without_changing_the_log(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]

    preview = client.get(f"/v1/workspace/event-logs/{log_id}/preview", params={"delimiter": ","}, headers=headers)

    assert preview.status_code == 422  # con la virgola resta una sola colonna
    assert client.get(f"/v1/workspace/event-logs/{log_id}", headers=headers).json()["delimiter"] == ";"


def test_unsupported_and_unreadable_files_are_refused(client):
    headers = _tenant()
    process_id = _process(client, headers)

    assert _upload(client, headers, process_id, b"%PDF-1.4", name="log.pdf").status_code == 415
    assert _upload(client, headers, process_id, b"", name="vuoto.csv").status_code == 415
    assert _upload(client, headers, process_id, XES, name="log.xes", delimiter=";").status_code == 415


def test_mapping_returns_quality_matches_and_kpis_and_is_saved(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]

    response = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["event_log"]["status"] == "mapped"
    assert body["quality"]["events"] == 5
    assert body["quality"]["rows_excluded"] == 4
    codes = {issue["code"] for issue in body["quality"]["issues"]}
    assert {"missing_case_id", "unreadable_timestamp", "end_before_start", "duplicate_event"} <= codes
    matches = {m["activity"]: m["element_id"] for m in body["activities"]["matches"]}
    assert matches == {"Ricevi richiesta": "T1", "Paga fornitore": "T3", "Approva ordine": None}
    assert body["activities"]["confirmed"] is False
    assert body["activities"]["bpmn_version_id"] is not None
    assert [e["element_id"] for e in body["activities"]["unobserved_elements"]] == ["T2"]
    assert body["summary"]["source"] == "real"
    assert body["summary"]["casesCompleted"] == 2

    stored = client.get(f"/v1/workspace/event-logs/{log_id}/analysis", headers=headers)
    assert stored.status_code == 200
    assert stored.json()["quality"] == body["quality"]


def _model_resources(client, headers, process_id) -> dict[str, str]:
    process = client.get(f"/v1/workspace/processes/{process_id}", headers=headers).json()
    template = client.post(
        f"/v1/workspace/bpmn-models/{process['bpmn_model_id']}/simulation-template", json={}, headers=headers
    ).json()
    return {resource["name"]: resource["id"] for resource in template["resources"]}


def test_log_resources_match_the_model_resources_by_identical_name(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]
    lanes = _model_resources(client, headers, process_id)

    body = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers).json()

    resources = body["resources"]
    assert resources["confirmed"] is False
    assert {m["resource"]: m["model_resource_id"] for m in resources["matches"]} == {
        "anna": lanes["Anna"], "luca": None, "marco": None,
    }
    assert sorted(resources["unmatched_resources"]) == ["luca", "marco"]
    assert [r["name"] for r in resources["unobserved_model_resources"]] == ["Direzione"]
    assert resources["events_without_resource"] == 0


def test_the_consultant_confirms_the_resource_matches(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]
    lanes = _model_resources(client, headers, process_id)
    confirmed = {"anna": lanes["Anna"], "marco": lanes["Direzione"], "luca": None}

    body = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping",
        json={"mapping": MAPPING, "resource_matches": confirmed},
        headers=headers,
    ).json()

    assert body["resources"]["confirmed"] is True
    assert {m["resource"]: m["model_resource_id"] for m in body["resources"]["matches"]} == confirmed
    assert body["resources"]["unobserved_model_resources"] == []
    stored = client.get(f"/v1/workspace/event-logs/{log_id}/analysis", headers=headers).json()
    assert stored["resources"] == body["resources"]

    unknown = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping",
        json={"mapping": MAPPING, "resource_matches": {"anna": "bpmn-lane-inesistente"}},
        headers=headers,
    )
    assert unknown.status_code == 400


def test_the_consultant_confirms_the_activity_matches(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]
    confirmed = {"Ricevi richiesta": "T1", "Approva ordine": "T2", "Paga fornitore": None}

    body = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping",
        json={"mapping": MAPPING, "activity_matches": confirmed},
        headers=headers,
    ).json()

    assert body["activities"]["confirmed"] is True
    assert {m["activity"]: m["element_id"] for m in body["activities"]["matches"]} == confirmed
    assert body["activities"]["unmatched_activities"] == ["Paga fornitore"]

    unknown = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping",
        json={"mapping": MAPPING, "activity_matches": {"Approva ordine": "T99"}},
        headers=headers,
    )
    assert unknown.status_code == 400


def test_mapping_on_missing_columns_and_unmapped_analysis_are_explicit(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]

    assert client.get(f"/v1/workspace/event-logs/{log_id}/analysis", headers=headers).status_code == 409
    wrong = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping",
        json={"mapping": {**MAPPING, "resource": "Operatore"}},
        headers=headers,
    )
    assert wrong.status_code == 422
    assert "Operatore" in wrong.json()["error"]["message"]
    both = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping",
        json={"mapping": MAPPING, "template_id": 1},
        headers=headers,
    )
    assert both.status_code == 422


def test_a_log_without_valid_events_has_no_kpis(client):
    headers = _tenant()
    process_id = _process(client, headers)
    csv = "Ordine;Riga;Attivita;Inizio;Fine;Utente;Importo;Paese\n;1;Ricevi;ieri;oggi;anna;1;IT\n"
    log_id = _upload(client, headers, process_id, csv.encode()).json()["id"]

    body = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers).json()

    assert body["summary"] is None
    assert body["quality"]["events"] == 0


def test_a_process_without_bpmn_leaves_every_activity_unmatched(client):
    headers = _tenant()
    process_id = _process(client, headers, bpmn=None)
    log_id = _upload(client, headers, process_id).json()["id"]

    body = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers).json()

    assert body["activities"]["bpmn_version_id"] is None
    assert len(body["activities"]["unmatched_activities"]) == 3
    assert len(body["resources"]["unmatched_resources"]) == 3
    assert body["summary"] is not None


def test_templates_are_versioned_and_remap_with_one_click(client):
    headers = _tenant()
    process_id = _process(client, headers)
    columns = _upload(client, headers, process_id).json()["columns"]

    first = client.post(
        "/v1/workspace/event-log-templates",
        json={"name": "Export SAP", "mapping": {**MAPPING, "resource": None}, "columns": columns},
        headers=headers,
    )
    assert first.status_code == 201, first.text
    key = first.json()["template_key"]
    second = client.post(
        "/v1/workspace/event-log-templates",
        json={"name": "Export SAP", "mapping": MAPPING, "columns": columns, "template_key": key},
        headers=headers,
    ).json()
    assert second["version"] == 2

    latest = client.get("/v1/workspace/event-log-templates", headers=headers).json()
    assert [(t["template_key"], t["version"]) for t in latest] == [(key, 2)]
    versions = client.get(f"/v1/workspace/event-log-templates/{key}/versions", headers=headers).json()
    assert [v["version"] for v in versions] == [2, 1]

    other_file = ERP_CSV.replace("PO-4", "PO-5").encode()
    log_id = _upload(client, headers, process_id, other_file, name="erp-ottobre.csv").json()["id"]
    body = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping", json={"template_id": first.json()["id"]}, headers=headers
    ).json()
    assert body["event_log"]["template"] == {"id": first.json()["id"], "template_key": key, "version": 1, "name": "Export SAP"}
    assert body["event_log"]["mapping"]["resource"] is None
    assert body["quality"]["resources"] == 0


def test_a_template_must_use_its_own_columns(client):
    headers = _tenant()
    response = client.post(
        "/v1/workspace/event-log-templates",
        json={"name": "Rotto", "mapping": MAPPING, "columns": ["Ordine"]},
        headers=headers,
    )
    assert response.status_code == 422
    unknown_key = client.post(
        "/v1/workspace/event-log-templates",
        json={"name": "X", "mapping": MAPPING, "columns": list(MAPPING_COLUMNS), "template_key": "tmpl_nessuno"},
        headers=headers,
    )
    assert unknown_key.status_code == 404


MAPPING_COLUMNS = ("Ordine", "Riga", "Attivita", "Inizio", "Fine", "Utente", "Importo", "Paese")


def test_another_tenant_sees_nothing(client):
    owner = _tenant()
    stranger = _tenant()
    process_id = _process(client, owner)
    log_id = _upload(client, owner, process_id).json()["id"]
    template = client.post(
        "/v1/workspace/event-log-templates",
        json={"name": "SAP", "mapping": MAPPING, "columns": list(MAPPING_COLUMNS)},
        headers=owner,
    ).json()

    assert _upload(client, stranger, process_id).status_code == 404
    assert client.get(f"/v1/workspace/processes/{process_id}/event-logs", headers=stranger).status_code == 404
    assert client.get(f"/v1/workspace/event-logs/{log_id}", headers=stranger).status_code == 404
    assert client.get(f"/v1/workspace/event-logs/{log_id}/preview", headers=stranger).status_code == 404
    assert client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=stranger
    ).status_code == 404
    assert client.delete(f"/v1/workspace/event-logs/{log_id}", headers=stranger).status_code == 404
    assert client.get("/v1/workspace/event-log-templates", headers=stranger).json() == []
    assert client.get(
        f"/v1/workspace/event-log-templates/{template['template_key']}/versions", headers=stranger
    ).status_code == 404
    # Il template di un altro tenant non si applica nemmeno al proprio log.
    own_process = _process(client, stranger)
    own_log = _upload(client, stranger, own_process).json()["id"]
    assert client.post(
        f"/v1/workspace/event-logs/{own_log}/mapping", json={"template_id": template["id"]}, headers=stranger
    ).status_code == 404


def test_deleting_the_log_or_its_process_removes_it(client):
    headers = _tenant()
    process_id = _process(client, headers)
    first = _upload(client, headers, process_id).json()["id"]
    client.post(f"/v1/workspace/event-logs/{first}/mapping", json={"mapping": MAPPING}, headers=headers)

    assert client.delete(f"/v1/workspace/event-logs/{first}", headers=headers).status_code == 204
    assert client.get(f"/v1/workspace/event-logs/{first}", headers=headers).status_code == 404

    second = _upload(client, headers, process_id).json()["id"]
    deleted = client.delete(f"/v1/workspace/processes/{process_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert client.get(f"/v1/workspace/event-logs/{second}", headers=headers).status_code == 404


def test_conformance_replays_the_cases_on_the_process_model(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]

    before = client.get(f"/v1/workspace/event-logs/{log_id}/conformance", headers=headers)
    assert before.status_code == 409
    assert before.json()["error"]["code"] == "not_mapped"

    matches = {"Ricevi richiesta": "T1", "Approva ordine": "T2", "Paga fornitore": "T3"}
    mapped = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping",
        json={"mapping": MAPPING, "activity_matches": matches},
        headers=headers,
    )
    assert mapped.status_code == 200, mapped.text

    response = client.get(f"/v1/workspace/event-logs/{log_id}/conformance", headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    # PO-1 passa dall'approvazione; PO-2 paga il fornitore senza.
    assert body["cases"] == 2
    assert body["fitting_cases"] == 1
    assert 0 < body["fitness"] < 1
    # Il disegno e' una strada sola e nessuno salta l'inizio: niente di permesso resta inutilizzato.
    assert body["precision"] == {"value": 1.0, "allowed": 5, "unused": 0, "unused_paths": []}
    deviations = {d["element_id"]: d for d in body["deviations"]}
    assert deviations["T3"]["executed_out_of_order"] == 1
    assert deviations["T2"]["left_waiting"] == 1
    assert deviations["T2"]["name"] == "Approvazione ordine"
    assert deviations["T2"]["cases_affected"] == 1
    assert body["bpmn_version_id"] == body["mapping_bpmn_version_id"]
    assert body["warnings"] == []
    # Due casi non bastano per dire una durata tipica.
    assert body["step_impacts"] == []

    # Caso per caso: a PO-2 manca l'approvazione, una correzione sola.
    url = f"/v1/workspace/event-logs/{log_id}/conformance/cases"
    listed = client.get(url, headers=headers).json()
    assert (listed["total"], listed["exact"], listed["excluded_cases"]) == (2, True, 0)
    assert listed["cases"] == [
        {"case_id": "PO-2 · 1", "corrections": 1, "unusual": None, "rarity": None},
        {"case_id": "PO-1 · 1", "corrections": 0, "unusual": None, "rarity": None},
    ]
    assert client.get(url, params={"offset": 1}, headers=headers).json()["cases"] == listed["cases"][1:]
    assert client.get(url, headers=_tenant()).status_code == 404


def test_the_corrections_are_counted_once_until_something_changes(client, monkeypatch):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]
    counted = []
    count = questions.count_corrections

    def counting(prepared, **choices):
        counted.append(choices["matches"])
        return count(prepared, **choices)

    monkeypatch.setattr(questions, "count_corrections", counting)
    url = f"/v1/workspace/event-logs/{log_id}"

    def pages(matches):
        mapped = client.post(f"{url}/mapping", json={"mapping": MAPPING, "activity_matches": matches}, headers=headers)
        assert mapped.status_code == 200, mapped.text
        found = [client.get(f"{url}/conformance/cases", params={"offset": n, "limit": 1}, headers=headers) for n in (0, 1)]
        return [page.json()["cases"][0]["corrections"] for page in found]

    assert pages({"Ricevi richiesta": "T1", "Approva ordine": "T2", "Paga fornitore": "T3"}) == [1, 0]
    assert len(counted) == 1

    # Con un altro abbinamento il conto si rifa': senza T3, a ogni caso manca un passo del disegno.
    assert pages({"Ricevi richiesta": "T1", "Approva ordine": "T2", "Paga fornitore": None}) != [1, 0]
    assert len(counted) == 2


def test_conformance_of_another_tenant_log_is_not_found(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]

    response = client.get(f"/v1/workspace/event-logs/{log_id}/conformance", headers=_tenant())

    assert response.status_code == 404


def test_timings_by_population_and_segment(client):
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers)).json()["id"]
    url = f"/v1/workspace/event-logs/{log_id}/timings"
    assert client.get(url, headers=headers).status_code == 409
    client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers)

    params = {"first": "Ricevi richiesta", "then": "Paga fornitore"}
    body = client.get(url, params={**params, "population": "concluded"}, headers=headers).json()
    assert sum(body["populations"].values()) == body["cases"]
    assert body["pairs"][0]["spread"]["typical"] > 0
    assert client.get(url, params={"first": "Ricevi richiesta"}, headers=headers).status_code == 422
    assert client.get(url, params={"cancelled_by": "Inventato"}, headers=headers).status_code == 422
    assert client.get(url, params={"population": "altro"}, headers=headers).status_code == 422
    assert client.get(url, headers=_tenant()).status_code == 404


def test_diagnostics_of_a_mapped_log(client):
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers)).json()["id"]
    url = f"/v1/workspace/event-logs/{log_id}/diagnostics"
    client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers)
    body = client.get(url, headers=headers).json()
    assert body["cases"] >= body["concluded"] > 0
    assert client.get(url, params={"shared_by": "Inventata"}, headers=headers).status_code == 422
    assert client.get(url, headers=_tenant()).status_code == 404


def test_comparison_reads_the_mapped_log_and_explains_bad_choices(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]
    url = f"/v1/workspace/event-logs/{log_id}/comparison"

    assert client.get(url, headers=headers).status_code == 409
    client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers)

    body = client.get(url, params={"first": "Ricevi richiesta", "then": "Paga fornitore"}, headers=headers).json()
    assert body["cases"] >= body["concluded"] > 0
    assert body["transition"]["spread"]["typical"] > 0
    assert client.get(url, params={"step": "Inventato"}, headers=headers).status_code == 422
    assert client.get(url, headers=_tenant()).status_code == 404


def test_a_colleague_s_mapping_is_not_overwritten_in_silence(client):
    headers = _tenant()
    log = _upload(client, headers, _process(client, headers)).json()
    url = f"/v1/workspace/event-logs/{log['id']}"

    def save(seen: str | None, **changes):
        return client.post(f"{url}/mapping", headers=headers, json={"mapping": {**MAPPING, **changes}, "seen_mapped_at": seen})

    # Due consulenti aprono lo stesso log non ancora mappato: vince il primo che salva.
    first = save(None)
    assert first.status_code == 200, first.text
    second = save(None, resource=None)
    assert second.status_code == 409
    assert "collega" in second.json()["error"]["message"]
    kept = client.get(url, headers=headers).json()
    assert kept["mapping"]["resource"] == MAPPING["resource"]

    # Ricaricato il log, la modifica passa.
    assert save(kept["mapped_at"], resource=None).status_code == 200
    assert client.get(url, headers=headers).json()["mapping"]["resource"] is None


def test_of_many_consultants_saving_together_exactly_one_wins(client):
    headers = _tenant()
    log = _upload(client, headers, _process(client, headers)).json()

    def save(number: int) -> int:
        body = {"mapping": {**MAPPING, "joiner": f"-{number}-"}, "seen_mapped_at": None}
        return client.post(f"/v1/workspace/event-logs/{log['id']}/mapping", headers=headers, json=body).status_code

    with ThreadPoolExecutor(max_workers=6) as consultants:
        answers = list(consultants.map(save, range(6)))

    assert sorted(answers) == [200, 409, 409, 409, 409, 409]
    saved = client.get(f"/v1/workspace/event-logs/{log['id']}", headers=headers).json()
    assert saved["mapping"]["joiner"] == f"-{answers.index(200)}-"


OBJECTS = {"objects": [{"column": "Utente", "name": "Persona"}, {"column": "Paese", "name": "Paese"}]}


def _objects(client, headers, log_id: str) -> list[dict]:
    answer = client.get(f"/v1/workspace/event-logs/{log_id}/analysis", headers=headers)
    assert answer.status_code == 200, answer.text
    return answer.json()["objects"]


def test_the_objects_of_a_log_stay_after_a_restart_and_follow_the_mapping(client):
    headers = _tenant()
    process = _process(client, headers)
    log_id = _upload(client, headers, process).json()["id"]
    url = f"/v1/workspace/event-logs/{log_id}/mapping"
    applied = client.post(url, headers=headers, json={"mapping": {**MAPPING, **OBJECTS}})
    assert applied.status_code == 200, applied.text
    saved = applied.json()["objects"]
    assert [(one["name"], one["is_case"]) for one in saved] == [("Ordine · Riga", True), ("Persona", False), ("Paese", False)]
    assert saved[0]["events"] == applied.json()["quality"]["events"]

    # Un processo nuovo, senza niente in memoria: legge le stesse cose dal database.
    fresh = subprocess.run(
        [sys.executable, "-c", (
            "import json, sys; from backend.eventlog import storage; from backend.security import acting_as\n"
            "with acting_as(sys.argv[1]): print(storage.get_analysis(sys.argv[2]).model_dump_json(include={'objects'}))"
        ), headers["X-DeliR-Tenant-ID"], log_id],
        capture_output=True, text=True, check=True,
    )
    assert json.loads(fresh.stdout.splitlines()[-1])["objects"] == saved == _objects(client, headers, log_id)

    # Tolti dal mapping, non restano quelli di prima; con un altro separatore il log torna da mappare.
    assert client.post(url, headers=headers, json={"mapping": MAPPING}).json()["objects"] == []
    assert _objects(client, headers, log_id) == []


def test_a_different_separator_forgets_the_objects_read_with_the_old_one(client):
    headers = _tenant()
    process = _process(client, headers)
    payload = b"caso|passo;fine|sede;x\nC1|A;2026-01-05T09:00:00|Roma;x\n"
    log_id = _upload(client, headers, process, payload, delimiter="|").json()["id"]
    mapped = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", headers=headers, json={"mapping": {
        "case_id": ["caso"], "activity": ["caso"], "end": "passo;fine", "timestamps": {"pattern": "A;%Y-%m-%dT%H:%M:%S"},
        "objects": [{"column": "sede;x", "name": "Sede"}],
    }})
    assert [one["objects"] for one in mapped.json()["objects"]] == [1, 1]

    assert _upload(client, headers, process, payload, delimiter=";").json()["status"] == "uploaded"
    assert _saved_objects(headers) == 0


def test_the_objects_of_a_log_belong_to_its_company_and_go_with_it(client):
    mine, theirs = _tenant(), _tenant()
    log_id = _upload(client, mine, _process(client, mine)).json()["id"]
    client.post(f"/v1/workspace/event-logs/{log_id}/mapping", headers=mine, json={"mapping": {**MAPPING, **OBJECTS}})

    # Una query senza nessun filtro: è il database a separare le aziende.
    assert (_saved_objects(mine), _saved_objects(theirs)) == (3, 0)
    with acting_as(theirs["X-DeliR-Tenant-ID"]), pytest.raises(ProgrammingError, match="row-level security"):
        with workspace_connection() as session:
            session.execute(text(
                "INSERT INTO workspace_event_log_object_types"
                " (event_log_id, name, tenant_id, position, columns_json, objects, events, left_out, copied, copies, mixed_json)"
                " VALUES (:log, 'Intruso', :tenant, 9, '[]', 0, 0, 0, 0, 0, '{}')"
            ), {"log": log_id, "tenant": mine["X-DeliR-Tenant-ID"]})

    assert client.delete(f"/v1/workspace/event-logs/{log_id}", headers=mine).status_code in {200, 204}
    assert _saved_objects(mine) == 0


def _saved_objects(headers: dict[str, str]) -> int:
    with acting_as(headers["X-DeliR-Tenant-ID"]), workspace_connection() as session:
        return session.execute(text("SELECT count(*) FROM workspace_event_log_object_types")).scalar_one()


def test_object_columns_the_file_does_not_have_are_refused(client):
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers)).json()["id"]
    answer = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", headers=headers, json={
        "mapping": {**MAPPING, "objects": [{"column": "'; DROP TABLE workspace_event_logs; --", "name": "x"}]},
    })
    assert answer.status_code == 422
    assert client.get(f"/v1/workspace/event-logs/{log_id}", headers=headers).json()["status"] == "uploaded"


def test_very_long_headings_do_not_stop_the_objects_from_being_saved(client):
    headers = _tenant()
    heading = " ".join(uuid.uuid4().hex for _ in range(300)) + "\x00"
    payload = f"{heading};passo;fine;sede\nC1;A;2026-01-05T09:00:00;Roma\n".encode()
    log_id = _upload(client, headers, _process(client, headers), payload).json()["id"]
    mapped = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", headers=headers, json={"mapping": {
        "case_id": [heading], "activity": ["passo"], "end": "fine", "objects": [{"column": "sede", "name": "Sede"}],
    }})
    assert mapped.status_code == 200, mapped.text
    assert [one["name"] for one in _objects(client, headers, log_id)] == [heading.rstrip("\x00"), "Sede"]


@pytest.mark.parametrize("name", ["a\x00b", "   "])
def test_object_names_that_cannot_be_read_or_stored_are_refused(client, name):
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers)).json()["id"]
    answer = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", headers=headers, json={
        "mapping": {**MAPPING, "objects": [{"column": "Paese", "name": name}]},
    })
    assert answer.status_code == 422


# --------------------------------------------------------------------------- #
# OCEL 2.0
# --------------------------------------------------------------------------- #

OCEL = (Path(__file__).parents[1] / "fixtures" / "ocel" / "running-example.json").read_bytes()
OCEL_MAPPING = {"case_id": ["Purchase Order"], "activity": ["ocel:activity"], "timestamp": "ocel:timestamp"}


def test_an_object_log_goes_from_the_file_to_the_database_and_back_out(client):
    headers = _tenant()
    process_id = _process(client, headers)
    uploaded = _upload(client, headers, process_id, OCEL, "acquisti.json")
    assert uploaded.status_code == 201, uploaded.text
    log = uploaded.json()
    assert (log["format"], log["row_count"], log["delimiter"]) == ("ocel-json", 13, None)

    mapped = client.post(f"/v1/workspace/event-logs/{log['id']}/mapping", json={"mapping": OCEL_MAPPING}, headers=headers)
    assert mapped.status_code == 200, mapped.text
    assert (mapped.json()["quality"]["events"], mapped.json()["quality"]["cases"]) == (5, 2)
    saved = client.get(f"/v1/workspace/event-logs/{log['id']}/analysis", headers=headers).json()
    assert saved == mapped.json()
    assert [(one["name"], one["objects"]) for one in saved["objects"]] == [
        ("Purchase Order", 2), ("Invoice", 3), ("Payment", 3), ("Purchase Requisition", 1),
    ]

    for format in ("json", "xml", "sqlite"):
        out = client.get(f"/v1/workspace/event-logs/{log['id']}/ocel", params={"format": format}, headers=headers)
        assert out.status_code == 200, out.text
        assert out.headers["content-disposition"] == f"attachment; filename*=UTF-8''acquisti.{format}"
        assert read_ocel(f"a.{format}", out.content) == read_ocel("a.json", OCEL)
    # Un altro cliente non vede il log, neanche per scaricarlo.
    assert client.get(f"/v1/workspace/event-logs/{log['id']}/ocel", headers=_tenant()).status_code == 404


def test_a_process_drawn_from_an_object_log_has_its_own_object_log(client):
    headers = _tenant()
    log = _upload(client, headers, _process(client, headers), OCEL, "acquisti.json").json()
    address = f"/v1/workspace/event-logs/{log['id']}"
    assert client.post(f"{address}/mapping", json={"mapping": OCEL_MAPPING}, headers=headers).status_code == 200
    drawn = client.post(f"{address}/processes", json={"name": "Ordini"}, headers=headers)
    assert drawn.status_code == 201, drawn.text
    part = drawn.json()["event_log"]
    assert (part["format"], part["name"], part["row_count"], part["status"]) == ("ocel-json", "acquisti.json", 5, "mapped")
    assert part["columns"] == log["columns"]


def test_a_table_leaves_as_an_object_log_only_after_its_columns_are_chosen(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log = _upload(client, headers, process_id).json()
    address = f"/v1/workspace/event-logs/{log['id']}"
    assert client.get(f"{address}/ocel", headers=headers).status_code == 409
    assert client.post(f"{address}/mapping", json={"mapping": MAPPING}, headers=headers).status_code == 200
    out = client.get(f"{address}/ocel", headers=headers)
    assert out.status_code == 200
    assert list(read_ocel("a.json", out.content).object_types) == ["Ordine · Riga"]


@pytest.mark.parametrize(("name", "payload"), [
    ("a.xml", b"<html/>"), ("a.sqlite", b"SQLite format 3\x00 rotto"), ("a.json", b'{"clienti": [1]}'),
])
def test_a_file_that_is_not_an_object_log_is_refused_with_the_reason(client, name, payload):
    headers = _tenant()
    refused = _upload(client, headers, _process(client, headers), payload, name)
    assert refused.status_code == 415
    assert "OCEL" in refused.text or "SQLite" in refused.text


def test_an_object_log_has_no_separator_and_its_case_is_an_object(client):
    headers = _tenant()
    log = _upload(client, headers, _process(client, headers), OCEL, "acquisti.json").json()
    address = f"/v1/workspace/event-logs/{log['id']}"
    assert client.get(f"{address}/preview", params={"delimiter": ";"}, headers=headers).status_code == 422
    wrong = client.post(f"{address}/mapping", json={"mapping": {**OCEL_MAPPING, "case_id": ["po_creator"]}}, headers=headers)
    assert wrong.status_code == 422
    assert "tipo di oggetto" in wrong.text
