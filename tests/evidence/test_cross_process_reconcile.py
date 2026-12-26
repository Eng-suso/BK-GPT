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
from backend.security import acting_as, reset_current_tenant_id, set_current_tenant_id  # noqa: E402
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
    _work(tenant)
    return created["id"]


def _contradictions(tenant: str, project: dict, process: dict) -> list:
    return _canonical(tenant, project, process, "SELECT process_id, project_id, affected_process_ids FROM kg_contradiction")


def _canonical(tenant: str, project: dict, process: dict, sql: str) -> list:
    token = set_current_tenant_id(tenant)
    try:
        ids = canonical_scope.resolve(project["id"], process["id"])
    finally:
        reset_current_tenant_id(token)
    with create_engine(settings.canonical_migrator_url).begin() as conn:
        for key, value in (("consultant", ids.consultant_id), ("client", ids.client_id)):
            conn.execute(text(f"SELECT set_config('app.current_{key}_id', :v, true)"), {"v": value})
        return list(conn.execute(text(f"{sql} WHERE client_id = :c"), {"c": ids.client_id}).all())


def _work(tenant: str) -> None:
    while source_worker.drain_once(10, only_tenant_id=tenant):
        pass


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
    [written] = _contradictions(tenant, project, buying)
    assert written.process_id is None and written.project_id is not None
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


@pytest.fixture()
def dispute(http, tenant, client_id) -> dict:
    """Due uffici, due soglie diverse, un confronto fatto."""
    project, buying = _process(http, client_id, "Acquisti")
    _, paying = _process(http, client_id, "Pagamenti", project)
    first, second = _file(http, tenant, project, buying, BUYING), _file(http, tenant, project, paying, PAYING)
    return {"project": project, "process": buying, "first": first, "second": second}


def _seen(http: TestClient, source_id: str) -> dict:
    [relation] = http.get(f"/v1/workspace/sources/{source_id}/relations").json()
    return relation


def _decide(http: TestClient, source_id: str, body: dict | None):
    path = f"/v1/workspace/sources/{source_id}/relations/{_seen(http, source_id)['id']}/decision"
    return http.put(path, json=body) if body is not None else http.delete(path)


def _statements(tenant: str, dispute: dict) -> dict[str, str]:
    rows = _canonical(tenant, dispute["project"], dispute["process"], "SELECT statement, claim_status FROM kg_claim")
    return {row.statement: row.claim_status for row in rows}


def test_the_consultant_says_which_version_holds_and_can_change_it(http, tenant, dispute):
    """ONB-7: la scelta si vede dai due file, e chi legge le affermazioni la rispetta."""
    first, second = dispute["first"], dispute["second"]
    assert _seen(http, second)["decision"] is None

    assert _decide(http, second, {"holds": "other", "note": "  Confermato dal direttore  "}).status_code == 204
    decision = _seen(http, second)["decision"]
    assert (decision["holds"], decision["note"]) == ("other", "Confermato dal direttore") and decision["decided_at"]
    # Dall'altra fonte la stessa scelta si legge al contrario.
    assert _seen(http, first)["decision"]["holds"] == "claim"
    assert [one["superseded"] for one in http.get(f"/v1/workspace/sources/{second}/claims").json()] == [True]

    _work(tenant)
    # Per gli agenti non e' piu' una domanda aperta, e la versione superata non c'e'.
    assert _contradictions(tenant, dispute["project"], dispute["process"]) == []
    assert _statements(tenant, dispute) == {BUYING: "confirmed"}
    token = set_current_tenant_id(tenant)
    try:
        assert [claim["statement"] for claim in wd.list_claims_for_sources([first, second])] == [BUYING]
    finally:
        reset_current_tenant_id(token)

    assert _decide(http, second, {"holds": "claim"}).status_code == 204
    _work(tenant)
    assert _seen(http, first)["decision"] == {**_seen(http, second)["decision"], "holds": "other"}
    assert _statements(tenant, dispute) == {PAYING: "confirmed"}

    assert _decide(http, first, {"holds": "both", "note": "Soglie diverse per sede"}).status_code == 204
    _work(tenant)
    assert _statements(tenant, dispute) == {PAYING: "partial", BUYING: "partial"}
    assert _contradictions(tenant, dispute["project"], dispute["process"]) == []

    # Annullata, torna una domanda aperta per tutti. Annullarla due volte non e' un errore.
    assert _decide(http, first, None).status_code == _decide(http, first, None).status_code == 204
    _work(tenant)
    assert _seen(http, second)["decision"] is None
    assert len(_contradictions(tenant, dispute["project"], dispute["process"])) == 1


def _read_again(tenant: str, source_id: str) -> None:
    with acting_as(tenant), wd.workspace_connection() as session:
        source = wd.tenant_row(session, wd.WorkspaceSource, source_id)
        source.claims_status, source.claims_attempts = "pending", 0
        source.claims_next_attempt_at = wd.now_iso()
    _work(tenant)


