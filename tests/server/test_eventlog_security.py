"""Le rotte degli event log viste da chi non deve entrarci: senza accesso, da un altro account, con dati ostili.

Le rotte si leggono dall'app, non da un elenco: una rotta nuova entra da sola in queste prove.
"""

from __future__ import annotations

import json
import re

import pytest

from tests.eventlog.test_eventlog_api import MAPPING
from tests.eventlog.test_eventlog_import import ERP_CSV
from tests.eventlog.test_linked_tables import CHOICES, FILES
from tests.server.test_account_isolation import _client_with_project, anna, api, bruno, pytestmark, signing_key  # noqa: F401

PLACES = re.compile(r"{(\w+)}")
WORDS = ("/event-logs", "/event-log-tables", "/compliance-rules", "/event-log-templates", "/financial-impact")


def _routes(app) -> list[tuple[str, str]]:
    found = []
    for route in app.routes:
        path = getattr(route, "path", "")
        if path.startswith("/v1/workspace") and any(word in path for word in WORDS):
            found += [(method, path) for method in sorted(route.methods - {"HEAD", "OPTIONS"})]
    return found


def _log_of(person) -> dict[str, str]:
    _, project = _client_with_project(person, "Rossi")
    process = person.post(f"/v1/workspace/projects/{project['id']}/processes", json={"name": "Acquisti"})
    assert process.status_code == 200, process.text
    process_id = process.json()["id"]
    uploaded = person.post(f"/v1/workspace/processes/{process_id}/event-logs", files={"file": ("erp.csv", ERP_CSV.encode(), "text/csv")})
    assert uploaded.status_code == 201, uploaded.text
    return {"process_id": process_id, "event_log_id": uploaded.json()["id"]}


#: Richieste valide: chi e' fuori deve essere fermato dal permesso, non da un modulo compilato male.
BODIES = {
    "/mapping": {"mapping": MAPPING},
    "/tables": CHOICES,
    "/event-logs/shared": {"event_log_id": "elog_1"},
    "/processes": {"name": "Copia", "detail": "balanced"},
    "/compliance/interpret": {"sentence": "non si paga senza approvazione"},
    "/compliance-rules": {"revision": 0, "rules": []},
    "/financial-impact": {"revision": 0, "items": []},
}
PARAMS = {"rule_id": "r1", "case_id": "1", "pair": 0, "finding": "only", "result_id": 1, "run_ids": 1}


def _ask(client, method: str, path: str, ids: dict[str, str], headers: dict[str, str]):
    url = PLACES.sub(lambda place: ids.get(place[1], "1"), path)
    body = next((body for ending, body in BODIES.items() if path.endswith(ending)), None)
    if method == "POST" and path.endswith("/{process_id}/event-logs"):
        return client.request(method, url, files={"file": ("erp.csv", ERP_CSV.encode(), "text/csv")}, headers=headers)
    if path.endswith("/event-log-tables"):
        return client.request(method, url, files=[("files", one) for one in FILES], data={"choices": json.dumps(CHOICES)}, headers=headers)
    return client.request(method, url, params=PARAMS, json=body, headers=headers)


def test_without_signing_in_no_route_answers(api, anna):  # noqa: F811
    ids = _log_of(anna)
    routes = _routes(api.app)
    assert len(routes) >= 20
    for method, path in routes:
        for headers in ({}, {"Authorization": "Bearer inventato"}, {"X-DeliR-Tenant-ID": anna.tenant}):
            assert _ask(api, method, path, ids, headers).status_code == 401, (method, path, headers)


