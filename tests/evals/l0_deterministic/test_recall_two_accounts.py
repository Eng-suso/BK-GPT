"""SEC-13 e SEC-14: nessuna lettura della memoria attraversa due account.

Un account scrive un testo riconoscibile (canary) in Mem0, nel grafo e nei playbook. Un
altro, che conosce gli id di cliente, progetto e processo, prova ogni percorso di
lettura. Il percorso Neo4j sta in `tests/knowledge_graph/test_gateway.py`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import pytest
from sqlalchemy import create_engine, text

from backend.settings import settings

if not all((settings.canonical_migrator_url, settings.canonical_database_url)):
    pytest.skip("servono le DSN canonical", allow_module_level=True)

from backend.db import canonical_session  # noqa: E402
from backend.memory import canonical_memory, forget, gateway, mem0_client  # noqa: E402
from backend.memory.gateway import graph  # noqa: E402
from backend.memory.knowledge_graph import canonical  # noqa: E402
from backend.memory.projection_health import ProjectionHealth, ProjectionReport  # noqa: E402
from backend.memory.semantic import semantic_store  # noqa: E402
from backend.security import (  # noqa: E402
    account_tenant_id,
    reset_current_tenant_id,
    set_current_tenant_id,
)
from backend.toolsets import memory as memory_tools  # noqa: E402

MIGRATOR = create_engine(settings.canonical_migrator_url, future=True)


@dataclass
class SharedMem0:
    """Come Mem0: un archivio solo per tutti, che filtra soltanto se glielo si chiede."""

    rows: dict[str, dict] = field(default_factory=dict)

    def add(self, content, *, user_id, metadata=None, infer=True) -> dict:
        memory_id = str(uuid.uuid4())
        self.rows[memory_id] = {
            "id": memory_id, "memory": content, "user_id": user_id, "metadata": metadata or {},
        }
        return {"results": [{"id": memory_id}]}

    def get_all(self, *, filters=None, top_k=20) -> dict:
        wanted = (filters or {}).get("user_id")
        return {"results": [r for r in self.rows.values() if wanted in (None, r["user_id"])][:top_k]}

    def search(self, *, query, filters=None, top_k=20, threshold=None) -> dict:
        return self.get_all(filters=filters, top_k=top_k)

    def get(self, memory_id) -> dict | None:
        return self.rows.get(memory_id)

    def delete(self, memory_id) -> None:
        del self.rows[memory_id]


@dataclass(frozen=True)
class Two:
    owner: str
    intruder: str
    client: str
    project: str
    process: str
    canary: str
    memory_id: str
    mem0: SharedMem0


@contextmanager
def _as(consultant: str) -> Iterator[None]:
    token = set_current_tenant_id(account_tenant_id(consultant))
    try:
        yield
    finally:
        reset_current_tenant_id(token)


@pytest.fixture()
def two(monkeypatch: pytest.MonkeyPatch) -> Iterator[Two]:
    mem0 = SharedMem0()
    monkeypatch.setattr(mem0_client, "get_memory", lambda: mem0)
    # Il grafo letto da Postgres: e' il ripiego vero quando Neo4j e' indietro.
    monkeypatch.setattr(graph, "graph_available", lambda: True)
    monkeypatch.setattr(
        graph, "projection_report", lambda *_: ProjectionReport(health=ProjectionHealth.UNKNOWN)
    )
    owner, intruder, client, project, process = (str(uuid.uuid4()) for _ in range(5))
    canary = f"canary{uuid.uuid4().hex}"
    with MIGRATOR.begin() as conn:
        for consultant in (owner, intruder):
            conn.execute(
                text("INSERT INTO consultant (id, email, display_name) VALUES (:i, :e, 't')"),
                {"i": consultant, "e": f"{consultant}@t.local"},
            )
    with canonical_session(owner, client) as session:
        ids = {"c": owner, "cl": client, "pj": project, "pr": process}
        for statement in (
            "INSERT INTO client (id, consultant_id, name) VALUES (:cl, :c, 'A')",
            "INSERT INTO project (id, client_id, consultant_id, name) VALUES (:pj, :cl, :c, 'A')",
            "INSERT INTO process (id, project_id, client_id, consultant_id, name)"
            " VALUES (:pr, :pj, :cl, :c, 'A')",
        ):
            session.execute(text(statement), ids)
    canonical.write_evidence(
        consultant_id=owner, client_id=client, project_id=project, process_id=process,
        source_text=f"margine {canary}", source_title=f"Intervista {canary}",
        entities=[canary, "Ufficio"],
        relationships=[{"source": "Ufficio", "relation": "approves", "target": canary}],
        claims=[{"statement": f"margine {canary}", "process_area": "activity"}],
    )
    playbook = canonical_memory.write_procedural_candidate(
        owner, kind="playbook", title=f"margine {canary}", body=canary,
        applies_when="margine", client_id=client,
    )
    with canonical_session(owner, client) as session:
        session.execute(
            text(
                "UPDATE procedural_memory SET status = 'active', guardrail_status = 'clean'"
                " WHERE id = CAST(:i AS uuid)"
            ),
            {"i": playbook},
        )
    with _as(owner):
        _, memory_id = semantic_store.add_mem0_memory_with_id(f"margine {canary}")
    assert memory_id
    yield Two(owner, intruder, client, project, process, canary, memory_id, mem0)
    with MIGRATOR.begin() as conn:
        conn.execute(
            text("DELETE FROM consultant WHERE id = ANY(CAST(:ids AS uuid[]))"),
            {"ids": [owner, intruder]},
        )


READS: dict[str, Callable[[Two, str], object]] = {
    "graph_retrieve": lambda t, who: gateway.graph_retrieve(
        consultant_id=who, client_id=t.client, query="margine", entity_names=["Ufficio"],
        process_id=t.process, scope_project_id=t.project, scope_process_id=t.process,
    ),
    "graph_retrieve_client_wide": lambda t, who: gateway.graph_retrieve(
        consultant_id=who, client_id=t.client, query="margine", entity_names=["Ufficio"],
        allow_client_wide=True,
    ),
    "claim_ledger": lambda t, who: gateway.claim_ledger(
        consultant_id=who, client_id=t.client, scope_project_id=t.project,
        scope_process_id=t.process,
    ),
    "procedural_retrieve": lambda t, who: gateway.procedural_retrieve(
        consultant_id=who, client_id=t.client, task_text="margine",
    ),
    "memory_search": lambda t, who: gateway.memory_search(
        consultant_id=who, client_id=t.client, query="margine",
    ),
    "list_memories": lambda t, who: semantic_store.list_consultant_memories(),
    "search_memories": lambda t, who: semantic_store.list_consultant_memories(query="margine"),
    "search_tool": lambda t, who: memory_tools.search_consultant_memory.invoke({"query": "margine"}),
    "forget_by_words": lambda t, who: forget.resolve_targets(
        consultant_id=who, mem0_user_id=mem0_client.mem0_user_id(who), query="margine",
    ),
    "forget_by_id": lambda t, who: forget.resolve_targets(
        consultant_id=who, mem0_user_id=mem0_client.mem0_user_id(who), memory_ids=[t.memory_id],
    ),
}


@pytest.mark.parametrize("name", READS)
def test_the_owner_finds_it_and_the_other_account_does_not(two: Two, name: str) -> None:
    with _as(two.owner):
        mine = str(READS[name](two, two.owner))
    assert two.canary in mine, "il canary non c'e' nemmeno per chi l'ha scritto: test vuoto"
    with _as(two.intruder):
        theirs = str(READS[name](two, two.intruder))
    assert two.canary not in theirs


def test_the_other_account_cannot_delete_by_id(two: Two) -> None:
    with _as(two.intruder):
        outcome = forget.execute_forget(
            consultant_id=two.intruder,
            mem0_user_id=mem0_client.mem0_user_id(two.intruder),
            targets=[{"memory_id": two.memory_id, "statement": "x"}],
        )
    assert outcome["status"] == "partial"
    assert two.memory_id in two.mem0.rows


def test_two_accounts_never_share_a_mem0_space() -> None:
    accounts = [str(uuid.uuid4()), str(uuid.uuid4()), str(settings.default_consultant_id)]
    assert len({mem0_client.mem0_user_id(account) for account in accounts}) == len(accounts)
