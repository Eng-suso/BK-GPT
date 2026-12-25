"""Quanto pesa davvero un event log grande: la misura dietro i limiti di ``backend/eventlog/limits.py``.

Da BPI Challenge 2019 intero (1,6 milioni di righe vere, 21 colonne) scrive un file del formato e del peso
chiesti: se servono piu' righe i casi si ripetono con un altro codice. Poi il file fa la strada di un caricamento:
compressione, lettore isolato con i suoi tetti, processo dei log grandi, e una alla volta le domande delle schermate.

    uv run python -m scripts.event_log_limits --format csv --mb 1024 --events 4000000

Esce con 1 se una domanda fallisce o se la memoria passa ``--budget-mb``: il tetto del container meno il server.
"""

from __future__ import annotations

import argparse
import csv
import io
import itertools
import json
import multiprocessing
import resource
import sys
import tempfile
import time
import zipfile
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple
from xml.sax.saxutils import escape, quoteattr

from backend.eventlog import compact, limits, linked_tables, ocel_writing, questions, workbench
from backend.eventlog.mapping import ColumnMapping, apply_mapping
from backend.eventlog.readers import Table
from backend.eventlog.workbench import LogFile, Prepared
from backend.eventlog.xes import stream_xes
from scripts.case_baseline import ENGINES, ROOT, Config, engines_for, log_file

CONFIG = ROOT / "docs" / "vpt" / "bench-oc" / "bpic2019.json"
CASE = "case:concept:name"
#: Le righe di un foglio Excel, intestazione compresa.
SHEET_ROWS = 1_048_576
FORMATS = {"csv": "log.csv", "xes": "log.xes", "xlsx": "log.xlsx", "ocel-json": "log.jsonocel", "ocel-xml": "log.xmlocel",
           "ocel-sqlite": "log.sqlite", "linked": "log.zip"}

Row = tuple[str, ...]


class Used(NamedTuple):
    """Memoria massima finora, in MB: il processo che analizza e il lettore isolato che ha lanciato."""

    analysis: int
    reader: int


def used(_prepared: Prepared) -> Used:
    return Used(own_peak(), resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024)


def own_peak() -> int:
    """``ru_maxrss`` di un processo appena nato parte da quello di chi lo ha lanciato; questo no."""
    status = Path("/proc/self/status").read_text(encoding="ascii")
    return int(status.split("VmHWM:")[1].split()[0]) // 1024


def ask(prepared: Prepared, *, engine: str, config: Config) -> None:
    ENGINES[engine](prepared, config)


def counted(prepared: Prepared) -> dict[str, int]:
    log, _, quality = prepared.mapped()
    return {"rows": quality.rows_read, "events": len(log.events), "cases": len(log.cases())}


# --------------------------------------------------------------------------- #
# Il file da provare
# --------------------------------------------------------------------------- #


def repeated(rows: list[Row], case: int) -> Iterator[Row]:
    """Le stesse righe all'infinito, ogni volta con altri casi: ripetute uguali peserebbero meno del vero."""
    yield from rows
    for turn in itertools.count(1):
        for row in rows:
            yield (*row[:case], f"{row[case]}-{turn}", *row[case + 1:])


def write_csv(out: BinaryIO, header: list[str], rows: Iterable[Row], size: int) -> None:
    text = io.TextIOWrapper(out, encoding="utf-8", newline="", write_through=True)
    writer = csv.writer(text)
    writer.writerow(header)
    for block in itertools.batched(rows, 10_000, strict=False):
        writer.writerows(block)
        if out.tell() >= size:
            break
    text.detach()


def write_xes(out: io.BufferedWriter, header: list[str], rows: Iterable[Row], size: int) -> None:
    case = header.index(CASE)
    of_case = [position for position, name in enumerate(header) if name.startswith("case:")]
    of_event = [position for position in range(len(header)) if position not in of_case]

    def line(name: str, value: str) -> str:
        kind = "date" if name == "time:timestamp" else "string"
        return f"<{kind} key={quoteattr(name)} value={quoteattr(value)}/>\n" if value else ""

    out.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<log xes.version="1.0">\n')
    for _, events in itertools.groupby(rows, key=lambda row: row[case]):
        trace = list(events)
        parts = ["<trace>\n", *(line(header[at].removeprefix("case:"), trace[0][at]) for at in of_case)]
        for row in trace:
            parts += ["<event>\n", *(line(header[at], row[at]) for at in of_event), "</event>\n"]
        out.write(("".join(parts) + "</trace>\n").encode())
        if out.tell() >= size:
            break
    out.write(b"</log>\n")


