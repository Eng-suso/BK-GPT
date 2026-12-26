"""ONB-8: «Riordina» dalle API su PostgreSQL: coda, correzioni, download, e che cosa si rifiuta."""

from __future__ import annotations

import io
import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.app import app  # noqa: E402
from backend.security import acting_as  # noqa: E402
from backend.workers import source_worker  # noqa: E402
from backend.workspace_services.evidence import tidy  # noqa: E402
from backend.workspace_storage import WorkspaceSource, WorkspaceSourceTidy, WorkspaceSourceTidyRow  # noqa: E402
from tests.evidence.diary import Reader, small_diary  # noqa: E402
from tests.evidence.messy_diary import CSV_FACTS, FACTS, MESSY_CSV, messy_workbook  # noqa: E402


class Office:
    """Un account con un diario caricato e letto."""

    def __init__(self) -> None:
        self.tenant = f"riordino-{uuid.uuid4().hex[:10]}"
        self.http = TestClient(app, headers={"X-DeliR-Tenant-ID": self.tenant})
        client = self.http.post("/v1/workspace/clients", json={"name": "Officina"}).json()["id"]
        self.project = self.http.post("/v1/workspace/projects", json={"client_id": client, "name": "Ordini"}).json()["id"]
        self.source = self.upload("diario.xlsx", small_diary())

    def upload(self, name: str, payload: bytes) -> str:
        answer = self.http.post(
            f"/v1/workspace/projects/{self.project}/sources/upload", files={"file": (name, payload)},
            data={"roles": '["process_evidence"]', "retention": "persistent"},
        )
        assert answer.status_code < 300, answer.text
        self.work()
        return answer.json()["id"]

    def work(self) -> None:
        while source_worker.drain_once(5, only_tenant_id=self.tenant):
            pass

    def call(self, verb: str, path: str = "", body: Any = None, status: int | None = None, source: str | None = None) -> Any:
        answer = self.http.request(verb, f"/v1/workspace/sources/{source or self.source}/tidy{path}", json=body)
        assert answer.status_code == status if status else answer.status_code < 300, answer.text
        return answer.json() if "json" in answer.headers.get("content-type", "") else answer.content

    def tidy(self, titles: list[str] | None = None) -> dict:
        self.call("POST", body={"titles": titles or []})
        self.work()
        return self.call("GET")

    def segments(self, source: str) -> list[dict]:
        with acting_as(self.tenant):
            return wd.list_evidence_segments(source)

    def rows(self, only: str = "kept") -> list[dict]:
        return self.call("GET", f"/rows?only={only}&limit=100")["rows"]


@pytest.fixture
def model(monkeypatch) -> Reader:
    reader = Reader()
    monkeypatch.setattr(tidy, "llm_run", reader)
    return reader


@pytest.fixture
def office(model) -> Office:
    return Office()


def test_a_diary_is_tidied_in_the_background_and_every_value_shows_its_cell(office):
    assert office.call("GET")["status"] == "none" and office.call("GET")["available"]
    assert office.call("POST", body={}, status=202)["status"] == "pending"
    # A meta' lavoro non se ne chiede un altro.
    office.call("POST", body={}, status=409)
    office.work()
    state = office.call("GET")
    assert state["status"] == "done" and state["rows"] == len(office.rows()) > 5
    assert [column["title"] for column in state["columns"]] == ["Data", "Problema", "Ore perse", "Colore"]
    row = next(one for one in office.rows() if "4501" in one["values"].get("c2", ""))
    assert row["origins"]["c2"] == [{"ref": "'settembre 2026'!B3", "text": "Rossi chiama: manca il disegno per l'ordine 4501"}]
    assert [one["number"] for one in office.rows()] == list(range(1, state["rows"] + 1))


