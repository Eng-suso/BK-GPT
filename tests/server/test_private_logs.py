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

from backend.private_logs import Plain, keep_customer_text_out, learn_routes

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


@pytest.mark.parametrize("name", ["Rossi", "rossi", "mario.rossi@azienda.it", "gestione-ordini-rossi-spa", "rossi/spa"])
def test_a_name_in_one_word_becomes_a_fingerprint(log: io.StringIO, name: str) -> None:
    ours = logging.getLogger("backend.prova")
    ours.info("processo %s", name)
    ours.info("processo %s", name)
    first, second = log.getvalue().splitlines()
    assert "rossi" not in first.lower() and "#" in first
    assert first == second  # si segue lo stesso processo da una riga all'altra


def test_ids_and_numbers_stay_and_texts_become_a_length(log: io.StringIO) -> None:
    ours = logging.getLogger("backend.prova")
    ours.info("fonte %s: %d righe, %.1f s, %r, %s", "0b7c1f7e-3f43-4c55-9a53-0f3b1c2d4e5f", 3, 1.5, SECRET, [SECRET])
    ours.info("fasi: %s", Plain("lettura 0.1 s, calcolo 2 s"))
    ours.info("%(chi)s", {"chi": SECRET})
    said = log.getvalue()
    assert "Rossi" not in said
    assert "fonte 0b7c1f7e-3f43-4c55-9a53-0f3b1c2d4e5f: 3 righe, 1.5 s, " in said and "<1 elementi>" in said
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


def test_a_degradation_keeps_its_cause(log: io.StringIO) -> None:
    from backend.services import degradation_counters

    degradation_counters.bump("graph_retrieve", "error", detail=TimeoutError(SECRET))
    assert "degradation graph_retrieve:error (count=" in log.getvalue()
    assert log.getvalue().strip().endswith("TimeoutError")


@pytest.mark.usefixtures("log")
def test_the_access_log_keeps_the_path_and_drops_the_search() -> None:
    learn_routes(["/v1/projects/{project_id}/memory"])
    # La riga, non dove finisce: uvicorn, se un altro test l'ha avviato, ha cambiato i suoi logger.
    record = logging.getLogger("uvicorn.access").makeRecord(
        "uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
        ("10.0.0.1:5", "GET", "/v1/projects/rossi-spa/memory?q=Rossi%20salta", "1.1", 200), None,
    )
    said = record.getMessage()
    assert "rossi" not in said.lower()
    assert said.startswith('10.0.0.1:5 - "GET /v1/projects/#') and said.endswith('/memory HTTP/1.1" 200')


@pytest.mark.parametrize(("environment", "protected"), [("prod", True), ("dev", False)])
def test_every_process_with_settings_has_it_outside_development(environment: str, protected: bool) -> None:
    code = (
        "import logging, backend.settings;"
        "print(logging.getLogRecordFactory().__module__ == 'backend.private_logs')"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
        env={**os.environ, "DELIR_ENVIRONMENT": environment},
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.split()[-1] == str(protected)


@pytest.mark.parametrize(
    ("last_words", "expected"),
    [
        ("raise RuntimeError('manca DELIR_X')", "manca DELIR_X"),  # configurazione: si deve leggere
        ("raise ValueError('Rossi')", "ValueError"),
        ("try: int('Rossi')\nexcept ValueError as e: raise RuntimeError(str(e)) from e", "RuntimeError"),
    ],
)
def test_a_process_that_dies_does_not_print_the_customer(last_words: str, expected: str) -> None:
    code = f"from backend.private_logs import keep_customer_text_out\nkeep_customer_text_out()\n{last_words}"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 1
    # Fuori dal messaggio Python puo' citare la riga di codice: qui e' l'esempio, non un dato.
    assert expected in done.stderr and "Error: Rossi" not in done.stderr


def test_the_file_reader_has_it_too() -> None:
    code = (
        "import logging; from fastapi.testclient import TestClient; from backend.reader_service import app\n"
        "with TestClient(app): print(logging.getLogRecordFactory().__module__)"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.split() == ["backend.private_logs"], done.stderr[-2000:]
