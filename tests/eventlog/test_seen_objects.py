"""Quanti oggetti sono legati fra loro nei dati: i conti sono fatti a mano, e dove i dati non lo dicono non si conta."""

import pytest

from backend.eventlog.mapping import ColumnMapping, apply_mapping
from backend.eventlog.readers import read_table
from backend.eventlog.seen_objects import seen_objects
from backend.eventlog.workbench import Prepared
from tests.eventlog.test_linked_tables import MAPPING, _table

ROWS = b"ordine;attivita;fine;fattura\n1;Crea;2026-01-01T08:00;\n1;Fattura;2026-01-02T08:00;A\n1;Fattura;2026-01-03T08:00;B\n2;Crea;2026-01-01T08:00;\n"
OBJECTS = {"case_id": ["ordine"], "activity": ["attivita"], "end": "fine", "objects": [{"name": "Fattura", "column": "fattura"}]}


def _seen(table, mapping):
    log, quality = apply_mapping(table, mapping)
    return seen_objects(Prepared(table, mapping, log, quality))


def _side(seen, one, other):
    return next(side for side in seen.sides if (side.object, side.other) == (one, other))


def _numbers(side):
    return side.objects, side.without, side.several, side.most, side.without_examples, side.several_examples


def test_links_written_between_tables_are_counted_from_both_ends():
    seen = _seen(_table(), ColumnMapping(case_id=("Ordine",), **MAPPING))
    assert {one.name: one.objects for one in seen.types} == {"Ordine": 2, "Cliente": 2, "Fattura": 3}
    assert _numbers(_side(seen, "Ordine", "Fattura")) == (2, 1, 1, 2, ("O2",), ("O1",))
    # F3 cita un ordine che non c'e': resta senza, l'ordine non si inventa.
    assert _numbers(_side(seen, "Fattura", "Ordine")) == (3, 1, 0, 1, ("F3",), ())


def test_the_answer_does_not_depend_on_the_chosen_viewpoint():
    seen = [_seen(_table(), ColumnMapping(case_id=(one,), **MAPPING)) for one in ("Ordine", "Fattura")]
    assert seen[0] == seen[1]


def test_columns_of_one_table_are_counted_row_by_row():
    seen = _seen(read_table("log.csv", ROWS), ColumnMapping.model_validate(OBJECTS))
    case = next(one.name for one in seen.types if one.name != "Fattura")
    assert _numbers(_side(seen, case, "Fattura")) == (2, 1, 1, 2, ("2",), ("1",))
    assert _numbers(_side(seen, "Fattura", case)) == (2, 0, 0, 1, (), ())


@pytest.mark.parametrize("rows", [b"", b"3;Crea;2026-01-04T08:00;C\n"])
def test_counting_twice_gives_the_same_answer_without_counting_again(rows):
    log, quality = apply_mapping(table := read_table("log.csv", ROWS + rows), mapping := ColumnMapping.model_validate(OBJECTS))
    prepared = Prepared(table, mapping, log, quality)
    assert seen_objects(prepared) is seen_objects(prepared)
