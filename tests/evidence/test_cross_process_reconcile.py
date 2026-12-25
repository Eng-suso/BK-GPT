"""ONB-6: due uffici in processi diversi dello stesso progetto che si contraddicono.

Il percorso e' quello vero - caricamento, conferma, lettura, estrazione, confronto (modelli finti),
canonical - tranne il grafo Neo4j, che ha i suoi test.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from backend.settings import settings

if not (settings.workspace_database_url and settings.canonical_database_url and settings.canonical_migrator_url):
    pytest.skip("servono WORKSPACE_DATABASE_URL e le DSN canonical", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.app import app  # noqa: E402
from backend.memory import scope as canonical_scope  # noqa: E402
from backend.security import reset_current_tenant_id, set_current_tenant_id  # noqa: E402
from backend.workers import source_worker  # noqa: E402
from backend.workspace_services.evidence import claims as claims_module  # noqa: E402
from backend.workspace_services.evidence import reconcile as reconcile_module  # noqa: E402
from backend.workspace_services.evidence.claims import ClaimExtraction  # noqa: E402
from backend.workspace_services.evidence.reconcile import Reconciliation  # noqa: E402

BUYING = "Sopra i 50.000 EUR gli ordini li approva il CFO."
PAYING = "Il CFO approva gli ordini sopra i 30.000 EUR."


@pytest.fixture()
def tenant() -> str:
    return f"incrocio-{uuid.uuid4().hex[:10]}"


@pytest.fixture()
def http(tenant: str, monkeypatch):
    def extract(**kwargs):
        shown = kwargs["messages"][1].content
        said = [
            {"statement": sentence, "segment": int(line[2:].split("]")[0]), "quote": sentence}
            for line in shown.splitlines() if line.startswith("[S")
            for sentence in (BUYING, PAYING) if sentence in line
        ]
        return ClaimExtraction.model_validate({"claims": said})

    def compare(**_):
        return Reconciliation.model_validate({"pairs": [{
            "new": 1, "existing": 1, "relation": "diverge", "divergence_type": "incompatible",
            "explanation": "Soglie di approvazione diverse.",
        }]})

    monkeypatch.setattr(claims_module, "llm_run", extract)
    monkeypatch.setattr(reconcile_module, "llm_run", compare)
    with TestClient(app, headers={"X-DeliR-Tenant-ID": tenant}) as client:
        yield client


@pytest.fixture()
def client_id(http: TestClient) -> str:
    return http.post("/v1/workspace/clients", json={"name": f"Incrocio {uuid.uuid4().hex[:8]}"}).json()["id"]


def _process(http: TestClient, client_id: str, name: str, project: dict | None = None) -> tuple[dict, dict]:
    project = project or http.post(
        "/v1/workspace/projects", json={"client_id": client_id, "name": f"Progetto {uuid.uuid4().hex[:6]}"}
    ).json()
    return project, http.post(f"/v1/workspace/projects/{project['id']}/processes", json={"name": name}).json()


def _file(http: TestClient, tenant: str, project: dict, process: dict, sentence: str) -> str:
    created = http.post(
        f"/v1/workspace/projects/{project['id']}/sources/upload",
        data={"roles": '["process_evidence"]', "retention": "persistent",
              "scopes": f'[{{"type":"process","id":"{process["id"]}"}}]'},
        files={"file": (f"{uuid.uuid4().hex[:8]}.md", f"# Note {uuid.uuid4().hex[:6]}\n\n{sentence}".encode(), "application/octet-stream")},
    ).json()
    assert http.post(f"/v1/workspace/sources/{created['id']}/verify").status_code == 200
    while source_worker.drain_once(10, only_tenant_id=tenant):
        pass
    return created["id"]


def test_two_offices_in_different_processes_that_disagree_are_compared(http, tenant, client_id):
    project, buying = _process(http, client_id, "Acquisti")
    _, paying = _process(http, client_id, "Pagamenti", project)
    first = _file(http, tenant, project, buying, BUYING)
    second = _file(http, tenant, project, paying, PAYING)

    [seen] = http.get(f"/v1/workspace/sources/{second}/relations").json()
    assert (seen["kind"], seen["claim"]["process_name"]) == ("divergence", "Pagamenti")
    assert (seen["other"]["source_id"], seen["other"]["process_name"]) == (first, "Acquisti")
    # Si vede anche partendo dall'altro ufficio.
    [mirrored] = http.get(f"/v1/workspace/sources/{first}/relations").json()
    assert mirrored["other"]["process_name"] == "Pagamenti"

    # Per l'agente la contraddizione sta sul progetto: la leggono le chat di tutti e due i processi.
    token = set_current_tenant_id(tenant)
    try:
        ids = canonical_scope.resolve(project["id"], buying["id"])
    finally:
        reset_current_tenant_id(token)
    with create_engine(settings.canonical_migrator_url).begin() as conn:
        for key, value in (("consultant", ids.consultant_id), ("client", ids.client_id)):
            conn.execute(text(f"SELECT set_config('app.current_{key}_id', :v, true)"), {"v": value})
        [written] = conn.execute(
            text("SELECT process_id, project_id, affected_process_ids FROM kg_contradiction WHERE client_id = :c"),
            {"c": ids.client_id},
        ).all()
    assert written.process_id is None and str(written.project_id) == str(ids.project_id)
    assert len(written.affected_process_ids) == 2


def test_the_nearest_files_are_compared_first_and_other_projects_never(http, tenant, client_id):
    project, buying = _process(http, client_id, "Acquisti")
    _, paying = _process(http, client_id, "Pagamenti", project)
    elsewhere, selling = _process(http, client_id, "Vendite")
    far = _file(http, tenant, project, paying, PAYING)
    near = _file(http, tenant, project, buying, BUYING)
    _file(http, tenant, elsewhere, selling, PAYING)
    last = _file(http, tenant, project, buying, BUYING)

    token = set_current_tenant_id(tenant)
    try:
        new, existing = wd.reconcile_inputs(last)
    finally:
        reset_current_tenant_id(token)
    assert [claim["process_name"] for claim in new] == ["Acquisti"]
    assert [(claim["source_id"], claim["process_name"]) for claim in existing] == [(near, "Acquisti"), (far, "Pagamenti")]

    stranger = set_current_tenant_id(f"estraneo-{uuid.uuid4().hex[:8]}")
    try:
        assert wd.reconcile_inputs(last) == ([], [])
    finally:
        reset_current_tenant_id(stranger)
