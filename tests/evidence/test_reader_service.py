"""Il container che apre i file: stesse risposte del lettore locale, e l'app non si fida di lui (SEC-21)."""

from __future__ import annotations

import gzip
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator

import httpx
import pytest
import uvicorn

from backend import reader_service
from backend.settings import settings
from backend.workspace_services.evidence import confined
from backend.workspace_services.evidence.canonical import SourceUnreadable


@pytest.fixture()
def service(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Il servizio vero, su una porta di questa macchina."""
    server = uvicorn.Server(uvicorn.Config(reader_service.app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.01)
    url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    monkeypatch.setattr(settings, "file_reader_url", url)
    yield url
    server.should_exit = True
    thread.join(timeout=10)


def _ask(handler: Callable[[httpx.Request], httpx.Response]) -> bytes:
    """La domanda dell'app a un container dei file che risponde come vuole il test."""
    with confined._ask_service(
        "http://file-reader:8001", "source", b"x", {}, transport=httpx.MockTransport(handler)
    ) as answer:
        answer.seek(0)
        return answer.read()


def test_the_service_answers_like_the_local_reader(service: str) -> None:
    log = "attività;note\n1;è \"così\"\n2;\n".encode()
    options = {"filename": "log à.csv", "delimiter": None}
    here = list(confined._values(confined.read_here("event_log", log, options)))
    about, rows, last = here  # gli eventi arrivano a blocchi, e le colonne quando sono finiti
    assert about["format"] == "csv" and last["header"] == ["attività", "note"] and rows == [["1", 'è "così"'], ["2", ""]]
    assert list(confined.read("event_log", log, **options)) == here


def test_a_refused_file_keeps_its_reason(service: str) -> None:
    with pytest.raises(SourceUnreadable, match="non corrisponde|danneggiato|non può essere"):
        confined.read("check", b"PK non un archivio", extension=".docx")


def test_a_machine_fault_can_be_retried(service: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        confined.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, returncode=-9)
    )
    with pytest.raises(confined.ReaderInterrupted):
        confined.read("check", b"%PDF", extension=".pdf")


def test_the_turn_is_free_again_after_a_refusal(service: str) -> None:
    for _ in range(3):
        with pytest.raises(SourceUnreadable):
            confined.read("check", b"no", extension=".docx")


def test_an_oversized_body_and_an_unknown_task_are_refused(
    service: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(confined, "ANSWER_BYTES", 10)
    assert httpx.post(f"{service}/read/check", content=b"x" * 11).status_code == 413
    assert httpx.post(f"{service}/read/altro", content=b"x").status_code == 422


@pytest.mark.parametrize("status", [413, 500, 503])
def test_a_service_that_fails_is_not_the_fault_of_the_file(status: int) -> None:
    with pytest.raises(confined.ReaderInterrupted):
        _ask(lambda request: httpx.Response(status))


def test_a_service_that_is_down_can_be_retried() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("giù")

    with pytest.raises(confined.ReaderInterrupted):
        _ask(down)


def test_a_compromised_service_cannot_fill_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(confined, "ANSWER_BYTES", 1_000)
    with pytest.raises(SourceUnreadable, match="complesso"):
        _ask(lambda request: httpx.Response(200, stream=httpx.ByteStream(b"x" * 5_000)))


def test_a_compressed_answer_does_not_expand_in_the_app() -> None:
    bomb = gzip.compress(b"x" * 5_000_000)
    answer = _ask(
        lambda request: httpx.Response(
            200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(bomb)
        )
    )
    assert answer == bomb


@pytest.mark.parametrize("body", [b"x" * 100_000, b"non json", b"[]"])
def test_a_reason_that_makes_no_sense_is_not_shown(body: bytes) -> None:
    with pytest.raises(SourceUnreadable, match="danneggiato"):
        _ask(lambda request: httpx.Response(422, stream=httpx.ByteStream(body)))


def test_the_service_starts_without_the_settings_of_the_app() -> None:
    """Il container non ha segreti: il suo codice non deve nemmeno cercarli."""
    code = (
        "import sys, backend.reader_service; "
        "print(sorted(m for m in sys.modules if m in ('backend.settings', 'backend.local_store', 'openai')))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True,
        env={"PATH": os.environ["PATH"]}, cwd=confined._ROOT,
    )
    assert done.stdout.strip() == "[]"


def test_a_large_event_log_passes_through_the_service(service: str) -> None:
    from backend.eventlog.readers import read_uploaded_table

    row = b"caso-1;Registra fattura;2026-01-05T10:00:00;Anna;nota lunga quanto basta a pesare\n"
    payload = b"caso;passo;quando;chi;nota\n" + row * (confined.ANSWER_BYTES // len(row) + 1)
    assert len(payload) > confined.ANSWER_BYTES
    assert len(read_uploaded_table("log.csv", payload).rows) == payload.count(b"\n") - 1
