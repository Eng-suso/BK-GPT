"""Un episodio appartiene a un solo spazio di lavoro (SEC-01).

Due account sullo stesso database: B conosce gli id di A (il caso peggiore) e non
deve poter leggere, cercare, cambiare o cancellare niente. La seconda meta' prova
che lo garantisce anche il database, senza i filtri dello store.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy import text

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend.memory.episodic import episodic_store  # noqa: E402
from backend.security import (  # noqa: E402
    account_tenant_id,
    get_current_tenant_id,
    reset_current_tenant_id,
    set_current_tenant_id,
)
from backend.toolsets.memory import manage_consulting_evidence  # noqa: E402


@contextmanager
def _as(tenant: str) -> Iterator[None]:
    token = set_current_tenant_id(tenant)
    try:
        yield
    finally:
        reset_current_tenant_id(token)


@dataclass(frozen=True)
class Secret:
    owner: str
    intruder: str
    episode_id: str
    source_id: str
    canary: str
    path: Path


@pytest.fixture()
def secret(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Secret]:
    """Un'intervista riservata di A, senza progetto: lo scope del thread non la protegge."""
    monkeypatch.setattr(episodic_store, "SOURCES_DIR", tmp_path)
    monkeypatch.setattr(
        episodic_store, "add_mem0_memory_with_id", lambda *a, **k: ("ok", None)
    )
    monkeypatch.setattr(episodic_store, "mirror_episodic_to_canonical", lambda **k: None)
    monkeypatch.setattr(episodic_store, "search_consultant_memory", lambda **k: "")
    owner, intruder = (account_tenant_id(str(uuid.uuid4())) for _ in range(2))
    canary = f"canary-{uuid.uuid4().hex}"
    with _as(owner):
        episodic_store.save_episode_memory(
            episode_type="interview", title=f"Intervista {canary}", raw_content=f"margine {canary}"
        )
        saved = episodic_store.list_episode_memory(query=canary)[0]
    yield Secret(
        owner, intruder, saved["episode_id"], saved["source_id"], canary, Path(saved["path"])
    )
    with _as(owner):
        episodic_store.delete_episode_memory(saved["episode_id"])


def _owner_view(secret: Secret) -> dict:
    with _as(secret.owner):
        episode = episodic_store.get_episode_memory(secret.episode_id, include_source_text=True)
    assert episode is not None
    return episode


def test_owner_still_reads_and_changes_their_episode(secret: Secret) -> None:
    assert secret.canary in _owner_view(secret)["source_text"]
    with _as(secret.owner):
        assert secret.canary in episodic_store.search_episode_memory(secret.canary)
        assert episodic_store.archive_episode_memory(secret.episode_id)["status"] == "archived"
        assert episodic_store.restore_episode_memory(secret.episode_id)["status"] == "restored"


def test_another_account_cannot_read_or_search(secret: Secret) -> None:
    with _as(secret.intruder):
        assert episodic_store.list_episode_memory(status="any") == []
        assert episodic_store.local_episode_matches("", include_archived=True) == []
        assert secret.canary not in episodic_store.search_episode_memory("")
        assert episodic_store.get_episode_memory(episode_id=secret.episode_id) is None
        assert (
            episodic_store.get_episode_memory(source_id=secret.source_id, include_source_text=True)
            is None
        )


def test_another_account_cannot_write(secret: Secret) -> None:
    before = _owner_view(secret)
    with _as(secret.intruder):
        results = [
            episodic_store.update_episode_metadata(secret.episode_id, title="mio"),
            episodic_store.archive_episode_memory(secret.episode_id),
            episodic_store.restore_episode_memory(secret.episode_id),
            episodic_store.delete_episode_memory(secret.episode_id),
        ]
    assert {result["status"] for result in results} == {"not_found"}
    assert _owner_view(secret) == before
    assert secret.path.exists()


@pytest.mark.parametrize("operation", ["list", "inspect", "update_metadata", "archive", "delete"])
def test_the_agent_tool_does_not_cross_accounts(secret: Secret, operation: str) -> None:
    before = _owner_view(secret)
    with _as(secret.intruder):
        answer = manage_consulting_evidence.invoke(
            {
                "operation": operation,
                "episode_id": secret.episode_id,
                "status": "any",
                "title": "mio" if operation == "update_metadata" else "",
                "include_source_text": True,
            }
        )
    assert secret.canary not in (answer if isinstance(answer, str) else json.dumps(answer))
    assert _owner_view(secret) == before


# --- il database, senza i filtri dello store ---------------------------------


def _count(session, table: str, secret: Secret) -> int:
    return session.execute(
        text(f"SELECT count(*) FROM {table} WHERE episode_id = :e"), {"e": secret.episode_id}
    ).scalar_one()


