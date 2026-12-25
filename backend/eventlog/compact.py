"""Il file di un event log, conservato compresso senza perdere niente.

Un export pesa dieci volte il suo contenuto: qui si comprime una volta, al caricamento, e da li' in poi resta
compresso nel database, fra i processi e verso il lettore isolato. Chi legge lo scorre un pezzo alla volta, senza
averlo mai intero in memoria.

Prima di conservarlo si riapre e si confronta la sua impronta (SHA-256) con quella del file ricevuto; a ogni
lettura successiva la compressione controlla da sola che nessun byte sia cambiato.
"""

from __future__ import annotations

import hashlib
import io
from compression import zstd
from dataclasses import dataclass
from typing import BinaryIO, cast

_CHUNK = 1024 * 1024
_OPTIONS: dict[int, int] = {zstd.CompressionParameter.compression_level: 3, zstd.CompressionParameter.checksum_flag: 1}


class ContentTooLarge(ValueError):
    """Il file supera il limite indicato: letto solo fin li'."""


@dataclass(frozen=True, slots=True)
class Compact:
    """Un file compresso: ``byte_size`` e ``content_hash`` sono quelli dell'originale."""

    data: bytes
    byte_size: int
    content_hash: str = ""

    def open(self) -> BinaryIO:
        return cast(BinaryIO, zstd.ZstdFile(io.BytesIO(self.data)))


#: Il contenuto di un file: com'e', o compresso.
Content = bytes | Compact


def opened(content: Content) -> BinaryIO:
    """Il contenuto originale, da scorrere dall'inizio."""
    return content.open() if isinstance(content, Compact) else io.BytesIO(content)


def whole(content: Content) -> bytes:
    """Il contenuto originale tutto insieme: solo per chi non puo' scorrerlo."""
    if isinstance(content, bytes):
        return content
    with content.open() as file:
        return file.read()


def size_of(content: Content) -> int:
    return content.byte_size if isinstance(content, Compact) else len(content)


def compacted(source: Content | BinaryIO, limit: int | None = None) -> Compact:
    """Il file compresso, dopo aver verificato che riaprendolo e' identico byte per byte.

    Raises:
        ContentTooLarge: il file supera ``limit`` byte.
    """
    if isinstance(source, Compact):
        if limit is not None and source.byte_size > limit:
            raise ContentTooLarge
        return source
    file = io.BytesIO(source) if isinstance(source, bytes) else source
    seen, size, out = hashlib.sha256(), 0, io.BytesIO()
    compressor = zstd.ZstdCompressor(options=_OPTIONS)
    while chunk := file.read(_CHUNK):
        size += len(chunk)
        if limit is not None and size > limit:
            raise ContentTooLarge
        seen.update(chunk)
        out.write(compressor.compress(chunk))
    out.write(compressor.flush())
    made = Compact(out.getvalue(), size, seen.hexdigest())
    with zstd.ZstdFile(io.BytesIO(made.data)) as again:
        if hashlib.file_digest(again, "sha256").hexdigest() != made.content_hash:
            raise RuntimeError("il file compresso non torna uguale all'originale")
    return made
