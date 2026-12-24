"""L'impatto economico dall'API: si salva, si riapre, si propone dal log, dalle fonti e dalle simulazioni."""

from __future__ import annotations

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.financial import from_sources, service
from backend.settings import settings
from backend.simulation.claims import SourceClaim
from backend.simulation.experiment_runner import ExperimentNotReady
from tests.eventlog.test_eventlog_api import _process, _tenant, _upload
from tests.financial.test_from_log import _clinic

REWORK = {
    "id": "a", "name": "Fatture registrate di nuovo", "activity": "Registra fattura", "kind": "repeated",
    "occurrences": {"value": 10_000}, "work_minutes": {"value": 15}, "hourly_cost": {"value": 35}, "reduction": {"value": 60},
}
LOG_MAPPING = {"case_id": ["pratica"], "activity": ["passo"], "start": "inizio", "end": "fine", "timestamps": {"timezone": "UTC"}}


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def _path(process_id: str, rest: str = "") -> str:
    return f"/v1/workspace/processes/{process_id}/financial-impact{rest}"


def _save(client, headers, process_id, *items, revision=0, **common):
    return client.put(_path(process_id), json={"revision": revision, "items": list(items), **common}, headers=headers)


def _clinic_log(client, headers, process_id) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(("pratica", "passo", "inizio", "fine"))
    writer.writerows((case, step, at.isoformat(), (at + timedelta(minutes=lasts)).isoformat()) for case, step, at, lasts in _clinic())
    log = _upload(client, headers, process_id, out.getvalue().encode(), name="ambulatorio.csv").json()["id"]
    mapped = client.post(f"/v1/workspace/event-logs/{log}/mapping", json={"mapping": LOG_MAPPING}, headers=headers)
    assert mapped.status_code == 200, mapped.text
    return log


def test_a_process_starts_empty_and_keeps_what_is_saved(client):
    headers = _tenant()
    process_id = _process(client, headers)
    empty = client.get(_path(process_id), headers=headers).json()
    assert (empty["revision"], empty["items"], empty["totals"]["cost"]["value"], empty["hours_per_person"]) == (0, [], 0, 1720)

    saved = _save(client, headers, process_id, REWORK, yearly_cases={"value": 60_000, "origin": "declared"}, hours_per_person=1600)
    assert saved.status_code == 200, saved.text
    assert client.get(_path(process_id), headers=headers).json() == saved.json()
    body = saved.json()
    assert (body["revision"], body["totals"]["cost"]["value"], body["totals"]["cash_saving"]["value"]) == (1, 87_500, 0)
    assert body["totals"]["freed_capacity"]["value"] == pytest.approx(52_500)
    assert body["results"][0]["assumed"] == ["occurrences", "work_minutes", "hourly_cost", "reduction"]


def test_an_old_window_does_not_overwrite_a_newer_save(client):
    headers = _tenant()
    process_id = _process(client, headers)
    _save(client, headers, process_id, REWORK)
    stale = _save(client, headers, process_id, revision=0)
    assert stale.status_code == 409 and "ricarica" in stale.text
    assert len(client.get(_path(process_id), headers=headers).json()["items"]) == 1
    assert _save(client, headers, process_id, revision=1).json()["revision"] == 2


def test_only_one_of_many_first_saves_wins(client):
    headers = _tenant()
    process_id = _process(client, headers)
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda n: _save(client, headers, process_id, {**REWORK, "id": f"n{n}"}).status_code, range(6)))
    assert sorted(codes) == [200] + [409] * 5
    assert client.get(_path(process_id), headers=headers).json()["revision"] == 1


@pytest.mark.parametrize("bad", [
    {**REWORK, "occurrences": {"value": -1}}, {**REWORK, "reduction": {"value": 140}}, {**REWORK, "name": "  "},
    {**REWORK, "hourly_cost": {"value": 30, "low": 40}}, {**REWORK, "tenant_id": "altro"}, {**REWORK, "kind": "magia"},
])
def test_impossible_items_are_refused(client, bad):
    headers = _tenant()
    process_id = _process(client, headers)
    assert _save(client, headers, process_id, bad).status_code == 422
    assert client.get(_path(process_id), headers=headers).json()["revision"] == 0


