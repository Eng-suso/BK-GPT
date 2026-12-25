"""I controlli su un archivio Office (docx, pptx, xlsx) prima di qualunque lettura.

Sono zip di XML. Si guarda tutto il contenuto, non l'inizio: un DOCTYPE dopo un
commento lungo, o scritto in UTF-16, e' pericoloso quanto uno in prima riga. Girano
nel lettore isolato (`confined.py`).
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from typing import IO

from backend.workspace_services.evidence.canonical import SourceUnreadable

MAX_ARCHIVE_BYTES = 40 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 5_000

_CFB_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_CONTENT_TYPES = "[Content_Types].xml"
# Il tipo della parte principale: e' quello a dire se il file e' un documento, una
# presentazione o un foglio. Il nome della parte cambia da un programma all'altro.
_MAIN_PART = {
    ".docx": (b"wordprocessingml.document.main+xml", "Word (.docx)"),
    ".pptx": (b"presentationml.presentation.main+xml", "PowerPoint (.pptx)"),
    ".xlsx": (b"spreadsheetml.sheet.main+xml", "Excel (.xlsx)"),
}
# Immagini e pagine incorporate hanno di norma un DOCTYPE; le entita' invece no, e restano vietate.
_EMBEDDED_MARKUP = (".svg", ".html", ".htm", ".xhtml", ".mht")
_DECLARATION = re.compile(rb"<\?xml([^>]*)>")
_ENCODING = re.compile(rb"encoding\s*=\s*[\"']([^\"']+)")
_PLAIN_ENCODINGS = {b"utf-8", b"utf-16", b"us-ascii", b"ascii", b"iso-8859-1", b"windows-1252"}
_BOMS = b"\xef\xbb\xbf\xff\xfe"
_CHUNK_BYTES = 1024 * 1024
_LONGEST_WORD = len(b"<!DOCTYPE") - 1


def check_ooxml_archive(payload: bytes, extension: str, *, max_bytes: int = MAX_ARCHIVE_BYTES) -> None:
    """Rifiuta un file Office cifrato, sproporzionato, con XML non sicuro o di un altro tipo.

    ``max_bytes`` e' il peso massimo del contenuto aperto. Ogni parte si scorre a pezzi: non sta mai intera in memoria.
    """
    main_part, label = _MAIN_PART[extension]
    if payload.startswith(_CFB_MAGIC):
        raise SourceUnreadable(
            f"Il file {label} è protetto da password o in un formato vecchio: salvalo senza password nel formato attuale."
        )
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ARCHIVE_ENTRIES:
                raise SourceUnreadable(f"Il file {label} contiene troppi elementi.")
            if sum(item.file_size for item in entries) > max_bytes:
                raise SourceUnreadable(f"Il contenuto del file {label} è troppo grande.")
            content_types = b""
            for item in entries:
                with archive.open(item) as part:
                    if not _is_safe(item.filename.lower(), part):
                        raise SourceUnreadable(f"Il file {label} contiene XML non sicuro.")
                if item.filename == _CONTENT_TYPES:
                    content_types = _without_nulls(archive.read(item))
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError, RuntimeError) as exc:
        # RuntimeError: una parte cifrata. NotImplementedError: una compressione che Office non usa.
        raise SourceUnreadable(f"Il file {label} non è valido: potrebbe essere danneggiato.") from exc
    if main_part not in content_types:
        raise SourceUnreadable(f"Il contenuto non corrisponde a un file {label}.")


def _without_nulls(content: bytes) -> bytes:
    """Il markup XML e' ASCII: tolti gli zeri, UTF-16 e UTF-32 si leggono come UTF-8."""
    return content.replace(b"\x00", b"") if b"\x00" in content else content


def _is_safe(name: str, part: IO[bytes]) -> bool:
    embedded = name.endswith(_EMBEDDED_MARKUP)
    forbidden = (b"<!ENTITY",) if embedded else (b"<!DOCTYPE", b"<!ENTITY")
    start, before = True, b""
    while raw := part.read(_CHUNK_BYTES):
        content = _without_nulls(raw)
        if start:
            content = content.lstrip(_BOMS + b" \t\r\n")
            # Un pezzo di soli spazi o zeri non e' ancora l'inizio del contenuto.
            if not content:
                continue
            start = False
            if not embedded and not content.startswith(b"<"):
                # Una parte che si dichiara XML ma non si legge come ASCII usa una codifica che
                # Office non scrive: non sapremmo cosa contiene.
                return not name.endswith((".xml", ".rels", ".vml"))
            if not embedded and not _has_plain_encoding(content):
                return False
        # Con la fine del pezzo prima: una parola vietata puo' stare a cavallo.
        joined = before + content
        if any(word in joined for word in forbidden):
            return False
        before = joined[-_LONGEST_WORD:]
    return True


def _has_plain_encoding(content: bytes) -> bool:
    declaration = _DECLARATION.match(content)
    if content.startswith(b"<?xml") and declaration is None:
        return False
    encoding = _ENCODING.search(declaration.group(1)) if declaration else None
    return encoding is None or encoding.group(1).lower() in _PLAIN_ENCODINGS
