"""ONB-8: dal foglio usato come diario alla tabella, con un modello finto. E il file che si scarica."""

from __future__ import annotations

import io
from collections.abc import Callable
from typing import Any

import pytest
from openpyxl import load_workbook

from backend.llm import OperationKind, operation
from backend.workspace_services.evidence import tidy
from backend.workspace_services.evidence.tidy import ColumnProposal, NothingToTidy, RowsRead, TidyResult, tidy_sheet
from backend.workspace_services.evidence.tidy_export import tidy_workbook
from backend.workspace_services.evidence.xlsx import parse_xlsx
from tests.evidence.diary import Reader, small_diary, year_diary


def _segments(payload: bytes) -> list[dict]:
    return [
        {"ordinal": n, "ref": one.anchor.ref, "locator": one.anchor.locator, "text": one.text, "attributes": one.attributes}
        for n, one in enumerate(parse_xlsx(payload).segments)
    ]


@pytest.fixture
def read(monkeypatch) -> Callable[..., TidyResult]:
    def go(model, segments, titles=None) -> TidyResult:
        monkeypatch.setattr(tidy, "llm_run", model)
        with operation(OperationKind.SOURCE_TIDY, tenant_id="prova"):
            return tidy_sheet(segments, source_name="diario.xlsx", titles=titles)
    return go


def _answers(rows: list, columns=(("Data", "date"), ("Problema", "text"), ("Ore perse", "number"))):
    """Un modello che risponde sempre le stesse righe: `(colonna, valore, riferimenti)`."""
    def model(*, output, messages, **_):
        if output is ColumnProposal:
            return ColumnProposal.model_validate({"columns": [{"title": t, "kind": k} for t, k in columns]})
        return RowsRead.model_validate({"rows": [
            {"cells": [{"column": c, "value": v, "segments": s} for c, v, s in row]} for row in rows
        ]})
    return model


def test_a_messy_diary_becomes_a_table_that_points_back_to_its_cells(read):
    segments = _segments(small_diary())
    at = {one["ref"]: one["ordinal"] for one in segments}
    sheet = "'settembre 2026'!"
    result = read(_answers([
        [("c1", "2026-09-07", [at[sheet + "A3"]]), ("c2", "manca il disegno per l'ordine 4501", [at[sheet + "B3"]]),
         ("c3", "2.5", [at[sheet + "D3"]])],
        [("c1", "2026-09-09", [at[sheet + "A6"]]), ("c2", "ordine 4503 urgente, passa davanti", [at[sheet + "C6"]])],
        [("c1", "2026-10-12", [at["'ottobre 2026'!B2"]]), ("c2", "Reso per misure errate", [at["'ottobre 2026'!B2"]]),
         ("c3", "2", [at["'ottobre 2026'!B2"]])],
    ]), segments)

    assert [(one.key, one.title) for one in result.columns] == [
        ("c1", "Data"), ("c2", "Problema"), ("c3", "Ore perse"), ("color", "Colore")]
    first, urgent, returned = result.rows
    assert first.cells == {"c1": [sheet + "A3"], "c2": [sheet + "B3"], "c3": [sheet + "D3"]} and not first.doubts
    # Il colore non lo riporta il modello: lo legge il codice dalle celle citate.
    assert urgent.values["color"] == "sfondo rosso" and urgent.cells["color"] == [sheet + "A6", sheet + "C6"]
    # Parole e numeri che nella cella non ci sono restano, segnalati.
    assert returned.doubts == {"c2": "reworded", "c3": "number_missing"}
    # Quello che nessuna riga riporta si dice: il commento, il titolo, la tabellina, la formula.
    assert sheet + "C6#commento" in result.unplaced and "'ottobre 2026'!D6" in result.unplaced
    assert sheet + "B4" in result.unplaced and sheet + "B3" not in result.unplaced
    assert result.left_out == 0


