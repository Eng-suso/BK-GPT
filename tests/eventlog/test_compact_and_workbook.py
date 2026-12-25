"""Il file conservato compresso senza perdere niente, e gli Excel letti come tabelle."""

import contextlib
import gzip
import io
import json
import os
from dataclasses import replace
from datetime import datetime, time, timedelta

import pytest
from openpyxl import Workbook
from sqlalchemy import select, update

from backend.eventlog import compact, limits
from backend.eventlog.compact import Compact, ContentTooLarge, compacted, opened, whole
from backend.eventlog.mapping import ColumnMapping, apply_mapping
from backend.eventlog.readers import EventLogFileError, TooManyRows, read_table, read_uploaded_table, uploaded_sheets
from backend.security import reset_current_tenant_id, set_current_tenant_id
from backend.workspace_storage import WorkspaceEventLog, WorkspaceEventLogPayload, workspace_connection
from tests.eventlog.test_eventlog_api import MAPPING, XES, _process, _tenant, _upload, client  # noqa: F401
from tests.eventlog.test_eventlog_import import ERP_CSV

CSV = ERP_CSV.encode()
ORDERS = [
    ["Ordine", "Creato", "Utente"],
    ["O1", datetime(2026, 1, 5, 9, 0), "anna"],
    ["O2", datetime(2026, 1, 6), "bruno"],
]
INVOICES = [["Fattura", "Ordine", "Registrata", "Importo"], ["F1", "O1", datetime(2026, 1, 9, 15, 30), 1200.5]]
LINKED = {
    "tables": [
        {"file": "erp.xlsx", "sheet": "Ordini", "type": "Ordine", "id": "Ordine", "resource": "Utente",
         "events": [{"column": "Creato", "activity": "Crea ordine"}]},
        {"file": "erp.xlsx", "sheet": "Fatture", "type": "Fattura", "id": "Fattura",
         "links": [{"column": "Ordine", "type": "Ordine"}],
         "events": [{"column": "Registrata", "activity": "Registra fattura"}]},
    ]
}


