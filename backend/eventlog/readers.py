"""Lettura dei file di event log in tabella: intestazione e righe di testo.

Il mapping (``mapping.py``) decide cosa significa ogni colonna; qui si legge e
basta. CSV con codifica e separatore riconosciuti; XES appiattito in una riga
per evento, con gli attributi del trace prefissati ``case:`` come fa la
convenzione di pm4py, cosi' il mapping li tratta come colonne qualsiasi.
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import islice
from xml.etree.ElementTree import Element, ParseError

from defusedxml import ElementTree as SafeElementTree
from defusedxml.common import DefusedXmlException

from backend.eventlog.model import CanonicalEvent
from backend.workspace_services.evidence import confined
from backend.workspace_services.evidence.canonical import SourceUnreadable
from backend.workspace_services.evidence.plaintext import text_encoding

CANDIDATE_DELIMITERS = ",;\t|"
_SNIFFED_LINES = 20
#: Ogni quante righe si dice a che punto e' la lettura.
PROGRESS_ROWS = 20_000
#: La riga 1 del file e' l'intestazione.
FIRST_ROW = 2

#: Riceve la quota di lavoro fatta, da 0 a 1.
OnProgress = Callable[[float], None]


class EventLogFileError(SourceUnreadable):
    """Il file non si legge come event log; il messaggio dice perche'."""


@dataclass(frozen=True, slots=True)
class Table:
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    delimiter: str | None = None
    format: str = "csv"

    def row_of(self, event: CanonicalEvent) -> tuple[str, ...] | None:
        """La riga da cui viene l'evento. Chi vuole un dato non mappato passa da qui: nessun altro conta le righe del file."""
        return self.rows[event.source_row - FIRST_ROW] if event.source_row else None

    def cell(self, event: CanonicalEvent, position: int) -> str:
        row = self.row_of(event)
        return row[position].strip() if row is not None else ""

    def values(self, events: Iterable[CanonicalEvent], position: int) -> set[str]:
        """I valori diversi di una colonna negli eventi, senza quelli vuoti."""
        return {self.cell(event, position) for event in events} - {""}


def read_csv(payload: bytes, delimiter: str | None = None) -> Table:
    """Il CSV come tabella. Senza ``delimiter`` lo si riconosce dalle prime righe."""
    return _whole(*_stream_csv(payload, delimiter))


def _whole(table: Table, rows: Iterable[Sequence[str]]) -> Table:
    # Casi, passi e persone si ripetono su migliaia di righe: un solo testo per valore.
    known: dict[str, str] = {}
    return replace(table, rows=tuple([tuple([known.setdefault(cell, cell) for cell in row]) for row in rows]))


def _stream_csv(payload: bytes, delimiter: str | None) -> tuple[Table, Iterator[tuple[str, ...]]]:
    try:
        encoding = text_encoding(payload)
    except SourceUnreadable as exc:
        raise EventLogFileError(str(exc)) from exc
    head = "".join(islice(_lines(payload, encoding), _SNIFFED_LINES))
    sep = delimiter or (detect_delimiter(head) if head.strip() else CANDIDATE_DELIMITERS[0])
    rows = _records(payload, encoding, sep)
    header = next(rows, None)
    if header is None:
        raise EventLogFileError("Il file è vuoto.")
    if len(header) < 2:
        raise EventLogFileError(
            "Il file ha una sola colonna: il separatore non è stato riconosciuto. Indicalo a mano."
        )
    duplicates = sorted(name for name, times in Counter(header).items() if times > 1)
    if duplicates:
        raise EventLogFileError(f"Colonne con lo stesso nome: {', '.join(duplicates)}.")
    return Table(header=header, rows=(), delimiter=sep, format="csv"), _csv_events(rows, len(header))


def _csv_events(rows: Iterator[tuple[str, ...]], width: int) -> Iterator[tuple[str, ...]]:
    for line_number, row in enumerate(rows, start=2):
        if len(row) > width:
            raise EventLogFileError(
                f"La riga {line_number} contiene {len(row)} valori, ma il file ha {width} colonne. "
                "Controlla il separatore o le virgolette nell'export."
            )
        yield row + ("",) * (width - len(row))


def _lines(payload: bytes, encoding: str) -> io.TextIOWrapper:
    """Il testo del file riga per riga: un export grande non si tiene decodificato per intero."""
    return io.TextIOWrapper(io.BytesIO(payload), encoding=encoding, newline="\n")


