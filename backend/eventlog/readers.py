"""Lettura dei file di event log in tabella: intestazione e righe di testo.

Il mapping (``mapping.py``) decide cosa significa ogni colonna; qui si legge e
basta. CSV con codifica e separatore riconosciuti; Excel, un foglio per tabella
(``workbook.py``); XES appiattito in una riga per evento, con gli attributi del trace
prefissati ``case:`` come fa la convenzione di pm4py, cosi' il mapping li tratta come
colonne qualsiasi (``xes.py``). OCEL 2.0 in una riga per evento, con gli oggetti di ogni
riga accanto (``linked.py``).
"""

from __future__ import annotations

import csv
import io
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import islice
from operator import itemgetter
from typing import Any

from backend.eventlog import linked_tables, workbook
from backend.eventlog.compact import Compact, Content, opened, size_of, whole
from backend.eventlog.linked import LinkedRows, linked_rows
from backend.eventlog.model import CanonicalEvent
from backend.eventlog.ocel import Broken, BrokenRule, Ocel, checked, from_values, to_values
from backend.eventlog.ocel_reading import format_of, read_ocel
from backend.eventlog.xes import stream_xes
from backend.workspace_services.evidence import confined
from backend.workspace_services.evidence.canonical import SourceUnreadable
from backend.workspace_services.evidence.plaintext import encoding_of

CANDIDATE_DELIMITERS = ",;\t|"
_SNIFFED_LINES = 20
#: Ogni quante righe si dice a che punto e' la lettura.
PROGRESS_ROWS = 20_000
_ROWS_PER_VALUE = 1_000
UNSUPPORTED = "Formato non supportato: servono CSV, Excel (.xlsx), XES o OCEL 2.0 (JSON, XML, SQLite)."
#: La riga 1 del file e' l'intestazione.
FIRST_ROW = 2

#: Riceve la quota di lavoro fatta, da 0 a 1.
OnProgress = Callable[[float], None]


class EventLogFileError(SourceUnreadable):
    """Il file non si legge come event log; il messaggio dice perche'."""


class TooManyRows(EventLogFileError):
    """Il log ha piu' eventi di quanti questa macchina ne analizza."""

    def __init__(self, limit: int) -> None:
        # Il numero resta in ``args``: con quello l'errore si ricrea passando dal processo dei log grandi al server.
        super().__init__(limit)

    def __str__(self) -> str:
        said = f"{self.args[0]:,}".replace(",", ".")
        return f"Il file ha più di {said} eventi, il massimo analizzabile qui: dividilo per periodo o per società."


@dataclass(frozen=True, slots=True)
class Table:
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    delimiter: str | None = None
    format: str = "csv"
    #: Gli oggetti di ogni riga, se il file li dice lui (OCEL). Senza, li indica il consulente nel mapping.
    linked: LinkedRows | None = None
    #: Dove la numerazione delle righe del file salta (``workbook.Breaks``); vuoto, i dati iniziano dalla seconda.
    breaks: tuple[tuple[int, int], ...] = ()

    def lines(self) -> Iterator[int]:
        """Il numero che ogni riga ha nel file, come lo vede chi lo apre."""
        breaks = self.breaks or ((0, FIRST_ROW),)
        ends = (*(position for position, _ in breaks[1:]), len(self.rows))
        for (position, line), end in zip(breaks, ends, strict=True):
            yield from range(line, line + end - position)

    def _index(self, line: int) -> int:
        if not self.breaks:
            return line - FIRST_ROW
        position, start = self.breaks[bisect_right(self.breaks, line, key=itemgetter(1)) - 1]
        return position + line - start

    def cell(self, event: CanonicalEvent, position: int) -> str:
        """Il dato del file per quell'evento. Chi vuole un dato non mappato passa da qui: nessun altro conta le righe.

        Un evento che tocca due ordini sta in due casi: in ognuno la colonna dell'ordine dice il suo.
        """
        if not event.source_row:
            return ""
        index = self._index(event.source_row)
        if self.linked is not None and (own := self.linked.own(index, position, event.case_id)) is not None:
            return own
        return self.rows[index][position].strip()

    def codes(self, event: CanonicalEvent, position: int) -> tuple[str, ...]:
        """Come ``cell``, ma una cella che elenca piu' oggetti li da' uno per uno."""
        if event.source_row and self.linked is not None:
            found = self.linked.codes(self._index(event.source_row), position, event.case_id)
            if found is not None:
                return found
        return (self.cell(event, position),)

    def each(self, event: CanonicalEvent, position: int) -> tuple[str, ...]:
        """Tutti i valori della riga, uno per oggetto: non dipendono dal caso da cui la si guarda."""
        if not event.source_row:
            return ()
        index = self._index(event.source_row)
        found = self.linked.each(index, position) if self.linked is not None else None
        return found if found is not None else (self.rows[index][position].strip(),)

    def column(self, position: int) -> Iterable[str]:
        """Tutti i valori di una colonna del file, un oggetto alla volta."""
        found = self.linked.of_type(position) if self.linked is not None else None
        return found if found is not None else (row[position] for row in self.rows)

    def values(self, events: Iterable[CanonicalEvent], position: int) -> set[str]:
        """I valori diversi di una colonna negli eventi, senza quelli vuoti."""
        return {self.cell(event, position) for event in events} - {""}


