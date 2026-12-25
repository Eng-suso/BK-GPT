"""Tabelle collegate e log usati da piu' processi del progetto, dalle API al database."""

import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from sqlalchemy import delete

from backend.eventlog import limits
from backend.security import reset_current_tenant_id, set_current_tenant_id
from backend.workspace_storage import WorkspaceEventLogPayload, workspace_connection
from tests.eventlog.test_eventlog_api import OCEL, OCEL_MAPPING, _process, _tenant, _upload, client  # noqa: F401
from tests.eventlog.test_linked_tables import CHOICES, FILES

MAPPING = {"case_id": ["Ordine"], "activity": ["ocel:activity"], "timestamp": "ocel:timestamp"}


def _tables(client, headers, process_id, files=FILES, choices=CHOICES, **form):  # noqa: F811
    return client.post(
        f"/v1/workspace/processes/{process_id}/event-log-tables",
        files=[("files", (name, content, "text/csv")) for name, content in files],
        data={"choices": choices if isinstance(choices, str) else json.dumps(choices), **form}, headers=headers,
    )


def _sibling(client, headers, process_id) -> str:  # noqa: F811
    project = client.get(f"/v1/workspace/processes/{process_id}", headers=headers).json()["project_id"]
    return client.post(f"/v1/workspace/projects/{project}/processes", json={"name": "Fatture"}, headers=headers).json()["id"]


def _share(client, headers, process_id, log_id):  # noqa: F811
    return client.post(f"/v1/workspace/processes/{process_id}/event-logs/shared", json={"event_log_id": log_id}, headers=headers)


def test_tables_become_one_object_log_that_stays(client):  # noqa: F811
    headers = _tenant()
    process = _process(client, headers)
    heads = client.post("/v1/workspace/event-log-tables/columns", files=[("files", file) for file in FILES], headers=headers)
    assert [(one["file"], one["columns"]) for one in heads.json()] == [
        ("ordini.csv", ["numero", "cliente", "creato", "importo"]), ("fatture.csv", ["fattura", "ordine", "emessa", "pagata", "chi"])]
    created = _tables(client, headers, process)
    assert created.status_code == 201, created.text
    log = created.json()
    assert (log["name"], log["format"], log["row_count"]) == ("ordini e un'altra tabella.zip", "linked-tables", 6)
    assert log["preview"]["object_types"] == [
        {"name": "Ordine", "objects": 2, "events": 5}, {"name": "Fattura", "objects": 3, "events": 4},
        {"name": "Cliente", "objects": 2, "events": 2}]
    # Anche senza analisi: gli oggetti sono gia' nelle tabelle.
    assert client.get(f"/v1/workspace/event-logs/{log['id']}/ocel", headers=headers).status_code == 200
    analysed = client.post(f"/v1/workspace/event-logs/{log['id']}/mapping", json={"mapping": MAPPING}, headers=headers)
    assert (analysed.json()["quality"]["cases"], analysed.json()["quality"]["events"]) == (2, 5)
    # Lo stesso caricamento ritrova il suo log, anche compresso.
    packed = [(name, gzip.compress(content)) for name, content in FILES]
    again = _tables(client, headers, process, packed, compression="gzip")
    assert (again.status_code, again.json()["id"], again.json()["status"]) == (200, log["id"], "mapped")


def test_the_links_between_tables_are_found_before_and_after_saving(client):  # noqa: F811
    headers = _tenant()
    files = [
        ("ordini.csv", "numero;creato\n" + "".join(f"45{n:05};2026-01-05\n" for n in range(1, 40))),
        ("fatture.csv", "fattura;ordine\n" + "".join(f"F{n:04};45{n // 2 + 1:05}\n" for n in range(1, 40)) + "F0099;4599999\n"),
    ]
    upload = [("files", (name, text.encode(), "text/csv")) for name, text in files]
    found = client.post("/v1/workspace/event-log-tables/relations", files=upload, headers=headers)
    assert found.status_code == 200, found.text
    orders, invoices = found.json()
    assert (orders["key"]["columns"], invoices["key"]["columns"], orders["relations"]) == (["numero"], ["fattura"], [])
    assert invoices["relations"] == [{
        "columns": ["ordine"], "target": 0, "rows": 40, "missing_rows": 1, "examples": ["4599999"], "many": True, "doubt": None}]

    process = _process(client, headers)
    choices = {"tables": [
        {"file": "ordini.csv", "type": "Ordine", "id": "numero", "events": [{"column": "creato", "activity": "Crea"}]},
        {"file": "fatture.csv", "type": "Fattura", "id": "fattura", "links": [{"column": "ordine", "type": "Ordine"}]}]}
    log = _tables(client, headers, process, [(name, text.encode()) for name, text in files], choices).json()
    place = f"/v1/workspace/event-logs/{log['id']}/tables/relations"
    assert client.get(place, headers=headers).json() == found.json()
    assert client.get(place, headers=_tenant()).status_code == 404


