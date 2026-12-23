"""Il container che apre i file caricati (SEC-21).

Un file ostile che sfrutta un difetto della libreria che lo legge prende al massimo
questo container: non ha password, non vede i database e non esce su Internet. L'app
gli manda il file e riceve la risposta di `confined.read`, una riga JSON per valore.

Qui non si importano impostazioni, archivi o altro dell'app: solo il lettore.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import IO

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from backend.private_logs import keep_customer_text_out
from backend.workspace_services.evidence.canonical import SourceUnreadable
from backend.workspace_services.evidence.confined import (
    ANSWER_BYTES,
    LARGE_FILE_BYTES,
    OPTIONS_HEADER,
    REFUSED_STATUS,
    WALL_SECONDS,
    ReaderInterrupted,
    Task,
    read_here,
)

# Il piu' grande degli ingressi usuali: un file caricato (25 MB) o la risposta di docling.
# Un event log grande ha un limite suo (`LARGE_FILE_BYTES`).
MAX_PAYLOAD_BYTES = ANSWER_BYTES


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    keep_customer_text_out()
    yield


app = FastAPI(lifespan=_lifespan, title="DeliR, lettore dei file", docs_url=None, redoc_url=None, openapi_url=None)
# Il turno si prende prima di ricevere il file: chi aspetta non occupa memoria qui.
_READING = asyncio.Semaphore(1)
_CHECKING = asyncio.Semaphore(1)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/read/{task}")
async def read_file(task: Task, request: Request) -> Response:
    turn = _CHECKING if task == "check" else _READING
    try:
        await asyncio.wait_for(turn.acquire(), timeout=WALL_SECONDS)
    except TimeoutError:
        return Response(status_code=503)
    try:
        payload = await _received(request, LARGE_FILE_BYTES if task == "large_event_log" else MAX_PAYLOAD_BYTES)
        if payload is None:
            return Response(status_code=413)
        options = json.loads(request.headers.get(OPTIONS_HEADER, "{}"))
        answer = await run_in_threadpool(read_here, task, payload, options)
    except SourceUnreadable as exc:
        return JSONResponse({"reason": str(exc)}, status_code=REFUSED_STATUS)
    except ReaderInterrupted:
        return Response(status_code=503)
    finally:
        turn.release()
    # La lunghezza dichiarata: una risposta interrotta a meta' non passa per intera.
    size = answer.seek(0, os.SEEK_END)
    return StreamingResponse(
        _chunks(answer), media_type="application/x-ndjson", headers={"content-length": str(size)}
    )


async def _received(request: Request, limit: int) -> bytes | None:
    payload = bytearray()
    async for chunk in request.stream():
        payload += chunk
        if len(payload) > limit:
            return None
    return bytes(payload)


def _chunks(answer: IO[bytes]) -> Iterator[bytes]:
    with answer:
        answer.seek(0)
        while chunk := answer.read(256 * 1024):
            yield chunk
