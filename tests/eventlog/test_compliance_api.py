"""Le regole di compliance dall'API: si salvano sul processo, si controllano sul log, si apre il caso."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.eventlog.rule_language import RuleTranslation
from backend.settings import settings
from tests.eventlog.test_eventlog_import import ERP_CSV
from tests.eventlog.test_eventlog_api import MAPPING, _process, _tenant, _upload

PAY_AFTER_APPROVAL = {
    "id": "r1", "text": "non si paga senza approvazione",
    "rule": {"kind": "before", "step": "Approva ordine", "other": "Paga fornitore"},
}


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def _mapped(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]
    mapped = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers)
    assert mapped.status_code == 200, mapped.text
    return process_id, log_id


def _save(client, headers, process_id, *rules, revision=0, closed_by: list[str] | None = None):
    return client.put(
        f"/v1/workspace/processes/{process_id}/compliance-rules",
        json={"revision": revision, "closed_by": closed_by, "rules": list(rules)}, headers=headers,
    )


def test_a_violation_opens_its_case(client):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    assert _save(client, headers, process_id, PAY_AFTER_APPROVAL).json()["revision"] == 1

    body = client.get(f"/v1/workspace/event-logs/{log_id}/compliance", headers=headers).json()
    [rule] = body["rules"]
    assert sum(rule["counts"].values()) == body["cases"]
    assert (rule["counts"]["violated"], rule["counts"]["respected"]) == (1, 1)
    assert rule["text"] == PAY_AFTER_APPROVAL["text"] and rule["problem"] is None

    page = client.get(
        f"/v1/workspace/event-logs/{log_id}/compliance/cases", params={"rule_id": "r1"}, headers=headers
    ).json()
    assert page["total"] == 1
    [violation] = page["cases"]
    assert violation["reason"] == "missing"

    opened = client.get(
        f"/v1/workspace/event-logs/{log_id}/case", params={"case_id": violation["case_id"]}, headers=headers
    ).json()
    assert "Approva ordine" not in [event["activity"] for event in opened["events"]]
    assert set(violation["rows"]) <= {event["row"] for event in opened["events"]}
    # Chi, quando e le altre colonne del file; quelle gia' mostrate non si ripetono.
    assert opened["events"][0]["person"] and "Importo" in opened["events"][0]["details"]
    assert "Attivita" not in opened["events"][0]["details"]


def test_the_same_rule_saved_twice_stays_one(client):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    other = {**PAY_AFTER_APPROVAL, "id": "r3", "rule": {**PAY_AFTER_APPROVAL["rule"], "step": "Paga fornitore", "other": "Approva ordine"}}
    saved = _save(client, headers, process_id, PAY_AFTER_APPROVAL, {**PAY_AFTER_APPROVAL, "id": "r2", "text": ""}, other).json()
    assert [rule["id"] for rule in saved["rules"]] == ["r1", "r3"]
    body = client.get(f"/v1/workspace/event-logs/{log_id}/compliance", headers=headers).json()
    assert [rule["id"] for rule in body["rules"]] == ["r1", "r3"]


def test_rules_belong_to_the_process_and_check_the_next_log_too(client):
    headers = _tenant()
    process_id, _ = _mapped(client, headers)
    _save(client, headers, process_id, PAY_AFTER_APPROVAL)
    next_month = ERP_CSV.replace("/01/2026", "/02/2026").encode()
    second = _upload(client, headers, process_id, next_month, name="mese-dopo.csv").json()["id"]

    # Non ancora mappato: lo si dice, senza conteggi.
    assert client.get(f"/v1/workspace/event-logs/{second}/compliance", headers=headers).status_code == 409
    client.post(f"/v1/workspace/event-logs/{second}/mapping", json={"mapping": MAPPING}, headers=headers)
    body = client.get(f"/v1/workspace/event-logs/{second}/compliance", headers=headers).json()
    assert [rule["id"] for rule in body["rules"]] == ["r1"]


def test_an_old_page_does_not_overwrite_a_colleagues_rules(client):
    headers = _tenant()
    process_id = _process(client, headers)
    assert _save(client, headers, process_id, PAY_AFTER_APPROVAL, closed_by=["Paga fornitore"]).status_code == 200

    assert _save(client, headers, process_id).status_code == 409
    # I finali scelti restano, se chi salva una regola non li tocca.
    assert _save(client, headers, process_id, revision=1).json() == {"revision": 2, "closed_by": ["Paga fornitore"], "endings": {}, "hours": None, "performers": {"column": None, "kinds": {}}, "rules": []}


def test_a_half_written_rule_is_not_saved(client):
    headers = _tenant()
    process_id = _process(client, headers)
    bad = {**PAY_AFTER_APPROVAL, "rule": {"kind": "before", "step": "Approva ordine"}}
    assert _save(client, headers, process_id, bad).status_code == 422


def test_another_tenant_neither_reads_nor_writes_the_rules(client):
    owner, stranger = _tenant(), _tenant()
    process_id, log_id = _mapped(client, owner)
    _save(client, owner, process_id, PAY_AFTER_APPROVAL)
    base = f"/v1/workspace/event-logs/{log_id}"

    assert _save(client, stranger, process_id, revision=1).status_code == 404
    for path, params in (
        ("/compliance", {}), ("/compliance/words", {}), ("/compliance/cases", {"rule_id": "r1"}), ("/case", {"case_id": "PO-1"}),
    ):
        assert client.get(base + path, params=params, headers=stranger).status_code == 404, path
    assert client.post(f"{base}/compliance/interpret", json={"sentence": "x"}, headers=stranger).status_code == 404
    assert client.get(f"{base}/compliance", headers=owner).json()["revision"] == 1


def test_deleting_the_process_deletes_its_rules(client):
    from sqlalchemy import select

    from backend.local_store import across_tenants
    from backend.workspace_storage import WorkspaceComplianceRules, workspace_connection

    headers = _tenant()
    process_id, _ = _mapped(client, headers)
    _save(client, headers, process_id, PAY_AFTER_APPROVAL)
    assert client.delete(f"/v1/workspace/processes/{process_id}", headers=headers).status_code == 200
    with workspace_connection() as session, across_tenants(session):
        assert session.execute(
            select(WorkspaceComplianceRules).where(WorkspaceComplianceRules.process_id == process_id)
        ).first() is None


# --------------------------------------------------------------------------- #
# La frase
# --------------------------------------------------------------------------- #


@pytest.fixture()
def model(monkeypatch):
    import backend.llm as llm

    calls: list[dict] = []
    answer: dict = {"rules": [], "not_understood": ""}

    def run(**kwargs):
        calls.append(kwargs)
        if "error" in answer:
            raise answer["error"]
        return RuleTranslation.model_validate(answer)

    monkeypatch.setattr(llm, "run", run)
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    monkeypatch.setattr(settings, "delir_fake_llm", False)
    return calls, answer


def _model_rule(**fields) -> dict:
    return {"kind": "before", "step": "S0", "other": None, "within_days": None, "times": None, "condition": None, **fields}


def _interpret(client, headers, log_id, sentence="non si paga senza approvazione"):
    return client.post(f"/v1/workspace/event-logs/{log_id}/compliance/interpret", json={"sentence": sentence}, headers=headers)


def test_a_sentence_becomes_a_rule_with_the_real_names_and_nothing_is_saved(client, model):
    calls, answer = model
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    words = client.get(f"/v1/workspace/event-logs/{log_id}/compliance/words", headers=headers).json()
    names = [column["name"] for column in words["columns"]]
    step = {name: f"S{index}" for index, name in enumerate(words["steps"])}
    answer["rules"] = [_model_rule(
        step=step["Approva ordine"], other=step["Paga fornitore"],
        condition={"column": f"C{names.index('Importo')}", "operator": "more_than", "value": None, "number": 1000},
    )]

    body = _interpret(client, headers, log_id).json()

    [rule] = body["rules"]
    assert (rule["step"], rule["other"]) == ("Approva ordine", "Paga fornitore")
    assert rule["when"] == {"column": "Importo", "operator": "more_than", "value": None, "number": 1000}
    assert body["not_understood"] is None
    assert client.get(f"/v1/workspace/event-logs/{log_id}/compliance", headers=headers).json()["rules"] == []
    # Al modello vanno i nomi, mai i valori del file.
    sent = calls[0]["messages"][1].content
    assert "Approva ordine" in sent and "PO-1" not in sent and "Rossi" not in sent
    for column in words["columns"]:
        assert not any(value in sent for value in column["values"] if len(value) > 3)


@pytest.mark.parametrize("wrong", [
    {"other": "S99"},
    {"other": None},
    {"other": "S0"},
    {"other": "S1", "condition": {"column": "C99", "operator": "is", "value": "x", "number": None}},
    {"other": "S1", "condition": {"column": "C0", "operator": "at_least", "value": None, "number": 3}},
])
def test_a_rule_that_does_not_hold_is_dropped_and_said(client, model, wrong):
    _, answer = model
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    words = client.get(f"/v1/workspace/event-logs/{log_id}/compliance/words", headers=headers).json()
    assert words["columns"][0]["number"] is False
    answer["rules"] = [_model_rule(**wrong)]
    assert _interpret(client, headers, log_id).json() == {"rules": [], "not_understood": "una parte della frase"}


def test_without_the_model_the_reason_is_clear(client, model, monkeypatch):
    _, answer = model
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    answer["error"] = RuntimeError("timeout")
    assert _interpret(client, headers, log_id).status_code == 502
    monkeypatch.setattr(settings, "openai_api_key", "")
    refused = _interpret(client, headers, log_id)
    assert refused.status_code == 503 and "comporre la regola con le scelte" in refused.json()["error"]["message"]
    assert _interpret(client, headers, log_id, "   ").status_code == 422
