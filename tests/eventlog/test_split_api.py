"""Un log diviso per una colonna: ogni gruppo diventa un processo con il suo disegno e le sue righe."""

from __future__ import annotations

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.eventlog import drawn_processes, storage
from backend.schemas.eventlog import EventLogOrigin
from backend.services import thread_lock
from backend.settings import settings
from backend.workspace_database import tenant_id
from tests.eventlog.test_eventlog_api import _process, _tenant, _upload

HEADER = ["Ordine", "Passo", "Quando", "Tipo", "Nota"]
MAPPING = {
    "case_id": ["Ordine"], "activity": ["Passo"], "end": "Quando", "timestamps": {"pattern": "%Y-%m-%d %H:%M"},
}


def _csv() -> bytes:
    """80 ordini di merci, 40 di servizi, uno senza tipo e uno con due tipi."""
    rows: list[list[str]] = []

    def order(number: str, steps: list[str], kind: list[str]) -> None:
        for index, step in enumerate(steps):
            rows.append([number, step, f"2026-03-02 {8 + index:02d}:00", kind[index % len(kind)], 'dice "sì, va bene"'])

    for n in range(80):
        order(f"M{n}", ["Ordina", "Ricevi merce", "Paga"], ["Merci"])
    for n in range(40):
        order(f"S{n}", ["Ordina", "Approva", "Paga"] if n % 2 else ["Ordina", "Paga"], ["Servizi"])
    order("X1", ["Ordina", "Paga"], [""])
    order("X2", ["Ordina", "Paga"], ["Merci", "Servizi"])
    # Una riga che il mapping scarta: l'ordine c'e', la data no.
    rows.append(["M0", "Paga", "ieri", "Merci", ""])
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerows([HEADER, *rows])
    return out.getvalue().encode()


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def _mapped(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id, _csv(), name="acquisti.csv").json()["id"]
    mapped = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers)
    assert mapped.status_code == 200, mapped.text
    return process_id, log_id


def _groups(client, headers, log_id, **params):
    return client.get(f"/v1/workspace/event-logs/{log_id}/groups", params=params, headers=headers)


def _create(client, headers, log_id, **body):
    return client.post(f"/v1/workspace/event-logs/{log_id}/processes", json=body, headers=headers)


def test_the_groups_of_a_column_add_up_to_the_whole_log(client):
    headers = _tenant()
    _, log_id = _mapped(client, headers)

    whole = _groups(client, headers, log_id).json()
    assert {"name": "Tipo", "groups": 2} in whole["columns"]
    assert [(group["value"], group["cases"]) for group in whole["groups"]] == [(None, 122)]

    body = _groups(client, headers, log_id, column="Tipo").json()
    assert [(group["value"], group["cases"]) for group in body["groups"]] == [("Merci", 80), ("Servizi", 40)]
    assert body["ungrouped_cases"] == 2 and body["other_groups"] == 0
    assert body["groups"][0]["steps"] == ["Ordina", "Paga", "Ricevi merce"]
    assert body["groups"][1]["steps"] == ["Ordina", "Paga", "Approva"]


def test_a_group_becomes_a_process_of_its_own(client):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    before = client.get(f"/v1/workspace/processes/{process_id}/event-logs", headers=headers).json()

    made = _create(client, headers, log_id, name="Acquisti di servizi", column="Tipo", value="Servizi")
    assert made.status_code == 201, made.text
    new_id, new_log = made.json()["process"]["id"], made.json()["event_log"]
    assert new_log["process_id"] == new_id and new_log["status"] == "mapped"
    assert new_log["origin"] == {"event_log_id": log_id, "column": "Tipo", "value": "Servizi"}

    # Ogni passo del disegno e' gia' abbinato e il disegno sa rifare tutti i casi del gruppo.
    conformance = client.get(f"/v1/workspace/event-logs/{new_log['id']}/conformance", headers=headers)
    assert conformance.status_code == 200, conformance.text
    assert conformance.json()["fitness"] == 1.0
    # Il log di partenza non e' toccato, e ora sa quale processo ne e' nato.
    assert client.get(f"/v1/workspace/processes/{process_id}/event-logs", headers=headers).json() == before
    groups = _groups(client, headers, log_id, column="Tipo").json()["groups"]
    assert [group["processes"] for group in groups] == [[], [{"id": new_id, "name": "Acquisti di servizi"}]]


def test_the_same_group_asked_twice_is_one_process(client):
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    first, again = (_create(client, headers, log_id, name="Merci", column="Tipo", value="Merci").json() for _ in range(2))
    assert again["process"] == first["process"] and again["event_log"]["id"] == first["event_log"]["id"]
    # Un altro gruppo resta un processo suo.
    assert _create(client, headers, log_id, name="Servizi", column="Tipo", value="Servizi").json()["process"]["id"] != first["process"]["id"]
    groups = _groups(client, headers, log_id, column="Tipo").json()["groups"]
    assert [len(group["processes"]) for group in groups] == [1, 1]


def test_the_same_group_asked_by_many_at_once_is_one_process(client):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    project = client.get(f"/v1/workspace/processes/{process_id}", headers=headers).json()["project_id"]
    ready = Barrier(4)

    def ask(_: int):
        ready.wait()
        return _create(client, headers, log_id, name="Merci", column="Tipo", value="Merci")

    with ThreadPoolExecutor(4) as people:
        answers = list(people.map(ask, range(4)))
    assert {answer.status_code for answer in answers} == {201}, [answer.text for answer in answers]
    assert len({answer.json()["process"]["id"] for answer in answers}) == 1
    assert len(client.get(f"/v1/workspace/projects/{project}/processes", headers=headers).json()) == 2