def _records(payload: bytes, encoding: str, delimiter: str) -> Iterator[tuple[str, ...]]:
    """Le righe non vuote del CSV, con le celle senza spazi ai bordi."""
    try:
        for row in csv.reader(_lines(payload, encoding), delimiter=delimiter):
            cells = tuple([cell.strip() for cell in row])
            if any(cells):
                yield cells
    except csv.Error as exc:
        raise EventLogFileError("Il CSV non è valido: controlla virgolette e separatori.") from exc


def detect_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:_SNIFFED_LINES])
    try:
        return csv.Sniffer().sniff(sample, delimiters=CANDIDATE_DELIMITERS).delimiter
    except csv.Error:
        # Il separatore piu' frequente nella prima riga: lo Sniffer rinuncia
        # quando le righe hanno campi vuoti in posizioni diverse.
        first = text.splitlines()[0]
        return max(CANDIDATE_DELIMITERS, key=first.count)


def read_xes(payload: bytes) -> Table:
    """Il log XES appiattito: una riga per evento, attributi del trace come ``case:<nome>``."""
    return _whole(*_stream_xes(payload))


def _stream_xes(payload: bytes) -> tuple[Table, Iterator[tuple[str, ...]]]:
    # Il file arriva da fuori: defusedxml rifiuta entita' esterne e espansioni
    # ricorsive (XXE, billion laughs) invece di eseguirle.
    try:
        root = SafeElementTree.fromstring(payload)
    except DefusedXmlException as exc:
        raise EventLogFileError("Il file XES contiene costrutti XML non ammessi (entità o DTD).") from exc
    except ParseError as exc:
        raise EventLogFileError("Il file XES non è un XML valido.") from exc
    traces = [element for element in root if _local(element.tag) == "trace"]
    if not traces:
        raise EventLogFileError("Il file XES non contiene tracce.")

    records: list[dict[str, str]] = []
    # Un dizionario tiene l'ordine e non rilegge tutte le colonne a ogni attributo.
    columns: dict[str, None] = {}
    for trace in traces:
        case_values = {f"case:{key}": value for key, value in _attributes(trace).items()}
        for event in (element for element in trace if _local(element.tag) == "event"):
            record = {**case_values, **_attributes(event)}
            records.append(record)
            columns.update(dict.fromkeys(record))
    if not records:
        raise EventLogFileError("Il file XES non contiene eventi.")
    header = tuple(columns)
    rows = (tuple([record.get(column, "") for column in header]) for record in records)
    return Table(header=header, rows=(), format="xes"), rows


def read_table(filename: str, payload: bytes, delimiter: str | None = None) -> Table:
    return _whole(*stream_table(filename, payload, delimiter))


def stream_table(
    filename: str, payload: bytes, delimiter: str | None = None
) -> tuple[Table, Iterator[tuple[str, ...]]]:
    """La tabella senza righe, e le righe una alla volta: un log largo non sta due volte in memoria."""
    if filename.lower().endswith(".xes"):
        return _stream_xes(payload)
    if filename.lower().endswith((".csv", ".txt", ".tsv")):
        return _stream_csv(payload, delimiter)
    raise EventLogFileError("Formato non supportato: servono CSV o XES.")


def read_uploaded_table(
    filename: str, payload: bytes, delimiter: str | None = None, *, on_progress: OnProgress | None = None
) -> Table:
    """`read_table` per un file caricato: la lettura gira nel processo isolato (SEC-17).

    Raises:
        EventLogFileError: Il file non si legge come event log.
        confined.ReaderInterrupted: La lettura e' stata fermata; si puo' riprovare.
    """
    task: confined.Task = "event_log" if len(payload) <= confined.USUAL_FILE_BYTES else "large_event_log"
    try:
        answer = confined.read(task, payload, on_progress=on_progress, filename=filename, delimiter=delimiter)
    except SourceUnreadable as exc:
        raise EventLogFileError(str(exc)) from exc
    table = next(answer)
    return _whole(
        Table(header=tuple(table["header"]), rows=(), delimiter=table["delimiter"], format=table["format"]),
        (row for rows in answer for row in rows),
    )


def _attributes(element: Element) -> dict[str, str]:
    values: dict[str, str] = {}
    for child in element:
        key = child.get("key")
        if key is not None and child.get("value") is not None:
            values[key] = child.get("value", "")
    return values


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