def _says(statement: str, quote: str):
    """Una rilettura in cui il modello usa altre parole."""
    return lambda **_: ClaimExtraction.model_validate({"claims": [{"statement": statement, "segment": 1, "quote": quote}]})


def test_a_version_comes_back_when_the_one_that_beat_it_is_gone(http, tenant, dispute, monkeypatch):
    """La scelta vale fra due affermazioni: se chi ha vinto cambia, chi ha perso non resta scartato di nascosto."""
    _decide(http, dispute["second"], {"holds": "other"})
    _work(tenant)
    assert set(_statements(tenant, dispute)) == {BUYING}
    monkeypatch.setattr(claims_module, "llm_run", _says("Altra frase.", BUYING))
    _read_again(tenant, dispute["first"])

    assert _seen(http, dispute["second"])["decision"] is None
    assert [one["superseded"] for one in http.get(f"/v1/workspace/sources/{dispute['second']}/claims").json()] == [False]
    assert set(_statements(tenant, dispute)) == {"Altra frase.", PAYING}


def test_a_decision_does_not_reach_another_statement_from_the_same_words(http, tenant, client_id, monkeypatch):
    project, buying = _process(http, client_id, "Acquisti")
    _, paying = _process(http, client_id, "Pagamenti", project)
    _file(http, tenant, project, buying, BUYING)
    monkeypatch.setattr(claims_module, "llm_run", lambda **_: ClaimExtraction.model_validate({"claims": [
        {"statement": said, "segment": 1, "quote": PAYING} for said in ("La soglia è diversa.", "Si paga via email.")
    ]}))
    second = _file(http, tenant, project, paying, PAYING)
    assert _decide(http, second, {"holds": "other"}).status_code == 204
    claims = http.get(f"/v1/workspace/sources/{second}/claims").json()
    assert {claim["statement"]: claim["superseded"] for claim in claims} == {"La soglia è diversa.": True, "Si paga via email.": False}


def test_a_decision_taken_while_the_graph_is_being_written_is_not_lost(http, tenant, dispute):
    _decide(http, dispute["second"], {"holds": "claim"})
    with acting_as(tenant):
        taken = wd.due_source_graph(1, only_tenant_id=tenant)[0]
        _decide(http, dispute["second"], {"holds": "other"})
        wd.complete_source_graph(taken["id"], taken["lease"])
    _work(tenant)
    assert _statements(tenant, dispute) == {BUYING: "confirmed"}


def test_a_decision_survives_a_new_reading_of_the_same_file(http, tenant, dispute):
    _decide(http, dispute["second"], {"holds": "claim", "note": "Procedura del 2026"})
    before = _seen(http, dispute["second"])
    _read_again(tenant, dispute["second"])

    after = _seen(http, dispute["second"])
    assert after["id"] != before["id"]
    assert after["decision"] == before["decision"]
    # Il numero di prima non c'e' piu': la pagina aperta riceve una frase, non un guasto.
    stale = http.put(
        f"/v1/workspace/sources/{dispute['second']}/relations/{before['id']}/decision", json={"holds": "both"}
    )
    assert stale.status_code == 404 and "Riapri la fonte" in stale.text


@pytest.mark.parametrize("body", [
    {}, {"holds": "nessuna"}, {"holds": None}, {"holds": "claim", "note": "x" * 1001},
    {"holds": "claim", "note": "a\u0000b"}, {"holds": "claim", "tenant_id": "altro"}, [],
])
def test_a_malformed_decision_is_refused(http, dispute, body):
    assert _decide(http, dispute["second"], body).status_code == 422
    assert _seen(http, dispute["second"])["decision"] is None


def test_only_a_real_divergence_of_this_account_can_be_decided(http, tenant, dispute):
    number = _seen(http, dispute["second"])["id"]
    for relation_id, status in ((0, 422), (-1, 422), (2**31, 422), (2**31 - 1, 404), ("x", 422)):
        path = f"/v1/workspace/sources/{dispute['second']}/relations/{relation_id}/decision"
        assert http.put(path, json={"holds": "claim"}).status_code == status
    path = f"/v1/workspace/sources/{dispute['second']}/relations/{number}/decision"
    with TestClient(app, headers={"X-DeliR-Tenant-ID": f"estraneo-{uuid.uuid4().hex[:8]}"}) as stranger:
        assert stranger.put(path, json={"holds": "claim"}).status_code == 404
        assert stranger.delete(path).status_code == 404
    # Una fonte dello stesso account che non c'entra non e' una porta di servizio.
    _, other = _process(http, dispute["project"]["client_id"], "Altro", dispute["project"])
    unrelated = _file(http, tenant, dispute["project"], other, "Nessuna regola.")
    assert http.put(
        f"/v1/workspace/sources/{unrelated}/relations/{number}/decision", json={"holds": "claim"}
    ).status_code == 404
    assert _seen(http, dispute["second"])["decision"] is None
