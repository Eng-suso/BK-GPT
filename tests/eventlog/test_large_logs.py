"""I file grandi: letti in un processo a parte, analizzati in sottofondo, con gli stessi numeri."""

import gzip
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from sqlalchemy import event

from backend.settings import settings
from backend.workspace_storage import WorkspaceEventLogPayload
from backend.eventlog import jobs, limits, questions, storage, workbench
from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.readers import TooManyRows
from tests.eventlog.test_eventlog_api import MAPPING, _process, _tenant, _upload, client  # noqa: F401
from tests.eventlog.test_eventlog_import import ERP_CSV

CSV = ERP_CSV.encode()


@pytest.fixture
def large(monkeypatch):
    """Ogni file conta come grande."""
    monkeypatch.setattr(workbench, "INLINE_BYTES", 0)
    yield
    workbench.close()


def _file(payload: bytes, reads: list[int] | None = None) -> workbench.LogFile:
    def load() -> bytes:
        if reads is not None:
            reads.append(1)
        return payload

    return workbench.LogFile("erp.csv", str(hash(payload)), len(payload), None, load)


def _finished(client, headers, log_id: str) -> dict:
    for _ in range(200):
        log = client.get(f"/v1/workspace/event-logs/{log_id}", headers=headers).json()
        if log["job"] is None or log["job"]["status"] == "failed":
            return log
        time.sleep(0.05)
    raise AssertionError("l'analisi non finisce")


def _quit(_prepared: workbench.Prepared) -> None:
    os._exit(1)


def test_a_large_file_gives_the_same_answers_as_a_small_one(monkeypatch):
    mapping = ColumnMapping.model_validate(MAPPING)
    choices = {"elements": [], "resources": []}
    small = workbench.run(_file(CSV), mapping, questions.analyze, **choices)
    monkeypatch.setattr(workbench, "INLINE_BYTES", 0)
    try:
        assert workbench.run(_file(CSV), mapping, questions.analyze, **choices) == small
    finally:
        workbench.close()


def test_the_file_is_read_once_for_many_questions(large):
    reads: list[int] = []
    file = _file(CSV, reads)
    first = workbench.run(file, None, questions.preview)
    known = workbench.LogFile(file.name, file.content_hash, file.byte_size, first.delimiter, file.load)
    mapping = ColumnMapping.model_validate(MAPPING)
    workbench.run(known, mapping, questions.compare)
    workbench.run(known, mapping, questions.compare)
    assert reads == [1]


def test_the_server_survives_a_calculation_that_dies(large):
    with pytest.raises(workbench.WorkbenchLost):
        workbench.run(_file(CSV), None, _quit)
    assert workbench.run(_file(CSV), None, questions.preview).row_count > 0


def _quit_later(_prepared: workbench.Prepared) -> None:
    time.sleep(1.0)
    os._exit(1)


def test_who_was_only_waiting_does_not_fall_with_the_calculation_that_dies(large):
    workbench.run(_file(CSV), None, questions.preview)
    with ThreadPoolExecutor(3) as people:
        guilty = people.submit(workbench.run, _file(CSV), None, _quit_later)
        time.sleep(0.3)
        waiting = [people.submit(workbench.run, _file(CSV), None, questions.preview) for _ in range(2)]
        assert [answer.result().row_count > 0 for answer in waiting] == [True, True]
        with pytest.raises(workbench.WorkbenchLost):
            guilty.result()


def test_a_large_log_is_analysed_in_the_background(client, large):
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers)).json()["id"]
    url = f"/v1/workspace/event-logs/{log_id}"

    started = client.post(f"{url}/mapping", json={"mapping": MAPPING}, headers=headers)
    assert started.status_code == 202
    assert started.json()["job"]["status"] == "running"

    log = _finished(client, headers, log_id)
    assert log["job"] is None and log["status"] == "mapped"
    assert client.get(f"{url}/analysis", headers=headers).json()["quality"]["events"] > 0
    assert client.get(f"{url}/comparison", headers=headers).status_code == 200
    assert client.get(url, headers=_tenant()).status_code == 404