@dataclass(frozen=True, slots=True)
class Reading:
    """Una tabella mentre la si legge: le righe si scorrono una volta sola.

    ``header`` e' completa a righe finite: in XES un attributo puo' comparire solo in fondo. Una riga letta prima e'
    piu' corta, e le mancano valori vuoti.
    """

    header: list[str]
    rows: Iterator[Sequence[str]]
    format: str
    delimiter: str | None = None
    #: Come l'intestazione, si completano a righe finite.
    breaks: workbook.Breaks = field(default_factory=list)

    def table(self, max_rows: int | None = None) -> Table:
        """
        Raises:
            TooManyRows: le righe sono piu' di ``max_rows``.
            EventLogFileError: il file si rivela illeggibile mentre lo si scorre.
        """
        # Casi, passi e persone si ripetono su migliaia di righe: un solo testo per valore.
        known: dict[str, str] = {}
        rows: list[tuple[str, ...]] = []
        try:
            for row in self.rows:
                if max_rows is not None and len(rows) >= max_rows:
                    raise TooManyRows(max_rows)
                rows.append(tuple([known.setdefault(cell, cell) for cell in row]))
        except EventLogFileError:
            raise
        except SourceUnreadable as exc:
            raise EventLogFileError(str(exc)) from exc
        width = len(self.header)
        for position, one in enumerate(rows):
            if len(one) < width:
                rows[position] = one + ("",) * (width - len(one))
        return Table(
            header=tuple(self.header), rows=tuple(rows), delimiter=self.delimiter, format=self.format,
            breaks=tuple((position, line) for position, line in self.breaks),
        )


def read_csv(content: Content, delimiter: str | None = None) -> Table:
    """Il CSV come tabella. Senza ``delimiter`` lo si riconosce dalle prime righe."""
    return _stream_csv(content, delimiter).table()


def _stream_csv(content: Content, delimiter: str | None) -> Reading:
    try:
        encoding = encoding_of(lambda: opened(content))
    except SourceUnreadable as exc:
        raise EventLogFileError(str(exc)) from exc
    with _lines(content, encoding) as lines:
        head = "".join(islice(lines, _SNIFFED_LINES))
    sep = delimiter or (detect_delimiter(head) if head.strip() else CANDIDATE_DELIMITERS[0])
    rows = _records(content, encoding, sep)
    header = next(rows, None)
    if header is None:
        raise EventLogFileError("Il file è vuoto.")
    if len(header) < 2:
        raise EventLogFileError(
            "Il file ha una sola colonna: il separatore non è stato riconosciuto. Indicalo a mano."
        )
    _check_names(header)
    return Reading(list(header), _csv_events(rows, len(header)), "csv", sep)


def _check_names(header: Iterable[str]) -> None:
    duplicates = sorted(name for name, times in Counter(header).items() if times > 1)
    if duplicates:
        raise EventLogFileError(f"Colonne con lo stesso nome: {', '.join(duplicates)}.")


def _csv_events(rows: Iterator[tuple[str, ...]], width: int) -> Iterator[tuple[str, ...]]:
    for line_number, row in enumerate(rows, start=2):
        if len(row) > width:
            raise EventLogFileError(
                f"La riga {line_number} contiene {len(row)} valori, ma il file ha {width} colonne. "
                "Controlla il separatore o le virgolette nell'export."
            )
        yield row + ("",) * (width - len(row))


