"""Un file Excel letto come tabelle: ogni foglio con dei dati e' una tabella, come un CSV.

Le celle diventano testo una volta sola e senza ambiguita': date in ISO 8601, numeri con il punto. Di una formula si
legge il valore salvato da Excel. L'intestazione e' la prima riga con almeno due celle scritte, cosi' un titolo in
cima al foglio non conta come colonna.

Gira nel lettore isolato dei file caricati.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from itertools import chain
from typing import Any

from python_calamine import CalamineError, CalamineSheet, CalamineWorkbook, SheetTypeEnum

from backend.eventlog import linked_tables
from backend.workspace_services.evidence.canonical import SourceUnreadable
from backend.workspace_services.evidence.ooxml import check_ooxml_archive

SUFFIX = ".xlsx"
FORMAT = "xlsx"
#: Il contenuto di un foglio pesa dieci volte il file: e' XML compresso.
MAX_OPENED_BYTES = 2 * 1024 * 1024 * 1024
NO_TABLE = "Il file Excel non ha fogli con una tabella: servono un'intestazione, almeno due colonne e una riga di dati."
TOO_MANY_CELLS = "Il file Excel ha troppe celle da leggere: salva il foglio in CSV e caricalo così, oppure togli le colonne che non servono."
_BROKEN = "Il file Excel non può essere letto: aprilo in Excel e salvalo di nuovo come .xlsx."
_LETTERS = 26
_WEIGHT = 10
#: Dove una riga di dati riprende dopo un titolo o delle righe vuote: posizione fra i dati, riga nel foglio.
Breaks = list[tuple[int, int]]


def is_workbook(filename: str) -> bool:
    return filename.lower().endswith(SUFFIX)


def opened_size(filename: str, byte_size: int) -> int:
    """Quanto c'e' da leggere: un Excel e' compresso, e aperto pesa dieci volte tanto.

    Come un Excel pesano le tabelle collegate: possono contenerne, e unirle moltiplica le righe.
    """
    heavy = is_workbook(filename) or filename.lower().endswith(linked_tables.SUFFIX)
    return byte_size * (_WEIGHT if heavy else 1)


def sheets(payload: bytes) -> list[str]:
    """I fogli con dei dati, nell'ordine del file; anche quelli nascosti, che Excel non elenca ma il file contiene."""
    book = _opened(payload)
    return [name for name in _names(book) if _table(_sheet(book, name)) is not None]


def _names(book: CalamineWorkbook) -> list[str]:
    return [one.name for one in book.sheets_metadata if one.typ == SheetTypeEnum.WorkSheet]


def sheet_rows(payload: bytes, wanted: str | None = None) -> tuple[list[str], Iterator[tuple[str, ...]], Breaks]:
    """L'intestazione e le righe di un foglio; senza ``wanted``, del primo che ha dei dati.

    I ``Breaks`` si completano scorrendo le righe.

    Raises:
        SourceUnreadable: il file non e' un Excel leggibile, o il foglio non c'e' o e' vuoto.
    """
    book = _opened(payload)
    if wanted is not None and wanted not in _names(book):
        raise SourceUnreadable(f"Il foglio «{wanted}» non è nel file.")
    for name in _names(book) if wanted is None else [wanted]:
        if (found := _table(_sheet(book, name))) is not None:
            return found
    raise SourceUnreadable(NO_TABLE)


def _opened(payload: bytes) -> CalamineWorkbook:
    check_ooxml_archive(payload, SUFFIX, max_bytes=MAX_OPENED_BYTES)
    try:
        return CalamineWorkbook.from_filelike(io.BytesIO(payload))
    except CalamineError as exc:
        raise SourceUnreadable(_BROKEN) from exc


def _sheet(book: CalamineWorkbook, name: str) -> CalamineSheet:
    try:
        return book.get_sheet_by_name(name)
    except CalamineError as exc:
        raise SourceUnreadable(_BROKEN) from exc


def _table(sheet: CalamineSheet) -> tuple[list[str], Iterator[tuple[str, ...]], Breaks] | None:
    rows = (
        (number, cells)
        for number, row in enumerate(sheet.iter_rows(), 1)
        if any(cells := tuple([_text(value) for value in row]))
    )
    head = next((row for _, row in rows if sum(map(bool, row)) > 1), None)
    if head is None:
        return None
    first = next(rows, None)
    if first is None:
        return None
    # Una colonna senza titolo ma con dei dati resta, con la lettera che ha in Excel.
    left = sheet.start[1] if sheet.start else 0
    header = [name or f"Colonna {_letter(left + position)}" for position, name in enumerate(head)]
    breaks: Breaks = []
    return header, _numbered(chain([first], rows), breaks), breaks


def _numbered(rows: Iterator[tuple[int, tuple[str, ...]]], breaks: Breaks) -> Iterator[tuple[str, ...]]:
    expected = 0
    for position, (number, row) in enumerate(rows):
        if number != expected:
            breaks.append((position, number))
        expected = number + 1
        yield row


def _letter(position: int) -> str:
    found = ""
    position += 1
    while position:
        position, rest = divmod(position - 1, _LETTERS)
        found = chr(ord("A") + rest) + found
    return found


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        # Quindici cifre, come le mostra Excel: 0,1 + 0,2 e' 0.3.
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else f"{value:.15g}"
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, timedelta):
        return f"{value.total_seconds():.15g}"
    return str(value)
