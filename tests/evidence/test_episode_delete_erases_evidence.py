"""Cancellare un'intervista la toglie da ogni posto in cui il suo testo e' arrivato (SEC-04).

Prima spariva solo l'episodio: restavano il riassunto nella memoria, la copia Mem0, il
testo e le affermazioni nel grafo, la voce tra le Fonti e i pacchetti ancora in coda.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from backend.settings import settings

if not all((
    settings.workspace_database_url, settings.canonical_migrator_url,
    settings.canonical_database_url, settings.canonical_worker_url,
)):
    pytest.skip("servono WORKSPACE_DATABASE_URL e le DSN canonical", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.memory import canonical_memory, mem0_client  # noqa: E402
from backend.memory import scope as canonical_scope  # noqa: E402
from backend.memory.episodic import episodic_store  # noqa: E402
from backend.memory.knowledge_graph import erase  # noqa: E402
from backend.security import reset_current_tenant_id, set_current_tenant_id  # noqa: E402
from backend.toolsets.process_memory import manage_process_evidence  # noqa: E402
from backend.workers import ingest_worker, mem0_worker  # noqa: E402
from backend.workers.ingest_worker import drain_once as drain_ingest_once  # noqa: E402

MIGRATOR = create_engine(settings.canonical_migrator_url, future=True)


@dataclass
class FakeMem0:
    """Le copie per id. `down` = Mem0 non risponde."""

    copies: dict[str, str] = field(default_factory=dict)
    down: bool = False

    def _check(self) -> None:
        if self.down:
            raise ConnectionError("mem0 giu'")

    def add(self, content, *, user_id, metadata=None, infer=True) -> dict:
        self._check()
        memory_id = str(uuid.uuid4())
        self.copies[memory_id] = content
        return {"results": [{"id": memory_id}]}

    def get(self, memory_id) -> dict | None:
        self._check()
        if memory_id not in self.copies:
            return None
        owner = mem0_client.mem0_user_id(settings.default_consultant_id)
        return {"id": memory_id, "memory": self.copies[memory_id], "user_id": owner}

    def delete(self, memory_id) -> None:
        self._check()
        del self.copies[memory_id]


@dataclass(frozen=True)
class Place:
    project: str
    process: str
    client: str
    mem0: FakeMem0
    canary: str

    def copies(self) -> list[str]:
        """Le copie Mem0 di questo test: la coda e' di tutta la suite."""
        return [copy for copy in self.mem0.copies.values() if self.canary in copy]


@pytest.fixture()
def place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Place]:
    mem0 = FakeMem0()
    monkeypatch.setattr(mem0_client, "get_memory", lambda: mem0)
    monkeypatch.setattr(episodic_store, "SOURCES_DIR", tmp_path)
    monkeypatch.setattr(mem0_worker, "_paused_until", 0.0)
    token = set_current_tenant_id(f"t-{uuid.uuid4().hex[:8]}")
    suffix = uuid.uuid4().hex[:8]
    client = wd.create_client(name=f"Alfa {suffix}")["id"]
    project = wd.create_project(client_id=client, name=f"Incarico {suffix}")["id"]
    process = wd.create_process(project_id=project, name=f"Ordini {suffix}")["id"]
    canonical = canonical_scope.resolve(project, process)
    try:
        yield Place(project, process, canonical.client_id, mem0, f"canary{uuid.uuid4().hex}")
    finally:
        mem0.down = False
        wd.delete_client(client)
        _sync()
        reset_current_tenant_id(token)


def _sync() -> None:
    while mem0_worker.drain_once():
        pass


def _ingest() -> None:
    while drain_ingest_once(limit=50, only_consultant=settings.default_consultant_id):
        pass


def _save(place: Place, title: str, raw_content: str) -> str:
    manage_process_evidence.invoke({
        "operation": "save_interview", "project_id": place.project, "process_id": place.process,
        "title": title, "raw_content": raw_content, "summary": f"Sintesi {raw_content}",
        "entities": [f"Reparto {place.canary}", f"Solo {title} {place.canary}"],
        "claims": [{"claim": f"{title}: {raw_content}", "source_name": title, "process_area": "other"}],
    })
    [saved] = [
        episode for episode in episodic_store.list_episode_memory(project=place.project, limit=50)
        if episode["source_title"] == title
    ]
    return saved["episode_id"]


