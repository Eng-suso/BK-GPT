"""Log a oggetti OCEL 2.0: l'esempio pubblicato nella specifica e' la risposta nota."""

import io
import json
import random
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from backend.eventlog import ocel_reading
from backend.eventlog.kpi import summarize
from backend.eventlog.links import read_codes
from backend.eventlog.mapping import ColumnMapping, MappingError, apply_mapping
from backend.eventlog.ocel import Link, Ocel, OcelEvent, OcelObject, OcelValue, checked, typed
from backend.eventlog.ocel_reading import OcelFileError, read_ocel
from backend.eventlog.ocel_writing import from_table, write
from backend.eventlog.readers import EventLogFileError, Table, read_csv, read_table, read_uploaded_table
from backend.eventlog.split import cut_out

FIXTURES = Path(__file__).parents[1] / "fixtures" / "ocel"
EXAMPLE = (FIXTURES / "running-example.json").read_bytes()
FORMATS = ("json", "xml", "sqlite")
EPOCH = "1970-01-01T00:00:00+00:00"


def _mapping(case: str, **changes) -> ColumnMapping:
    return ColumnMapping(**{"case_id": (case,), "activity": ("ocel:activity",), "timestamp": "ocel:timestamp", **changes})


def _table(log: Ocel) -> Table:
    return read_table("log.json", write(log, "json").content)


# --------------------------------------------------------------------------- #
# Lettura e scrittura
# --------------------------------------------------------------------------- #


def test_the_example_of_the_standard_reads_the_same_from_json_and_xml():
    from_json = read_ocel("a.json", EXAMPLE)
    assert from_json == read_ocel("a.xmlocel", (FIXTURES / "running-example.xml").read_bytes())
    assert (len(from_json.events), len(from_json.objects)) == (13, 9)
    assert list(from_json.object_types) == ["Invoice", "Payment", "Purchase Order", "Purchase Requisition"]
    created = from_json.events[2]
    assert (created.id, created.type, created.time) == ("e3", "Create Purchase Order", "2022-01-10T09:15:00+00:00")
    assert created.links == (Link("PR1", "Created order from PR"), Link("PO1", "Created order with identifier"))
    order = next(one for one in from_json.objects if one.id == "PO1")
    assert order.values[-1] == OcelValue("po_quantity", "2022-01-13T12:00:00+00:00", "600")
    assert checked(from_json) == (from_json, {})


@pytest.mark.parametrize("format", FORMATS)
def test_what_is_written_reads_back_identical(format):
    log = read_ocel("a.json", EXAMPLE)
    assert read_ocel(f"a.{format}", write(log, format).content) == log
    assert write(log, format).sha256 == write(log, format).sha256


@pytest.mark.parametrize("format", FORMATS)
def test_awkward_names_and_values_survive_every_format(format):
    """Nomi che in SQLite sarebbero la stessa colonna, o una tabella che esiste gia', e testi con a capo e virgolette."""
    types = {
        "object": {"Prezzo": "float", "prezzo": "integer", "ocel_time": "string"},
        "map type": {"attivo": "boolean", 'a"b': "string"},
        "Map-Type": {},
    }
    log = Ocel(
        {"object": {"nota": "string"}, "crea & invia": {}}, types,
        [OcelEvent("e1", "object", "2026-01-05T09:00:00+01:00", (("nota", ' due\nrighe <"&"> '),), (Link("ò1", 'ruolo "a"'), Link("ò1", ""))),
         OcelEvent("e2", "crea & invia", "2026-01-05T10:00:00+01:00", (), ())],
        [OcelObject("ò1", "object", (
            OcelValue("Prezzo", EPOCH, "1.5"), OcelValue("prezzo", EPOCH, "9" * 30), OcelValue("ocel_time", EPOCH, "x"),
            OcelValue("Prezzo", "2026-02-01T00:00:00+00:00", "2.5"),
        ), (Link("m", "contiene"),)),
         OcelObject("m", "map type", (OcelValue("attivo", EPOCH, "true"), OcelValue('a"b', EPOCH, "007")), ()),
         OcelObject("n", "Map-Type", (), ())],
    )
    back = read_ocel(f"a.{format}", write(log, format).content)
    assert (back.events, list(back.object_types)) == (log.events, list(types))
    if format != "sqlite":
        assert back == log
    else:
        # SQLite ha interi fino a 64 bit: oltre restano approssimati.
        assert [value.value for value in back.objects[0].values] == ["1.5", "1e+30", "x", "2.5"]
        assert back.objects[1:] == [log.objects[1]._replace(values=(OcelValue("attivo", EPOCH, "true"), OcelValue('a"b', EPOCH, "007"))), log.objects[2]]


