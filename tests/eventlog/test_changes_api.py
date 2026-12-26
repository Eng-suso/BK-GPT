"""Cambiamenti, periodi ed esecutori dall'API: le scelte restano sul processo, e gli altri tenant non le vedono."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.eventlog.test_eventlog_api import _process, _tenant, _upload

START = datetime(2026, 1, 5, tzinfo=UTC)
MAPPING = {"case_id": ["pratica"], "activity": ["attivita"], "end": "fine", "resource": "persona", "timestamps": {"timezone": "UTC"}}
KINDS = {"column": None, "kinds": {"Anna": "person", "svc-01": "bot"}}


def _file() -> bytes:
    """Duecento pratiche, una ogni sei ore: dalla centesima il controllo lo fa un servizio, e c'e' un collaudo in piu'."""
    rows = ["pratica,attivita,fine,persona"]
    for number in range(200):
        steps = [("Apri", "Anna"), ("Controlla", "svc-01" if number >= 100 else "Anna"), *([("Collauda", "Anna")] if number >= 100 else []), ("Chiudi", "Anna")]
        rows += [f"P{number:03d},{step},{START + timedelta(hours=number * 6 + at):%Y-%m-%dT%H:%M:%SZ},{who}" for at, (step, who) in enumerate(steps)]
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


def _get(client, headers, log_id, what, **params):
    return client.get(f"/v1/workspace/event-logs/{log_id}/{what}", params=params, headers=headers)


def _save(client, headers, process_id, revision=0, **changes):
    return client.put(f"/v1/workspace/processes/{process_id}/compliance-rules", json={"revision": revision, "rules": [], **changes}, headers=headers)


def test_a_change_with_its_date_and_what_changed(client):
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    body = _get(client, headers, log_id, "changes").json()
    [change] = body["changes"]
    assert change["at"].startswith("2026-01-30") and (change["before"]["objects"], body["choices"]) == (100, ["pratica"])
    [first, *_] = change["differences"]
    assert first["sign"] == {"kind": "activity", "name": "Collauda", "then": ""} and (first["before"], first["after"]) == (0, 1)
    assert first["examples"][0] == "P100"


def test_two_periods(client):
    headers = _tenant()
    _, log_id = _mapped(client, headers)
    same = _get(client, headers, log_id, "periods", first_until="2026-01-16", second_since="2026-01-17", second_until="2026-01-28").json()
    assert not any(one["supported"] for one in same["differences"]) and same["first_rate"] == pytest.approx(4)
    apart = _get(client, headers, log_id, "periods", first_until="2026-01-29", second_since="2026-01-30").json()
    assert {"kind": "activity", "name": "Collauda", "then": ""} in [one["sign"] for one in apart["differences"] if one["supported"]]
    refused = _get(client, headers, log_id, "periods", first_until="2026-01-06", second_since="2026-01-07")
    assert refused.status_code == 422 and "almeno 30" in refused.text
    assert _get(client, headers, log_id, "periods", first_until="ieri").status_code == 422


def test_performers_are_kept_for_the_next_consultant(client):
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    before = _get(client, headers, log_id, "performers").json()
    assert (before["column"], [one["who"] for one in before["kinds"]]) == ("persona", ["unknown"])
    assert _save(client, headers, process_id, performers=KINDS).json()["performers"] == KINDS
    after = _get(client, headers, log_id, "performers").json()
    assert {one["who"]: one["events"] for one in after["kinds"]} == {"person": 600, "bot": 100} and after["events"] == 700
    assert {(one["before"], one["after"]): one["times"] for one in after["handovers"]} == {("person", "bot"): 100, ("bot", "person"): 100}
    assert after["resource"] and after["saved"] == KINDS["kinds"]
    assert _get(client, headers, log_id, "performers", column="persona").json()["kinds"] == after["kinds"]
    # Il passaggio al servizio entra fra le differenze del cambiamento.
    [change] = _get(client, headers, log_id, "changes").json()["changes"]
    assert {"kind": "performer", "name": "bot", "then": ""} in [one["sign"] for one in change["differences"]]
    # Chi salva altro non lo tocca; una colonna diversa si prova senza salvarla.
    assert _save(client, headers, process_id, revision=1).json()["performers"] == KINDS
    assert _get(client, headers, log_id, "performers", column="attivita").status_code == 200
    assert _get(client, headers, log_id, "performers").json()["column"] == "persona"


@pytest.mark.parametrize("performers", [{"kinds": {"Anna": "alieno"}}, {"kinds": {"": "bot"}}, {"kinds": {}, "altro": 1}])
def test_impossible_kinds_are_refused(client, performers):
    headers = _tenant()
    assert _save(client, headers, _process(client, headers), performers=performers).status_code == 422


def test_errors_and_other_tenants(client):
    owner, stranger = _tenant(), _tenant()
    process_id, log_id = _mapped(client, owner)
    for what in ("changes", "periods", "performers"):
        assert _get(client, stranger, log_id, what).status_code == 404
    assert _save(client, stranger, process_id, performers=KINDS).status_code == 404
    assert _get(client, owner, log_id, "changes", object_type="pacco").status_code == 422
    assert _get(client, owner, log_id, "performers", column="ruolo").status_code == 422
    raw = _upload(client, owner, process_id, _file() + b"\n", name="senza-mapping.csv").json()["id"]
    assert _get(client, owner, raw, "changes").status_code == 409


def test_several_consultants_at_once(client):
    """Due salvano insieme: ne passa uno, l'altro lo sa. Chi legge intanto riceve sempre una risposta intera."""
    headers = _tenant()
    process_id, log_id = _mapped(client, headers)
    other = {"column": None, "kinds": {"Anna": "person", "svc-01": "ai"}}
    with ThreadPoolExecutor(8) as pool:
        saves = [pool.submit(_save, client, headers, process_id, performers=one) for one in (KINDS, other)]
        reads = [pool.submit(_get, client, headers, log_id, what) for what in ("performers", "changes") * 3]
    assert sorted(one.result().status_code for one in saves) == [200, 409]
    for read in reads:
        body = read.result()
        assert body.status_code == 200
        if "kinds" in body.json():
            assert sum(one["events"] for one in body.json()["kinds"]) == 700
