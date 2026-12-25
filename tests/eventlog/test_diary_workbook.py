"""Un Excel usato come un diario: titoli, appunti, fogli senza tabella. I legami fra i fogli utili si trovano lo stesso."""

import datetime
import io

import openpyxl
import pytest

from backend.eventlog import service, workbench


def _diary() -> bytes:
    book = openpyxl.Workbook()
    orders = book.active
    orders.title = "GENNAIO"
    orders.append(["Situazione ordini - aggiornata a mano"])
    orders.append([])
    orders.append(["ordine", "cliente", "note", "data"])
    for n in range(1, 30):
        orders.append([4500000 + n, f"C{n % 5}", "sentire il lunedì" if n % 7 == 0 else None, datetime.date(2026, 1, 1 + n % 28)])
    orders.append([])
    orders.append(["richiamare il magazzino!!"])
    deliveries = book.create_sheet("consegne")
    deliveries.append(["bolla", "rif ordine", "quando"])
    for n in range(1, 40):
        # Il codice scritto come testo, con uno spazio: in Excel succede sempre.
        deliveries.append([f"B{n:04}", f"{4500000 + n % 29 + 1} ", datetime.datetime(2026, 1, 1 + n % 28, 9)])
    notes = book.create_sheet("appunti")
    notes["B3"], notes["D9"], notes["A15"] = "chiamare magazzino", "12/3 merce rotta, vedi 4500007", 7
    book.create_sheet("vuoto")
    twice = book.create_sheet("doppio")
    twice.append(["numero", "numero"])
    twice.append([1, 2])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.mark.parametrize("small", [True, False])
def test_the_sheets_that_hold_tables_are_linked_and_the_rest_does_not_get_in_the_way(monkeypatch, small):
    # Aperto una volta sola, o un foglio alla volta se e' grande: la risposta e' la stessa.
    if not small:
        monkeypatch.setattr(service.workbook, "opened_size", lambda name, size: workbench.INLINE_BYTES + 1)
        monkeypatch.setattr(workbench, "aside", lambda heavy, work, *args: work(*args))
    found = {one.sheet: one for one in service.table_relations([("cliente.xlsx", _diary())])}
    assert found["GENNAIO"].key.columns == ["ordine"] and found["consegne"].key.columns == ["bolla"]
    [link] = found["consegne"].relations
    assert (link.columns, link.target, link.rows, link.missing_rows, link.many, link.doubt) == (["rif ordine"], 0, 39, 0, True, None)
    assert found["doppio"].key is None and "vuoto" not in found