def test_errors_are_told_before_or_after_reading(client, large, monkeypatch):
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers)).json()["id"]
    url = f"/v1/workspace/event-logs/{log_id}/mapping"

    wrong = {**MAPPING, "activity": ["Inventata"]}
    assert client.post(url, json={"mapping": wrong}, headers=headers).status_code == 422

    # Un elemento che il modello non ha si scopre solo calcolando.
    client.post(url, json={"mapping": MAPPING, "activity_matches": {"Ricevi richiesta": "Task_X"}}, headers=headers)
    job = _finished(client, headers, log_id)["job"]
    assert job["status"] == "failed" and "Task_X" in job["error"]

    def broken(*_args, **_kwargs):
        raise KeyError("dettaglio interno")

    monkeypatch.setattr(jobs.service, "apply_mapping", broken)
    client.post(url, json={"mapping": MAPPING}, headers=headers)
    assert "dettaglio interno" not in _finished(client, headers, log_id)["job"]["error"]


def test_one_analysis_at_a_time_and_a_silent_one_can_be_restarted(client, large, monkeypatch):
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers)).json()["id"]
    url = f"/v1/workspace/event-logs/{log_id}/mapping"
    monkeypatch.setattr(jobs._watchers, "submit", lambda *_: None)  # parte e non da' piu' notizie

    assert client.post(url, json={"mapping": MAPPING}, headers=headers).status_code == 202
    assert client.post(url, json={"mapping": MAPPING}, headers=headers).status_code == 409

    monkeypatch.setattr(storage, "JOB_SILENCE_SECONDS", -1.0)
    job = client.get(f"/v1/workspace/event-logs/{log_id}", headers=headers).json()["job"]
    assert job == {"status": "failed", "stage": "waiting", "share": 0.0, "error": storage.JOB_INTERRUPTED}
    assert client.post(url, json={"mapping": MAPPING}, headers=headers).status_code == 202


def test_a_log_with_too_many_events_says_so_from_the_other_process(large):
    with pytest.raises(TooManyRows, match="più di 3 eventi"):
        workbench.run(_file(CSV, []), None, _too_many)


def _too_many(_prepared):
    raise TooManyRows(3)


def test_two_consultants_on_two_large_logs_do_not_reread_them(large, monkeypatch):
    monkeypatch.setitem(limits._BY_MACHINE, 16, replace(limits.current(), open_logs=2))
    benches = workbench._Benches()
    monkeypatch.setattr(workbench, "_benches", benches)
    reads: dict[str, list[int]] = {"a": [], "b": [], "c": []}
    files = {name: replace(_file(CSV * (n + 1), reads[name]), delimiter=";") for n, name in enumerate(reads)}
    try:
        for name in "abab":
            workbench.run(files[name], None, questions.preview)
        assert {name: len(found) for name, found in reads.items()} == {"a": 1, "b": 1, "c": 0}
        # Il terzo prende il posto di quello usato meno di recente, e l'altro resta aperto.
        for name in "cbc":
            workbench.run(files[name], None, questions.preview)
        assert {name: len(found) for name, found in reads.items()} == {"a": 1, "b": 1, "c": 1}
    finally:
        benches.close()


def test_an_analysis_given_up_never_overwrites_the_one_that_replaced_it(client, large, monkeypatch):
    headers = _tenant()
    log_id = _upload(client, headers, _process(client, headers)).json()["id"]
    url = f"/v1/workspace/event-logs/{log_id}/mapping"
    started = []
    monkeypatch.setattr(jobs._watchers, "submit", lambda run, *work: started.append((run, work)))
    old = {**MAPPING, "resource": None}
    assert client.post(url, json={"mapping": old}, headers=headers).status_code == 202
    monkeypatch.setattr(storage, "JOB_SILENCE_SECONDS", -1.0)
    assert client.post(url, json={"mapping": MAPPING}, headers=headers).status_code == 202
    monkeypatch.undo()
    monkeypatch.setattr(workbench, "INLINE_BYTES", 0)

    # Finisce prima la nuova; quella vecchia arriva tardi e non scrive niente.
    for run, work in reversed(started):
        run(*work)
    log = _finished(client, headers, log_id)
    assert log["status"] == "mapped" and log["job"] is None
    assert log["mapping"]["resource"] == MAPPING["resource"]