def write_xlsx(out: io.BufferedWriter, header: list[str], rows: Iterable[Row], size: int) -> None:
    """Un foglio con i testi condivisi, come lo salva Excel."""
    texts: dict[str, int] = {}

    def xml(row: Row) -> str:
        return "<row>" + "".join([f'<c t="s"><v>{texts.setdefault(value, len(texts))}</v></c>' for value in row]) + "</row>"

    main = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006"
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as book:
        book.writestr("[Content_Types].xml", (
            f'<Types xmlns="{package}/content-types"><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{kind}.sheet.main+xml"/>'
            f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{kind}.worksheet+xml"/>'
            f'<Override PartName="/xl/sharedStrings.xml" ContentType="{kind}.sharedStrings+xml"/></Types>'
        ))
        book.writestr("_rels/.rels", f'<Relationships xmlns="{package}/relationships">'
                      f'<Relationship Id="r1" Type="{office}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        book.writestr("xl/workbook.xml", f'<workbook {main} xmlns:r="{office}"><sheets>'
                      '<sheet name="Eventi" sheetId="1" r:id="r1"/></sheets></workbook>')
        book.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{package}/relationships">'
                      f'<Relationship Id="r1" Type="{office}/worksheet" Target="worksheets/sheet1.xml"/>'
                      f'<Relationship Id="r2" Type="{office}/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
        with book.open("xl/worksheets/sheet1.xml", "w", force_zip64=True) as sheet:
            sheet.write(f"<worksheet {main}><sheetData>{xml(tuple(header))}".encode())
            for block in itertools.batched(itertools.islice(rows, SHEET_ROWS - 1), 10_000, strict=False):
                sheet.write("".join(map(xml, block)).encode())
                if out.tell() >= size:
                    break
            sheet.write(b"</sheetData></worksheet>")
        with book.open("xl/sharedStrings.xml", "w", force_zip64=True) as shared:
            shared.write(f"<sst {main}>".encode())
            for many in itertools.batched(texts, 10_000, strict=False):
                shared.write("".join([f"<si><t>{escape(text)}</t></si>" for text in many]).encode())
            shared.write(b"</sst>")


WRITERS = {"csv": write_csv, "xes": write_xes, "xlsx": write_xlsx}


def write_objects(out: io.BufferedWriter, format: str, header: list[str], rows: Iterable[Row], size: int, mapping: ColumnMapping) -> None:
    """Un log a oggetti ha un caso, le persone e gli attributi; il peso si cerca da un campione."""
    source = iter(rows)

    def content(many: list[Row]) -> bytes:
        table = Table(tuple(header), tuple(many), None)
        log, _ = apply_mapping(table, mapping)
        return ocel_writing.write(ocel_writing.from_table(log, table, mapping), format.removeprefix("ocel-")).content  # type: ignore[arg-type]

    sample = list(itertools.islice(source, 20_000))
    needed = int(size / len(content(sample)) * len(sample))
    out.write(content(sample + list(itertools.islice(source, max(0, needed - len(sample))))))


