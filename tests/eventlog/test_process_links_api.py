"""I passaggi fra i processi di un'azienda, dall'API: dai file caricati ai casi che li provano."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.eventlog.test_eventlog_api import _tenant, _upload

START = datetime(2026, 1, 1)


def _csv(case: str, code: str, rows: list[tuple[str, int, int, str]]) -> bytes:
    """Un caso per riga: nome, giorno di inizio, giorno di fine, codice. L'area e' un'altra colonna."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([case, "Passo", "Inizio", "Fine", code, "Sede"])
    for name, begins, ends, value in rows:
        writer.writerow([name, "Lavora", *((START + timedelta(days=day)).isoformat() for day in (begins, ends)), value, "Milano"])
    return out.getvalue().encode()


def _mapping(case: str) -> dict:
    return {"case_id": [case], "activity": ["Passo"], "start": "Inizio", "end": "Fine"}


class Company:
    """Un'azienda con i suoi processi, ognuno con il suo file."""

    def __init__(self, client: TestClient, headers: dict[str, str], name: str = "Rossi Spa") -> None:
        self.client, self.headers = client, headers
        self.id = self._post("/v1/workspace/clients", {"name": name})["id"]
        self.project = self._post("/v1/workspace/projects", {"client_id": self.id, "name": "Acquisti"})["id"]
        self.url = f"/v1/workspace/clients/{self.id}/process-links"

    def _post(self, url: str, body: dict) -> dict:
        answer = self.client.post(url, json=body, headers=self.headers)
        assert answer.status_code < 300, answer.text
        return answer.json()

    def process(self, name: str, **placement) -> str:
        return self._post(f"/v1/workspace/projects/{self.project}/processes", {"name": name, **placement})["id"]

    def log(self, process_id: str, case: str, code: str, rows, *, mapped: bool = True) -> str:
        log_id = _upload(self.client, self.headers, process_id, _csv(case, code, rows), name=f"{process_id}.csv").json()["id"]
        if mapped:
            self._post(f"/v1/workspace/event-logs/{log_id}/mapping", {"mapping": _mapping(case)})
        return log_id

    def links(self) -> dict:
        answer = self.client.get(self.url, headers=self.headers)
        assert answer.status_code == 200, answer.text
        return answer.json()


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def company(client) -> Company:
    return Company(client, _tenant())


@pytest.fixture
def chain(company) -> tuple[Company, str, str, str]:
    """Acquisti, poi magazzino, poi pagamenti: tutti con il numero d'ordine. Un ordine non arriva."""
    buy, store, pay = (company.process(name) for name in ("Acquisti", "Magazzino", "Pagamenti"))
    company.log(buy, "Richiesta", "Ordine", [(f"RDA-{n}0", n, n + 2, f"PO{4500 + n}") for n in range(30)])
    company.log(store, "Bolla", "Rif. ordine", [(f"DDT-{n}0", n + 5, n + 6, f"PO{4500 + n}") for n in range(30) if n != 4])
    company.log(pay, "Fattura", "N. ordine", [(f"FT-{n}0", n + 16, n + 17, f"PO{4500 + n}") for n in range(30) if n != 4])
    return company, buy, store, pay


def test_the_links_between_processes_are_found_without_choosing_anything(chain):
    company, buy, store, pay = chain
    body = company.links()

    assert {item["process_id"]: item["state"] for item in body["processes"]} == {buy: "ready", store: "ready", pay: "ready"}
    found = {(link["from_process_id"], link["to_process_id"]): link for link in body["links"]}
    assert set(found) == {(buy, store), (store, pay), (buy, pay)}
    first = found[buy, store]
    assert (first["from_column"], first["to_column"], first["chosen"], first["order"]) == ("Ordine", "Rif. ordine", False, "clear")
    assert first["wait"]["typical"] == 3 * 86400 and first["sent"]["missing"] == 1
    # Dagli acquisti ai pagamenti si passa dal magazzino.
    assert found[buy, pay]["through"] == store and first["through"] is None


