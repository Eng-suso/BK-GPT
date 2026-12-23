"""Il varco apre solo gli host autorizzati, e solo la loro porta (SEC-25)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from backend.egress_gate import HEADER_BYTES, Gate, allowed_hosts


@asynccontextmanager
async def _gate(*allowed: str) -> AsyncIterator[tuple[int, int]]:
    """Il varco e, dietro, un fornitore finto che ripete quello che riceve."""

    async def echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        while chunk := await reader.read(1024):
            writer.write(chunk)
            await writer.drain()
        writer.close()

    provider = await asyncio.start_server(echo, "127.0.0.1", 0)
    port = provider.sockets[0].getsockname()[1]
    server = await asyncio.start_server(
        Gate(frozenset(allowed), port=port).handle, "127.0.0.1", 0, limit=HEADER_BYTES
    )
    async with provider, server:
        yield server.sockets[0].getsockname()[1], port


async def _ask(gate: int, request: bytes) -> tuple[bytes, asyncio.StreamReader, asyncio.StreamWriter]:
    reader, writer = await asyncio.open_connection("127.0.0.1", gate)
    writer.write(request)
    await writer.drain()
    try:
        answer = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
    except asyncio.IncompleteReadError:
        answer = b""
    return answer, reader, writer


def _connect(host: str, port: int) -> bytes:
    return f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode()


def test_an_allowed_host_is_reached_and_the_bytes_go_both_ways() -> None:
    async def run() -> None:
        async with _gate("127.0.0.1") as (gate, port):
            answer, reader, writer = await _ask(gate, _connect("127.0.0.1", port))
            assert answer.startswith(b"HTTP/1.1 200 ")
            sent = b"x" * 300_000
            writer.write(sent)
            assert await asyncio.wait_for(reader.readexactly(len(sent)), 10) == sent
            writer.close()

    asyncio.run(run())


@pytest.mark.parametrize(
    ("host", "shift", "status"),
    [
        ("localhost", 0, b"403"),  # non in elenco, anche se porta allo stesso posto
        ("127.0.0.1.example.com", 0, b"403"),
        ("127.0.0.1", 1, b"403"),  # l'host giusto, un'altra porta
    ],
)
def test_everything_else_is_refused(host: str, shift: int, status: bytes) -> None:
    async def run() -> None:
        async with _gate("127.0.0.1") as (gate, port):
            answer, _, writer = await _ask(gate, _connect(host, port + shift))
            assert answer.split()[1] == status
            writer.close()

    asyncio.run(run())


@pytest.mark.parametrize(
    "request_", [b"GET http://127.0.0.1/ HTTP/1.1\r\n\r\n", b"CONNECT [::1]:443 HTTP/1.1\r\n\r\n", b"\x00\r\n\r\n"]
)
def test_only_connect_is_understood(request_: bytes) -> None:
    async def run() -> None:
        async with _gate("127.0.0.1") as (gate, _port):
            answer, _, writer = await _ask(gate, request_)
            assert answer.split()[1] == b"405"
            writer.close()

    asyncio.run(run())


def test_a_header_without_end_closes_the_connection() -> None:
    async def run() -> None:
        async with _gate("127.0.0.1") as (gate, _port):
            reader, writer = await asyncio.open_connection("127.0.0.1", gate)
            writer.write(b"C" * (HEADER_BYTES * 3))
            try:
                assert await asyncio.wait_for(reader.read(), 5) == b""
            except ConnectionResetError:
                pass
            writer.close()

    asyncio.run(run())


def test_no_list_means_nobody() -> None:
    assert allowed_hosts("") == frozenset()
    assert allowed_hosts(" API.openai.com, ,b.example ") == {"api.openai.com", "b.example"}
