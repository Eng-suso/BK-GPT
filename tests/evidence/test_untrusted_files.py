"""Un file caricato puo' essere ostile: si rifiuta con un motivo, e l'app resta in piedi (SEC-17)."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import zipfile

import httpx
import pytest
from openpyxl import Workbook

from backend.eventlog.readers import EventLogFileError, read_table, read_uploaded_table
from backend.workspace_services.evidence import confined, documents, plaintext
from backend.workspace_services.evidence.canonical import CanonicalSource, SourceUnreadable
from backend.workspace_services.evidence.ooxml import check_ooxml_archive
from backend.workspace_services.evidence.xlsx import parse_xlsx, render_text
from backend.workspace_services.source_ingestion import (
    SourceFileError,
    inspect_upload,
    parse_source_file,
)

_DOCTYPE = '<!DOCTYPE x [<!ENTITY a "boom">]>'
_WORD = (
    '<Types><Override PartName="/word/document.xml" ContentType="application/'
    'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
)


def _archive(parts: dict[str, str | bytes]) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return stream.getvalue()


def _docx(document: str | bytes = "<w:document/>", **parts: str | bytes) -> bytes:
    return _archive({"[Content_Types].xml": _WORD, "word/document.xml": document, **parts})


def _workbook() -> bytes:
    workbook = Workbook()
    workbook.active["A1"] = "Ordine"
    workbook.active["B2"] = 42.5
    workbook.create_sheet("Storico")["C3"] = "vecchio"
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def _workbook_bomb() -> bytes:
    """180 KB che si espandono in due milioni e mezzo di celle."""
    row = "<row>" + "<c><v>1</v></c>" * 100 + "</row>"
    sheet = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        + row * 25_000
        + "</sheetData></worksheet>"
    )
    source = zipfile.ZipFile(io.BytesIO(_workbook()))
    parts: dict[str, str | bytes] = {name: source.read(name) for name in source.namelist()}
    return _archive({**parts, "xl/worksheets/sheet1.xml": sheet})


# --- il contenuto e' quello che dice di essere -------------------------------


@pytest.mark.parametrize(
    "document",
    [
        _DOCTYPE + "<x/>",
        "<!--" + " " * 10_000 + "-->" + _DOCTYPE + "<x/>",
        (_DOCTYPE + "<x/>").encode("utf-16"),
        (_DOCTYPE + "<x/>").encode("utf-16-be"),
        (_DOCTYPE + "<x/>").encode("utf-32"),
        ('<?xml version="1.0" encoding="UTF-7"?><x>+ADwAIQ-DOCTYPE</x>').encode(),
        " " * 600 + _DOCTYPE + "<x/>",
        '<?xml version="1.0"' + " " * 600 + 'encoding="UTF-7"?><x/>',
        '<?xml version="1.0" encoding="UTF-7"',
        ('<?xml version="1.0" encoding="cp037"?>' + _DOCTYPE).encode("cp037"),
    ],
    ids=["in-testa", "dopo-un-commento", "utf-16", "utf-16-senza-bom", "utf-32", "utf-7",
         "dopo-molti-spazi", "codifica-lontana", "dichiarazione-aperta", "ebcdic"],
)
def test_dangerous_xml_is_found_wherever_it_hides(document: str | bytes) -> None:
    with pytest.raises(SourceUnreadable, match="XML non sicuro"):
        check_ooxml_archive(_docx(document), ".docx")


def test_an_embedded_image_cannot_carry_entities() -> None:
    with pytest.raises(SourceUnreadable, match="XML non sicuro"):
        check_ooxml_archive(_docx(**{"word/document.svg": _DOCTYPE + "<svg/>"}), ".docx")


def test_ordinary_office_files_pass() -> None:
    check_ooxml_archive(_docx("<w:document/>".encode("utf-16")), ".docx")
    # Un disegno SVG ha di norma il suo DOCTYPE, e non lo apre nessun lettore.
    check_ooxml_archive(_docx(**{"word/media/logo.svg": "<!DOCTYPE svg><svg/>"}), ".docx")
    check_ooxml_archive(_workbook(), ".xlsx")


@pytest.mark.parametrize(
    ("name", "payload", "reason"),
    [
        ("a.docx", _archive({"ciao.txt": "x"}), "non corrisponde a un file Word"),
        ("a.docx", _workbook(), "non corrisponde a un file Word"),
        ("a.xlsx", _docx(), "non corrisponde a un file Excel"),
        ("a.pptx", _docx(), "non corrisponde a un file PowerPoint"),
        ("a.txt", b"MZ\x90\x00" + b"\x01" * 200, "non è testo"),
        ("a.csv", _workbook(), "non è testo"),
        ("a.md", b"%PDF-1.7 testo", "non è testo"),
    ],
)
def test_a_renamed_file_is_refused(name: str, payload: bytes, reason: str) -> None:
    with pytest.raises(SourceFileError, match=reason):
        inspect_upload(name, payload)


def test_a_damaged_archive_has_a_reason() -> None:
    payload = bytearray(_docx("<x>" + "q" * 5_000 + "</x>"))
    at = payload.index(b"word/document.xml") + len("word/document.xml") + 4
    payload[at] ^= 0xFF
    with pytest.raises(SourceFileError, match="danneggiato"):
        inspect_upload("a.docx", bytes(payload))


def test_text_saved_by_windows_programs_is_still_text() -> None:
    assert plaintext.decode_plain_text("Verifica del città".encode("utf-16")) == "Verifica del città"
    assert plaintext.decode_plain_text("Verifica del città".encode("cp1252")) == "Verifica del città"
    for encoding in ("utf-16-le", "utf-16-be"):
        assert plaintext.decode_plain_text("Verifica del città".encode(encoding)) == "Verifica del città"
    # Un carattere sporco in un export vecchio, o la fine file del DOS, non lo rende un programma.
    assert plaintext.decode_plain_text(b"a;b\r\n1;2\r\n\x1a")
    assert plaintext.decode_plain_text(b"ordine;importo\n" * 50 + b"\x00")


# --- la lettura non puo' portarsi via l'app ----------------------------------


def test_the_confined_reader_reads_the_same_as_the_parser() -> None:
    payload = _workbook()
    direct = parse_xlsx(payload)

    parsed = parse_source_file("ordini.xlsx", payload, None)

    assert parsed.evidence == direct
    assert parsed.text == render_text(direct)
    assert CanonicalSource.from_dicts(direct.head_to_dict(), direct.to_dict()["segments"]) == direct

    log = b"case;activity\n1;Approva\n1;Paga\n"
    assert read_uploaded_table("log.csv", log) == read_table("log.csv", log)


_LIMITS = pytest.mark.skipif(sys.platform != "linux", reason="i limiti li mette il sistema")


@_LIMITS
def test_a_workbook_built_to_exhaust_memory_is_refused() -> None:
    with pytest.raises(SourceFileError, match="complesso"):
        parse_source_file("ordini.xlsx", _workbook_bomb(), None)


# Tuple una dentro l'altra: alla fine non c'e' posto nemmeno per una tupla sola.
_NO_MEMORY_LEFT = """
import gc, os
from backend.workspace_services.evidence import confined_child
def source(payload):
    gc.disable()
    kept = None
    while True:
        kept = (kept, None)