def test_characters_xml_cannot_hold_do_not_break_the_file():
    log = Ocel({"a": {"n": "string"}}, {"o": {}}, [OcelEvent("e", "a", "2026-01-05T09:00:00+00:00", (("n", "x\x07y"),), ())], [])
    assert read_ocel("a.xml", write(log, "xml").content).events[0].values == (("n", "x\ufffdy"),)


def test_json_is_read_the_same_whatever_the_chunk_it_arrives_in(monkeypatch):
    whole = read_ocel("a.json", EXAMPLE)
    for size in (1, 7, 101):
        monkeypatch.setattr(ocel_reading, "_CHUNK", size)
        assert ocel_reading.read_json(io.BytesIO(EXAMPLE)) == whole


@pytest.mark.parametrize(("text", "kind", "expected"), [
    ("7", "integer", 7), ("7.5", "float", 7.5), ("nan", "float", "nan"), ("inf", "float", "inf"),
    ("True", "boolean", True), ("forse", "boolean", "forse"), ("x", "integer", "x"), ("007", "string", "007"),
])
def test_a_value_takes_the_declared_type_only_if_it_has_it(text, kind, expected):
    assert typed(text, kind) == expected


# --------------------------------------------------------------------------- #
# File sbagliati o ostili
# --------------------------------------------------------------------------- #

_BOMB = b"""<?xml version="1.0"?><!DOCTYPE log [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>
<log><events><event id="1" type="&b;" time="2026-01-05T09:00:00Z"/></events><objects/></log>"""
_FILE_ENTITY = b"""<?xml version="1.0"?><!DOCTYPE log [<!ENTITY a SYSTEM "file:///etc/passwd">]>
<log><events><event id="1" type="&a;" time="2026-01-05T09:00:00Z"/></events><objects/></log>"""


@pytest.mark.parametrize(("name", "payload", "message"), [
    ("a.json", b"", "non è valido"),
    ("a.json", EXAMPLE[:-200], "incompleto"),
    ("a.json", b"[1, 2]", "non è valido"),
    ("a.json", b'{"events": [], "objects": []}', "non contiene eventi"),
    ("a.json", b'{"nome": "altro"}', "mancano gli eventi e gli oggetti"),
    ("a.json", b'{"events": [{"id": "1"}], "objects": []}', "«type»"),
    ("a.json", b'{"events": ["x"], "objects": []}', "struttura"),
    ("a.json", '{"è": 1}'.encode("utf-16"), "UTF-8"),
    ("a.json", b'{"events": ' + b"[" * 200_000, "non è valido"),
    ("a.xml", _BOMB, "entità"),
    ("a.xml", _FILE_ENTITY, "entità"),
    ("a.xml", b"<log><events>", "non è valido"),
    ("a.xml", b"<html><body/></html>", "mancano"),
    ("a.sqlite", b"non un database" * 100, "SQLite"),
    ("a.sqlite", b"", "SQLite"),
])
def test_a_file_that_is_not_an_object_log_says_why(name, payload, message):
    with pytest.raises(OcelFileError, match=message):
        read_ocel(name, payload)
    with pytest.raises(EventLogFileError, match=message):
        read_uploaded_table(name, payload)


def _database(script: str) -> bytes:
    with closing(sqlite3.connect(":memory:")) as base:
        base.deserialize(write(read_ocel("a.json", EXAMPLE), "sqlite").content)
        base.executescript(script)
        return base.serialize()


@pytest.mark.parametrize(("script", "message"), [
    ("DROP TABLE event_object", "event_object"),
    ("DROP TABLE event_Insert_Payment", "event_Insert_Payment"),
    # Una vista al posto di una tabella farebbe girare la query di chi ha scritto il file.
    ("ALTER TABLE event_object RENAME TO vero; CREATE VIEW event_object AS SELECT * FROM vero", "event_object"),
    ("DROP TABLE event_object; CREATE VIRTUAL TABLE event_object USING fts5(ocel_event_id, ocel_object_id, ocel_qualifier)", "event_object"),
    ("ALTER TABLE event_object RENAME COLUMN ocel_qualifier TO altro", "ocel_qualifier"),
])
def test_a_tampered_database_is_refused(script, message):
    with pytest.raises(OcelFileError, match=message):
        read_ocel("a.sqlite", _database(script))


