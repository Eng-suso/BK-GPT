"""Oggetti insoliti e associazioni dall'API: regole e conclusioni salvate valgono, e gli altri tenant non vedono niente."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.eventlog.test_changes_api import START, _get, _save
from tests.eventlog.test_eventlog_api import _process, _tenant, _upload

MAPPING = {"case_id": ["pratica"], "activity": ["attivita"], "end": "fine", "resource": "persona", "timestamps": {"timezone": "UTC"}}
SLOW = {"id": "r1", "text": "Entro un giorno", "rule": {"kind": "completed_within", "within_days": 1}}


def _file() -> bytes:
    """Trecento pratiche: una su tre viene dall'estero e dura due giorni invece di mezzo; una salta il controllo."""
    rows = ["pratica,attivita,fine,persona,origine"]
    for number in range(300):
        abroad = number % 3 == 0
        steps = [("Apri", 0), ("Controlla", 3), ("Chiudi", 48 + number % 5 if abroad else 12 + number % 5)]
        for step, at in steps:
            if (number, step) != (100, "Controlla"):
                rows.append(f"P{number:03d},{step},{START + timedelta(hours=number * 6 + at):%Y-%m-%dT%H:%M:%SZ},Anna,{'estero' if abroad else 'Italia'}")
    return "\n".join(rows).encode()


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def _mapped(client, headers) -> tuple[str, str]:
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id, _file(), name="pratiche.csv").json()["id"]
    assert client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers).status_code == 200
    return process_id, log_id


def test_the_unusual_object_and_its_reason(client):
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    body = _get(client, headers, log_id, "anomalies").json()
    assert (body["objects"], body["concluded"], body["flagged"], body["total"]) == (300, 300, 1, 1)
    [one] = body["found"]
    reason = one["reasons"][0]
    assert (one["object"], reason["kind"], reason["name"], reason["seen"], reason["among"]) == ("P100", "missing", "Controlla", 1, 300)
    assert "Chiudi" in body["steps"] and body["kinds"] == [{"kind": "missing", "objects": 1}]
    assert _get(client, headers, log_id, "anomalies", kind="repeat").json()["total"] == 0
    assert _get(client, headers, log_id, "anomalies", offset=1).json()["found"] == []


def test_what_goes_with_being_slow(client):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    body = _get(client, headers, log_id, "associations").json()
    assert body["outcome"]["seconds"] > 0 and body["choices"] == ["pratica"]
    chosen = _get(client, headers, log_id, "associations", days=1).json()
    [cause] = chosen["found"]
    assert (cause["factor"]["name"], cause["factor"]["value"], cause["role"]) == ("origine", "estero", "possible")
    assert (cause["having"], cause["having_outcome"], cause["others_outcome"], cause["difference"]) == (100, 100, 0, 1)
    # La stessa domanda da una regola salvata.
    assert _save(client, headers, process_id, rules=[SLOW]).status_code == 200
    ruled = _get(client, headers, log_id, "associations", outcome="rule", rule_id="r1").json()
    assert [(one["factor"], one["role"]) for one in ruled["found"]] == [(cause["factor"], "possible")]


def test_refused_and_other_tenants(client):
    owner, stranger = _tenant(), _tenant()
    process_id, log_id = _mapped(client, owner)
    for what in ("anomalies", "associations"):
        assert _get(client, stranger, log_id, what).status_code == 404
        assert client.get(f"/v1/workspace/event-logs/{log_id}/{what}").status_code == 404
        assert _get(client, owner, log_id, what, object_type="pacco").status_code == 422
    for wrong in ({"outcome": "rule", "rule_id": "altra"}, {"outcome": "rule"}, {"outcome": "activity"}, {"outcome": "activity", "activity": "'; DROP TABLE x"},
                  {"outcome": "caso"}, {"days": 0}, {"days": "inf"}, {"days": "nan"}):
        assert _get(client, owner, log_id, "associations", **wrong).status_code == 422, wrong
    assert _get(client, owner, log_id, "anomalies", limit=1000).status_code == 422
    raw = _upload(client, owner, process_id, _file() + b"\n", name="senza-mapping.csv").json()["id"]
    assert _get(client, owner, raw, "anomalies").status_code == 409


def test_several_consultants_at_once(client):
    """Due salvano conclusioni diverse mentre altri leggono: uno passa, l'altro lo sa, ogni risposta e' intera."""
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    with ThreadPoolExecutor(8) as pool:
        saves = [pool.submit(_save, client, headers, process_id, closed_by=[step]) for step in ("Chiudi", "Controlla")]
        reads = [pool.submit(_get, client, headers, log_id, what) for what in ("anomalies", "associations") * 3]
    assert sorted(one.result().status_code for one in saves) == [200, 409]
    assert all(one.result().status_code == 200 and one.result().json()["choices"] == ["pratica"] for one in reads)
    kept = next(one.result().json()["closed_by"] for one in saves if one.result().status_code == 200)
    assert _get(client, headers, log_id, "anomalies").json()["closed_by"] == kept