def test_several_consultants_link_different_tables_at_the_same_time(client):  # noqa: F811
    """Due aziende, due consulenti ciascuna: ognuno riceve le prove e il log delle sue tabelle, e solo quelli."""
    tenants = [_tenant(), _tenant()]
    places = [(headers, _process(client, headers)) for headers in tenants for _ in range(2)]

    def work(number: int):
        headers, process = places[number]
        orders = "numero;creato\n" + "".join(f"{number + 1}5{n:05};2026-01-05\n" for n in range(1, 40))
        notes = "nota;ordine\n" + "".join(f"N{n:04};{number + 1}5{n:05}\n" for n in range(1, 30 + number)) + f"N9999;{number + 1}599999\n"
        files = [("ordini.csv", orders.encode()), ("note.csv", notes.encode())]
        found = client.post("/v1/workspace/event-log-tables/relations", files=[("files", one) for one in files], headers=headers).json()
        choices = {"tables": [
            {"file": "ordini.csv", "type": "Ordine", "id": "numero", "events": [{"column": "creato", "activity": "Crea"}]},
            {"file": "note.csv", "type": "Nota", "id": "nota", "links": [{"column": "ordine", "type": "Ordine"}]}]}
        return found[1]["relations"][0], _tables(client, headers, process, files, choices).json()["id"]

    with ThreadPoolExecutor(len(places)) as pool:
        answers = list(pool.map(work, range(len(places))))
    for number, ((relation, log), (headers, process)) in enumerate(zip(answers, places, strict=True)):
        assert (relation["rows"], relation["examples"]) == (30 + number, [f"{number + 1}599999"])
        assert [one["id"] for one in client.get(f"/v1/workspace/processes/{process}/event-logs", headers=headers).json()] == [log]
        again = client.get(f"/v1/workspace/event-logs/{log}/tables/relations", headers=headers).json()
        assert again[1]["relations"][0] == relation
        stranger = tenants[1 - number // 2]
        assert client.get(f"/v1/workspace/event-logs/{log}/tables/relations", headers=stranger).status_code == 404


def test_a_large_group_of_tables_is_compared_in_its_own_process(client, monkeypatch):  # noqa: F811
    headers = _tenant()
    upload = [("files", (name, content, "text/csv")) for name, content in FILES]
    here = client.post("/v1/workspace/event-log-tables/relations", files=upload, headers=headers).json()
    monkeypatch.setattr("backend.eventlog.workbench.INLINE_BYTES", 1)
    assert client.post("/v1/workspace/event-log-tables/relations", files=upload, headers=headers).json() == here


@pytest.mark.parametrize(("files", "choices", "status", "message"), [
    (FILES, "non json", 422, "non sono valide"),
    (FILES, {"tables": []}, 422, "non sono valide"),
    (FILES[:1], CHOICES, 422, "non sono quelli"),
    ([("ordini.csv", b"a;b\n1;2"), FILES[1]], CHOICES, 422, "colonne non presenti"),
    ([("ordini.csv", b"\x00\xff\x00binario"), FILES[1]], CHOICES, 422, ""),
    (FILES, {"tables": [{"file": "ordini.csv", "type": "A", "id": "numero"}]}, 422, "data di un evento"),
])
def test_tables_that_do_not_fit_are_refused_with_the_reason(client, files, choices, status, message):  # noqa: F811
    headers = _tenant()
    process = _process(client, headers)
    answer = _tables(client, headers, process, files, choices)
    assert answer.status_code == status, answer.text
    assert message in answer.text
    assert client.get(f"/v1/workspace/processes/{process}/event-logs", headers=headers).json() == []


def test_only_tables_are_joined_and_the_package_is_not_a_file_to_upload(client):  # noqa: F811
    headers = _tenant()
    heads = client.post("/v1/workspace/event-log-tables/columns", files=[("files", ("log.json", OCEL))], headers=headers)
    assert heads.status_code == 415
    assert client.post("/v1/workspace/event-log-tables/columns", data={"choices": ""}, headers=headers).status_code == 422
    assert _upload(client, headers, _process(client, headers), b"PK\x03\x04", "tabelle.zip").status_code == 415


def test_another_company_cannot_add_tables_or_use_a_log(client):  # noqa: F811
    headers, others = _tenant(), _tenant()
    process, theirs = _process(client, headers), _process(client, others)
    log = _upload(client, headers, process, OCEL, "a.json").json()
    assert _tables(client, others, process).status_code == 404
    assert _share(client, others, theirs, log["id"]).status_code == 404
    assert _share(client, others, process, log["id"]).status_code == 404
    assert client.get(f"/v1/workspace/processes/{theirs}/event-logs", headers=others).json() == []


def test_a_log_is_used_by_two_processes_each_with_its_own_view(client):  # noqa: F811
    headers = _tenant()
    orders = _process(client, headers)
    invoices = _sibling(client, headers, orders)
    log = _upload(client, headers, orders, OCEL, "a.json").json()
    client.post(f"/v1/workspace/event-logs/{log['id']}/mapping", json={"mapping": OCEL_MAPPING}, headers=headers)
    shared = _share(client, headers, invoices, log["id"])
    assert (shared.status_code, shared.json()["status"], shared.json()["content_hash"]) == (201, "uploaded", log["content_hash"])
    view = {**OCEL_MAPPING, "case_id": ["Invoice"]}
    seen = client.post(f"/v1/workspace/event-logs/{shared.json()['id']}/mapping", json={"mapping": view}, headers=headers).json()
    kept = client.get(f"/v1/workspace/event-logs/{log['id']}/analysis", headers=headers).json()
    assert (seen["quality"]["cases"], kept["quality"]["cases"]) == (3, 2)
    # Togliere il primo non toglie il file all'altro.
    assert client.delete(f"/v1/workspace/event-logs/{log['id']}", headers=headers).status_code == 204
    assert client.get(f"/v1/workspace/event-logs/{shared.json()['id']}/preview", headers=headers).status_code == 200


def test_a_log_does_not_leave_its_project(client):  # noqa: F811
    headers = _tenant()
    log = _upload(client, headers, _process(client, headers), OCEL, "a.json").json()
    assert _share(client, headers, _process(client, headers), log["id"]).status_code == 404


def test_many_consultants_together_leave_one_log(client):  # noqa: F811
    headers = _tenant()
    orders = _process(client, headers)
    invoices = _sibling(client, headers, orders)
    log = _upload(client, headers, orders, OCEL, "a.json").json()
    with ThreadPoolExecutor(6) as people:
        shared = list(people.map(lambda _: _share(client, headers, invoices, log["id"]), range(6)))
        joined = list(people.map(lambda _: _tables(client, headers, invoices), range(3)))
    assert sorted(one.status_code for one in shared) == [200] * 5 + [201]
    assert {one.status_code for one in joined} <= {200, 201}
    assert len({one.json()["id"] for one in shared}) == len({one.json()["id"] for one in joined}) == 1
    assert len(client.get(f"/v1/workspace/processes/{invoices}/event-logs", headers=headers).json()) == 2


def test_the_links_are_changed_without_sending_the_files_again(client):  # noqa: F811
    headers = _tenant()
    process = _process(client, headers)
    first = _tables(client, headers, process).json()
    path = f"/v1/workspace/event-logs/{first['id']}/tables"
    saved = client.get(path, headers=headers).json()
    assert [one["file"] for one in saved["tables"]] == ["ordini.csv", "fatture.csv"]
    assert client.post(path, json=saved["choices"], headers=headers).json()["id"] == first["id"]
    saved["choices"]["tables"][1]["links"] = []
    changed = client.post(path, json=saved["choices"], headers=headers)
    assert changed.status_code == 201 and changed.json()["id"] != first["id"]
    assert changed.json()["preview"]["object_types"][0] == {"name": "Ordine", "objects": 2, "events": 2}
    assert client.post(path, json={"tables": []}, headers=headers).status_code == 422
    for call in (client.get(path, headers=_tenant()), client.post(path, json=saved["choices"], headers=_tenant())):
        assert call.status_code == 404
    plain = _upload(client, headers, process).json()["id"]
    assert client.get(f"/v1/workspace/event-logs/{plain}/tables", headers=headers).status_code == 422


def test_tables_have_the_room_of_a_log_not_of_a_document(client):  # noqa: F811
    headers = _tenant()
    wide = b"numero,nota\n" + b"1," + b"x" * (28 * 1024 * 1024)
    # Rifiutate per le scelte, non per il peso: il limite e' quello dei log.
    assert _tables(client, headers, _process(client, headers), [("ordini.csv", wide)], "non json").status_code == 422


def test_a_log_deleted_while_it_is_shared_leaves_nothing_behind(client):  # noqa: F811
    headers = _tenant()
    orders = _process(client, headers)
    invoices = _sibling(client, headers, orders)
    log = _upload(client, headers, orders, OCEL, "a.json").json()
    token = set_current_tenant_id(headers["X-DeliR-Tenant-ID"])
    try:
        with workspace_connection() as session:
            session.execute(delete(WorkspaceEventLogPayload).where(WorkspaceEventLogPayload.event_log_id == log["id"]))
    finally:
        reset_current_tenant_id(token)
    assert _share(client, headers, invoices, log["id"]).status_code == 404
    assert client.get(f"/v1/workspace/processes/{invoices}/event-logs", headers=headers).json() == []


def test_a_group_too_heavy_to_reopen_does_not_become_a_process(client, monkeypatch):  # noqa: F811
    headers = _tenant()
    process = _process(client, headers)
    log = _tables(client, headers, process).json()
    client.post(f"/v1/workspace/event-logs/{log['id']}/mapping", json={"mapping": MAPPING}, headers=headers)
    path = f"/v1/workspace/event-logs/{log['id']}/processes"
    monkeypatch.setitem(limits._BY_MACHINE, 16, replace(limits.current(), objects=100))
    refused = client.post(path, json={"name": "Tutti"}, headers=headers)
    assert refused.status_code == 409 and "superano il limite" in refused.text
    monkeypatch.undo()
    assert client.post(path, json={"name": "Tutti"}, headers=headers).status_code == 201