def test_a_corrupted_database_is_refused_or_read_but_never_crashes():
    whole = write(read_ocel("a.json", EXAMPLE), "sqlite").content
    dice = random.Random(7)
    for _ in range(150):
        damaged = bytearray(whole)
        for _ in range(20):
            damaged[dice.randrange(100, len(damaged))] = dice.randrange(256)
        try:
            read_ocel("a.sqlite", bytes(damaged))
        except OcelFileError:
            pass


def test_a_file_with_thousands_of_types_is_refused():
    types = {f"t{number}": {"a": "string"} for number in range(400)}
    log = Ocel({"a": {}}, types, [OcelEvent("e", "a", "2026-01-05T09:00:00+00:00", (), ())], [])
    with pytest.raises(EventLogFileError, match="802"):
        _table(log)


# --------------------------------------------------------------------------- #
# Che cosa non rispetta lo standard
# --------------------------------------------------------------------------- #


def test_broken_references_are_counted_with_the_event_they_are_in():
    log = Ocel(
        {"a": {}}, {"ordine": {}},
        [OcelEvent("e1", "a", "2026-01-05T09:00:00Z", (), (Link("o1", "r"),)),
         OcelEvent("e1", "a", "2026-01-05T09:30:00Z", (), (Link("o1", "r"),)),
         OcelEvent("e2", "b", "2026-01-05T10:00:00Z", (("n", "1"),), (Link("o1", "r"), Link("o1", "r"), Link("sparito", "r")))],
        [OcelObject("o1", "ordine", (), (Link("sparito", ""),)), OcelObject("o1", "ordine", (), ())],
    )
    kept, broken = checked(log)
    assert [event.id for event in kept.events] == ["e1", "e2"]
    assert kept.events[1].links == (Link("o1", "r"),)
    assert {rule: (found.count, found.events) for rule, found in broken.items()} == {
        "repeated_object_id": (1, []), "object_link_to_nowhere": (1, []), "repeated_event_id": (1, [1]),
        "undeclared_type": (1, [2]), "undeclared_attribute": (1, [2]),
        "event_link_to_nowhere": (1, [2]), "repeated_event_link": (1, [2]),
    }
    _, quality = apply_mapping(_table(kept), _mapping("ordine"))
    assert quality.events == 2


def test_the_quality_report_says_what_the_file_got_wrong():
    raw = json.loads(EXAMPLE)
    raw["events"][3]["relationships"].append({"objectId": "PO9", "qualifier": "x"})
    raw["events"].append(raw["events"][0])
    _, quality = apply_mapping(read_table("a.json", json.dumps(raw).encode()), _mapping("Purchase Order"))
    issues = {issue.code: issue for issue in quality.issues}
    assert (issues["event_link_to_nowhere"].count, issues["event_link_to_nowhere"].rows) == (1, [5])
    assert issues["repeated_event_id"].count == 1
    # Gli eventi che non riguardano l'ordine non sono righe sbagliate: solo la ripetizione e' esclusa.
    assert (quality.rows_read, quality.rows_excluded, issues["outside_viewpoint"].count, quality.events) == (14, 1, 8, 5)


def test_links_written_for_an_event_that_is_not_there_are_counted():
    table = read_table("a.sqlite", _database("INSERT INTO event_object VALUES ('gone', 'PO1', 'x')"))
    assert table.linked.broken["link_from_nowhere"].count == 1


# --------------------------------------------------------------------------- #
# Da un punto di vista
# --------------------------------------------------------------------------- #


def test_every_object_type_is_a_viewpoint_and_says_what_it_leaves_out():
    log, quality = apply_mapping(read_table("a.json", EXAMPLE), _mapping("Invoice"))
    assert {case: [event.activity for event in events] for case, events in log.cases().items()}["R3"] == [
        "Insert Invoice", "Create Purchase Order", "Set Payment Block", "Remove Payment Block", "Insert Payment",
    ]
    assert {issue.code: issue.count for issue in quality.issues}["outside_viewpoint"] == 4
    assert [(one.name, one.is_case, one.objects, one.events) for one in quality.objects] == [
        ("Invoice", True, 3, 9), ("Payment", False, 3, 3), ("Purchase Order", False, 2, 5), ("Purchase Requisition", False, 1, 3),
    ]


