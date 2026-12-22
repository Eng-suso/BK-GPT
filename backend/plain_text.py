"""Il testo dei file caricati: quale codifica li legge. Senza altre dipendenze, si importa in fretta."""

from __future__ import annotations

import codecs

_DECODE_CHUNK_BYTES = 1024 * 1024


class SourceFileError(ValueError):
    pass


def decode_plain_text(payload: bytes) -> str:
    """Il testo di un file, nella prima codifica che lo legge: utf-8 (con o senza BOM), poi cp1252.

    Raises:
        SourceFileError: Nessuna delle codifiche supportate legge il file.
    """
    return payload.decode(text_encoding(payload))


def text_encoding(payload: bytes) -> str:
    """La prima codifica che legge tutto il file, senza tenerne il testo intero in memoria.

    Raises:
        SourceFileError: Nessuna delle codifiche supportate legge il file.
    """
    view = memoryview(payload)
    for encoding in ("utf-8-sig", "cp1252"):
        decoder = codecs.getincrementaldecoder(encoding)()
        try:
            for start in range(0, len(view), _DECODE_CHUNK_BYTES):
                decoder.decode(view[start:start + _DECODE_CHUNK_BYTES])
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            continue
        return encoding
    raise SourceFileError("Il testo non usa una codifica supportata.")