@pytest.mark.parametrize("table", ["episodes", "sources"])
def test_rls_hides_rows_from_unfiltered_sql(secret: Secret, table: str) -> None:
    with _as(secret.owner), episodic_store.episodic_connection() as session:
        assert _count(session, table, secret) == 1
    with _as(secret.intruder), episodic_store.episodic_connection() as session:
        assert _count(session, table, secret) == 0


@pytest.mark.parametrize("table", ["episodes", "sources"])
def test_rls_denies_a_connection_without_tenant(secret: Secret, table: str) -> None:
    with episodic_store.SessionLocal() as session:
        assert _count(session, table, secret) == 0


def test_rls_refuses_writing_into_another_account(secret: Secret) -> None:
    from sqlalchemy.exc import ProgrammingError

    with pytest.raises(ProgrammingError, match="row-level security"):
        with _as(secret.owner), episodic_store.episodic_connection() as session:
            session.execute(
                text("UPDATE episodes SET tenant_id = :t WHERE episode_id = :e"),
                {"t": secret.intruder, "e": secret.episode_id},
            )
    with pytest.raises(ProgrammingError, match="row-level security"):
        with _as(secret.intruder), episodic_store.episodic_connection() as session:
            session.execute(
                text(
                    "INSERT INTO sources (source_id, episode_id, source_type, title, path, origin,"
                    " content_hash, created_at) VALUES (:s, :e, 'note', 't', '', 'chat', '', '')"
                ),
                {"s": str(uuid.uuid4()), "e": secret.episode_id},
            )


def test_the_tenant_does_not_stay_on_a_pooled_connection(secret: Secret) -> None:
    """Il tenant vale per la transazione: chi la riprende ha il suo."""
    with _as(secret.owner), episodic_store.episodic_connection() as session:
        assert _count(session, "episodes", secret) == 1
    with episodic_store.SessionLocal() as session:
        assert session.execute(
            text("SELECT current_setting('app.current_tenant_id', true)")
        ).scalar_one() == get_current_tenant_id()


@pytest.mark.parametrize(
    "occurred_at", ["../../../../fuori", "/tmp/fuori", "..\\..\\fuori", "2026-12-01/../../../fuori", "ieri"]
)
def test_the_date_of_an_episode_cannot_choose_where_its_file_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, occurred_at: str
) -> None:
    """La data la scrive l'agente, che legge documenti altrui: nel percorso entra solo un giorno (SEC-28)."""
    root = tmp_path / "a" / "b" / "sources"
    monkeypatch.setattr(episodic_store, "SOURCES_DIR", root)
    source = episodic_store.save_raw_source("e", "interview", "Titolo", "testo", occurred_at)
    path = Path(source["path"])
    assert path.resolve().is_relative_to(root) and path.exists()
    assert [file for file in tmp_path.rglob("*.md")] == [path]


def test_a_real_date_still_names_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(episodic_store, "SOURCES_DIR", tmp_path)
    source = episodic_store.save_raw_source("e", "interview", "Titolo", "testo", "2026-12-01T09:30:00Z")
    assert Path(source["path"]).name.startswith("2026-12-01_titolo_")


def test_a_stored_path_outside_the_owners_folder_is_neither_read_nor_deleted(
    secret: Secret, tmp_path: Path
) -> None:
    """Il percorso sta in una riga del database: non basta per aprire un file qualsiasi (SEC-28)."""
    outside = tmp_path.parent / f"{secret.canary}.txt"
    outside.write_text("fuori", encoding="utf-8")
    link = secret.path.parent / "link.md"
    link.symlink_to(outside)
    try:
        with _as(secret.intruder):
            assert episodic_store.read_source_text({"path": str(secret.path)}) == ""
        with _as(secret.owner):
            assert secret.canary in episodic_store.read_source_text({"path": str(secret.path)})
            for path in (outside, link):
                assert episodic_store.read_source_text({"path": str(path)}) == ""

        # La riga di un episodio dell'intruso punta al file di A: cancellarla non lo tocca.
        with _as(secret.intruder):
            episodic_store.save_episode_memory(episode_type="note", title="mio", raw_content="mio")
            mine = episodic_store.list_episode_memory()[0]
            with episodic_store.episodic_connection() as session:
                session.execute(
                    text("UPDATE sources SET path = :p WHERE source_id = :s"),
                    {"p": str(secret.path), "s": mine["source_id"]},
                )
            result = episodic_store.delete_episode_memory(
                mine["episode_id"]
            )
        assert result["skipped_raw_source_paths"] == [str(secret.path)]
        assert secret.path.exists()
    finally:
        outside.unlink()
