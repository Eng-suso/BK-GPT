"""I conteggi di riferimento dei log a oggetti, su un caso contato a mano."""

import sqlite3

from scripts.ocel_reference import Event, Object, count, measure

ORDERS = [Object("o1", "order", 1, 0, [("i1", "contains"), ("i2", "contains")]), Object("o2", "order", 0, 0, [("i3", "contains")])]
ITEMS = [Object(f"i{n}", "item", 0, 0, []) for n in (1, 2, 3)]
#: Il pacco p copre due ordini; gli articoli di o1 si preparano in due momenti.
EVENTS = [
    Event("e1", "order", [("o1", "order"), ("i1", "item"), ("i2", "item")]),
    Event("e2", "order", [("o2", "order"), ("i3", "item")]),
    Event("e3", "pick", [("o1", "order"), ("i1", "item")]),
    Event("e4", "pick", [("o1", "order"), ("i2", "item")]),
    Event("e5", "ship", [("o1", "order"), ("o2", "order")]),
    Event("e6", "check stock", []),
    Event("e7", "pay", [("o2", "order"), ("gone", "")]),
]


def test_one_case_per_object_type_loses_copies_and_mixes_events():
    found = count([*ORDERS, *ITEMS], EVENTS)
    assert found["as_one_case"]["order"] == {"left_out": 1, "copied": 1, "copies": 1, "mixed_cases": {"item": 1}}
    assert found["as_one_case"]["item"] == {"left_out": 3, "copied": 1, "copies": 1, "mixed_cases": {}}
    totals = found["totals"]
    assert (totals["events"], totals["objects"], totals["event_relations"], totals["object_relations"]) == (7, 5, 13, 3)
    assert (totals["events_without_objects"], totals["event_relations_to_nowhere"]) == (1, 1)
    assert found["cardinalities"]["order -> contains -> item"]["observed"] == "1:N"


def test_many_to_many_is_seen_from_both_sides():
    shared = [Object("a", "invoice", 0, 0, [("x", ""), ("y", "")]), Object("b", "invoice", 0, 0, [("x", "")])]
    found = count([*shared, Object("x", "order", 0, 0, []), Object("y", "order", 0, 0, [])], [])
    assert found["cardinalities"]["invoice -> (senza ruolo) -> order"] == {
        "pairs": 3, "most_targets": 2, "most_sources": 2, "observed": "N:M",
    }
    assert found["totals"]["objects_without_events"] == 4


def test_sqlite_counts_values_and_changes(tmp_path):
    path = tmp_path / "log.sqlite"
    with sqlite3.connect(path) as base:
        base.executescript("""
            CREATE TABLE object (ocel_id, ocel_type); CREATE TABLE event (ocel_id, ocel_type);
            CREATE TABLE object_map_type (ocel_type, ocel_type_map);
            CREATE TABLE object_object (ocel_source_id, ocel_target_id, ocel_qualifier);
            CREATE TABLE event_object (ocel_event_id, ocel_object_id, ocel_qualifier);
            CREATE TABLE object_ord (ocel_id, ocel_time, ocel_changed_field, price, state);
            INSERT INTO object VALUES ('o1', 'order'), ('o2', 'order');
            INSERT INTO object_map_type VALUES ('order', 'ord');
            INSERT INTO object_ord VALUES ('o1', '1970', NULL, 5, 'open'), ('o1', '2026', 'price', 7, NULL), ('o2', '1970', NULL, 3, NULL);
            INSERT INTO object_object VALUES ('o2', 'o1', 'replaces');
            INSERT INTO event VALUES ('e1', 'create'); INSERT INTO event_object VALUES ('e1', 'o1', 'order'), ('gone', 'o1', 'order');
        """)
    base.close()
    totals = measure(path)["totals"]
    assert (totals["object_values"], totals["changing_object_attributes"]) == (4, 1)
    assert (totals["objects"], totals["objects_without_events"], totals["object_relations"]) == (2, 1, 1)
    assert (totals["event_relations"], totals["event_relations_from_nowhere"], totals["object_relations_from_nowhere"]) == (1, 1, 0)
