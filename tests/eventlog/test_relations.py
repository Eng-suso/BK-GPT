"""I legami fra le tabelle: certi solo quando i valori lo dimostrano. Le misure sui log veri sono in ``scripts/link_truth.py``."""

import json

import pytest

from backend.eventlog import relations
from backend.eventlog.codes import same_code
from backend.eventlog.relations import SourceTable, discover
from scripts.link_truth import RESULT, failures


def _table(name, header, *rows):
    return SourceTable(name, tuple(header.split(",")), tuple(tuple(row.split(",")) for row in rows))


def _found(*tables):
    result = discover(tables)
    return {
        (tables[one.table].name, "+".join(one.columns), tables[one.target].name): one.doubt for one in result.relations
    }


ORDERS = _table("Ordini", "numero,cliente", *(f"45{n:05},C{n % 7}" for n in range(1, 60)))
NUMBERED = _table("ordini", "id,importo", *(f"{n},{n}.50" for n in range(1, 60)))


def test_codes_found_in_one_table_only_are_a_proof_whatever_the_column_is_called():
    notes = _table("t2", "a,b", *(f"45{n:05},x" for n in range(1, 30)))
    assert _found(ORDERS, notes) == {("t2", "a", "Ordini"): None}


def test_a_progressive_number_proves_nothing_without_a_name():
    lines = _table("t2", "c1,c2", *(f"{n % 50 + 1},{n % 3}" for n in range(90)))
    assert _found(NUMBERED, lines) == {("t2", "c1", "ordini"): "small_numbers"}
    named = _table("t2", "id_ordine,c2", *(f"{n % 50 + 1},{n % 3}" for n in range(90)))
    assert _found(NUMBERED, named) == {("t2", "id_ordine", "ordini"): None}


def test_a_quantity_named_after_the_order_is_not_its_code():
    lines = _table("righe", "id_ordine,quantità ordine", *(f"{n % 50 + 1},{n % 5 + 1}" for n in range(90)))
    assert _found(NUMBERED, lines) == {("righe", "id_ordine", "ordini"): None, ("righe", "quantità ordine", "ordini"): "small_numbers"}


def test_codes_present_in_two_tables_are_left_to_the_consultant():
    archive = _table("Archivio", "codice,data", *(f"45{n:05},2026-01-05" for n in range(1, 59)), "4599999,2026-01-05")
    notes = _table("note", "rif,testo", *(f"45{n:05},x" for n in range(1, 30)), *(f"45{n:05},y" for n in range(1, 30)))
    found = _found(ORDERS, archive, notes)
    # Ordini o archivio: i codici sono gli stessi, e «numero» e «codice» non dicono quale dei due li descrive.
    assert set(found.values()) == {"either_way"}
    # Chi li cita puo' parlare dell'uno o dell'altro: si offrono tutti e due.
    assert {target for table, _, target in found if table == "note"} == {"Ordini", "Archivio"}


def test_the_table_that_lists_more_codes_does_not_own_them():
    # I prelievi citano un ordine che manca: hanno un codice in piu', ma «ordine» e' il nome dell'altra tabella.
    picked = _table("prelievi", "ordine,data", *(f"45{n:05},2026-01-05" for n in range(1, 60)), "4599999,2026-01-05")
    for tables in ((ORDERS, picked), (picked, ORDERS)):
        assert _found(*tables) == {("prelievi", "ordine", "Ordini"): None}
    keys = discover([ORDERS, picked]).keys
    assert (keys[0].columns, keys[0].certain, keys[1]) == (("numero",), True, None)


def test_a_column_named_after_another_table_is_not_certain():
    customers = _table("clienti", "codice", *(f"77{n:05}" for n in range(1, 60)))
    notes = _table("note", "id cliente,testo", *(f"45{n:05},x" for n in range(1, 30)), *(f"45{n:05},y" for n in range(1, 30)))
    assert _found(ORDERS, customers, notes)[("note", "id cliente", "Ordini")] == "other_name"