def test_two_items_with_one_id_and_too_many_items_are_refused(client):
    headers = _tenant()
    process_id = _process(client, headers)
    assert _save(client, headers, process_id, REWORK, REWORK).status_code == 422
    assert _save(client, headers, process_id, *({**REWORK, "id": str(n)} for n in range(101))).status_code == 422


def test_another_account_neither_reads_nor_writes(client):
    headers, stranger = _tenant(), _tenant()
    process_id = _process(client, headers)
    _save(client, headers, process_id, REWORK)
    assert client.get(_path(process_id), headers=stranger).status_code == 404
    assert _save(client, stranger, process_id, revision=1).status_code == 404
    for rest in ("/event-log", "/scenarios"):
        assert client.get(_path(process_id, rest), headers=stranger).status_code == 404
    assert client.post(_path(process_id, "/sources"), headers=stranger).status_code == 404
    assert client.get(_path(process_id), headers=headers).json()["revision"] == 1


def test_the_row_is_invisible_to_the_database_of_another_account(client):
    """La difesa sotto l'applicazione: la policy della tabella, non solo il filtro nel codice."""
    from sqlalchemy import text

    from backend.security import acting_as
    from backend.workspace_storage import workspace_connection

    headers = _tenant()
    process_id = _process(client, headers)
    _save(client, headers, process_id, REWORK)
    for tenant, rows in ((headers["X-DeliR-Tenant-ID"], 1), (_tenant()["X-DeliR-Tenant-ID"], 0)):
        with acting_as(tenant), workspace_connection() as session:
            assert session.execute(text("select count(*) from workspace_financial_impacts")).scalar() == rows


def test_deleting_the_process_deletes_its_values(client):
    from backend.security import acting_as
    from backend.workspace_storage import WorkspaceFinancialImpact, workspace_connection

    headers = _tenant()
    process_id = _process(client, headers)
    _save(client, headers, process_id, REWORK)
    gone = client.delete(f"/v1/workspace/processes/{process_id}", headers=headers)
    assert gone.status_code in {200, 202, 204}, gone.text
    if gone.status_code != 202:
        with acting_as(headers["X-DeliR-Tenant-ID"]), workspace_connection() as session:
            assert session.get(WorkspaceFinancialImpact, process_id) is None


# --- Dal log -----------------------------------------------------------------------


def test_the_log_proposes_items_that_can_be_saved_as_they_are(client):
    headers = _tenant()
    process_id = _process(client, headers)
    nothing = client.get(_path(process_id, "/event-log"), headers=headers).json()
    assert (nothing["event_log_id"], nothing["items"]) == (None, [])

    log_id = _clinic_log(client, headers, process_id)
    found = client.get(_path(process_id, "/event-log"), headers=headers).json()
    assert (found["event_log_id"], found["cases"], found["short_period"]) == (log_id, 100, False)
    exam = next(item for item in found["items"] if item["activity"] == "Esame")
    assert (exam["kind"], exam["occurrences"]["origin"], exam["occurrences"]["source"]) == ("repeated", "measured", "ambulatorio.csv")
    assert exam["work_minutes"]["value"] == pytest.approx(20)
    # Il costo di un'ora non sta nel log e nessuno lo ha confermato: si chiede, non si inventa 35.
    assert exam["hourly_cost"] is None
    assert next(row for row in found["evidence"] if row["id"] == exam["id"])["observed"] == 25

    saved = _save(client, headers, process_id, *found["items"], yearly_cases=found["yearly_cases"])
    assert saved.status_code == 200, saved.text
    assert all("hourly_cost" in result["missing"] for result in saved.json()["results"])


# --- Dalle fonti --------------------------------------------------------------------


