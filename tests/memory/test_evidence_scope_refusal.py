"""Un'evidenza fuori dallo scope si rifiuta senza mostrarla.

Il rifiuto (`blocked`) portava con se' l'evidenza rifiutata, testo integrale
compreso: la chat del progetto di un cliente leggeva l'intervista di un altro.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.memory.episodic import episodic_store  # noqa: E402
from backend.security import reset_current_tenant_id, set_current_tenant_id  # noqa: E402
from backend.toolsets.process_memory import manage_process_evidence  # noqa: E402
from backend.toolsets.project_memory import manage_project_evidence  # noqa: E402

CANARY = "canary-margine-riservato"


@pytest.fixture()
def two_clients(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, str]]:
    monkeypatch.setattr(episodic_store, "SOURCES_DIR", tmp_path)
    monkeypatch.setattr(episodic_store, "add_mem0_memory_with_id", lambda *a, **k: ("ok", None))
    monkeypatch.setattr(episodic_store, "mirror_episodic_to_canonical", lambda **k: None)
    monkeypatch.setattr(episodic_store.canonical_scope, "resolve", lambda *a, **k: None)
    token = set_current_tenant_id(f"t-{uuid.uuid4().hex[:8]}")
    try:
        projects = [
            wd.create_project(client_id=wd.create_client(name=name)["id"], name=f"Incarico {name}")
            for name in ("Alfa", "Beta")
        ]
        mine, other = (project["id"] for project in projects)
        process = wd.create_process(project_id=mine, name="Ordini")["id"]
        sibling = wd.create_process(project_id=mine, name="Fatture")["id"]
        for project, owner_process in ((other, None), (mine, sibling)):
            episodic_store.save_episode_memory(
                episode_type="interview", title=CANARY, raw_content=CANARY,
                project=project, process_id=owner_process,
            )
        yield {
            "project": mine,
            "process": process,
            "other_client": episodic_store.list_episode_memory(project=other)[0]["episode_id"],
            "sibling_process": episodic_store.list_episode_memory(project=mine)[0]["episode_id"],
        }
        for project in (mine, other):
            for episode in episodic_store.list_episode_memory(project=project, status="any"):
                episodic_store.delete_episode_memory(
                    episode["episode_id"], confirm_destructive_action=True
                )
        wd.reset_workspace()
    finally:
        reset_current_tenant_id(token)


def _refused(answer: object) -> None:
    text = answer if isinstance(answer, str) else json.dumps(answer)
    assert "blocked" in text
    assert CANARY not in text


@pytest.mark.parametrize("operation", ["inspect", "update_metadata", "archive", "delete"])
def test_project_tool_does_not_show_another_clients_evidence(
    two_clients: dict[str, str], operation: str
) -> None:
    _refused(
        manage_project_evidence.invoke(
            {
                "operation": operation,
                "project_id": two_clients["project"],
                "episode_id": two_clients["other_client"],
                "include_source_text": True,
            }
        )
    )


@pytest.mark.parametrize("operation", ["inspect", "update_metadata", "archive", "delete"])
@pytest.mark.parametrize("episode", ["other_client", "sibling_process"])
def test_process_tool_does_not_show_evidence_outside_the_process(
    two_clients: dict[str, str], operation: str, episode: str
) -> None:
    _refused(
        manage_process_evidence.invoke(
            {
                "operation": operation,
                "project_id": two_clients["project"],
                "process_id": two_clients["process"],
                "episode_id": two_clients[episode],
                "include_source_text": True,
            }
        )
    )