def test_the_consultant_corrects_removes_restores_adds_and_downloads(office):
    kept = office.tidy()["rows"]
    row = next(one for one in office.rows() if "4502" in one["values"].get("c2", ""))
    office.call("PUT", f"/rows/{row['id']}", {"values": {"c1": "2026-09-08", "c3": "1.50"}})
    changed = next(one for one in office.rows() if one["id"] == row["id"])
    assert changed["values"] == {"c1": "2026-09-08", "c2": row["values"]["c2"], "c3": "1.5"} and changed["edited"]
    # Un valore svuotato sparisce dalla riga.
    office.call("PUT", f"/rows/{row['id']}", {"values": {"c3": ""}})
    assert "c3" not in next(one for one in office.rows() if one["id"] == row["id"])["values"]

    other = next(one for one in office.rows() if "4503" in one["values"].get("c2", ""))
    office.call("PUT", f"/rows/{other['id']}/removed", {"removed": True})
    assert [one["id"] for one in office.rows("removed")] == [other["id"]] and office.call("GET")["rows"] == kept - 1
    # I numeri si richiudono: sono quelli della tabella che si scarica.
    assert [one["number"] for one in office.rows()] == list(range(1, kept))
    office.call("PUT", f"/rows/{other['id']}/removed", {"removed": False})

    office.call("POST", "/rows", {"values": {"c1": "2026-12-01", "c2": "=1+1"}})
    assert office.rows()[-1]["values"] == {"c1": "2026-12-01", "c2": "=1+1"} and office.rows()[-1]["origins"] == {}
    office.call("PUT", "/columns", {"columns": [
        {"key": "c1", "title": "Giorno"}, {"key": "c2", "title": "Che cosa"}, {"key": "c3", "title": "Ore"}, {"key": "color", "title": "Urgente"}]})

    answer = office.http.get(f"/v1/workspace/sources/{office.source}/tidy/export")
    assert "diario-riordinato.xlsx" in answer.headers["content-disposition"]
    book = load_workbook(io.BytesIO(answer.content))
    data = [[cell.value for cell in line] for line in book["Dati"].iter_rows()]
    assert data[0] == ["Giorno", "Che cosa", "Ore", "Urgente", "Celle di origine"]
    assert len(data) == kept + 2 and data[-1][1] == "=1+1"
    assert next(line for line in data if "4503" in str(line[1]))[3] == "sfondo rosso"


def test_the_doubts_are_closed_by_saving_the_row_or_all_together_by_reason(office, monkeypatch):
    real = tidy.llm_run

    def careless(*, output, messages, **rest):
        answer = real(output=output, messages=messages, **rest)
        for row in getattr(answer, "rows", []):
            for cell in row.cells:
                cell.value = cell.value if cell.column != "c2" else f"Riassunto di {cell.value}"
        return answer

    monkeypatch.setattr(tidy, "llm_run", careless)
    state = office.tidy()
    assert state["doubts"] == {"reworded": state["to_check"]} and state["to_check"] > 4
    first, second, *_ = office.rows("to_check")
    # Salvare un valore com'e' lo conferma.
    office.call("PUT", f"/rows/{first['id']}", {"values": {"c2": first["values"]["c2"]}})
    office.call("PUT", f"/rows/{second['id']}", {"values": {"c2": "Come dico io"}})
    left = office.call("GET")
    assert left["to_check"] == state["to_check"] - 2 == office.call("GET", "/rows?only=to_check")["total"]
    # Una riga tolta non chiede piu' niente.
    office.call("PUT", f"/rows/{office.rows('to_check')[0]['id']}/removed", {"removed": True})
    assert office.call("GET")["to_check"] == left["to_check"] - 1
    office.call("POST", "/confirm", {"doubt": "reworded"})
    assert office.call("GET")["to_check"] == 0 and office.call("GET")["doubts"] == {}


def test_what_no_row_carries_is_listed_page_by_page(office, monkeypatch):
    monkeypatch.setattr(tidy, "MAX_BLOCKS", 1)
    monkeypatch.setattr(tidy, "BLOCK_CHARS", 200)
    state = office.tidy()
    assert state["unplaced"] >= state["left_out"] > 2
    page = office.call("GET", "/unplaced?offset=1&limit=2")
    assert page["total"] == state["unplaced"] and len(page["cells"]) == 2 and page["cells"][0]["text"]


def test_a_failure_keeps_the_table_of_before_and_can_be_asked_again(office, model, monkeypatch):
    before = office.tidy()

    def broken(**_):
        raise RuntimeError("il modello non risponde: chiave sk-segreta")

    monkeypatch.setattr(tidy, "llm_run", broken)
    office.call("POST", body={})
    for _ in range(4):
        with acting_as(office.tenant), wd.workspace_connection() as session:
            session.get_one(WorkspaceSourceTidy, office.source).next_attempt_at = "2000-01-01T00:00:00+00:00"
        office.work()
    state = office.call("GET")
    assert state["status"] == "failed" and state["rows"] == before["rows"]
    # Il guasto resta nei log: a schermo non arrivano dettagli del fornitore.
    assert "sk-segreta" not in state["error"] and "Riprova" in state["error"]
    office.call("PUT", f"/rows/{office.rows()[0]['id']}", {"values": {"c2": "Ancora correggibile"}})
    monkeypatch.setattr(tidy, "llm_run", model)
    assert office.tidy(["Data", "Nota"])["status"] == "done"