def test_an_object_shows_its_value_at_the_moment_of_the_event():
    table = read_table("a.json", EXAMPLE)
    log, _ = apply_mapping(table, _mapping("Purchase Order"))
    quantity = table.header.index("Purchase Order · po_quantity")
    assert [table.cell(event, quantity) for event in log.cases()["PO1"]] == ["500", "600", "600", "600"]


def _shared() -> Ocel:
    """Una spedizione porta due ordini, e costa una volta sola."""
    return Ocel(
        {"ordina": {}, "spedisci": {"costo": "float"}}, {"ordine": {"paese": "string"}, "utente": {}},
        [OcelEvent("e1", "ordina", "2026-01-05T09:00:00+00:00", (), (Link("o1", ""), Link("u1", ""))),
         OcelEvent("e2", "ordina", "2026-01-05T10:00:00+00:00", (), (Link("o2", ""), Link("u1", ""))),
         OcelEvent("e3", "spedisci", "2026-01-06T10:00:00+00:00", (("costo", "30.0"),), (Link("o1", ""), Link("o2", "")))],
        [OcelObject("o1", "ordine", (OcelValue("paese", EPOCH, "IT"),), ()), OcelObject("o2", "ordine", (OcelValue("paese", EPOCH, "FR"),), ()),
         OcelObject("u1", "utente", (), ())],
    )


def test_an_event_of_two_cases_is_in_both_and_each_sees_its_own_data():
    table = _table(_shared())
    attributes = ({"column": "ordine · paese", "name": "paese"},)
    log, quality = apply_mapping(table, _mapping("ordine", cost="costo", case_attributes=attributes))
    assert log.case_attributes == {"o1": {"paese": "IT"}, "o2": {"paese": "FR"}}
    shipped = [event for event in log.events if event.activity == "spedisci"]
    code, country = table.header.index("ordine"), table.header.index("ordine · paese")
    assert [(event.case_id, table.cell(event, code), table.cell(event, country)) for event in shipped] == [("o1", "o1", "IT"), ("o2", "o2", "FR")]
    assert {issue.code: issue.count for issue in quality.issues}["in_several_cases"] == 1
    assert summarize(log)["cost"] == {"total": 30.0, "perCase": 15.0, "eventsWithCost": 1}


def test_codes_of_an_event_that_touches_several_objects_are_read_one_by_one():
    table = _table(_shared())
    log, _ = apply_mapping(table, _mapping("utente"))
    codes = read_codes(log, table, _mapping("utente"), wanted=("ordine",)).columns["ordine"]
    assert codes == {"o1": (0,), "o2": (0,)}


def test_a_column_that_is_not_an_object_type_cannot_be_the_case():
    with pytest.raises(MappingError, match="Invoice, Payment"):
        apply_mapping(read_table("a.json", EXAMPLE), _mapping("po_creator"))


def test_paths_are_separated_only_by_an_object_the_file_has():
    with pytest.raises(MappingError, match="Fattura"):
        apply_mapping(read_table("a.json", EXAMPLE), _mapping("Invoice", separate="Fattura"))
    log, _ = apply_mapping(read_table("a.json", EXAMPLE), _mapping("Invoice", separate="Payment"))
    assert any(event.documents for event in log.events)


def test_two_identical_events_of_an_object_log_are_two_events():
    log = _shared()
    log.events.append(log.events[0]._replace(id="e1 bis"))
    _, quality = apply_mapping(_table(log), _mapping("ordine"))
    assert (quality.rows_excluded, {issue.code: issue.count for issue in quality.issues}["possible_duplicate"]) == (0, 1)


def test_start_and_completion_pair_only_on_the_same_objects():
    log = Ocel(
        {"lavora": {"fase": "string"}}, {"ordine": {}},
        [OcelEvent("e1", "lavora", "2026-01-05T09:00:00+00:00", (("fase", "start"),), (Link("o1", ""),)),
         OcelEvent("e2", "lavora", "2026-01-05T09:10:00+00:00", (("fase", "start"),), (Link("o2", ""),)),
         OcelEvent("e3", "lavora", "2026-01-05T09:30:00+00:00", (("fase", "complete"),), (Link("o2", ""),)),
         OcelEvent("e4", "lavora", "2026-01-05T10:00:00+00:00", (("fase", "complete"),), (Link("o1", ""),))],
        [OcelObject("o1", "ordine", (), ()), OcelObject("o2", "ordine", (), ())],
    )
    found, _ = apply_mapping(_table(log), _mapping("ordine", lifecycle="fase"))
    assert {event.case_id: (event.end - event.start).total_seconds() / 60 for event in found.events} == {"o1": 60, "o2": 20}


