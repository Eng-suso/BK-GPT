"""Piu' tabelle di un gestionale lette come un log solo: i conti si fanno a mano su quattro righe."""

import json
import zipfile
from io import BytesIO

import pytest
from pydantic import ValidationError

from backend.eventlog.linked_tables import LinkedTables, LinkedTablesError, packed, unpacked
from backend.eventlog.mapping import ColumnMapping, apply_mapping
from backend.eventlog.readers import read_table, read_uploaded_table, stream_values

ORDERS = b"numero;cliente;creato;importo\nO1;ACME;05/01/2026;1.000,50\nO2;BETA;06/01/2026;200\n;ACME;07/01/2026;1\n"
INVOICES = (
    b"fattura;ordine;emessa;pagata;chi\n"
    b"F1;O1;07/01/2026;10/01/2026;anna\nF2;O1;08/01/2026;;bruno\nF3;O9;09/01/2026;mai;anna\n"
)
FILES = [("ordini.csv", ORDERS), ("fatture.csv", INVOICES)]
CHOICES = {
    "tables": [
        {"file": "ordini.csv", "type": "Ordine", "id": "numero", "links": [{"column": "cliente", "type": "Cliente"}],
         "events": [{"column": "creato", "activity": "Crea ordine"}], "attributes": [{"column": "importo", "name": "importo", "type": "number"}], "dates": {"creato": "%d/%m/%Y"}},
        {"file": "fatture.csv", "type": "Fattura", "id": "fattura", "links": [{"column": "ordine", "type": "Ordine"}], "resource": "chi",
         "events": [{"column": "emessa", "activity": "Emetti fattura"}, {"column": "pagata", "activity": "Paga fattura"}],
         "dates": {"emessa": "%d/%m/%Y", "pagata": "%d/%m/%Y"}},
    ],
    "numbers": {"decimal": ",", "thousands": "."},
}
MAPPING = {"activity": ("ocel:activity",), "timestamp": "ocel:timestamp", "resource": "chi"}


def _choices(**changes) -> LinkedTables:
    return LinkedTables.model_validate({**CHOICES, **changes})


def _table(files=FILES, choices=None):
    return read_table("ordini.zip", packed(files, choices or _choices()))


def _case(events, case):
    return [(event.activity, event.resource) for event in events if event.case_id == case]


def test_an_order_is_seen_with_the_dates_of_its_invoices():
    log, report = apply_mapping(_table(), ColumnMapping(case_id=("Ordine",), **MAPPING))
    assert _case(log.events, "O1") == [
        ("Crea ordine", None), ("Emetti fattura", "anna"), ("Paga fattura", "anna"), ("Emetti fattura", "bruno")]
    assert _case(log.events, "O2") == [("Crea ordine", None)]
    # La riga senza numero, la fattura di un ordine che non c'e' (legame e, da qui, i suoi eventi) e «mai», che non e' una data.
    assert {issue.code: issue.count for issue in report.issues} == {
        "row_without_id": 1, "event_link_to_nowhere": 1, "object_link_to_nowhere": 1, "event_without_date": 1, "outside_viewpoint": 1}
    assert {one.name: (one.objects, one.events) for one in report.objects} == {"Ordine": (2, 5), "Cliente": (2, 2), "Fattura": (3, 4)}


def test_an_invoice_has_its_own_view_of_the_same_file():
    log, _ = apply_mapping(_table(), ColumnMapping(case_id=("Fattura",), **MAPPING))
    assert {case: [name for name, _ in _case(log.events, case)] for case in log.cases()} == {
        "F1": ["Emetti fattura", "Paga fattura"], "F2": ["Emetti fattura"], "F3": ["Emetti fattura"]}


def test_numbers_and_dates_leave_the_format_of_the_file_and_every_event_says_its_row():
    table = _table()
    first = dict(zip(table.header, table.rows[0], strict=True))
    assert (first["ocel:timestamp"], first["Ordine · importo"], first["Riga di origine"]) == (
        "2026-01-05T00:00:00+01:00", "1000.5", "ordini.csv, riga 2")


def test_the_isolated_reader_gives_the_same_table():
    package = packed(FILES, _choices())
    assert read_uploaded_table("ordini.zip", package).rows == read_table("ordini.zip", package).rows


def test_the_reader_answers_with_the_tables_not_with_the_joined_log():
    rows = [f"{n:07},C1,2026-01-05,1" for n in range(5_000)]
    package = packed([("ordini.csv", "\n".join(["numero,cliente,creato,importo", *rows]).encode()), FILES[1]], _choices())
    assert sum(len(json.dumps(value)) for value in stream_values("ordini.zip", package, None)) < 2 * len(package)