def test_missing_codes_and_repeated_rows_are_counted_with_their_examples():
    orders = _table("Ordini", "numero,cliente", *(f"45{n:05},C1" for n in range(1, 60)), "4500001,C1", "4500002,C9")
    notes = _table("note", "rif,testo", *(f" 45{n:05} ,x" for n in range(1, 30)), "4599998,x", "4599998,y")
    result = discover([orders, notes])
    key, relation = result.keys[0], result.relations[0]
    assert (key.repeated, key.conflicting, key.examples) == (2, 1, ("4500002",))
    assert (relation.rows, relation.missing_rows, relation.examples, relation.many) == (31, 2, ("4599998",), False)


def test_half_the_codes_are_a_possibility_not_a_proof():
    notes = _table("note", "rif,testo", *(f"45{n:05},x" for n in range(1, 20)), *(f"88{n:05},x" for n in range(1, 10)))
    assert _found(ORDERS, notes) == {("note", "rif", "Ordini"): "missing"}


def test_a_line_number_that_restarts_is_half_of_the_code():
    lines = _table("righe", "ordine,riga,articolo", *(f"45{n:05},{line * 10},A{line}" for n in range(1, 60) for line in range(1, n % 3 + 2)))
    picked = _table("prelievi", "ordine,riga,chi", *(f"45{n:05},10,anna" for n in range(1, 30)), "4500002,20,x", "4500002,30,x")
    shipments = _table("spedizioni", "id,data", *(f"{n},2026-01-05" for n in range(1, 60)))
    # La riga 10 non e' la spedizione 10.
    assert not any(target == "spedizioni" for _, _, target in _found(ORDERS, lines, picked, shipments))
    result = discover([ORDERS, lines, picked])
    assert result.keys[1].columns == ("ordine", "riga") and result.keys[2] is None
    found = _found(ORDERS, lines, picked)
    assert found[("prelievi", "ordine+riga", "righe")] is None and found[("prelievi", "ordine", "Ordini")] is None


def test_a_column_that_only_happens_to_be_unique_is_not_a_sure_code():
    diary = _table("Foglio1", "appunti,altro", "chiamare Rossi,a", "manca bolla,a", "merce in ritardo,b", "sentire Bianchi,b")
    assert not discover([diary]).keys[0].certain


@pytest.mark.parametrize("tables", [[], [_table("vuota", "a,b")], [_table("una", "a", "1")]])
def test_nothing_to_compare_is_not_an_error(tables):
    assert discover(tables).relations == ()


def test_zeros_are_the_code_zero():
    assert same_code("000") == same_code("0") == "0" and same_code("  ") == ""


def test_the_measured_links_meet_the_criteria():
    assert failures(json.loads(RESULT.read_text(encoding="utf-8"))) == []


def test_a_cell_with_thousands_of_digits_does_not_stop_the_search():
    orders = _table("Ordini", "id", *(f"45{n:05}" for n in range(50)), "9" * 5000)
    notes = _table("Note", "nota,ordine", *(f"N{n},45{n:05}" for n in range(20)))
    assert _found(orders, notes)[("Note", "ordine", "Ordini")] is None


def test_a_wide_table_without_a_key_tries_only_the_pairs_that_can_number_rows(monkeypatch):
    # Un'esportazione con decine di colonne di quantita' e categorie: le coppie sono migliaia.
    tried = []
    real = relations._restarts
    monkeypatch.setattr(relations, "_restarts", lambda above, line: tried.append(1) or real(above, line))
    sizes = [(3, 20, 400)[at % 3] + at for at in range(30)]
    wide = _table("Esportazione", ",".join(f"f{at}" for at in range(30)), *(",".join(str(n * 7919 // (at + 1) % size) for at, size in enumerate(sizes)) for n in range(1500)))
    assert discover([wide]).relations == () and len(tried) < 100


def test_every_possible_link_is_offered_once():
    first, second = (_table(name, "c1,c2", *(f"{n},{name}{n % 3}" for n in range(1, 60))) for name in ("t1", "t2"))
    third = _table("t3", "c1,c2", *(f"{n % 50 + 1},x{n % 4}" for n in range(90)))
    links = [(one.table, one.columns, one.target) for one in discover([first, second, third]).relations]
    assert (2, ("c1",), 0) in links and len(links) == len(set(links))


def test_a_row_can_refer_to_another_row_of_the_same_table():
    orders = _table("Ordini", "numero,ordine padre", *(f"45{n:05},45{n // 4 + 1:05}" for n in range(1, 60)))
    assert _found(orders) == {("Ordini", "ordine padre", "Ordini"): None}