def test_the_isolated_reader_gives_the_same_table():
    alone, whole = read_uploaded_table("a.json", EXAMPLE), read_table("a.json", EXAMPLE)
    assert (alone.header, alone.rows, alone.linked.events) == (whole.header, whole.rows, whole.linked.events)


# --------------------------------------------------------------------------- #
# Un gruppo di casi, e un log arrivato come tabella
# --------------------------------------------------------------------------- #


def test_a_group_keeps_its_cases_and_the_same_columns():
    log = _shared()
    for number in range(3, 23):
        log.objects.append(OcelObject(f"o{number}", "ordine", (OcelValue("paese", EPOCH, "IT" if number % 2 else "FR"),), ()))
        log.events.append(OcelEvent(f"e{number + 1}", "ordina", "2026-01-07T09:00:00+00:00", (), (Link(f"o{number}", ""),)))
    table, mapping = _table(log), _mapping("ordine")
    events, _ = apply_mapping(table, mapping)
    part = cut_out(events, table, mapping, column="ordine · paese", value="IT", detail="balanced")
    piece = read_table("parte.json", part.payload)
    assert (part.format, part.rows, piece.header) == ("ocel-json", 12, table.header)
    inside, _ = apply_mapping(piece, mapping)
    assert len(inside.cases()) == 11 and "o2" not in inside.cases()


TABLE = b"""ordine,fornitore,passo,inizio,fine,persona,importo,peso
A1,F1,ordina,2026-01-05T09:00:00Z,2026-01-05T09:30:00Z,Anna,100,2.5
A1,F1,paga,2026-01-06T09:00:00Z,2026-01-06T09:30:00Z,Bruno,100,
F1,F1,ordina,2026-01-07T09:00:00Z,2026-01-07T09:30:00Z,Anna,50,1
F1,F1,ordina,,2026-01-07T09:30:00Z,,50,x
,F1,ordina,,2026-01-07T09:30:00Z,,50,x
"""


def test_a_table_becomes_an_object_log_with_only_what_the_consultant_said():
    table = read_csv(TABLE)
    mapping = ColumnMapping(
        case_id=("ordine",), activity=("passo",), start="inizio", end="fine", resource="persona",
        case_attributes=({"column": "importo", "name": "importo", "type": "number"},),
        event_attributes=({"column": "peso", "name": "peso", "type": "number"}, {"column": "persona", "name": "resource"}),
        objects=({"column": "fornitore", "name": "fornitore"},),
    )
    log, _ = apply_mapping(table, mapping)
    found = from_table(log, table, mapping)
    assert checked(found) == (found, {})
    # Lo stesso codice e' un ordine e un fornitore: nello standard devono essere due.
    assert {(one.id, one.type) for one in found.objects} == {("A1", "ordine"), ("ordine:F1", "ordine"), ("fornitore:F1", "fornitore")}
    assert not any(one.links for one in found.objects)
    first = found.events[0]
    assert (first.id, first.time, first.links) == ("e2", "2026-01-05T09:30:00+00:00", (Link("A1", ""), Link("fornitore:F1", "")))
    assert dict(first.values) == {"peso": "2.5", "resource": "Anna", "start": "2026-01-05T09:00:00+00:00", "resource (DeliR)": "Anna"}
    assert found.event_types["ordina"]["start"] == "time"
    for format in FORMATS:
        again, quality = apply_mapping(read_table(f"a.{format}", write(found, format).content), _mapping("ordine"))
        assert (quality.events, len(again.cases())) == (len(log.events), 2)


def test_a_link_and_an_attribute_with_the_same_texts_stay_apart():
    log = {
        "objectTypes": [{"name": "Ordine", "attributes": []}],
        "eventTypes": [{"name": "Crea", "attributes": [{"name": "PO1", "type": "string"}]}],
        "objects": [{"id": "PO1", "type": "Ordine"}],
        "events": [{
            "id": "e1", "type": "Crea", "time": "2026-01-05T09:00:00Z",
            "attributes": [{"name": "PO1", "value": "x"}], "relationships": [{"objectId": "PO1", "qualifier": "x"}],
        }],
    }
    [event] = read_ocel("a.json", json.dumps(log).encode()).events
    assert event.links[0].target == "PO1" and dict(event.values) == {"PO1": "x"}