def test_the_weight_of_the_package_is_the_weight_of_its_tables():
    table = b"a,b\n" + b"1,2\n" * 10_000
    assert len(packed([("t.csv", table)], _choices())) > len(table)


def test_a_table_of_steps_names_them_in_a_column():
    steps = b"ordine,passo,quando\nO1,Approva,2026-01-05\nO1,,2026-01-06\nO2,Rifiuta,2026-01-07\n"
    choices = LinkedTables.model_validate({"tables": [
        {"file": "passi.csv", "links": [{"column": "ordine", "type": "Ordine"}], "events": [{"column": "quando", "activity_column": "passo"}]}]})
    log, report = apply_mapping(_table([("passi.csv", steps)], choices), ColumnMapping(
        case_id=("Ordine",), activity=("ocel:activity",), timestamp="ocel:timestamp"))
    assert [(event.case_id, event.activity) for event in log.events] == [("O1", "Approva"), ("O2", "Rifiuta")]
    assert [(issue.code, issue.count) for issue in report.issues] == [("event_without_activity", 1)]


def test_the_same_code_in_two_tables_is_two_objects():
    choices = _choices()
    files = [("ordini.csv", ORDERS), ("fatture.csv", INVOICES.replace(b"F1;", b"O1;"))]
    _, report = apply_mapping(_table(files, choices), ColumnMapping(case_id=("Ordine",), **MAPPING))
    assert {one.name: one.objects for one in report.objects} == {"Ordine": 2, "Cliente": 2, "Fattura": 3}


def test_the_files_stay_as_they_were_and_the_package_is_the_same_every_time():
    package = packed(FILES, _choices())
    assert package == packed(FILES, _choices())
    assert unpacked(package) == (_choices(codes_alike=True), FILES)


def test_a_log_kept_before_the_rule_on_codes_still_tells_them_apart():
    old = BytesIO()
    with zipfile.ZipFile(old, "w") as archive:
        archive.writestr("delir.json", json.dumps({"tables": [
            {"file": "passi.csv", "links": [{"column": "ordine", "type": "Ordine"}], "events": [{"column": "quando", "activity": "Passo"}]}]}))
        archive.writestr("0.csv", "ordine;quando\n0012;2026-01-05\n12;2026-01-06\n")
    choices, files = unpacked(old.getvalue())
    before, now = read_table("x.zip", old.getvalue()), read_table("x.zip", packed(files, choices))
    assert [len({one.id for one in table.linked.source.objects}) for table in (before, now)] == [2, 1]


@pytest.mark.parametrize(("change", "message"), [
    ({"tables": []}, "at least 1"),
    ({"tables": [{"file": "a.csv", "type": "A", "events": []}]}, "colonna del suo codice"),
    ({"tables": [{"file": "a.csv", "events": [{"column": "d", "activity": "X"}]}]}, "almeno un oggetto"),
    ({"tables": [{"file": "a.csv", "type": "A", "id": "a"}]}, "almeno una colonna con la data"),
    ({"tables": [{"file": "a.csv", "type": "A", "id": "a", "events": [{"column": "d"}]}]}, "nome dell'attività"),
    ({"timezone": "Marte/Olympus"}, "fuso orario sconosciuto"),
    ({"tables": [{**CHOICES["tables"][0], "attributes": [{"column": "importo", "name": "X"}, {"column": "cliente", "name": "X"}]}]}, "stesso nome"),
    ({"tables": [{**CHOICES["tables"][0], "attributes": [{"column": "importo", "name": "Riga di origine"}]}]}, "stesso nome"),
    ({"tables": [CHOICES["tables"][0], {**CHOICES["tables"][0], "file": "b.csv"}]}, "lo stesso oggetto"),
    ({"tables": [CHOICES["tables"][0], CHOICES["tables"][0]]}, "stesso nome di file"),
])
def test_choices_that_say_too_little_are_refused(change, message):
    with pytest.raises(ValidationError, match=message):
        _choices(**change)


def test_a_missing_column_is_named():
    with pytest.raises(LinkedTablesError, match="ordini.csv: colonne non presenti nel file: cliente"):
        _table([("ordini.csv", ORDERS.replace(b"cliente", b"altro")), FILES[1]])


@pytest.mark.parametrize("content", [b"non uno zip", b"PK\x03\x04rotto", b""])
def test_a_broken_package_is_refused(content):
    with pytest.raises(LinkedTablesError):
        read_table("x.zip", content)


def test_a_package_without_its_tables_is_refused():
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("delir.json", json.dumps(CHOICES))
    with pytest.raises(LinkedTablesError):
        read_table("x.zip", out.getvalue())


def _joined_log(files, *tables):
    spec = LinkedTables.model_validate({"tables": list(tables)})
    return read_table("x.zip", packed(files, spec)).linked.source


