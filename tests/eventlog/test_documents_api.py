"""Consegne, fatture e pagamenti dall'API: dal file caricato ai casi da controllare."""

from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient

from tests.eventlog.test_eventlog_api import _process, _tenant, _upload

MAPPING = {
    "case_id": ["Ordine"], "activity": ["Passo"], "end": "Quando", "timestamps": {"pattern": "%Y-%m-%d"},
}


def _csv() -> bytes:
    rows = []
    for n in range(20):
        rows += [[f"P{n}", "Registra consegna", f"2026-03-{n + 1:02d}", f"F{n}"],
                 [f"P{n}", "Registra fattura", f"2026-03-{n + 2:02d}", f"F{n}"],
                 [f"P{n}", "Paga fattura", f"2026-04-{n + 1:02d}", f"F{n}"]]
    # La stessa fattura pagata due volte; un'altra annullata e rifatta.
    rows += [["P3", "Paga fattura", "2026-04-20", "F3"], ["P4", "Annulla fattura", "2026-03-07", "F4"], ["P4", "Registra fattura", "2026-03-08", "F4b"]]
    out = io.StringIO()
    csv.writer(out).writerows([["Ordine", "Passo", "Quando", "Fattura n."], *rows])
    return out.getvalue().encode()


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def log(client) -> tuple[dict[str, str], str]:
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers), _csv(), name="acquisti.csv").json()["id"]
    mapped = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers)
    assert mapped.status_code == 200, mapped.text
    return headers, f"/v1/workspace/event-logs/{log_id}/documents"


def test_the_documents_are_recognised_and_matched_without_choosing_anything(client, log):
    headers, url = log
    body = client.get(url, headers=headers).json()

    assert [(kind["step"], kind["cancelled_by"], kind["recorded"], kind["cancelled"]) for kind in body["kinds"]] == [
        ("Registra consegna", None, 20, 0), ("Registra fattura", "Annulla fattura", 21, 1), ("Paga fattura", None, 21, 0),
    ]
    assert {item["outcome"]: item["cases"] for item in body["pairs"][0]["outcomes"]} == {"only": 20}
    assert {item["outcome"]: item["cases"] for item in body["pairs"][1]["outcomes"]} == {"only": 19, "more_second": 1}


def test_the_cases_to_check_open_with_the_rows_that_prove_it(client, log):
    headers, url = log
    params = [("step", "Registra fattura"), ("step", "Paga fattura"), ("pair", "0"), ("finding", "more_second")]
    page = client.get(f"{url}/cases", params=params, headers=headers)
    assert page.status_code == 200, page.text
    assert page.json()["total"] == 1
    found = page.json()["cases"][0]
    assert found["case_id"] == "P3" and len(found["rows"]) == 3

    case = client.get(url.replace("/documents", "/case"), params={"case_id": "P3"}, headers=headers).json()
    assert {event["row"] for event in case["events"]} > set(found["rows"])


@pytest.mark.parametrize("params", [
    [("step", "Registra fattura")],
    [("step", "Registra fattura"), ("step", "Non c'è")],
    [("step", "Registra fattura"), ("step", "Paga fattura"), ("cancelled_by", "Annulla fattura")],
    [("reference", "Ordine")],
])
def test_choices_that_do_not_exist_are_explained(client, log, params):
    headers, url = log
    refused = client.get(url, params=params, headers=headers)
    assert refused.status_code == 422, refused.text


def test_the_totals_follow_the_tolerance_and_the_single_count(client):
    headers = _tenant()
    rows = [["Ordine", "Passo", "Quando", "Numero", "Importo"]]
    for n in range(12):
        # La fattura e' scritta due volte, con l'intero importo; il pagamento e' piu' basso di due.
        rows += [[f"P{n}", "Registra fattura", "2026-03-01", f"F{n}", f"{100 + n}"], [f"P{n}", "Registra fattura", "2026-03-02", f"F{n}", f"{100 + n}"],
                 [f"P{n}", "Registra fattura", "2026-03-03", f"G{n}", "50"], [f"P{n}", "Paga fattura", "2026-04-01", f"F{n}", f"{98 + n}"],
                 [f"P{n}", "Paga fattura", "2026-04-02", f"G{n}", "50"]]
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    log_id = _upload(client, headers, _process(client, headers), out.getvalue().encode(), name="importi.csv").json()["id"]
    client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers)

    def balance(**params):
        body = client.get(f"/v1/workspace/event-logs/{log_id}/documents", params={"reference": "Numero", "amount": "Importo", **params}, headers=headers).json()
        assert body["copies"] == 12
        return {name: count for name, count in body["pairs"][0]["balance"].items() if count and name != "cases"}

    assert balance() == {"under": 12}
    assert balance(once=True) == {"under": 12}
    assert balance(once=True, tolerance_value=2) == {"balanced": 12}


def test_a_pair_that_was_not_chosen_is_explained(client, log):
    headers, url = log
    assert client.get(f"{url}/cases", params={"pair": 2, "finding": "only"}, headers=headers).status_code == 422


def test_another_tenant_sees_nothing(client, log):
    _, url = log
    other = _tenant()
    assert client.get(url, headers=other).status_code == 404
    assert client.get(f"{url}/cases", params={"pair": 0, "finding": "only"}, headers=other).status_code == 404
