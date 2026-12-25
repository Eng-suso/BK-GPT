"""Un log che ha scritto DeliR si legge senza il processo isolato, e dice le stesse cose."""

import hashlib

from backend.eventlog import workbench
from backend.eventlog.readers import read_uploaded_table

PAYLOAD = 'Ordine;Passo;Quando\n1;Registra;2026-01-05 10:00\n1;"Paga; subito";2026-01-06 09:30\n'.encode()


def _file(payload: bytes) -> workbench.LogFile:
    return workbench.LogFile("gruppo.csv", hashlib.sha256(payload).hexdigest(), len(payload), ";", load=lambda: payload)


def _table(prepared: workbench.Prepared):
    return prepared.table


def test_a_written_log_reads_the_same_and_does_not_start_the_isolated_reader(monkeypatch):
    workbench.close()
    isolated = read_uploaded_table("gruppo.csv", PAYLOAD, ";")

    def never(*_args, **_kwargs):
        raise AssertionError("il lettore isolato non serve per un file nostro")

    monkeypatch.setattr(workbench, "read_uploaded_table", never)
    workbench.written(_file(PAYLOAD))

    assert workbench.run(_file(PAYLOAD), None, _table) == isolated


def test_a_large_written_log_is_left_to_the_other_process(monkeypatch):
    workbench.close()
    monkeypatch.setattr(workbench, "INLINE_BYTES", 10)
    monkeypatch.setattr(workbench, "read_table", lambda *_: 1 / 0)

    workbench.written(_file(PAYLOAD))