def test_every_format_has_its_limit_and_the_refusal_says_it(client, monkeypatch):
    headers = _tenant()
    monkeypatch.setitem(limits._BY_MACHINE, 16, replace(limits.current(), xes=10))
    response = client.post(
        f"/v1/workspace/processes/{_process(client, headers)}/event-logs",
        files={"file": ("erp.xes", b"<log>" + b" " * 20 + b"</log>")}, headers=headers,
    )
    assert response.status_code == 413
    assert "per questo formato" in response.json()["error"]["message"]


def test_a_log_may_exceed_the_general_limit_but_only_for_who_is_known(client, monkeypatch):
    path = "/v1/workspace/processes/p1/event-logs"
    over_general = {"content-length": str(60 * 1024 * 1024), "content-type": "multipart/form-data; boundary=x"}
    assert client.post("/v1/workspace/sources", content=b"", headers=over_general).status_code == 413
    assert client.post(path, content=b"", headers={**over_general, "content-length": str(500 * 1024 * 1024)}).status_code == 413

    monkeypatch.setattr(settings, "delir_auth_enabled", True)
    monkeypatch.setattr(settings, "delir_auth_provider", "token")
    monkeypatch.setattr(settings, "delir_api_token", "segreto")
    # Senza credenziali si risponde prima di leggere il corpo, che qui non e' nemmeno un modulo valido.
    assert client.post(path, content=b"non un modulo", headers={"content-type": "multipart/form-data"}).status_code == 401


def test_a_compressed_upload_is_the_same_file(client, monkeypatch):  # noqa: F811
    headers = _tenant()
    process_id = _process(client, headers)
    plain = _upload(client, headers, process_id).json()
    packed = _upload(client, headers, process_id, payload=gzip.compress(CSV), compression="gzip")
    assert packed.status_code == 200 and packed.json()["id"] == plain["id"]

    broken = _upload(client, headers, process_id, payload=gzip.compress(CSV)[:-20], compression="gzip")
    assert broken.status_code == 422
    assert _upload(client, headers, process_id, payload=CSV, compression="gzip").status_code == 422

    # Un archivio piccolo che si apre enorme si ferma al limite, senza aprirlo tutto.
    monkeypatch.setitem(limits._BY_MACHINE, 16, replace(limits.current(), table=1000))
    bomb = _upload(client, headers, process_id, payload=gzip.compress(b"a;b\n" * 100_000), compression="gzip")
    assert bomb.status_code == 413


_SERVER = """
import os, signal, sys
from backend.eventlog import questions, workbench
from tests.eventlog.test_large_logs import child_pid, _file, CSV
if __name__ == "__main__":
    workbench.INLINE_BYTES = 0
    print(workbench.run(_file(CSV), None, child_pid), flush=True)
    os.kill(os.getpid(), signal.SIGKILL)
"""


def child_pid(_prepared: workbench.Prepared) -> int:
    return os.getpid()


def test_the_calculation_ends_with_the_server_even_if_killed():
    server = subprocess.run([sys.executable, "-c", _SERVER], capture_output=True, text=True, timeout=60)
    child = int(server.stdout)
    for _ in range(100):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    raise AssertionError("il processo di calcolo e' rimasto orfano")


def test_deleting_a_log_does_not_read_its_file(client):  # noqa: F811
    headers = _tenant()
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id).json()["id"]
    other = _upload(client, headers, process_id, payload=CSV + CSV.splitlines()[-1] + b"\n").json()["id"]
    read: list[str] = []

    @event.listens_for(WorkspaceEventLogPayload, "load")
    def loaded(payload, _context):
        read.append(payload.event_log_id)

    try:
        assert client.delete(f"/v1/workspace/event-logs/{log_id}", headers=headers).status_code == 204
        assert client.delete(f"/v1/workspace/processes/{process_id}?permanent=true", headers=headers).status_code < 300
    finally:
        event.remove(WorkspaceEventLogPayload, "load", loaded)
    assert read == []
    assert client.get(f"/v1/workspace/event-logs/{other}", headers=headers).status_code == 404