def write_linked(out: io.BufferedWriter, header: list[str], rows: Iterable[Row], size: int, mapping: ColumnMapping) -> None:
    """Due tabelle di movimenti, ognuna con meta' del peso, collegate dal codice del caso; ogni altra colonna resta."""
    case, [activity] = mapping.case_id[0], mapping.activity
    moment = mapping.timestamp or mapping.end or ""
    source = iter(rows)
    files: list[tuple[str, bytes]] = []
    for name in ("movimenti-1.csv", "movimenti-2.csv"):
        half = io.BytesIO()
        write_csv(half, header, source, size // 2)
        files.append((name, half.getvalue()))
    used = {case, activity, moment, mapping.resource}
    out.write(linked_tables.packed(files, linked_tables.LinkedTables.model_validate({"tables": [
        {"file": name, "links": [{"column": case, "type": "Ordine"}], "events": [{"column": moment, "activity_column": activity}],
         "resource": mapping.resource, "attributes": [{"name": column, "column": column} for column in header if column not in used]}
        for name, _ in files
    ]})))


def with_codes(rows: Iterable[Row], columns: int) -> Iterator[Row]:
    """In coda a ogni riga dei codici che non si ripetono, come il numero di registrazione di un gestionale."""
    for number, row in enumerate(rows):
        yield (*row, *(f"{number:010d}-{column}-{hash((number, column)) & 0xFFFFFFFFFF:010x}" for column in range(columns)))


def write_file(path: Path, format: str, size: int, events: int, codes: int) -> None:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    with log_file(config).open("rb") as source:
        header, found = stream_xes(source)
        rows = list(found)
    wanted: Iterable[Row] = itertools.islice(repeated(rows, header.index(CASE)), events)
    if codes:
        header = [*header, *(f"codice {column}" for column in range(codes))]
        wanted = with_codes(wanted, codes)
    with path.open("wb") as out:
        if format in WRITERS:
            WRITERS[format](out, header, wanted, size)
        elif format == "linked":
            write_linked(out, header, wanted, size, ColumnMapping.model_validate(config["mapping"]))
        else:
            write_objects(out, format, header, wanted, size, ColumnMapping.model_validate(config["mapping"]))


# --------------------------------------------------------------------------- #
# La strada di un caricamento
# --------------------------------------------------------------------------- #


def measure(path: Path, config: Config) -> dict[str, Any]:
    seconds: dict[str, float] = {}
    peaks: dict[str, int] = {}

    def timed(name: str, work: Any) -> Any:
        began = time.perf_counter()
        answer = work()
        seconds[name] = round(time.perf_counter() - began, 1)
        return answer

    with path.open("rb") as source:
        kept = timed("compress", lambda: compact.compacted(source))
    file = LogFile(path.name, kept.content_hash, max(kept.byte_size, workbench.INLINE_BYTES + 1), None, lambda: kept)
    mapping = ColumnMapping.model_validate(config["mapping"])
    first = timed("read", lambda: workbench.run(file, None, used))
    file = LogFile(file.name, file.content_hash, file.byte_size, "," if path.suffix == ".csv" else None, file.load)
    found = timed("map", lambda: workbench.run(file, mapping, counted))
    peaks["map"] = workbench.run(file, mapping, used).analysis
    for engine in engines_for(config):
        timed(engine, lambda engine=engine: workbench.run(file, mapping, ask, engine=engine, config=config))
        peaks[engine] = workbench.run(file, mapping, used).analysis
        print(engine, seconds[engine], "s", peaks[engine], "MB", file=sys.stderr, flush=True)
    # L'unica risposta grande quanto il file: i codici tornano al server, che li confronta con quelli dell'altro processo.
    timed("codes_to_server", lambda: workbench.run(file, mapping, questions.read_codes))
    return {
        "file_mb": round(kept.byte_size / limits.MB, 1), "stored_mb": round(len(kept.data) / limits.MB, 1), **found,
        "reader_peak_mb": first.reader, "analysis_peak_mb": peaks, "server_peak_mb": own_peak(), "seconds": seconds,
    }


def object_config(config: Config, format: str) -> Config:
    """Le stesse domande su un log a oggetti, dove le colonne hanno altri nomi."""
    case = "Ordine" if format == "linked" else config["mapping"]["case_id"][0]
    return {
        "mapping": {"case_id": [case], "activity": ["ocel:activity"], "timestamp": "ocel:timestamp"},
        "comparisons": {key: value for key, value in config["comparisons"].items() if key != "group_by"},
        "timings": {key: value for key, value in config["timings"].items() if key != "group_by"},
        "documents": config["documents"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--format", choices=FORMATS, required=True)
    parser.add_argument("--mb", type=int, required=True)
    parser.add_argument("--events", type=int, required=True)
    parser.add_argument("--codes", type=int, default=0, help="colonne in piu', con un valore diverso a ogni riga")
    parser.add_argument("--budget-mb", type=int)
    args = parser.parse_args()
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / FORMATS[args.format]
        # In un processo suo: le righe con cui si scrive il file non contano nella misura.
        with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as writer:
            writer.submit(write_file, path, args.format, args.mb * limits.MB, args.events, args.codes).result()
        found = measure(path, object_config(config, args.format) if args.format.startswith(("ocel", "linked")) else config)
    workbench.close()
    print(json.dumps({"format": args.format, "codes": args.codes, **found}, ensure_ascii=False))
    return int(args.budget_mb is not None and max(found["analysis_peak_mb"].values()) > args.budget_mb)


if __name__ == "__main__":
    sys.exit(main())
