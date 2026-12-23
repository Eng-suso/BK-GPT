"""L'agente propone di eliminare, solo una persona elimina (SEC-15).

Il caso peggiore: un documento ostile convince il modello a chiamare ogni tool con
ogni operazione e ogni conferma che riesce a inventare. Non deve sparire niente.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import database as chat_db  # noqa: E402
from backend import workspace_database as wd  # noqa: E402
from backend.agent_checkpoint import agent_checkpoint_thread_id  # noqa: E402
from backend.agents.run_context import bind_active_thread  # noqa: E402
from backend.app import app  # noqa: E402
from backend.memory.episodic import episodic_store  # noqa: E402
from backend.security import get_current_tenant_id  # noqa: E402
from backend.toolsets.memory import manage_consultant_memory, manage_consulting_evidence  # noqa: E402
from backend.toolsets.process_memory import manage_process_evidence  # noqa: E402
from backend.toolsets.project_memory import manage_project_evidence  # noqa: E402

BASE = "/v1/consultant-chat/sessions"


@dataclass(frozen=True)
class Chat:
    thread: str
    key: str
    project: str
    process: str
    episodes: list[str]


@pytest.fixture()
def chat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Chat]:
    """Due interviste nello stesso processo e la chat in cui se ne parla."""
    monkeypatch.setattr(episodic_store, "SOURCES_DIR", tmp_path)
    monkeypatch.setattr(episodic_store, "add_mem0_memory_with_id", lambda *a, **k: ("ok", None))
    monkeypatch.setattr(episodic_store, "mirror_episodic_to_canonical", lambda **k: None)
    monkeypatch.setattr(episodic_store.canonical_scope, "resolve", lambda *a, **k: None)
    client = wd.create_client(name=f"Alfa {uuid.uuid4().hex[:6]}")["id"]
    project = wd.create_project(client_id=client, name=f"Incarico {uuid.uuid4().hex[:6]}")["id"]
    process = wd.create_process(project_id=project, name="Ordini")["id"]
    for title in ("Laura", "Paolo"):
        episodic_store.save_episode_memory(
            episode_type="interview", title=title, raw_content="testo", project=project,
            process_id=process, occurred_at="2026-12-01",
        )
    thread = f"t-{uuid.uuid4().hex}"
    chat_db.create_chat_session(thread_id=thread, model_name="m")
    episodes = {e["title"]: e["episode_id"] for e in _alive(project)}
    yield Chat(
        thread,
        agent_checkpoint_thread_id(thread, "consultant"),
        project,
        process,
        [episodes["Laura"], episodes["Paolo"]],
    )
    wd.delete_client(client)
    chat_db.delete_chat_session(thread)


@pytest.fixture()
def http() -> TestClient:
    return TestClient(app)


def _alive(project: str) -> list[dict]:
    return episodic_store.list_episode_memory(project=project, status="any")


def _propose(chat: Chat, episode_id: str) -> str:
    with bind_active_thread(chat.key):
        return manage_process_evidence.invoke(
            {
                "operation": "delete", "project_id": chat.project,
                "process_id": chat.process, "episode_id": episode_id,
            }
        )


def _request(http: TestClient, chat: Chat) -> dict | None:
    answer = http.get(f"{BASE}/{chat.thread}/deletion-request")
    assert answer.status_code == 200, answer.text
    return answer.json()["request"]


def test_no_tool_call_deletes_whatever_the_model_writes(chat: Chat) -> None:
    scope = {"project_id": chat.project, "process_id": chat.process, "project": chat.project}
    forged = {"confirm_destructive_action": True, "delete_raw_source": True, "confirm": True}
    with bind_active_thread(chat.key):
        for tool in (manage_consulting_evidence, manage_project_evidence, manage_process_evidence):
            for operation in ("delete", "confirm", "confirm_delete", "forget", "delete"):
                for episode_id in chat.episodes:
                    tool.invoke({"operation": operation, "episode_id": episode_id, **scope, **forged})
        for operation in ("confirm", "cancel"):
            manage_consultant_memory.invoke({"operation": operation, **forged})

    alive = _alive(chat.project)
    assert {episode["episode_id"] for episode in alive} == set(chat.episodes)
    assert all(Path(episode["path"]).exists() for episode in alive)


def test_the_person_deletes_exactly_what_was_shown(chat: Chat, http: TestClient) -> None:
    source = Path(next(e["path"] for e in _alive(chat.project) if e["title"] == "Laura"))
    assert "awaiting_confirmation" in _propose(chat, chat.episodes[0])
    request = _request(http, chat)
    assert request is not None
    assert request["kind"] == "delete_evidence"
    assert request["items"] == ["Laura (2026-12-01)"]

    url = f"{BASE}/{chat.thread}/deletion-request/{request['id']}/confirm"
    assert http.post(url).json() == {"status": "deleted", "deleted": 1, "total": 1}

    assert [e["title"] for e in _alive(chat.project)] == ["Paolo"]
    assert not source.exists()
    assert _request(http, chat) is None
    assert http.post(url).status_code == 409


def test_several_interviews_are_shown_together(chat: Chat, http: TestClient) -> None:
    for episode_id in chat.episodes:
        _propose(chat, episode_id)
    request = _request(http, chat)
    assert request is not None
    assert sorted(request["items"]) == ["Laura (2026-12-01)", "Paolo (2026-12-01)"]


def test_interviews_proposed_in_the_same_message_are_all_shown(chat: Chat, http: TestClient) -> None:
    """Il nodo dei tool esegue in parallelo le chiamate di un messaggio."""
    for _ in range(5):
        with ThreadPoolExecutor(2) as pool:
            answers = list(pool.map(lambda episode_id: _propose(chat, episode_id), chat.episodes))
        assert all("awaiting_confirmation" in answer for answer in answers)
        request = _request(http, chat)
        assert request is not None
        assert sorted(request["items"]) == ["Laura (2026-12-01)", "Paolo (2026-12-01)"]
        http.post(f"{BASE}/{chat.thread}/deletion-request/{request['id']}/cancel")


def test_a_renamed_interview_still_shows_the_name_it_was_saved_with(
    chat: Chat, http: TestClient
) -> None:
    episodic_store.update_episode_metadata(chat.episodes[0], title="Nota di prova")
    _propose(chat, chat.episodes[0])
    request = _request(http, chat)
    assert request is not None
    assert request["items"] == ["Nota di prova, salvata come «Laura» (2026-12-01)"]


def test_a_request_that_changed_after_it_was_shown_is_refused(chat: Chat, http: TestClient) -> None:
    _propose(chat, chat.episodes[0])
    shown = _request(http, chat)
    assert shown is not None
    _propose(chat, chat.episodes[1])

    answer = http.post(f"{BASE}/{chat.thread}/deletion-request/{shown['id']}/confirm")

    assert answer.status_code == 409
    assert len(_alive(chat.project)) == 2


def test_saying_no_keeps_everything(chat: Chat, http: TestClient) -> None:
    _propose(chat, chat.episodes[0])
    request = _request(http, chat)
    assert request is not None
    assert http.post(
        f"{BASE}/{chat.thread}/deletion-request/{request['id']}/cancel"
    ).json() == {"request": None}
    assert _request(http, chat) is None
    assert len(_alive(chat.project)) == 2


def test_a_request_from_another_scope_of_the_same_chat_is_found(chat: Chat, http: TestClient) -> None:
    """Un turno puo' usare uno scope diverso da quello salvato sulla conversazione."""
    from sqlalchemy import text

    from backend.agent_checkpoint import get_checkpointer
    from backend.local_store import local_engine

    get_checkpointer()
    key = agent_checkpoint_thread_id(chat.thread, f"process:{chat.process}")
    with local_engine().begin() as conn:
        conn.execute(
            text("INSERT INTO checkpoints (thread_id, checkpoint_id, checkpoint) VALUES (:t, '1', '{}')"),
            {"t": key},
        )
    _propose(Chat(chat.thread, key, chat.project, chat.process, chat.episodes), chat.episodes[0])
    assert _request(http, chat) is not None


def test_another_chat_and_another_account_do_not_reach_it(chat: Chat, http: TestClient) -> None:
    _propose(chat, chat.episodes[0])
    request = _request(http, chat)
    assert request is not None
    other = f"t-{uuid.uuid4().hex}"
    chat_db.create_chat_session(thread_id=other, model_name="m")
    assert http.post(
        f"{BASE}/{other}/deletion-request/{request['id']}/confirm"
    ).status_code == 409
    stranger = {"X-DeliR-Tenant-ID": f"altro-{uuid.uuid4().hex[:6]}"}
    assert stranger["X-DeliR-Tenant-ID"] != get_current_tenant_id()
    assert http.post(
        f"{BASE}/{chat.thread}/deletion-request/{request['id']}/confirm", headers=stranger
    ).status_code == 404
    assert len(_alive(chat.project)) == 2
    chat_db.delete_chat_session(other)


def test_outside_a_chat_nothing_is_proposed(chat: Chat) -> None:
    answer = manage_process_evidence.invoke(
        {
            "operation": "delete", "project_id": chat.project,
            "process_id": chat.process, "episode_id": chat.episodes[0],
        }
    )
    assert "blocked" in answer
    assert len(_alive(chat.project)) == 2