def test_the_cases_that_prove_it_open(chain):
    company, buy, store, _ = chain
    cases = f"{company.url}/{buy}/{store}/cases"
    lost = company.client.get(cases, params={"finding": "not_arrived"}, headers=company.headers).json()
    assert lost["total"] == 1 and lost["cases"][0]["from_case"] == "RDA-40" and lost["cases"][0]["to_case"] is None
    page = company.client.get(cases, params={"finding": "after", "limit": 5, "offset": 25}, headers=company.headers).json()
    assert page["total"] == 29 and len(page["cases"]) == 4
    # La stessa domanda dall'altro lato ha la stessa risposta.
    turned = company.client.get(f"{company.url}/{store}/{buy}/cases", params={"finding": "not_arrived"}, headers=company.headers)
    assert turned.json() == lost


def test_the_choice_of_the_consultant_is_kept_and_can_be_undone(chain):
    company, buy, store, _ = chain
    pair = f"{company.url}/{store}/{buy}"

    assert company.client.put(pair, json={}, headers=company.headers).status_code == 204
    body = company.links()
    assert body["separate"] == [{"process_id": buy, "other_process_id": store}]
    assert len(body["links"]) == 2
    assert company.client.get(f"{pair}/cases", params={"finding": "after"}, headers=company.headers).json()["total"] == 0

    chosen = {"column": "Bolla", "other_column": "Richiesta"}
    assert company.client.put(pair, json=chosen, headers=company.headers).status_code == 204
    [link] = [link for link in company.links()["links"] if link["chosen"]]
    assert (link["order"], link["codes"]) == ("none", 0)

    assert company.client.delete(pair, headers=company.headers).status_code == 204
    assert len(company.links()["links"]) == 3


def test_the_last_word_on_a_link_is_the_one_that_counts(chain):
    """«Non sono collegati» e poi una conferma: resta la conferma. Un codice scelto non si perde."""
    company, buy, store, _ = chain
    pair, handoff = f"{company.url}/{buy}/{store}", f"/v1/workspace/clients/{company.id}/process-handoffs/{buy}/{store}"
    company.client.put(pair, json={}, headers=company.headers)
    assert company.client.put(handoff, json={"state": "confirmed"}, headers=company.headers).status_code == 204
    assert company.links()["separate"] == []
    company.client.put(pair, json={"column": "Ordine", "other_column": "Rif. ordine"}, headers=company.headers)
    company.client.put(handoff, json={"state": "confirmed"}, headers=company.headers)
    assert [link["chosen"] for link in company.links()["links"] if link["to_process_id"] == store] == [True]


def test_a_refused_link_does_not_carry_the_effect_of_a_change(chain):
    company, buy, store, _ = chain
    after = f"/v1/workspace/bpmn-models/{buy}-bpmn/downstream-processes"
    assert len(company.client.get(after, headers=company.headers).json()["processes"]) == 2
    company.client.put(
        f"/v1/workspace/clients/{company.id}/process-handoffs/{buy}/{store}", json={"state": "rejected"}, headers=company.headers
    )
    assert company.client.get(after, headers=company.headers).json()["processes"] == []


@pytest.mark.parametrize("body", [
    {"column": "Rif. ordine"}, {"column": "Non c'è", "other_column": "Ordine"}, {"column": "Rif. ordine", "other_column": "Bolla"},
])
def test_a_column_that_is_not_there_is_refused(chain, body):
    company, buy, store, _ = chain
    assert company.client.put(f"{company.url}/{store}/{buy}", json=body, headers=company.headers).status_code == 422


def test_a_process_without_data_is_said_and_does_not_stop_the_others(chain):
    company, *_ = chain
    empty, waiting = company.process("Resi"), company.process("Reclami")
    company.log(waiting, "Reclamo", "Ordine", [("RE-10", 1, 2, "PO4501")], mapped=False)
    body = company.links()
    states = {item["process_id"]: item["state"] for item in body["processes"]}
    assert (states[empty], states[waiting]) == ("no_log", "not_mapped") and len(body["links"]) == 3
    assert company.client.put(f"{company.url}/{empty}/{waiting}", json={}, headers=company.headers).status_code == 404


def test_the_same_file_on_two_processes_is_not_a_passage(company):
    rows = [(f"RDA-{n}0", n, n + 2, f"PO{4500 + n}") for n in range(10)]
    for name in ("Acquisti", "Acquisti To-Be"):
        company.log(company.process(name), "Richiesta", "Ordine", rows)
    assert company.links()["links"] == []


