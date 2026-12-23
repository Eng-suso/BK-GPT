"""Fuori dallo sviluppo nessun testo del cliente finisce nei log (SEC-25)."""

from __future__ import annotations

import io
import logging
import os
import subprocess
import sys
import threading
import warnings
from collections.abc import Iterator

import pytest
from pydantic import BaseModel

from backend.private_logs import Plain, keep_customer_text_out

SECRET = "Il magazziniere Rossi salta il controllo"


@pytest.fixture()
def log(monkeypatch: pytest.MonkeyPatch) -> Iterator[io.StringIO]:
    factory = logging.getLogRecordFactory()
    monkeypatch.setattr(warnings, "formatwarning", warnings.formatwarning)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    keep_customer_text_out()
    keep_customer_text_out()
    yield out
    logging.setLogRecordFactory(factory)
    root.removeHandler(handler)
    root.setLevel(level)


class _Step(BaseModel):
    minutes: int


def test_an_error_keeps_its_type_and_place_but_not_its_words(log: io.StringIO) -> None:
    ours = logging.getLogger("backend.prova")
    try:
        try:
            _Step(minutes=SECRET)  # type: ignore[arg-type]
        except ValueError as exc:
            raise RuntimeError(SECRET) from exc
    except RuntimeError as exc:
        ours.exception("lettura fallita: %s", exc)
    said = log.getvalue()
    assert "Rossi" not in said
    assert "lettura fallita: RuntimeError" in said
    assert "ValidationError" in said and "test_private_logs.py:" in said


def test_ids_and_numbers_stay_and_texts_become_a_length(log: io.StringIO) -> None:
    ours = logging.getLogger("backend.prova")
    ours.info("fonte %s: %d righe, %.1f s, %r, %s", "src-1:a/b", 3, 1.5, SECRET, [SECRET])
    ours.info("fasi: %s", Plain("lettura 0.1 s, calcolo 2 s"))
    ours.info("%(chi)s", {"chi": SECRET})
    said = log.getvalue()
    assert "Rossi" not in said
    assert "fonte src-1:a/b: 3 righe, 1.5 s, " in said and "<1 elementi>" in said
    assert "fasi: lettura 0.1 s, calcolo 2 s" in said


def test_a_library_says_where_and_not_what(log: io.StringIO) -> None:
    logging.getLogger("mem0.memory.main").info(f"Updating memory with {SECRET}")
    said = log.getvalue() + warnings.formatwarning(SECRET, UserWarning, "x.py", 3)
    assert "Rossi" not in said
    assert "messaggio omesso (test_private_logs.py:" in said and "x.py:3: UserWarning" in said


def test_a_thread_that_dies_does_not_print_the_error(
    log: io.StringIO, capsys: pytest.CaptureFixture[str]
) -> None:
    def work() -> None:
        raise ValueError(SECRET)

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    said = log.getvalue() + capsys.readouterr().err
    assert "Rossi" not in said and "ValueError" in said


def test_the_access_log_keeps_the_path_and_drops_the_search(log: io.StringIO) -> None:
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "10.0.0.1:5", "GET", "/v1/memory?q=Rossi%20salta", "1.1", 200
    )
    assert log.getvalue().strip() == '10.0.0.1:5 - "GET /v1/memory HTTP/1.1" 200'


@pytest.mark.parametrize(("environment", "protected"), [("prod", True), ("dev", False)])
def test_the_app_turns_it_on_outside_development(environment: str, protected: bool) -> None:
    code = (
        "import logging, backend.app;"
        "print(logging.getLogRecordFactory().__module__ == 'backend.private_logs')"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
        env={**os.environ, "DELIR_ENVIRONMENT": environment},
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.split()[-1] == str(protected)