def test_every_cell_of_a_year_is_read_and_the_rows_stay_in_order(read):
    payload, cells = year_diary()
    segments = _segments(payload)
    assert len(segments) == cells == 3_810
    model = Reader()
    result = read(model, segments)
    assert (len(result.rows), result.unplaced, result.left_out) == (1_270, [], 0)
    assert not any(row.doubts for row in result.rows)
    days = [row.values["c1"] for row in result.rows]
    assert days == sorted(days) and days[-1].startswith("2026-12")
    # Ogni lettura e' corta, e nessuna cella si legge due volte come riga da riportare.
    assert len(model.prompts) < 40
    assert max(len(prompt) for prompt in model.prompts[1:]) < 2 * tidy.BLOCK_CHARS


def test_a_file_beyond_the_limit_says_what_it_left_out(read, monkeypatch):
    monkeypatch.setattr(tidy, "MAX_BLOCKS", 2)
    result = read(Reader(), _segments(year_diary(300)[0]))
    assert result.left_out > 0 and result.left_out == len(result.unplaced)
    assert len(result.rows) * 3 + result.left_out == 900


def test_what_the_model_makes_up_does_not_enter_the_table(read):
    segments = _segments(small_diary())
    good = next(one["ordinal"] for one in segments if "4502" in one["text"])
    result = read(_answers([
        [("c2", "ordine 4502", [good]), ("c2", "due volte", [good]), ("c9", "colonna inventata", [good]), ("c3", "7", [99_999])],
        [("c2", "senza cella", [])], [("c2", "   ", [good])], [],
    ]), segments)
    assert [row.values for row in result.rows] == [{"c2": "ordine 4502"}]


def test_a_block_can_cite_the_rows_before_it_but_not_repeat_them(read, monkeypatch):
    monkeypatch.setattr(tidy, "BLOCK_CHARS", 300)
    rows = [("7/9/2026", 1), ("fermo ordine 4502", 2), ("x" * 280, 3), ("sbloccato 4502", 4)]
    segments = [{"ordinal": n, "ref": f"D!A{n}", "locator": {"sheet": "D", "row": n}, "text": text, "attributes": {}} for text, n in rows]
    everything = _answers([[("c1", "2026-09-07", [1]), ("c2", text, [n])] for text, n in rows[1:]])

    def careless(*, output, messages, **rest):
        """Riporta tutto quello che vede, contesto compreso."""
        answer = everything(output=output, messages=messages, **rest)
        if output is RowsRead:
            answer.rows = [row for row in answer.rows if f"[S{row.cells[1].segments[0]}]" in messages[1].content]
        return answer

    result = read(careless, segments)
    assert [row.values["c2"][:9] for row in result.rows] == ["fermo ord", "xxxxxxxxx", "sbloccato"]
    # L'ultima riga e' in un altro blocco: la data la prende dalle righe di contesto.
    assert result.rows[1].cells["c1"] == ["D!A1"]


def test_the_columns_the_consultant_asks_for_are_the_ones_it_gets(read):
    titles = ["Ordine", "Ore perse", "Chi"]
    # Il modello ne dimentica una e ne propone un'altra: valgono quelle chieste, nel loro ordine.
    result = read(Reader([("ore perse", "number"), ("Ordine", "text"), ("Extra", "text")]), _segments(year_diary(3)[0]), titles)
    assert [(one.title, one.kind) for one in result.columns] == [("Ordine", "text"), ("Ore perse", "number"), ("Chi", "text")]


def test_a_row_without_a_date_stays_under_the_one_before_it():
    columns = [tidy.TidyColumn("c1", "Data", "date"), tidy.TidyColumn("c2", "Nota", "text")]
    rows = [tidy.TidyRow(values) for values in (
        {"c2": "titolo"}, {"c1": "2026-03-01", "c2": "b"}, {"c2": "sotto b"}, {"c1": "2026-01-01", "c2": "a"}, {"c1": "lun 7", "c2": "sotto a"})]
    assert [row.values["c2"] for row in tidy.by_date(rows, columns)] == ["titolo", "a", "sotto a", "b", "sotto b"]


