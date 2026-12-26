"""I tempi a oggetti dall'API: con le conclusioni e l'orario salvati sul processo, e chiusi agli altri tenant."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from tests.eventlog.test_eventlog_api import _process, _tenant, _upload

#: Due ordini, ognuno con una fattura per riga; la fattura del secondo arriva dopo.
CSV = """ordine,attivita,inizio,fine,persona,fattura
O1,Ordina,2026-01-05T08:00:00Z,2026-01-05T09:00:00Z,Anna,
O1,Registra,2026-01-05T10:00:00Z,2026-01-05T11:00:00Z,Bruno,F1
O1,Paga,2026-01-05T12:00:00Z,2026-01-05T13:00:00Z,Anna,F1
O2,Ordina,2026-01-06T08:00:00Z,2026-01-06T09:00:00Z,Anna,
O2,Registra,2026-01-07T10:00:00Z,2026-01-07T11:00:00Z,Bruno,F2
O2,Paga,2026-01-07T19:00:00Z,2026-01-07T20:00:00Z,Anna,F2
"""
MAPPING = {
    "case_id": ["ordine"], "activity": ["attivita"], "start": "inizio", "end": "fine", "resource": "persona",
    "objects": [{"column": "fattura", "name": "fattura"}], "timestamps": {"timezone": "UTC"},
}
OFFICE = {"days": [0, 1, 2, 3, 4], "opens": 540, "closes": 1020}


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def _mapped(client, headers) -> tuple[str, str]:
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id, CSV.encode(), name="ordini.csv").json()["id"]
    mapped = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers)
    assert mapped.status_code == 200, mapped.text
    return process_id, log_id


def _save(client, headers, process_id, **changes):
    return client.put(f"/v1/workspace/processes/{process_id}/compliance-rules", json={"revision": 0, "rules": [], **changes}, headers=headers)


def _read(client, headers, log_id, **params):
    return client.get(f"/v1/workspace/event-logs/{log_id}/performance", params=params, headers=headers)


def test_the_times_of_every_object(client):
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    body = _read(client, headers, log_id).json()
    order, invoice = body["types"]
    assert (order["name"], order["is_case"], order["concluded"], invoice["name"], invoice["objects"]) == ("ordine", True, 2, "fattura", 2)
    assert order["duration"]["average"] == pytest.approx((5 + 36) / 2 * 3600) and order["duration_basis"] == "measured"
    assert invoice["processing"]["typical"] == 2 * 3600 and invoice["waiting_basis"] == "derived"
    assert body["work"] == {"events": 6, "repeated": 4, "timed": 6, "seconds": 6 * 3600, "repeated_seconds": 4 * 3600}
    assert [one["name"] for one in body["flow"]] == ["ordine", "fattura"]
    assert body["hours"] is None and all(one["utilization"] is None for one in body["resources"])
    assert [one["name"] for one in _read(client, headers, log_id, types=["fattura"]).json()["types"]] == ["fattura"]


def test_endings_and_working_hours_are_kept_for_the_next_consultant(client):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    assert _save(client, headers, process_id, endings={"fattura": ["Registra"]}, hours=OFFICE).status_code == 200
    body = _read(client, headers, log_id).json()
    assert body["types"][1]["closed_by"] == ["Registra"] and body["types"][0]["closed_by"] == ["Paga"]
    anna = next(one for one in body["resources"] if one["name"] == "Anna")
    # Fra le 8 di lunedi' e le 20 di mercoledi' ci sono 24 ore di lavoro: dentro c'e' solo il pagamento di O1.
    assert body["hours"] == OFFICE and anna["utilization"] == pytest.approx(1 / 24) and anna["outside"] == 3 * 3600

    # Chi salva altro non tocca l'orario; senza giorni si toglie.
    assert _save(client, headers, process_id, revision=1).json()["hours"] == OFFICE
    assert _save(client, headers, process_id, revision=2, hours={**OFFICE, "days": []}).json()["hours"] is None
    assert _read(client, headers, log_id).json()["hours"] is None


def test_the_hours_of_a_person_do_not_depend_on_the_chosen_objects(client):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    assert _save(client, headers, process_id, hours=OFFICE).status_code == 200
    whole, part = _read(client, headers, log_id).json(), _read(client, headers, log_id, types=["fattura"]).json()
    assert part["resources"] == whole["resources"] and part["work"]["events"] == 4


def test_the_limit_of_an_object_is_a_rule_of_the_process(client):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    limit = {"id": "sla", "rule": {"kind": "completed_within", "within_days": 1}}
    assert _save(client, headers, process_id, rules=[limit]).status_code == 200
    [rule] = client.get(f"/v1/workspace/event-logs/{log_id}/compliance", headers=headers).json()["rules"]
    assert (rule["counts"]["violated"], rule["counts"]["respected"], rule["reasons"]) == (1, 1, {"late": 1})
    [late] = client.get(f"/v1/workspace/event-logs/{log_id}/compliance/cases", params={"rule_id": "sla"}, headers=headers).json()["cases"]
    assert late["case_id"] == "O2" and len(late["rows"]) == 2


def test_delays_between_linked_objects(client):
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    asked = {"object_type": "ordine", "first": "Ordina", "linked_type": "fattura", "then": "Registra"}
    path = f"/v1/workspace/event-logs/{log_id}/delays"
    body = client.get(path, params=asked, headers=headers).json()
    assert (body["objects"], body["missing"], body["reversed"], body["pairs"]["cases"]) == (2, 0, 0, 2)
    assert body["slowest"][0] == {"one": "O2", "other": "F2", "seconds": 26 * 3600}
    assert client.get(path, params={**asked, "linked_type": "pacco"}, headers=headers).status_code == 422
    assert client.get(path, params={**asked, "then": "Ordina"}, headers=headers).status_code == 422


@pytest.mark.parametrize("hours", [{**OFFICE, "opens": 1020}, {**OFFICE, "days": [7]}, {**OFFICE, "closes": 1441}])
def test_impossible_working_hours_are_refused(client, hours):
    headers = _tenant()
    process_id = _process(client, headers)
    assert _save(client, headers, process_id, hours=hours).status_code == 422


def test_errors_and_other_tenants(client):
    owner, stranger = _tenant(), _tenant()
    process_id, log_id = _mapped(client, owner)
    asked = {"object_type": "ordine", "first": "Ordina", "linked_type": "fattura", "then": "Registra"}
    assert _read(client, stranger, log_id).status_code == 404
    assert client.get(f"/v1/workspace/event-logs/{log_id}/delays", params=asked, headers=stranger).status_code == 404
    assert _read(client, owner, log_id, types=["pacco"]).status_code == 422
    raw = _upload(client, owner, process_id, CSV.replace("O1", "O9").encode(), name="senza-mapping.csv").json()["id"]
    assert _read(client, owner, raw).status_code == 409


def test_several_consultants_read_while_one_saves(client):
    """Le scelte di uno valgono per tutti; due salvataggi dalla stessa versione non si coprono."""
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)

    def save(name):
        return _save(client, headers, process_id, endings={"fattura": [name]}).status_code

    with ThreadPoolExecutor(8) as pool:
        saves = [pool.submit(save, name) for name in ("Registra", "Paga")]
        reads = [pool.submit(_read, client, headers, log_id) for _ in range(10)]
        assert sorted(one.result() for one in saves) == [200, 409]
        assert {one.result().status_code for one in reads} == {200}
    kept = client.get(f"/v1/workspace/event-logs/{log_id}/compliance", headers=headers).json()
    assert {tuple(_read(client, headers, log_id).json()["types"][1]["closed_by"]) for _ in range(3)} == {tuple(kept["endings"]["fattura"])}