#: Dove il testo di un'intervista puo' restare nel database canonical.
_PLACES = {
    "episodic_memory": "coalesce(summary, '') || title",
    "mem0_projection_log": "mem0_payload::text",
    "kg_ingest_queue": "payload::text",
    "kg_chunk": "content",
    "kg_claim": "statement || quote",
    "kg_contradiction": "conflicting_statements::text",
    "kg_entity": "canonical_name",
    "kg_source": "title",
}


def _left(place: Place, needle: str) -> dict[str, int]:
    """Quante righe portano ancora `needle`, tabella per tabella."""
    with MIGRATOR.begin() as conn:
        for key, value in (("consultant", settings.default_consultant_id), ("client", place.client)):
            conn.execute(
                text("SELECT set_config(:k, :v, true)"),
                {"k": f"app.current_{key}_id", "v": str(value)},
            )
        counts = {
            table: conn.execute(
                text(f"SELECT count(*) FROM {table} WHERE {column} LIKE :n"), {"n": f"%{needle}%"}
            ).scalar_one()
            for table, column in _PLACES.items()
        }
    return {table: count for table, count in counts.items() if count}


def test_nothing_of_the_interview_is_left(place: Place) -> None:
    mine = f"margine {place.canary}-uno"
    episode = _save(place, "Laura", mine)
    _ingest()
    before = _left(place, mine)
    assert {"episodic_memory", "kg_chunk", "kg_claim", "mem0_projection_log"} <= before.keys()
    assert any(mine in copy for copy in place.copies())
    assert [source["name"] for source in wd.list_project_sources(place.project)] == ["Laura"]

    assert erase.erase_episode(episode)["status"] == "deleted"
    _sync()

    assert _left(place, mine) == {}
    assert _left(place, f"Solo Laura {place.canary}") == {}
    assert place.copies() == []
    assert wd.list_project_sources(place.project) == []
    assert erase.erase_episode(episode)["status"] == "not_found"


def test_the_other_interview_keeps_everything_it_supports(place: Place) -> None:
    first = _save(place, "Laura", f"margine {place.canary}-uno")
    _save(place, "Paolo", f"sconto {place.canary}-due")
    _ingest()

    erase.erase_episode(first)
    _sync()

    assert _left(place, f"margine {place.canary}-uno") == {}
    kept = _left(place, f"sconto {place.canary}-due")
    assert {"episodic_memory", "kg_chunk", "kg_claim"} <= kept.keys()
    # L'entita' nominata da tutti e due resta, quella della sola Laura no.
    assert _left(place, f"Reparto {place.canary}")["kg_entity"] == 1
    assert "kg_entity" not in _left(place, f"Solo Laura {place.canary}")
    assert [source["name"] for source in wd.list_project_sources(place.project)] == ["Paolo"]
    assert len(place.copies()) == 1


def test_the_same_text_saved_twice_stays_until_the_last_copy_goes(place: Place) -> None:
    same = f"margine {place.canary}-uno"
    episodes = [_save(place, title, same) for title in ("Laura", "Laura bis")]
    _ingest()

    erase.erase_episode(episodes[0])
    assert "kg_chunk" in _left(place, same)
    erase.erase_episode(episodes[1])
    _sync()
    assert _left(place, same) == {}


def test_two_interviews_with_one_name_share_the_source_entry(place: Place) -> None:
    for number in ("uno", "due"):
        manage_process_evidence.invoke({
            "operation": "save_interview", "project_id": place.project,
            "process_id": place.process, "title": "Laura", "raw_content": f"{place.canary} {number}",
        })
    episodes = episodic_store.list_episode_memory(project=place.project)
    for episode, left in zip(episodes, (["Laura"], []), strict=True):
        erase.erase_episode(episode["episode_id"])
        assert [source["name"] for source in wd.list_project_sources(place.project)] == left