@pytest.mark.parametrize(("segments", "model"), [
    ([], Reader()),
    ([{"ordinal": 0, "ref": "A!A1", "locator": {}, "text": "  ", "attributes": {}}], Reader()),
    ([{"ordinal": 0, "ref": "A!A1", "locator": {}, "text": "x", "attributes": {}}], _answers([], columns=())),
    ([{"ordinal": 0, "ref": "A!A1", "locator": {}, "text": "x", "attributes": {}}], _answers([])),
])
def test_a_file_with_nothing_to_tidy_says_so(read, segments, model):
    with pytest.raises(NothingToTidy):
        read(model, segments)


def _row(values: dict, doubts: dict | None = None) -> dict:
    origins = {key: [{"ref": "Foglio1!B3", "text": "x"}] for key in values}
    return {"values": values, "origins": origins, "doubts": doubts or {}}


def test_the_downloaded_file_has_typed_cells_the_doubts_and_what_was_left_out():
    columns = [{"key": "c1", "title": "Data", "kind": "date"}, {"key": "c2", "title": "=Titolo", "kind": "text"},
               {"key": "c3", "title": "Ore", "kind": "number"}]
    hostile = ["=HYPERLINK(\"http://x\",\"clicca\")", "+39 02", "-1", "@SUM(A1)", "a\x00\x0bb", "z" * 40_000]
    rows = [_row({"c1": "2026-09-07", "c2": text, "c3": "2.5"}) for text in hostile]
    rows.append(_row({"c1": "lun 7", "c2": "ok", "c3": "circa 2"}, {"c1": "not_a_date", "c3": "not_a_number"}))
    book = load_workbook(io.BytesIO(tidy_workbook(columns, rows, [{"ref": "A!A1", "text": "=1+1"}], "it")))
    assert book.sheetnames == ["Dati", "Da verificare", "Celle non riportate"]
    data = book["Dati"]
    assert [cell.value for cell in data[1]] == ["Data", "=Titolo", "Ore", "Celle di origine"]
    assert (data["A2"].value.date().isoformat(), data["C2"].value, data["D2"].value) == ("2026-09-07", 2.5, "Foglio1!B3")
    assert [data.cell(row, 2).value for row in range(2, 8)] == [*hostile[:4], "ab", "z" * 32_767]
    # Nessuna cella e' una formula, in nessun foglio.
    assert not [c.coordinate for sheet in book for line in sheet.iter_rows() for c in line if c.data_type == "f"]
    assert data["B2"].quotePrefix and data.auto_filter.ref == "A1:D8" and data.freeze_panes == "A2"
    assert [cell.value for cell in book["Da verificare"][2]] == [8, "Data", "lun 7", "Data incompleta o non riconosciuta", "Foglio1!B3"]
    assert book["Celle non riportate"]["B2"].value == "=1+1"


def test_the_downloaded_file_speaks_the_language_asked_for():
    book = load_workbook(io.BytesIO(tidy_workbook([{"key": "c1", "title": "Date", "kind": "date"}], [], [], "en")))
    assert book.sheetnames == ["Data"] and book["Data"]["B1"].value == "Source cells"


def test_chi_compila_le_righe_sa_che_cosa_contiene_ogni_colonna(read):
    """«Trasloco» da solo non dice se ci va un codice o una frase: lo dice la proposta, qualunque sia il titolo."""
    reader = Reader()

    def proposed(*, output: type, **rest: Any) -> Any:
        if output is tidy.ColumnProposal:
            return tidy.ColumnProposal.model_validate({"columns": [
                {"title": "Trasloco", "kind": "text", "holds": "code"}, {"title": "Chi", "kind": "text", "holds": "name"},
                {"title": "Ore", "kind": "number"}, {"title": "Note", "kind": "text"},
            ]})
        return reader(output=output, **rest)

    read(proposed, _segments(small_diary()))
    shown = reader.prompts[0]
    assert "Trasloco (solo il codice)" in shown and "Chi (solo il nome)" in shown
    assert "Ore (number)" in shown and "Note (la frase intera" in shown
