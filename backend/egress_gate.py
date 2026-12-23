"""Il varco verso Internet: passa solo chi sta in `DELIR_EGRESS_ALLOWED_HOSTS` (SEC-25).

`backend/llm/egress.py` controlla dove il nostro codice vuole mandare i dati. Qui si ferma
tutto il resto: una libreria che chiama casa, un pacchetto compromesso, un comando fatto
eseguire da un file ostile. In produzione i container stanno su una rete senza uscita e
questo e' l'unico che ne ha una (`ops/docker-compose.prod.yml`).

E' un proxy HTTP che conosce il solo metodo CONNECT, verso la porta 443: la connessione
resta cifrata fra l'app e il fornitore, e da qui non si legge niente. Non importa altro
dell'app: non ha segreti e non ne deve cercare.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re

logger = logging.getLogger(__name__)

PORT = 3128
HEADER_BYTES = 16 * 1024
HEADER_SECONDS = 10
CONNECT_SECONDS = 15
_CHUNK = 64 * 1024
_CONNECT = re.compile(rb"CONNECT ([A-Za-z0-9.-]{1,253}):(\d{1,5}) HTTP/1\.[01]\r\n")


def allowed_hosts(value: str) -> frozenset[str]:
    return frozenset(item.strip().lower() for item in value.split(",") if item.strip())


class Gate:
    def __init__(self, allowed: frozenset[str], *, port: int = 443) -> None:
        self._allowed = allowed
        self._port = port

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(OSError):
            try:
                await self._serve(reader, writer)
            finally:
                writer.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), HEADER_SECONDS)
        except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            return
        asked = _CONNECT.match(header)
        if asked is None:
            await _answer(writer, "405 Method Not Allowed")
            return
        host, port = asked[1].decode().lower(), int(asked[2])
        if host not in self._allowed or port != self._port:
            logger.warning("uscita rifiutata: %s:%d", host, port)
            await _answer(writer, "403 Forbidden")
            return
        try:
            async with asyncio.timeout(CONNECT_SECONDS):
                far_reader, far_writer = await asyncio.open_connection(host, port)
        except OSError as exc:  # anche il tempo scaduto e il nome che non si risolve
            logger.warning("%s non raggiungibile: %s", host, type(exc).__name__)
            await _answer(writer, "502 Bad Gateway")
            return
        try:
            await _answer(writer, "200 Connection Established")
            await _both_ways(reader, writer, far_reader, far_writer)
        finally:
            far_writer.close()


async def _answer(writer: asyncio.StreamWriter, status: str) -> None:
    writer.write(f"HTTP/1.1 {status}\r\n\r\n".encode())
    await writer.drain()


async def _both_ways(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
    far_reader: asyncio.StreamReader, far_writer: asyncio.StreamWriter,
) -> None:
    """Fino a quando uno dei due chiude: con TLS non esiste una mezza chiusura utile."""
    ways = [
        asyncio.create_task(_copy(reader, far_writer)),
        asyncio.create_task(_copy(far_reader, writer)),
    ]
    try:
        await asyncio.wait(ways, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for way in ways:
            way.cancel()
        await asyncio.gather(*ways, return_exceptions=True)


async def _copy(source: asyncio.StreamReader, target: asyncio.StreamWriter) -> None:
    while chunk := await source.read(_CHUNK):
        target.write(chunk)
        await target.drain()


async def main() -> None:
    allowed = allowed_hosts(os.environ.get("DELIR_EGRESS_ALLOWED_HOSTS", ""))
    server = await asyncio.start_server(Gate(allowed).handle, "0.0.0.0", PORT, limit=HEADER_BYTES)
    logger.info("varco aperto verso: %s", ", ".join(sorted(allowed)) or "nessuno")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(main())