def test_a_process_drawn_from_the_data_enters_the_map_where_its_source_is(chain):
    company, buy, store, _ = chain
    company.client.patch(
        f"/v1/workspace/processes/{buy}", json={"process_area": "Acquisti", "macro_processes": ["Procure to pay"]},
        headers=company.headers,
    )
    log_id = next(item["event_log_id"] for item in company.links()["processes"] if item["process_id"] == buy)
    drawn = company._post(f"/v1/workspace/event-logs/{log_id}/processes", {"name": "Acquisti dai dati", "column": None, "value": None})
    drawn_id = drawn["process"]["id"]
    process = company.client.get(f"/v1/workspace/processes/{drawn_id}", headers=company.headers).json()
    assert (process["process_area"], process["macro_processes"]) == ("Acquisti", ["Procure to pay"])

    pairs = {(link["from_process_id"], link["to_process_id"]) for link in company.links()["links"]}
    assert (drawn_id, store) in pairs
    # Gli stessi casi del processo da cui viene: non sono uno dopo l'altro.
    assert (drawn_id, buy) not in pairs and (buy, drawn_id) not in pairs


def test_another_tenant_sees_and_changes_nothing(chain):
    company, buy, store, _ = chain
    other = _tenant()
    seen = company.client.get(company.url, headers=other).json()
    assert seen == {"processes": [], "links": [], "separate": []}
    pair = f"{company.url}/{buy}/{store}"
    assert company.client.get(f"{pair}/cases", params={"finding": "after"}, headers=other).status_code == 404
    assert company.client.put(pair, json={}, headers=other).status_code == 404
    assert company.client.delete(pair, headers=other).status_code == 404
    assert len(company.links()["links"]) == 3


def test_a_process_of_another_client_is_refused(client, chain):
    company, buy, *_ = chain
    stranger = Company(client, company.headers, "Bianchi Spa")
    theirs = stranger.process("Magazzino")
    stranger.log(theirs, "Bolla", "Ordine", [(f"DDT-{n}0", n + 5, n + 6, f"PO{4500 + n}") for n in range(30)])
    assert client.put(f"{company.url}/{buy}/{theirs}", json={}, headers=company.headers).status_code == 404
    assert len(company.links()["links"]) == 3


def test_the_map_opens_again_without_reading_the_files(chain, monkeypatch):
    company, buy, *_ = chain
    first = company.links()

    def unreadable(*_args, **_kwargs):
        raise RuntimeError("file non leggibile")

    monkeypatch.setattr("backend.eventlog.process_links.workbench.run", unreadable)
    assert company.links() == first
    # Un processo nuovo con un file che non si legge non toglie gli altri dalla mappa.
    late = company.process("Resi")
    company_log = [(f"RESO-{n}0", n + 20, n + 21, f"PO{4500 + n}") for n in range(9)]
    monkeypatch.undo()
    company.log(late, "Reso", "Ordine", company_log)
    monkeypatch.setattr("backend.eventlog.process_links.workbench.run", unreadable)
    body = company.links()
    assert {item["process_id"]: item["state"] for item in body["processes"]}[late] == "failed"
    assert body["links"] == first["links"]


def test_what_a_change_in_a_process_reaches(chain):
    """M7: dai passaggi trovati nei dati, i processi che ricevono i casi, uno dopo l'altro."""
    company, buy, store, pay = chain

    def reached(process: str) -> list[dict]:
        model = company.client.get(f"/v1/workspace/processes/{process}", headers=company.headers).json()["bpmn_model_id"]
        answer = company.client.get(f"/v1/workspace/bpmn-models/{model}/downstream-processes", headers=company.headers)
        assert answer.status_code == 200, answer.text
        assert company.client.get(f"/v1/workspace/bpmn-models/{model}/downstream-processes", headers=_tenant()).status_code == 404
        return answer.json()["processes"]

    first, second = reached(buy)
    assert (first["process_id"], first["name"], first["from_name"], first["steps"]) == (store, "Magazzino", "Acquisti", 1)
    assert (first["linked"], first["after"], first["wait"]["typical"]) == (29, 29, 3 * 86400)
    # Ai pagamenti si arriva passando dal magazzino: due passaggi, non una freccia diretta.
    assert (second["process_id"], second["from_name"], second["steps"]) == (pay, "Magazzino", 2)
    assert [item["process_id"] for item in reached(store)] == [pay]
    assert reached(pay) == []