confined_child._TASKS["source"] = source
os._exit(confined_child.main())
"""


@_LIMITS
def test_the_reader_says_it_ran_out_of_memory_even_with_none_left() -> None:
    done = subprocess.run([sys.executable, "-c", _NO_MEMORY_LEFT, "source", "{}"], input=b"", check=False)
    assert done.returncode == confined.EXIT_LIMIT


@_LIMITS
def test_an_event_log_built_to_exhaust_memory_is_refused() -> None:
    wide = (",".join(f"c{i}" for i in range(50_000)) + "\n" + "a,b\n" * 20_000).encode()
    with pytest.raises(EventLogFileError, match="complesso"):
        read_uploaded_table("log.csv", wide)


@_LIMITS
def test_a_csv_whose_header_repeats_on_every_row_is_refused() -> None:
    # Un'intestazione lunghissima si ripete su ogni riga: 2 MB ne diventano migliaia.
    header = b"x" * 100_000 + b",b\n" + b"1,2\n" * 200_000
    with pytest.raises(SourceFileError, match="complesso"):
        parse_source_file("righe.csv", header, None)


def test_the_reader_does_not_receive_the_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "segreto")
    monkeypatch.setenv("WORKSPACE_DATABASE_URL", "segreto")
    seen: dict[str, dict[str, str]] = {}
    real = subprocess.run

    def spy(*args, **kwargs):
        seen["env"] = kwargs["env"]
        return real(*args, **kwargs)

    monkeypatch.setattr(confined.subprocess, "run", spy)
    confined.read("event_log", b"a;b\n1;2\n", filename="a.csv", delimiter=None)

    assert "segreto" not in seen["env"].values()
    assert set(seen["env"]) <= {
        "PATH", "SYSTEMROOT", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL",
        "PYTHONDONTWRITEBYTECODE", "PYTHONUTF8", "OPENBLAS_NUM_THREADS",
    }


@_LIMITS
@pytest.mark.parametrize("columns", [30, 8], ids=["largo", "lungo"])
def test_a_large_honest_event_log_is_read(columns: int) -> None:
    rows = 1_500_000 // columns
    log = (",".join(f"c{i}" for i in range(columns)) + "\n" + ("valore," * (columns - 1) + "fine\n") * rows).encode()
    assert len(read_uploaded_table("log.csv", log).rows) == rows


@_LIMITS
def test_a_large_honest_workbook_with_formulas_is_read() -> None:
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Ordini")
    for row in range(1, 10_001):
        sheet.append([row, "Fornitore", 12.5, f"=C{row}*2", "Approvato", "Rossi", "EUR", "a", "b", "c"])
    stream = io.BytesIO()
    workbook.save(stream)
    parsed = parse_source_file("ordini.xlsx", stream.getvalue(), None)
    assert parsed.evidence is not None and parsed.evidence.status == "complete"
    assert len(parsed.evidence.segments) == 100_000


def test_too_much_text_says_so_instead_of_blaming_the_file() -> None:
    with pytest.raises(SourceFileError, match="troppo grande"):
        parse_source_file("lungo.txt", "è una riga\n\n".encode() * 500_000, None)


@pytest.mark.parametrize("code", [-9, 1, 13], ids=["fermato", "python-non-parte", "disco-pieno"])
def test_a_fault_of_the_machine_can_be_retried(monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    monkeypatch.setattr(
        confined.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, returncode=code)
    )
    with pytest.raises(confined.ReaderInterrupted):
        confined.read("check", b"%PDF", extension=".pdf")


@pytest.mark.skipif(os.name != "posix", reason="segnali POSIX")
def test_a_native_library_out_of_memory_is_a_file_too_complex(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        confined.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, returncode=-6)
    )
    with pytest.raises(SourceUnreadable, match="complesso"):
        confined.read("check", b"%PDF", extension=".pdf")


@pytest.mark.skipif(os.name != "posix", reason="segnali POSIX")
def test_a_crash_of_the_library_is_the_fault_of_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        confined.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, returncode=-11)
    )
    with pytest.raises(SourceUnreadable, match="danneggiato"):
        confined.read("check", b"%PDF", extension=".pdf")


def test_a_reader_out_of_time_can_be_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    def too_slow(*args, **kwargs):
        raise subprocess.TimeoutExpired("lettore", 1)

    monkeypatch.setattr(confined.subprocess, "run", too_slow)
    with pytest.raises(confined.ReaderInterrupted):
        confined.read("check", b"%PDF", extension=".pdf")


def test_an_unexpected_failure_does_not_log_the_content(caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(SourceUnreadable, match="danneggiato"):
        confined.read("check", b"contenuto riservato", extension=".sconosciuta")
    assert "KeyError" in caplog.text
    assert "riservato" not in caplog.text and "sconosciuta" not in caplog.text


def test_a_strange_answer_of_the_document_service_is_not_the_fault_of_the_file() -> None:
    with pytest.raises(confined.ReaderInterrupted):
        confined.read("document", b'{"inatteso": true}', format="pdf")
    with pytest.raises(SourceUnreadable, match="non può essere letto"):
        confined.read("document", b'{"status": "failure"}', format="pdf")


def test_the_reason_survives_a_line_break_in_a_column_name() -> None:
    with pytest.raises(EventLogFileError, match="stesso nome: a\nb"):
        read_uploaded_table("log.csv", b'"a\nb";"a\nb"\n1;2\n')


def test_the_answer_of_the_document_service_has_a_ceiling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(documents, "MAX_RESULT_BYTES", 1_000)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v1/result"):
            return httpx.Response(200, content=b"x" * 5_000)
        return httpx.Response(200, json={"task_id": "t1", "task_status": "success"})

    with pytest.raises(documents.DocumentUnreadable, match="complesso"):
        documents.convert("a.pdf", b"%PDF", transport=httpx.MockTransport(handler))


def test_a_large_event_log_is_opened_by_the_isolated_reader_too() -> None:
    """Oltre 25 MB la risposta non sta nel limite degli altri file; l'isolamento resta."""
    row = b"caso-1;Registra fattura;2026-01-05T10:00:00;Anna;nota lunga quanto basta a pesare\n"
    payload = b"caso;passo;quando;chi;nota\n" + row * (confined.USUAL_FILE_BYTES * 3 // len(row))
    assert len(payload) > confined.ANSWER_BYTES
    seen: list[float] = []

    table = read_uploaded_table("grande.csv", payload, on_progress=seen.append)

    assert len(table.rows) == payload.count(b"\n") - 1
    assert table.rows[-1][1] == "Registra fattura"
    assert seen == sorted(seen) and 0 < seen[-1] <= 1


def test_the_analysis_process_never_opens_the_file_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.eventlog import questions, workbench

    launched: list[str] = []
    real = confined.subprocess.run

    def spy(command, **options):
        launched.append(command[3])
        return real(command, **options)

    monkeypatch.setattr(confined.subprocess, "run", spy)
    payload = b"caso;passo\n1;Ordine\n"
    workbench.run(workbench.LogFile("a.csv", "x", len(payload), None, lambda: payload), None, questions.preview)
    assert launched == ["event_log"]
