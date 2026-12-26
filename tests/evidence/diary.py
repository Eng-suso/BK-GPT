"""Un foglio Excel usato come diario, inventato: per provare «Riordina» su qualcosa che somiglia al vero."""

from __future__ import annotations

import io
import re
from datetime import date, timedelta
from typing import Any

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill

from backend.workspace_services.evidence.tidy import ColumnProposal, RowsRead

RED = PatternFill("solid", fgColor="FFFF0000")


def workbook(book: Workbook) -> bytes:
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def small_diary() -> bytes:
    """Tre fogli, frasi sparse, date scritte in tre modi, un commento, una tabellina a meta' foglio."""
    book = Workbook()
    september: Any = book.active
    september.title = "settembre 2026"
    september["A1"] = "Diario produzione"
    september["A3"], september["B3"], september["D3"] = "lun 7", "Rossi chiama: manca il disegno per l'ordine 4501", 2.5
    september["B4"] = "ordine 4502 fermo in attesa conferma"
    september["A6"], september["C6"] = date(2026, 9, 9), "Bianchi: ordine 4503 urgente, passa davanti"
    for cell in ("A6", "C6"):
        september[cell].fill = RED
    september["C6"].comment = Comment("sentire il commerciale", "MB")
    october: Any = book.create_sheet("ottobre 2026")
    october["B2"] = "12/10 ordine 4510 tornato indietro, misure sbagliate, persa 1 ora"
    for row, values in enumerate([("Ordine", "Ore"), ("4511", 3), ("4512", 1.5)], start=5):
        for column, value in enumerate(values, start=4):
            october.cell(row, column, value)
    notes: Any = book.create_sheet("Foglio3")
    notes["F20"] = "=1+1"
    notes["A1"] = "@ chiedere a Verdi del fornitore"
    return workbook(book)


def year_diary(rows: int = 1_270) -> tuple[bytes, int]:
    """Un anno di annotazioni, tre celle per riga. Returns: il file e quante celle ha."""
    book = Workbook()
    book.remove(book.active)  # type: ignore[arg-type]
    first = date(2026, 1, 1)
    sheets: dict[str, Any] = {}
    for number in range(rows):
        day = first + timedelta(days=number * 365 // rows)
        sheet = sheets.setdefault(day.strftime("%m"), None) or book.create_sheet(day.strftime("%m-%Y"))
        sheets[day.strftime("%m")] = sheet
        sheet.append([day, f"ordine {5000 + number} in ritardo, il cliente chiede la nuova data di consegna", number % 7 + 0.5])
    return workbook(book), rows * 3


class Reader:
    """Il modello finto: una riga di tabella per ogni riga di foglio, e ricorda che cosa ha letto."""

    PORTION = re.compile(r"^\[S(\d+)\] \((.+?)\) (.*)$", re.MULTILINE)

    def __init__(self, columns: list[tuple[str, str]] | None = None) -> None:
        self.columns = columns or [("Data", "date"), ("Problema", "text"), ("Ore perse", "number")]
        self.prompts: list[str] = []

    def __call__(self, *, output: type, messages: list, **_: Any) -> Any:
        prompt = messages[1].content
        self.prompts.append(prompt)
        if output is ColumnProposal:
            return ColumnProposal.model_validate({"columns": [{"title": t, "kind": k} for t, k in self.columns]})
        by_row: dict[str, list[tuple[str, str]]] = {}
        for number, where, text in self.PORTION.findall(prompt.split("Porzioni:\n", 1)[1]):
            ref = where.split(", ")[0].removesuffix("#commento")
            by_row.setdefault(re.sub(r"[A-Z]+(\d+)$", r"\1", ref), []).append((number, text))
        rows = []
        for cells in by_row.values():
            row = []
            for number, text in cells:
                # La sola data del diario piccolo che non e' gia' una data.
                text = "2026-09-07" if text == "lun 7" else text
                kind = 0 if re.fullmatch(r"\d{4}-\d\d-\d\d", text) else 2 if re.fullmatch(r"\d+(\.\d+)?", text) else 1
                row.append({"column": f"c{kind + 1}", "value": text, "segments": [int(number)]})
            rows.append({"cells": row})
        return RowsRead.model_validate({"rows": rows})