def test_only_a_sheet_that_was_read_can_be_tidied(office):
    note = office.upload("nota.txt", b"Gli ordini li approva il CFO.")
    assert office.call("GET", source=note) == {**office.call("GET", source=note), "available": False, "status": "none"}
    office.call("POST", body={}, status=409, source=note)
    for path in ("/rows", "/unplaced", "/export"):
        office.call("GET", path, status=404, source=note)
        office.call("GET", path, status=404)
    table = office.upload("ordini.csv", "Ordine;Problema\n4501;manca disegno\n".encode())
    office.call("POST", body={}, source=table)
    office.work()
    assert office.call("GET", "/rows", source=table)["rows"][0]["origins"]["c2"][0]["ref"] == "R1"


def test_the_first_line_of_a_csv_diary_is_not_lost(office):
    diary = office.upload("diario.csv", "lun 7;Rossi: manca il disegno\nmar 8;tutto bene\n".encode())
    cells = {segment["ref"]: segment["text"] for segment in office.segments(diary)}
    assert cells["R1"] == "lun 7; Rossi: manca il disegno"


def test_a_sheet_with_more_loose_cells_than_postgres_parameters_is_still_downloaded(office):
    """Oltre 65.535 riferimenti in una lettura sola: un parametro, non uno per cella."""
    office.tidy()
    with acting_as(office.tenant), wd.workspace_connection() as session:
        tidied = session.get(WorkspaceSourceTidy, office.source)
        tidied.unplaced_json = json.dumps([*json.loads(tidied.unplaced_json), *(f"Foglio!Z{n}" for n in range(70_000))])
    assert load_workbook(io.BytesIO(office.call("GET", "/export"))).sheetnames


@pytest.mark.parametrize(("verb", "path", "body"), [
    ("POST", "", {"titles": ["Data", "data"]}),
    ("POST", "", {"titles": [" "]}),
    ("POST", "", {"titles": ["x" * 81]}),
    ("POST", "", {"titles": [f"c{n}" for n in range(13)]}),
    ("POST", "", {"titles": ["a\u0000b"]}),
    ("POST", "", {"titles": [], "tenant_id": "altro"}),
    ("POST", "/rows", {"values": {"c1": {"$ne": 1}}}),
    ("POST", "/rows", {"values": {"__proto__": "x"}}),
    ("POST", "/rows", {"values": {"c2": "a\u0007"}}),
    ("POST", "/rows", {"values": {"c2": "x" * 32_768}}),
    ("PUT", "/rows/0", {"values": {}}),
    ("PUT", "/rows/2147483648", {"values": {}}),
    ("PUT", "/rows/1/removed", {"removed": "forse"}),
    ("PUT", "/columns", {"columns": []}),
    ("PUT", "/columns", {"columns": [{"key": "c1", "title": "A"}, {"key": "c2", "title": "a"}]}),
    ("PUT", "/columns", {"columns": [{"key": "c1", "title": "A"}, {"key": "c1", "title": "B"}]}),
    ("POST", "/confirm", {}),
    ("POST", "/confirm", {"doubt": "tutto"}),
    ("GET", "/rows?limit=101", None),
    ("GET", "/rows?offset=-1", None),
    ("GET", "/rows?only=tutte", None),
    ("GET", "/unplaced?offset=99999999999", None),
    ("GET", "/export?language=xx", None),
])
def test_a_malformed_request_is_refused_before_touching_the_table(office, verb, path, body):
    office.call(verb, path, body, status=422)


def test_a_value_that_does_not_fit_its_column_is_refused_with_its_name(office):
    office.tidy()
    row = office.rows()[0]["id"]
    for values, words in (({"c1": "ieri"}, "Data"), ({"c1": "2026-02-30"}, "Data"), ({"c3": "due"}, "Ore perse"),
                          ({"c12": "x"}, "Ricarica"), ({"c1": "", "c2": "", "c3": ""}, "Rimuovi")):
        answer = office.http.put(f"/v1/workspace/sources/{office.source}/tidy/rows/{row}", json={"values": values})
        assert answer.status_code == 409 and words in answer.text, values
    office.call("POST", "/rows", {"values": {"c2": "  "}}, status=409)
    office.call("PUT", "/columns", {"columns": [{"key": "c1", "title": "Solo una"}]}, status=409)
    office.call("PUT", "/rows/2147483647", {"values": {"c2": "x"}}, status=404)