@pytest.fixture()
def told(monkeypatch):
    """Una fonte finta e un modello finto: la verifica dei numeri e' quella vera."""
    import backend.llm as llm

    claims = [SourceClaim(id=7, statement="Il 10% torna indietro e servono 30 minuti", quote="", quote_verified=True, source_id="s")]
    monkeypatch.setattr(service, "process_claims", lambda _: ({"s": "Intervista.txt"}, claims))
    reading = {"items": [{"name": "Pratiche rifatte", "kind": "repeated", "evidence": "C7", "activity": None, "values": [
        {"claim": "C7", "measure": "share", "amount": 10, "upper": None, "unit": "percent", "per": None},
        {"claim": "C7", "measure": "work", "amount": 30, "upper": None, "unit": "minute", "per": None},
        {"claim": "C7", "measure": "hourly_cost", "amount": 99, "upper": None, "unit": "euro", "per": None},
    ]}], "volume": None}
    monkeypatch.setattr(llm, "run", lambda **_: from_sources.SourcesReading.model_validate(reading))
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    monkeypatch.setattr(settings, "delir_fake_llm", False)
    return reading


def test_the_sources_propose_only_what_they_say(client, told):
    headers = _tenant()
    process_id = _process(client, headers)
    _save(client, headers, process_id, yearly_cases={"value": 2000})
    found = client.post(_path(process_id, "/sources"), headers=headers)
    assert found.status_code == 200, found.text
    [item] = found.json()["items"]
    assert (item["occurrences"]["value"], item["work_minutes"]["value"], item["hourly_cost"]) == (200, 30, None)
    assert _save(client, headers, process_id, item, revision=1).status_code == 200


def test_without_a_model_or_with_a_broken_one_it_is_said(client, told, monkeypatch):
    import backend.llm as llm

    headers = _tenant()
    process_id = _process(client, headers)

    def broken(**_):
        raise RuntimeError("chiave sk-segreta rifiutata")

    monkeypatch.setattr(llm, "run", broken)
    failed = client.post(_path(process_id, "/sources"), headers=headers)
    assert failed.status_code == 502 and "segreta" not in failed.text
    monkeypatch.setattr(settings, "openai_api_key", None)
    assert client.post(_path(process_id, "/sources"), headers=headers).status_code == 503


# --- Dalle simulazioni ---------------------------------------------------------------


def test_an_alternative_becomes_euro_per_year(client, monkeypatch):
    headers = _tenant()
    process_id = _process(client, headers)
    assert client.get(_path(process_id, "/scenarios"), headers=headers).json() == {"status": "no_scenarios", "effects": []}

    alternatives = [SimpleNamespace(id=1, name="Automazione"), SimpleNamespace(id=2, name="Mai simulata")]
    monkeypatch.setattr(service, "get_scenario_workspace", lambda _: SimpleNamespace(alternatives=alternatives, baseline=None))
    monkeypatch.setattr(service, "scenario_run_name", lambda item: item.name)

    def verdict(_model, scenario_id, _kpi):
        if scenario_id == 2:
            raise ExperimentNotReady("Mancano le simulazioni.")
        return SimpleNamespace(primary=SimpleNamespace(baseline=10.0, alternative=7.0, delta=-3.0, low=-5.0, high=1.0, outcome="non_distinguibile"))

    monkeypatch.setattr(service, "scenario_verdict", verdict)
    first, second = client.get(_path(process_id, "/scenarios"), headers=headers).json()["effects"]
    assert first["yearly"] is None and second["unavailable"] == "Mancano le simulazioni."

    _save(client, headers, process_id, yearly_cases={"value": 1000, "low": 500, "high": 2000})
    [first, _] = client.get(_path(process_id, "/scenarios"), headers=headers).json()["effects"]
    # Da 5 euro in meno su 2.000 casi a 1 euro in piu' su 2.000 casi.
    assert first["yearly"] == {"low": -2000, "value": 3000, "high": 10_000}