def test_a_line_is_known_by_its_order_and_its_number():
    lines = b"ordine;riga;creata\n45;1;2026-01-05\n45;2;2026-01-05\n46;1;2026-01-06\n;1;2026-01-06\n"
    picked = b"ordine;riga;presa\n45;2;2026-01-07\n0046;1;2026-01-08\n"
    log = _joined_log(
        [("righe.csv", lines), ("prelievi.csv", picked)],
        {"file": "righe.csv", "type": "Riga", "id": "ordine", "line": "riga", "links": [{"column": "ordine", "type": "Ordine"}],
         "events": [{"column": "creata", "activity": "Crea"}]},
        {"file": "prelievi.csv", "links": [{"column": "ordine", "line": "riga", "type": "Riga"}, {"column": "ordine", "type": "Ordine"}],
         "events": [{"column": "presa", "activity": "Preleva"}]},
    )
    assert [one.id for one in log.objects if one.type == "Riga"] == ["45/1", "45/2", "46/1"]
    assert [[link.target for link in event.links] for event in log.events if event.type == "Preleva"] == [["45/2", "45"], ["46/1", "46"]]


@pytest.mark.parametrize("orders, linked", [
    (b"numero;creato\n12;2026-01-05\n", [["12"], ["12"]]),
    # La tabella degli ordini li distingue: sono due ordini.
    (b"numero;creato\n12;2026-01-05\n0012;2026-01-05\n", [["12"], ["0012"]]),
])
def test_the_same_code_written_in_two_ways_is_one_object(orders, linked):
    log = _joined_log(
        [("ordini.csv", orders), ("note.csv", b"ordine;quando\n12;2026-01-06\n0012;2026-01-07\n")],
        {"file": "ordini.csv", "type": "Ordine", "id": "numero", "events": [{"column": "creato", "activity": "Crea"}]},
        {"file": "note.csv", "links": [{"column": "ordine", "type": "Ordine"}], "events": [{"column": "quando", "activity": "Nota"}]},
    )
    assert [[link.target for link in event.links] for event in log.events if event.type == "Nota"] == linked


def test_a_table_of_pairs_links_many_to_many():
    log = _joined_log(
        [("ordini.csv", b"numero;creato\nA1;2026-01-05\nA2;2026-01-05\n"), ("coppie.csv", b"ordine;prodotto\nA1;P1\nA1;P2\nA2;P1\nA2;P1\n")],
        {"file": "ordini.csv", "type": "Ordine", "id": "numero", "events": [{"column": "creato", "activity": "Crea"}]},
        {"file": "coppie.csv", "links": [{"column": "ordine", "type": "Ordine"}, {"column": "prodotto", "type": "Prodotto"}]},
    )
    assert {one.id: [link.target for link in one.links] for one in log.objects} == {"A1": ["P1", "P2"], "A2": ["P1"], "P1": [], "P2": []}


def test_a_pair_that_starts_from_a_missing_order_is_counted():
    table = read_table("x.zip", packed(
        [("ordini.csv", b"numero;creato\nA1;2026-01-05\n"), ("coppie.csv", b"ordine;prodotto\nA1;P1\nA9;P2\n")],
        LinkedTables.model_validate({"tables": [
            {"file": "ordini.csv", "type": "Ordine", "id": "numero", "events": [{"column": "creato", "activity": "Crea"}]},
            {"file": "coppie.csv", "links": [{"column": "ordine", "type": "Ordine"}, {"column": "prodotto", "type": "Prodotto"}]},
        ]})))
    assert table.linked.broken["link_from_nowhere"].count == 1


def test_a_row_closed_before_its_order_exists_is_counted_and_kept():
    orders, invoices = b"numero;creato\nA1;2026-02-01\nA2;2026-01-05 10:00\n", b"fattura;ordine;emessa;pagata\nF1;A1;2026-01-05;2026-01-09\nF2;A1;2026-01-05;2026-02-09\nF3;A2;2026-01-05;\n"
    table = read_table("x.zip", packed([("ordini.csv", orders), ("fatture.csv", invoices)], LinkedTables.model_validate({"tables": [
        {"file": "ordini.csv", "type": "Ordine", "id": "numero", "events": [{"column": "creato", "activity": "Crea"}]},
        {"file": "fatture.csv", "type": "Fattura", "id": "fattura", "links": [{"column": "ordine", "type": "Ordine"}],
         "events": [{"column": "emessa", "activity": "Emetti"}, {"column": "pagata", "activity": "Paga"}]},
    ]})))
    assert {rule: broken.count for rule, broken in table.linked.broken.items()} == {"before_linked": 1}
    assert [link.target for link in table.linked.source.objects[2].links] == ["A1"]