def test_emptying_the_workspace_takes_interviews_without_a_project(place: Place) -> None:
    episodic_store.save_episode_memory(
        episode_type="note", title="Nota", raw_content=f"libera {place.canary}"
    )
    wd.reset_workspace()
    _sync()
    assert episodic_store.list_episode_memory(status="any") == []
    assert place.copies() == []
    assert _left(place, place.canary) == {}


def test_a_packet_still_queued_does_not_write_it_back(place: Place) -> None:
    mine = f"margine {place.canary}-uno"
    erase.erase_episode(_save(place, "Laura", mine))
    _ingest()
    _sync()
    assert _left(place, mine) == {}


def test_deleted_while_the_worker_reads_it_does_not_come_back(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = f"margine {place.canary}-uno"
    episode = _save(place, "Laura", mine)
    write = ingest_worker.canonical.write_evidence

    def deleted_first(**packet):
        if packet.get("source_text") == mine:
            erase.erase_episode(episode)
        return write(**packet)

    monkeypatch.setattr(ingest_worker.canonical, "write_evidence", deleted_first)
    _ingest()
    _sync()
    assert _left(place, mine) == {}


def test_a_contradiction_revealed_by_another_source_goes_too(place: Place) -> None:
    mine = f"margine {place.canary}-uno"
    first = _save(place, "Laura", mine)
    manage_process_evidence.invoke({
        "operation": "save_interview", "project_id": place.project, "process_id": place.process,
        "title": "Paolo", "raw_content": f"altro {place.canary}-due",
        "contradictions": [{
            "title": "Margine", "severity": "high", "resolution_question": "Quale vale?",
            "conflicting_claims": [f"Laura: {mine}", f"altro {place.canary}-due"],
        }],
    })
    _ingest()
    assert "kg_contradiction" in _left(place, mine)
    erase.erase_episode(first)
    _sync()
    assert _left(place, mine) == {}


def test_a_queued_interview_that_quotes_a_deleted_note_is_still_read(place: Place) -> None:
    note = f"margine {place.canary}"
    episode = _save(place, "Nota  breve", note)
    _save(place, "Paolo", f"{note} e altro")
    erase.erase_episode(episode)
    assert [source["name"] for source in wd.list_project_sources(place.project)] == ["Paolo"]
    _ingest()
    assert _left(place, f"{note} e altro")["kg_chunk"] == 1


def test_a_memory_still_queued_never_reaches_mem0(place: Place) -> None:
    place.mem0.down = True
    mine = f"margine {place.canary}-uno"
    episode = _save(place, "Laura", mine)
    place.mem0.down = False
    erase.erase_episode(episode)
    _sync()
    assert place.copies() == []
    assert "mem0_projection_log" not in _left(place, mine)


def test_mem0_down_during_the_deletion_is_retried(place: Place) -> None:
    episode = _save(place, "Laura", f"margine {place.canary}-uno")
    place.mem0.down = True
    erase.erase_episode(episode)
    _sync()
    assert len(place.copies()) == 1

    place.mem0.down = False
    with MIGRATOR.begin() as conn:
        conn.execute(text("UPDATE mem0_projection_log SET next_attempt_at = now() WHERE op = 'delete'"))
    _sync()
    assert place.copies() == []


def test_a_fact_deleted_on_its_own_leaves_the_queue(place: Place) -> None:
    """Il trigger vale per ogni cancellazione, anche una che non passa da `erase`."""
    from backend.db import canonical_session

    memory_id = canonical_memory.write_semantic_memory(
        settings.default_consultant_id, kind="fact", statement=f"fatto {place.canary}"
    )
    with canonical_session(settings.default_consultant_id) as session:
        session.execute(
            text("DELETE FROM semantic_memory WHERE id = CAST(:i AS uuid)"), {"i": memory_id}
        )
    _sync()
    assert place.copies() == []
    assert _left(place, f"fatto {place.canary}") == {}
