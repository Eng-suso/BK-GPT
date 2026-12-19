"""Il worker di Mem0 salva il fatto com'e', senza rifarlo estrarre a un LLM.

`memory.add()` con `infer=True` costa due chiamate al modello per riga: la via
diretta lo evitava gia' (`memory_verbatim_facts`), la coda no. In dev, con le
code accese, ogni fatto riprovato bruciava token per niente.
"""

from __future__ import annotations

from backend.settings import settings
from backend.workers.mem0_worker import _apply


class _Memory:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def add(self, text, **kwargs):
        self.calls.append({"text": text, **kwargs})
        return {"results": [{"id": "m-1"}]}


def _add(memory: _Memory) -> str | None:
    return _apply(memory, "add", {"text": "Laura approva gli ordini", "user_id": "u-1"})


def test_the_queue_saves_the_fact_verbatim(monkeypatch):
    monkeypatch.setattr(settings, "memory_verbatim_facts", True)
    memory = _Memory()

    assert _add(memory) == "m-1"
    assert memory.calls[0]["infer"] is False


def test_extraction_comes_back_only_when_asked(monkeypatch):
    monkeypatch.setattr(settings, "memory_verbatim_facts", False)
    memory = _Memory()

    _add(memory)
    assert memory.calls[0]["infer"] is True