def _workbook(**sheets: list[list]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# --------------------------------------------------------------------------- #
# Compressione
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("payload", [b"", CSV, os.urandom(3_000_000), "è;ù\r\n".encode("utf-16") * 1000])
def test_what_is_kept_opens_identical_byte_for_byte(payload):
    kept = compacted(payload)

    assert whole(kept) == payload == opened(kept).read()
    assert kept.byte_size == len(payload)
    assert compacted(io.BytesIO(payload)) == kept  # da un file che si scorre, lo stesso risultato


def test_a_repetitive_export_takes_a_fraction_of_its_weight():
    kept = compacted(CSV * 5_000)
    assert len(kept.data) * 50 < kept.byte_size


def test_a_damaged_file_never_passes_for_the_original():
    kept = compacted(CSV * 100)
    damaged = bytearray(kept.data)
    damaged[len(damaged) // 2] ^= 0xFF
    with pytest.raises(Exception, match="(?i)corrupt|checksum|zstd"):
        whole(Compact(bytes(damaged), kept.byte_size))


def test_a_compression_that_does_not_come_back_equal_is_never_stored(monkeypatch):
    real = compact.zstd.ZstdCompressor

    class Wrong:
        def __init__(self, **_):
            self._real = real()

        def compress(self, chunk):
            return self._real.compress(chunk.replace(b"O", b"0"))

        def flush(self):
            return self._real.flush()

    monkeypatch.setattr(compact, "zstd", type("Z", (), {"ZstdCompressor": Wrong, "ZstdFile": compact.zstd.ZstdFile}))
    with pytest.raises(RuntimeError, match="non torna uguale"):
        compacted(b"O;1\n")


def test_a_file_is_read_only_up_to_the_limit():
    endless = io.BufferedReader(gzip.GzipFile(fileobj=io.BytesIO(gzip.compress(b"a;b\n" * 1_000_000))))
    with pytest.raises(ContentTooLarge):
        compacted(endless, 1000)
    with pytest.raises(ContentTooLarge):
        compacted(compacted(b"x" * 11), 10)


@pytest.mark.parametrize(("name", "payload"), [("a.csv", CSV), ("a.csv", CSV.decode().encode("utf-16")), ("a.xes", XES)])
def test_a_compressed_file_reads_like_the_original(name, payload):
    assert read_uploaded_table(name, compacted(payload)) == read_table(name, payload)


def test_a_log_with_too_many_events_is_refused_with_what_to_do():
    with pytest.raises(TooManyRows, match="più di 1.000 eventi.*dividilo"):
        read_uploaded_table("a.csv", b"a;b\n" + b"1;2\n" * 1_001, max_rows=1_000)
    assert len(read_uploaded_table("a.csv", b"a;b\n" + b"1;2\n" * 1_000, max_rows=1_000).rows) == 1_000


def test_the_weight_before_and_after_is_told_and_old_files_still_open(client):  # noqa: F811
    headers = _tenant()
    process_id = _process(client, headers)
    log = _upload(client, headers, process_id, payload=CSV * 50).json()
    assert log["byte_size"] == len(CSV) * 50 and log["stored_size"] * 5 < log["byte_size"]

    # Un file conservato prima della compressione: i byte del consulente, e nessuna indicazione.
    token = set_current_tenant_id(headers["X-DeliR-Tenant-ID"])
    try:
        with workspace_connection() as session:
            stored = session.scalars(select(WorkspaceEventLogPayload).where(WorkspaceEventLogPayload.event_log_id == log["id"])).one()
            assert stored.compression == "zstd" and len(stored.payload) == log["stored_size"]
            assert whole(Compact(stored.payload, 0)) == CSV * 50
            stored.payload, stored.compression = CSV * 50, None
            session.execute(update(WorkspaceEventLog).where(WorkspaceEventLog.id == log["id"]).values(stored_size=len(CSV) * 50))
    finally:
        reset_current_tenant_id(token)
    preview = client.get(f"/v1/workspace/event-logs/{log['id']}/preview", headers=headers).json()
    assert preview["row_count"] == log["row_count"]
    assert client.post(f"/v1/workspace/event-logs/{log['id']}/mapping", json={"mapping": MAPPING}, headers=headers).status_code == 200


# --------------------------------------------------------------------------- #
# Excel
# --------------------------------------------------------------------------- #


def test_a_sheet_reads_like_a_csv_with_dates_and_numbers_written_one_way():
    rows = [["Estratto il 5 gennaio"], [], ["Ordine", "Data", "Ora", "Importo", "Ok", None, "Durata"],
            [1200, datetime(2026, 1, 5), time(9, 30), 0.1 + 0.2, True, "x", timedelta(hours=30)],
            ["007", datetime(2026, 1, 5, 9, 30, 15), None, 1e6, False, None, None]]
    table = read_uploaded_table("erp.xlsx", _workbook(Note=[["solo una nota"]], Ordini=rows))

    assert table.header == ("Ordine", "Data", "Ora", "Importo", "Ok", "Colonna F", "Durata")
    assert table.rows == (
        ("1200", "2026-01-05", "09:30:00", "0.3", "true", "x", "108000"),
        ("007", "2026-01-05T09:30:15", "", "1000000", "false", "", ""),
    )
    assert (table.format, table.delimiter) == ("xlsx", None)


def test_the_sheets_with_a_table_are_listed_and_each_can_be_chosen():
    payload = _workbook(Ordini=ORDERS, Vuoto=[], Fatture=INVOICES)
    assert [(one.sheet, one.header[0], len(one.rows)) for one in uploaded_sheets(payload, 1)] == [
        ("Ordini", "Ordine", 1), ("Fatture", "Fattura", 1)
    ]
    assert read_uploaded_table("erp.xlsx", payload).header[0] == "Ordine"
    assert read_uploaded_table("erp.xlsx", payload, sheet="Fatture").rows == (("F1", "O1", "2026-01-09T15:30:00", "1200.5"),)
    with pytest.raises(EventLogFileError, match="Manca"):
        read_uploaded_table("erp.xlsx", payload, sheet="Manca")


@pytest.mark.parametrize("payload", [b"", b"PK\x03\x04rotto", CSV, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 100])
def test_a_file_that_is_not_a_workbook_is_refused(payload):
    with pytest.raises(EventLogFileError):
        read_uploaded_table("erp.xlsx", payload)


def test_a_workbook_without_tables_or_with_repeated_columns_says_why():
    with pytest.raises(EventLogFileError, match="fogli con una tabella"):
        read_uploaded_table("erp.xlsx", _workbook(Note=[["una nota"]]))
    with pytest.raises(EventLogFileError, match="stesso nome: Data"):
        read_uploaded_table("erp.xlsx", _workbook(A=[["Data", "Data"], ["1", "2"]]))


def test_a_workbook_goes_from_upload_to_analysis(client):  # noqa: F811
    headers = _tenant()
    process_id = _process(client, headers)
    log = _upload(client, headers, process_id, payload=_workbook(Ordini=ORDERS), name="erp.xlsx").json()
    assert (log["format"], log["columns"], log["row_count"], log["sheet"]) == ("xlsx", ORDERS[0], 2, None)

    mapping = {"case_id": ["Ordine"], "activity": ["Utente"], "end": "Creato"}
    mapped = client.post(f"/v1/workspace/event-logs/{log['id']}/mapping", json={"mapping": mapping}, headers=headers)
    assert mapped.status_code == 200, mapped.text
    assert mapped.json()["quality"]["events"] == 2 and mapped.json()["quality"]["issues"] == []
    assert _upload(client, headers, process_id, payload=_workbook(Ordini=ORDERS), name="b.xlsx", delimiter=";").status_code == 415


def test_two_sheets_of_a_workbook_are_two_logs(client):  # noqa: F811
    headers = _tenant()
    process_id = _process(client, headers)
    payload = _workbook(Ordini=ORDERS, Fatture=INVOICES)
    orders = _upload(client, headers, process_id, payload=payload, name="erp.xlsx", sheet="Ordini")
    invoices = _upload(client, headers, process_id, payload=payload, name="erp.xlsx", sheet="Fatture")
    again = _upload(client, headers, process_id, payload=payload, name="erp.xlsx", sheet="Fatture")

    assert (orders.status_code, invoices.status_code, again.status_code) == (201, 201, 200)
    assert orders.json()["id"] != invoices.json()["id"] == again.json()["id"]
    assert client.get(f"/v1/workspace/event-logs/{invoices.json()['id']}/preview", headers=headers).json()["columns"][0] == "Fattura"
    assert _upload(client, headers, process_id, sheet="Ordini").status_code == 415  # un CSV non ha fogli


def test_the_sheets_of_a_workbook_become_linked_tables(client):  # noqa: F811
    headers = _tenant()
    process_id = _process(client, headers)
    payload = _workbook(Ordini=ORDERS, Fatture=INVOICES)
    files = [("files", ("erp.xlsx", payload))]
    seen = client.post("/v1/workspace/event-log-tables/columns", files=files, headers=headers)
    assert [(one["file"], one["sheet"], one["columns"][0]) for one in seen.json()] == [
        ("erp.xlsx", "Ordini", "Ordine"), ("erp.xlsx", "Fatture", "Fattura")
    ]

    log = client.post(
        f"/v1/workspace/processes/{process_id}/event-log-tables", files=files, data={"choices": json.dumps(LINKED)}, headers=headers
    )
    assert log.status_code == 201, log.text
    assert log.json()["format"] == "linked-tables" and log.json()["row_count"] == 3
    kept = client.get(f"/v1/workspace/event-logs/{log.json()['id']}/tables", headers=headers).json()
    assert [one["sheet"] for one in kept["tables"]] == ["Ordini", "Fatture"]

    mapping = {"case_id": ["Ordine"], "activity": ["ocel:activity"], "timestamp": "ocel:timestamp", "resource": "Utente"}
    mapped = client.post(f"/v1/workspace/event-logs/{log.json()['id']}/mapping", json={"mapping": mapping}, headers=headers).json()
    assert (mapped["quality"]["cases"], mapped["quality"]["events"]) == (2, 3)


def test_the_limits_of_this_machine_are_told(client):  # noqa: F811
    limits = client.get("/v1/workspace/event-log-limits", headers=_tenant()).json()
    assert limits.keys() == {"table", "xlsx", "xlsx_rows", "xes", "ocel", "linked", "events"}
    assert all(value > 0 for value in limits.values())


@pytest.mark.parametrize(("name", "megabytes", "lane"), [("a.csv", 20, "event_log"), ("a.csv", 26, "large_event_log"), ("a.xlsx", 2, "event_log"), ("a.xlsx", 3, "large_event_log"), ("a.xlsx + 1.zip", 3, "large_event_log")])
def test_a_workbook_gets_the_memory_of_what_it_contains(monkeypatch, name, megabytes, lane):
    """20 MB di Excel sono 200 MB di tabella: con la memoria dei file consueti non si aprirebbe."""
    asked = []

    def read(task, payload, **_):
        asked.append(task)
        return iter([{"format": "csv", "delimiter": ";"}, {"header": ["a", "b"], "breaks": []}])

    monkeypatch.setattr("backend.eventlog.readers.confined.read", read)
    with contextlib.suppress(KeyError):  # di un pacchetto qui conta solo dove si legge
        read_uploaded_table(name, Compact(b"", megabytes * 1024 * 1024))
    assert asked == [lane]


# --------------------------------------------------------------------------- #
# Casi emersi dalla revisione
# --------------------------------------------------------------------------- #


def test_a_sheet_with_repeated_titles_does_not_hide_the_others():
    payload = _workbook(Ordini=ORDERS, Riepilogo=[["Totale", "Totale"], [1, 2]])

    assert [one.sheet for one in uploaded_sheets(payload, 1)] == ["Ordini", "Riepilogo"]
    assert len(read_uploaded_table("erp.xlsx", payload, sheet="Ordini").rows) == 2
    with pytest.raises(EventLogFileError, match="Totale"):
        read_uploaded_table("erp.xlsx", payload, sheet="Riepilogo")


def test_row_numbers_are_the_ones_excel_shows():
    rows = [["Estrazione di gennaio"], [], ["Ordine", "Passo", "Fine"], ["O1", "Crea", "2026-01-05T09:00:00"], [], [], ["O2", "Crea", "ieri"]]
    table = read_uploaded_table("erp.xlsx", _workbook(Ordini=rows))
    mapping = ColumnMapping.model_validate({"case_id": ["Ordine"], "activity": ["Passo"], "end": "Fine"})
    log, quality = apply_mapping(table, mapping, source_name="erp.xlsx")

    assert list(table.lines()) == [4, 7]
    assert [(issue.code, issue.rows) for issue in quality.issues if issue.excludes_rows] == [("unreadable_timestamp", [7])]
    assert table.cell(log.events[0], 0) == "O1"


def test_linked_tables_say_the_row_of_the_sheet(client):  # noqa: F811
    headers = _tenant()
    titled = [["Ordini di gennaio"], [], *ORDERS]
    sent = client.post(
        f"/v1/workspace/processes/{_process(client, headers)}/event-log-tables",
        files=[("files", ("erp.xlsx", _workbook(Ordini=titled, Fatture=INVOICES)))], data={"choices": json.dumps(LINKED)}, headers=headers,
    ).json()
    said = {cell for row in sent["preview"]["sample_rows"] for cell in row if ", riga " in cell}
    assert said == {"erp.xlsx · Ordini, riga 4", "erp.xlsx · Ordini, riga 5", "erp.xlsx · Fatture, riga 2"}


def test_a_log_analysed_before_keeps_counting_people_as_its_report_says(client):  # noqa: F811
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers)).json()["id"]
    now = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": MAPPING}, headers=headers).json()
    assert now["event_log"]["mapping"]["nobody"] is None

    # Un mapping salvato prima che si potesse dire quali valori non sono persone.
    token = set_current_tenant_id(headers["X-DeliR-Tenant-ID"])
    try:
        with workspace_connection() as session:
            row = session.get_one(WorkspaceEventLog, log_id)
            row.mapping_json = json.dumps({name: value for name, value in json.loads(row.mapping_json).items() if name != "nobody"})
    finally:
        reset_current_tenant_id(token)
    before = client.get(f"/v1/workspace/event-logs/{log_id}/analysis", headers=headers).json()
    assert before["event_log"]["mapping"]["nobody"] == []


def test_a_stored_log_opens_even_over_the_limit_of_today(client, monkeypatch):  # noqa: F811
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]
    monkeypatch.setitem(limits._BY_MACHINE, 16, replace(limits.current(), events=2))

    assert client.get(f"/v1/workspace/event-logs/{log_id}/preview", headers=headers).status_code == 200
    refused = _upload(client, headers, process_id, payload=CSV + b"\n")
    assert refused.status_code == 415 and "più di 2 eventi" in refused.json()["error"]["message"]
