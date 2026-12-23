"""Acquisizione strutturale dei formati di testo: TXT, MD e CSV.

Anche un testo semplice ha una struttura citabile: i paragrafi di una nota o di
un verbale, le righe di un CSV. Senza porzioni ancorate un'affermazione estratta
da questi file non avrebbe niente da citare (P1.12).

- TXT e MD: un paragrafo per porzione (righe separate da una riga vuota),
  ancora `§3` con riga di inizio. I titoli Markdown restano nel testo.
- CSV: una riga per porzione, ancora `R7` come nel foglio. La prima riga e'
  l'intestazione: ogni porzione la porta, cosi' "1200" si legge come "importo:
  1200" e non come un numero orfano.
"""

from __future__ import annotations

import codecs
import csv
import io

from backend.workspace_services.evidence.canonical import (
    Anchor,
    CanonicalSource,
    EvidenceSegment,
    SourceUnreadable,
)

NOT_TEXT = "Il contenuto non è testo: controlla che l'estensione del file sia quella giusta."
_OTHER_FORMATS = (b"%PDF-", b"PK\x03\x04", b"\x7fELF", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")
_CONTROL = bytes([*range(0x09), *range(0x0E, 0x20)])
# Un export vecchio puo' avere qualche carattere di controllo; un programma o un'immagine ne e' pieno.
_MAX_CONTROL_SHARE = 0.01
_ALWAYS_TOLERATED = 8
_DECODE_CHUNK_BYTES = 1024 * 1024


def decode_plain_text(payload: bytes) -> str:
    """Il testo di un file, nella prima codifica che lo legge: utf-16, utf-8, cp1252.

    Raises:
        SourceUnreadable: Il contenuto e' di un altro formato o in una codifica non supportata.
    """
    return payload.decode(text_encoding(payload))


def text_encoding(payload: bytes) -> str:
    """La prima codifica che legge tutto il file, senza tenerne il testo intero in memoria.

    Raises:
        SourceUnreadable: Il contenuto e' di un altro formato o in una codifica non supportata.
    """
    if payload.startswith(_OTHER_FORMATS):
        raise SourceUnreadable(NOT_TEXT)
    utf16 = _utf16(payload)
    if utf16 is not None:
        try:
            text = payload.decode(utf16)
        except UnicodeDecodeError as exc:
            raise SourceUnreadable(NOT_TEXT) from exc
        _refuse_binary(text.encode("utf-8", "replace"))
        return utf16
    _refuse_binary(payload)
    for encoding in ("utf-8-sig", "cp1252"):
        if _decodes(payload, encoding):
            return encoding
    raise SourceUnreadable("Il testo non usa una codifica supportata.")


def _decodes(payload: bytes, encoding: str) -> bool:
    decoder = codecs.getincrementaldecoder(encoding)()
    view = memoryview(payload)
    try:
        for start in range(0, len(view), _DECODE_CHUNK_BYTES):
            decoder.decode(view[start:start + _DECODE_CHUNK_BYTES])
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return True


def _utf16(payload: bytes) -> str | None:
    """La variante di UTF-16, dal BOM o, se manca, da dove stanno gli zeri: uno ogni due byte."""
    if payload.startswith(_UTF16_BOMS):
        return "utf-16"
    half = len(payload) // 2
    even, odd = payload[::2].count(0), payload[1::2].count(0)
    if odd > half * 0.8 and even <= half * _MAX_CONTROL_SHARE:
        return "utf-16-le"
    if even > half * 0.8 and odd <= half * _MAX_CONTROL_SHARE:
        return "utf-16-be"
    return None


def _refuse_binary(payload: bytes) -> None:
    controls = len(payload) - len(payload.translate(None, _CONTROL))
    if controls > max(_ALWAYS_TOLERATED, len(payload) * _MAX_CONTROL_SHARE):
        raise SourceUnreadable(NOT_TEXT)


def read_text_source(payload: bytes, extension: str) -> tuple[str, CanonicalSource]:
    """Un TXT, MD o CSV: il testo e le sue porzioni ancorate."""
    text = decode_plain_text(payload)
    if extension != ".csv":
        return text, paragraphs(text.replace("\x00", ""), format=extension.lstrip("."))
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:
        # Virgolette non chiuse o un campo oltre il limite del lettore: e' il file a
        # non essere un CSV valido, non il server a rompersi.
        raise SourceUnreadable("Il CSV non è valido: controlla virgolette e separatori.") from exc
    return "\n".join("\t".join(cell.strip() for cell in row) for row in rows), csv_rows(rows)


def paragraphs(text: str, *, format: str) -> CanonicalSource:
    segments: list[EvidenceSegment] = []
    block: list[str] = []
    start = 0

    def close() -> None:
        body = "\n".join(block).strip()
        if body:
            number = len(segments) + 1
            segments.append(
                EvidenceSegment(
                    anchor=Anchor(kind="paragraph", ref=f"§{number}", locator={"paragraph": number, "line": start}),
                    text=body,
                    value_type="text",
                    value=body,
                )
            )

    for index, line in enumerate(text.splitlines(), start=1):
        if line.strip():
            if not block:
                start = index
            block.append(line)
        else:
            close()
            block = []
    close()
    return CanonicalSource(format=format, parser="plaintext", segments=tuple(segments), structure={"paragraphs": len(segments)})


def csv_rows(rows: list[list[str]]) -> CanonicalSource:
    # Le righe vuote restano fuori, ma ogni riga tiene il suo numero nel file:
    # l'ancora deve portare dove la riga e' davvero.
    numbered = [
        (number, [cell.strip() for cell in row])
        for number, row in enumerate(rows, start=1)
        if any(cell.strip() for cell in row)
    ]
    if not numbered:
        return CanonicalSource(format="csv", parser="plaintext", segments=(), structure={"rows": 0})
    (_, header), *data = numbered
    segments: list[EvidenceSegment] = []
    for number, row in data:
        cells = {
            (header[index] if index < len(header) and header[index] else f"colonna {index + 1}"): value
            for index, value in enumerate(row)
            if value
        }
        if not cells:
            continue
        pairs = [f"{name}: {value}" for name, value in cells.items()]
        segments.append(
            EvidenceSegment(
                anchor=Anchor(kind="row", ref=f"R{number}", locator={"row": number}),
                text="; ".join(pairs),
                value_type="row",
                value=cells,
            )
        )
    return CanonicalSource(
        format="csv",
        parser="plaintext",
        segments=tuple(segments),
        structure={"rows": len(rows), "columns": header},
    )