def _lines(content: Content, encoding: str) -> io.TextIOWrapper:
    """Il testo del file riga per riga: un export grande non si tiene decodificato per intero."""
    return io.TextIOWrapper(opened(content), encoding=encoding, newline="\n")


def _records(content: Content, encoding: str, delimiter: str) -> Iterator[tuple[str, ...]]:
    """Le righe non vuote del CSV, con le celle senza spazi ai bordi."""
    try:
        for row in csv.reader(_lines(content, encoding), delimiter=delimiter):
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


def read_xes(content: Content) -> Table:
    """Il log XES appiattito: una riga per evento, attributi del trace come ``case:<nome>``."""
    return stream_table(".xes", content).table()


def _stream_workbook(content: Content, sheet: str | None) -> Reading:
    try:
        header, rows, breaks = workbook.sheet_rows(whole(content), sheet)
    except SourceUnreadable as exc:
        raise EventLogFileError(str(exc)) from exc
    return Reading(header, rows, workbook.FORMAT, breaks=breaks)


def read_table(filename: str, content: Content, delimiter: str | None = None, sheet: str | None = None) -> Table:
    if (found := _objects_in(filename)) is not None:
        return _linked(found, *_object_log(found, filename, content))
    return stream_table(filename, content, delimiter, sheet).table()


def stream_table(filename: str, content: Content, delimiter: str | None = None, sheet: str | None = None) -> Reading:
    """La tabella con le righe una alla volta: un log largo non sta due volte in memoria."""
    if filename.lower().endswith(".xes"):
        return Reading(*stream_xes(opened(content)), "xes")
    if workbook.is_workbook(filename):
        reading = _stream_workbook(content, sheet)
        _check_names(reading.header)
        return reading
    if filename.lower().endswith((".csv", ".txt", ".tsv")):
        return _stream_csv(content, delimiter)
    raise EventLogFileError(UNSUPPORTED)


def stream_values(filename: str, content: Content, delimiter: str | None, sheet: str | None = None) -> Iterator[Any]:
    """Il file come valori JSON, dal lettore isolato a ``read_uploaded_table``: prima che cos'e', poi il contenuto a blocchi."""
    if (found := _objects_in(filename)) == linked_tables.FORMAT:
        # Le tabelle com'erano: unite pesano molte volte di piu'. Le unisce chi riceve la risposta.
        spec, files = linked_tables.unpacked(whole(content))
        yield {"format": found, "choices": spec.model_dump(mode="json")}
        for _, reading in _linked_readings(spec, dict(files)):
            yield from _blocks(reading.rows)
            yield {"header": reading.header, "breaks": reading.breaks}
        return
    if found is not None:
        yield {"format": found}
        yield from to_values(*_object_log(found, filename, content))
        return
    reading = stream_table(filename, content, delimiter, sheet)
    yield {"delimiter": reading.delimiter, "format": reading.format}
    yield from _blocks(reading.rows)
    yield {"header": reading.header, "breaks": reading.breaks}


def _linked_readings(
    spec: linked_tables.LinkedTables, files: Mapping[str, bytes]
) -> Iterator[tuple[str, Reading]]:
    for table in spec.tables:
        yield table.name(), stream_table(table.file, files[table.file], sheet=table.sheet)


def sheet_heads(content: bytes, rows: int) -> Iterator[Any]:
    """Ogni foglio con dei dati e le sue prime righe, come valori JSON. Uno con colonne omonime si rifiuta solo se scelto."""
    for name in workbook.sheets(content):
        reading = _stream_workbook(content, name)
        yield {"sheet": name, "header": reading.header, "rows": list(islice(reading.rows, rows))}


def _blocks(rows: Iterator[Sequence[str]]) -> Iterator[list[Sequence[str]]]:
    """Una riga per valore costerebbe il doppio del tempo."""
    while block := list(islice(rows, _ROWS_PER_VALUE)):
        yield block


def _objects_in(filename: str) -> str | None:
    """Il formato, se il file elenca da solo gli oggetti di ogni evento."""
    return linked_tables.FORMAT if filename.lower().endswith(linked_tables.SUFFIX) else format_of(filename)