def test_the_turn_holds_between_servers():
    """Un altro server tiene il turno di Postgres: chi arriva aspetta, non crea."""
    origin = EventLogOrigin(event_log_id="elog_turno", column="Tipo", value="Merci")
    key = f"delir-agent-thread:event-log-process:{tenant_id()}:{origin.model_dump_json()}"
    with thread_lock._engine().connect() as elsewhere:
        elsewhere.execute(text("SELECT pg_advisory_lock(hashtextextended(:key, 0))"), {"key": key})
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(drawn_processes, "TURN_SECONDS", 0.3)
            with pytest.raises(storage.JobRunning), drawn_processes._one_at_a_time(origin):
                raise AssertionError("il turno e' di un altro")
    with drawn_processes._one_at_a_time(origin):
        pass


def _two_columns() -> bytes:
    rows = [
        [f"{kind}{site}{n}", step, f"2026-03-02 {8 + index:02d}:00", kind, site]
        for kind, site, cases in (("Merci", "Roma", 30), ("Merci", "Bari", 20), ("Servizi", "Roma", 15), ("Servizi", "", 2))
        for n in range(cases) for index, step in enumerate(("Ordina", "Ricevi" if kind == "Merci" else "Approva", "Paga"))
    ]
    out = io.StringIO()
    csv.writer(out).writerows([["Ordine", "Passo", "Quando", "Tipo", "Sede"], *rows])
    return out.getvalue().encode()


def test_two_columns_together_make_the_groups_and_their_processes(client):
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id, _two_columns(), name="acquisti.csv").json()["id"]
    assert client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers).status_code == 200

    body = _groups(client, headers, log_id, column="Tipo", also=["Sede"]).json()
    assert body["column"] == "Tipo · Sede" and body["ungrouped_cases"] == 2
    assert [(group["value"], group["cases"]) for group in body["groups"]] == [("Merci · Roma", 30), ("Merci · Bari", 20), ("Servizi · Roma", 15)]

    made = _create(client, headers, log_id, name="Merci Bari", column="Tipo", also=["Sede"], value="Merci · Bari")
    assert made.status_code == 201, made.text
    assert made.json()["event_log"]["row_count"] == 60
    assert made.json()["event_log"]["origin"] == {"event_log_id": log_id, "column": "Tipo · Sede", "value": "Merci · Bari"}
    groups = _groups(client, headers, log_id, column="Tipo", also=["Sede"]).json()["groups"]
    assert [len(group["processes"]) for group in groups] == [0, 1, 0]

    assert _groups(client, headers, log_id, column="Tipo", also=["Altro"]).status_code == 422
    assert _groups(client, headers, log_id, column="Tipo", also=["Sede"] * 3).status_code == 422
    assert _create(client, headers, log_id, name="X", also=["Sede"]).status_code == 422


def test_the_file_of_a_group_keeps_every_original_row(client):
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    made = _create(client, headers, log_id, name="Merci", column="Tipo", value="Merci").json()["event_log"]
    # 80 ordini da 3 righe, piu' quella con la data illeggibile: la qualita' del dato resta visibile.
    assert made["row_count"] == 241 and made["columns"] == HEADER
    quality = client.get(f"/v1/workspace/event-logs/{made['id']}/analysis", headers=headers).json()["quality"]
    assert quality["cases"] == 80 and quality["events"] == 240


def test_choices_that_do_not_exist_leave_nothing_behind(client, monkeypatch):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    project_id = client.get("/v1/workspace/projects", headers=headers).json()[0]["id"]
    processes = f"/v1/workspace/projects/{project_id}/processes"
    before = client.get(processes, headers=headers).json()

    assert _groups(client, headers, log_id, column="Nota che non c'è").status_code == 422
    assert _create(client, headers, log_id, name="X", column="Tipo", value="Altro").status_code == 422
    assert _create(client, headers, log_id, name="X", column="Tipo").status_code == 422

    # Se qualcosa va storto a meta', il processo gia' creato sparisce.
    monkeypatch.setattr(drawn_processes.storage, "store_event_log", lambda _upload: None)
    assert _create(client, headers, log_id, name="X").status_code == 404
    assert client.get(processes, headers=headers).json() == before


def test_a_full_account_gets_told_and_no_half_process(client, monkeypatch):
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    project_id = client.get("/v1/workspace/projects", headers=headers).json()[0]["id"]
    processes = f"/v1/workspace/projects/{project_id}/processes"
    before = client.get(processes, headers=headers).json()

    monkeypatch.setattr(settings, "account_storage_max_bytes", len(_csv()) + 10)
    refused = _create(client, headers, log_id, name="Merci", column="Tipo", value="Merci")
    assert refused.status_code == 413 and "spazio" in refused.text
    assert client.get(processes, headers=headers).json() == before


def test_another_tenant_sees_and_creates_nothing(client):
    _, log_id = _mapped(client, _tenant())
    other = _tenant()
    assert _groups(client, other, log_id).status_code == 404
    assert _create(client, other, log_id, name="X").status_code == 404