def test_another_account_sees_and_changes_nothing(office):
    office.tidy()
    row = office.rows()[0]
    stranger = TestClient(app, headers={"X-DeliR-Tenant-ID": f"estraneo-{uuid.uuid4().hex[:8]}"})
    base = f"/v1/workspace/sources/{office.source}/tidy"
    for verb, path, body in (
        ("GET", "", None), ("GET", "/rows", None), ("GET", "/unplaced", None), ("GET", "/export", None), ("POST", "", {}),
        ("POST", "/rows", {"values": {"c2": "Preso"}}), ("PUT", f"/rows/{row['id']}", {"values": {"c2": "Preso"}}),
        ("PUT", f"/rows/{row['id']}/removed", {"removed": True}), ("POST", "/confirm", {"doubt": "reworded"}),
        ("PUT", "/columns", {"columns": [{"key": "c1", "title": "Preso"}]}),
    ):
        answer = stranger.request(verb, base + path, json=body)
        assert answer.status_code == 404 and "4501" not in answer.text, (verb, path)
    # Nello stesso account, la riga di un file non si raggiunge da un altro.
    other = office.upload("altro.csv", b"Nota\nciao\n")
    office.call("POST", body={}, source=other)
    office.work()
    office.call("PUT", f"/rows/{row['id']}", {"values": {"c2": "Preso"}}, status=404, source=other)
    assert office.rows()[0] == row


def test_the_database_itself_keeps_the_two_tables_apart(office):
    from sqlalchemy import text

    office.tidy()
    with acting_as(f"estraneo-{uuid.uuid4().hex[:8]}"), wd.workspace_connection() as session:
        for table in ("workspace_source_tidies", "workspace_source_tidy_rows"):
            assert session.scalar(text(f"SELECT count(*) FROM {table} WHERE source_id = :s"), {"s": office.source}) == 0


def test_deleting_the_file_deletes_its_table(office):
    from sqlalchemy import delete, func, select

    office.tidy()
    with acting_as(office.tenant), wd.workspace_connection() as session:
        session.execute(delete(WorkspaceSource).where(WorkspaceSource.id == office.source))
        assert session.scalar(select(func.count()).select_from(WorkspaceSourceTidyRow)) == 0


@pytest.mark.parametrize(("name", "payload", "facts"), [("confuso.xlsx", messy_workbook(), FACTS), ("confuso.csv", MESSY_CSV, CSV_FACTS)])
def test_un_diario_confuso_arriva_intero_nel_file_scaricato(model, name, payload, facts):
    """Sette fogli tenuti male, o un CSV senza intestazioni: ogni annotazione e' in una riga o fra quelle non riportate."""
    office = Office()
    source = office.upload(name, payload)
    office.call("POST", body={"titles": []}, source=source)
    office.work()
    assert office.call("GET", source=source)["status"] == "done"
    rows = office.call("GET", "/rows?limit=100", source=source)["rows"]
    placed = {origin["ref"] for row in rows for origins in row["origins"].values() for origin in origins}
    left = {cell["ref"] for cell in office.call("GET", "/unplaced?limit=100", source=source)["cells"]}
    assert {fact.ref for fact in facts} <= placed | left

    book = load_workbook(io.BytesIO(office.call("GET", "/export", source=source)))
    written = " ".join(str(cell.value) for sheet in book for line in sheet.iter_rows() for cell in line if cell.value is not None)
    assert [fact.word for fact in facts if fact.word not in written] == []


def test_senza_credito_del_modello_il_file_resta_in_coda_e_riprende_da_solo(monkeypatch):
    """Il credito finito non e' colpa del file: niente tabella a meta', e quando torna non serve richiederla."""
    office = Office()

    def exhausted(**_: Any) -> Any:
        raise RuntimeError("Error code: 429 - {'error': {'code': 'credit_balance_exhausted', 'type': 'insufficient_quota'}}")

    monkeypatch.setattr(tidy, "llm_run", exhausted)
    state = office.tidy()
    assert (state["status"], state["rows"], state["error"]) == ("pending", 0, "Riordino non riuscito. Riprova tra poco.")
    office.call("POST", body={"titles": []}, status=409)

    monkeypatch.setattr(tidy, "llm_run", Reader())
    with acting_as(office.tenant), wd.workspace_connection() as session:
        session.get(WorkspaceSourceTidy, office.source).next_attempt_at = "2026-01-01T00:00:00+00:00"
    office.work()
    assert office.call("GET")["status"] == "done"
