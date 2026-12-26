"""La tabella ordinata come file Excel: i dati, cio' che va verificato, le celle rimaste fuori (ONB-8).

Il file lo apre chi si fida di DeliR, e i testi vengono da un foglio che non e' suo: un testo che
comincia con ``=`` si scrive come testo, mai come formula.
"""

from __future__ import annotations

import datetime as dt
import io
from collections.abc import Iterable, Sequence
from typing import Any, Literal

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from backend.workspace_services.evidence.tidy_checks import Doubt, canonical_date, canonical_number

Language = Literal["it", "en"]
_CELL_MAX = 32_767

_WORDS: dict[Language, dict[str, str]] = {
    "it": {
        "data": "Dati", "check": "Da verificare", "unplaced": "Celle non riportate", "origin": "Celle di origine",
        "row": "Riga", "column": "Colonna", "value": "Valore", "reason": "Motivo", "cell": "Cella", "text": "Testo",
    },
    "en": {
        "data": "Data", "check": "To check", "unplaced": "Cells not carried over", "origin": "Source cells",
        "row": "Row", "column": "Column", "value": "Value", "reason": "Reason", "cell": "Cell", "text": "Text",
    },
}
_REASONS: dict[Language, dict[Doubt, str]] = {
    "it": {
        "reworded": "Testo diverso da quello della cella", "number_missing": "Numero non presente nella cella",
        "not_a_number": "Valore non numerico", "date_missing": "Giorno non presente nella cella",
        "date_completed": "Mese o anno dedotti", "weekday_mismatch": "Giorno della settimana non corrispondente",
        "not_a_date": "Data incompleta o non riconosciuta",
    },
    "en": {
        "reworded": "Text differs from the cell", "number_missing": "Number not found in the cell",
        "not_a_number": "Not a number", "date_missing": "Day not found in the cell",
        "date_completed": "Month or year inferred", "weekday_mismatch": "Day of the week does not match",
        "not_a_date": "Incomplete or unrecognised date",
    },
}


def tidy_workbook(
    columns: Sequence[dict[str, Any]], rows: Iterable[dict[str, Any]], unplaced: Iterable[dict[str, str]], language: Language
) -> bytes:
    """Il file da scaricare. Righe e celle come le danno `tidy_rows` e `tidy_unplaced`."""
    words = _WORDS[language]
    book = Workbook(write_only=True)
    data = _sheet(book, words["data"], [*(column["title"] for column in columns), words["origin"]],
                  [_width(column["kind"]) for column in columns] + [24])
    to_check: list[list[Any]] = []
    last = 1
    for last, row in enumerate(rows, start=2):
        refs = dict.fromkeys(one["ref"] for origin in row["origins"].values() for one in origin)
        data.append([
            *(_cell(data, row["values"].get(column["key"], ""), column["kind"]) for column in columns),
            _cell(data, ", ".join(refs)),
        ])
        for column in columns:
            if reason := row["doubts"].get(column["key"]):
                origin = ", ".join(one["ref"] for one in row["origins"].get(column["key"], ()))
                to_check.append([last, column["title"], row["values"].get(column["key"], ""), _REASONS[language][reason], origin])
    data.auto_filter.ref = f"A1:{get_column_letter(len(columns) + 1)}{last}"
    if to_check:
        sheet = _sheet(book, words["check"], [words[key] for key in ("row", "column", "value", "reason", "origin")], [8, 20, 40, 36, 24])
        for number, *texts in to_check:
            sheet.append([number, *(_cell(sheet, text) for text in texts)])
    left = list(unplaced)
    if left:
        sheet = _sheet(book, words["unplaced"], [words["cell"], words["text"]], [20, 90])
        for one in left:
            sheet.append([_cell(sheet, one["ref"]), _cell(sheet, one["text"])])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _sheet(book: Workbook, title: str, headers: Sequence[str], widths: Sequence[int]) -> Any:
    sheet: Any = book.create_sheet(title)
    # Le larghezze e il blocco dell'intestazione vanno detti prima della prima riga.
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    cells = [_cell(sheet, header) for header in headers]
    for cell in cells:
        cell.font = Font(bold=True)
    sheet.append(cells)
    return sheet


def _width(kind: str) -> int:
    return {"date": 12, "number": 12}.get(kind, 36)


def _cell(sheet: Any, value: str, kind: str = "text") -> Any:
    """Una data come data e un numero come numero, se lo sono; tutto il resto e' testo e resta testo."""
    typed: str | float | dt.date | None = None
    if kind == "date":
        typed = canonical_date(value)
    elif kind == "number" and (number := canonical_number(value)) is not None:
        typed = float(number) if "." in number else int(number)
    if typed is not None:
        cell = WriteOnlyCell(sheet, value=typed)
        if kind == "date":
            cell.number_format = "dd/mm/yyyy"
        return cell
    cell = WriteOnlyCell(sheet, value=ILLEGAL_CHARACTERS_RE.sub("", value)[:_CELL_MAX])
    # openpyxl prende per formula cio' che comincia con «=»: qui e' il testo di un'altra cella.
    cell.data_type = "s"
    # Il segno di Excel per «e' testo»: regge anche se la cella viene riscritta o copiata in un CSV.
    cell.quotePrefix = value.startswith(("=", "+", "-", "@"))
    cell.alignment = Alignment(wrap_text=True, vertical="top")
    return cell