def _object_log(found: str, filename: str, content: Content) -> tuple[Ocel, dict[BrokenRule, Broken]]:
    if found != linked_tables.FORMAT:
        return checked(read_ocel(filename, content))
    spec, files = linked_tables.unpacked(whole(content))
    return _joined({name: reading.table() for name, reading in _linked_readings(spec, dict(files))}, spec)


def _joined(tables: dict[str, Table], spec: linked_tables.LinkedTables) -> tuple[Ocel, dict[BrokenRule, Broken]]:
    log, unread = linked_tables.joined(tables, spec)
    log, broken = checked(log)
    return log, {**broken, **unread}


def _table_in(answer: Iterator[Any], about: Mapping[str, Any], max_rows: int | None = None) -> Table:
    """Una tabella mandata da ``stream_values``: prima le righe, poi l'intestazione."""
    header: list[str] = []
    breaks: workbook.Breaks = []

    def rows() -> Iterator[Sequence[str]]:
        for value in answer:
            if isinstance(value, dict):
                header.extend(value["header"])
                breaks.extend(value["breaks"])
                return
            yield from value

    return Reading(header, rows(), about["format"], about.get("delimiter"), breaks).table(max_rows)


def _linked(found: str, log: Ocel, broken: dict[BrokenRule, Broken]) -> Table:
    try:
        header, rows, linked = linked_rows(log, broken)
    except SourceUnreadable as exc:
        raise EventLogFileError(str(exc)) from exc
    return Table(header=header, rows=rows, format=found, linked=linked)


def read_uploaded_table(
    filename: str, content: Content, delimiter: str | None = None, *, sheet: str | None = None,
    max_rows: int | None = None, on_progress: OnProgress | None = None,
) -> Table:
    """`read_table` per un file caricato: la lettura gira nel processo isolato (SEC-17).

    Raises:
        TooManyRows: Il file ha piu' di ``max_rows`` eventi.
        EventLogFileError: Il file non si legge come event log.
        confined.ReaderInterrupted: La lettura e' stata fermata; si puo' riprovare.
    """
    task: confined.Task = "event_log" if workbook.opened_size(filename, size_of(content)) <= confined.USUAL_FILE_BYTES else "large_event_log"
    try:
        answer = confined.read(
            task, content.data if isinstance(content, Compact) else content, on_progress=on_progress,
            filename=filename, delimiter=delimiter, sheet=sheet, compact="zstd" if isinstance(content, Compact) else None,
        )
    except SourceUnreadable as exc:
        # Un foglio si apre intero, un CSV si scorre: lo stesso contenuto passa.
        too_many = workbook.is_workbook(filename) and str(exc) == confined.TOO_COMPLEX
        raise EventLogFileError(workbook.TOO_MANY_CELLS if too_many else str(exc)) from exc
    about = next(answer)
    if _objects_in(filename) is None:
        return _table_in(answer, about, max_rows)
    try:
        if "choices" in about:
            spec = linked_tables.LinkedTables.model_validate(about["choices"])
            table = _linked(about["format"], *_joined({table.name(): _table_in(answer, about) for table in spec.tables}, spec))
        else:
            table = _linked(about["format"], *from_values(answer))
    except SourceUnreadable as exc:
        raise EventLogFileError(str(exc)) from exc
    if max_rows is not None and len(table.rows) > max_rows:
        raise TooManyRows(max_rows)
    return table


@dataclass(frozen=True, slots=True)
class SheetHead:
    sheet: str
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


def uploaded_sheets(content: bytes, rows: int) -> list[SheetHead]:
    """I fogli di un Excel caricato, con le prime righe, letti nel processo isolato.

    Raises:
        Le stesse di ``read_uploaded_table``.
    """
    task: confined.Task = "workbook" if workbook.opened_size(workbook.SUFFIX, len(content)) <= confined.USUAL_FILE_BYTES else "large_workbook"
    try:
        found = list(confined.read(task, content, rows=str(rows)))
    except SourceUnreadable as exc:
        raise EventLogFileError(workbook.TOO_MANY_CELLS if str(exc) == confined.TOO_COMPLEX else str(exc)) from exc
    return [SheetHead(one["sheet"], tuple(one["header"]), tuple(map(tuple, one["rows"]))) for one in found]