def test_the_id_of_a_log_opens_nothing_in_another_account(api, anna, bruno):  # noqa: F811
    ids = _log_of(anna)
    assert anna.post(f"/v1/workspace/event-logs/{ids['event_log_id']}/mapping", json={"mapping": MAPPING}).status_code == 200
    before = anna.get(f"/v1/workspace/event-logs/{ids['event_log_id']}").json()
    for method, path in _routes(api.app):
        if "{event_log_id}" not in path and "{process_id}" not in path:
            continue
        # Anche dichiarando l'account di Anna: conta il token.
        headers = bruno.headers(**{"X-DeliR-Tenant-ID": anna.tenant})
        answer = _ask(api, method, path, ids, headers)
        assert answer.status_code in {404, 422}, (method, path, answer.status_code, answer.text[:200])
        # Un id che c'e' e uno inventato ricevono la stessa risposta: non si scopre nemmeno che esiste.
        unknown = _ask(api, method, path, {"event_log_id": "elog_inventato", "process_id": "processo-inventato"}, headers)
        assert (unknown.status_code, unknown.json()["error"]["message"]) == (answer.status_code, answer.json()["error"]["message"]), (method, path)
        assert "erp.csv" not in answer.text
    assert anna.get(f"/v1/workspace/event-logs/{ids['event_log_id']}").json() == before


HOSTILE = (
    "'; DROP TABLE workspace_event_logs; --", "=HYPERLINK(\"http://male.example\")", "<script>alert(1)</script>", "../../etc/passwd",
    "(a+)+$", "x" * 5000, "\u202e", "%s%s%n",
)


@pytest.mark.parametrize("word", HOSTILE)
def test_hostile_choices_are_refused_and_change_nothing(api, anna, word):  # noqa: F811
    ids = _log_of(anna)
    log = f"/v1/workspace/event-logs/{ids['event_log_id']}"
    assert anna.post(f"{log}/mapping", json={"mapping": MAPPING}).status_code == 200
    before = anna.get(log).json()
    mapped = anna.post(f"{log}/mapping", json={"mapping": {"case_id": [word], "activity": [word], "end": word}})
    assert mapped.status_code == 422, mapped.text
    for path, params in (
        ("groups", {"column": word}), ("comparison", {"group_by": word}), ("timings", {"group_by": word}), ("diagnostics", {"shared_by": word}),
        ("documents", {"reference": word}), ("documents", {"amount": word}), ("compliance/cases", {"rule_id": word}), ("case", {"case_id": word}),
    ):
        answer = anna.get(f"{log}/{path}", params=params)
        assert answer.status_code in {404, 422}, (path, answer.status_code)
        assert "Traceback" not in answer.text and "SELECT" not in answer.text
    assert anna.get(log).json() == before


def test_a_log_with_hostile_cells_is_only_text(api, anna):  # noqa: F811
    """Le celle del file restano testo: non diventano formule, marcatura o elementi del disegno."""
    ids = _log_of(anna)
    nasty = '<bpmn:task id="male"/>'
    rows = ["caso,passo,fine"] + [f'{case},"{step}",2026-01-0{day}T08:00:00' for case in range(12) for day, step in ((1, "Apri"), (2, nasty.replace('"', '""')), (3, "=1+1"))]
    uploaded = anna.post(f"/v1/workspace/processes/{ids['process_id']}/event-logs", files={"file": ("../../male.csv", "\n".join(rows).encode(), "text/csv")})
    assert uploaded.status_code == 201, uploaded.text
    assert "/" not in uploaded.json()["name"] and ".." not in uploaded.json()["name"]
    log = f"/v1/workspace/event-logs/{uploaded.json()['id']}"
    mapped = anna.post(f"{log}/mapping", json={"mapping": {"case_id": ["caso"], "activity": ["passo"], "end": "fine"}})
    assert mapped.status_code == 200, mapped.text
    drawn = anna.post(f"{log}/processes", json={"name": "Dai dati", "detail": "balanced"})
    assert drawn.status_code == 201, drawn.text
    new_log = drawn.json()["event_log"]["id"]
    conformance = anna.get(f"/v1/workspace/event-logs/{new_log}/conformance")
    assert conformance.status_code == 200 and conformance.json()["fitness"] == 1.0
