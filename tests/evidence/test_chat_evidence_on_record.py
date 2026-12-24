"""Le interviste incollate in chat finiscono agli atti, sul database vero.

La conversazione da cui nasce: interviste incollate una alla volta, senza mai
scrivere "questa e' un'evidenza". Lo specialista puo' anche non salvare niente:
il testo e la voce ci sono comunque.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda
from sqlalchemy import text as sql

from backend.settings import settings

if not all((settings.workspace_database_url, settings.canonical_database_url)):
    pytest.skip("servono WORKSPACE_DATABASE_URL e le DSN canonical", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.db import canonical_session  # noqa: E402
from backend.graphs.process.graph import build_process_subgraph  # noqa: E402
from backend.memory import scope  # noqa: E402
from backend.memory.episodic import episodic_store  # noqa: E402
from backend.security import reset_current_tenant_id, set_current_tenant_id  # noqa: E402
from backend.toolsets.process_memory import (  # noqa: E402
    index_process_evidence_graph,
    manage_process_evidence,
    register_process_source_text,
)
from backend.workers import ingest_worker  # noqa: E402

INTERVIEWS = {
    "Marco Bellini": "Marco Bellini: Controllo il centro di costo. Se manca, rimando la richiesta indietro.",
    "Sara Conti": "Sara Conti: Emetto l'ordine nel gestionale. Il mio limite di firma e' 2.000 euro.",
    "Davide Serra": "Davide Serra: Quando il direttore e' assente approvo io, per iscritto.",
}


@dataclass(frozen=True)
class Place:
    project: str
    process: str

    def episodes(self) -> list[dict]:
        return episodic_store.list_episode_memory(project=self.project, process_id=self.process, limit=50)

    def sources(self) -> list[str]:
        return sorted(source["name"] for source in wd.list_project_sources(self.project))


@pytest.fixture()
def place(tmp_path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Place]:
    monkeypatch.setattr(episodic_store, "SOURCES_DIR", tmp_path)
    token = set_current_tenant_id(f"t-{uuid.uuid4().hex[:8]}")
    suffix = uuid.uuid4().hex[:8]
    client = wd.create_client(name=f"Alfa {suffix}")["id"]
    project = wd.create_project(client_id=client, name=f"Incarico {suffix}")["id"]
    process = wd.create_process(project_id=project, name=f"Acquisti {suffix}")["id"]
    try:
        yield Place(project, process)
    finally:
        wd.delete_client(client)
        reset_current_tenant_id(token)


def _register(place: Place, title: str, text: str) -> tuple[str, bool]:
    return register_process_source_text(
        project_id=place.project, process_id=place.process, episode_type="interview",
        title=title, raw_content=text, participants=["Marco Bellini"],
    )


def test_the_same_text_is_one_source_and_a_second_interview_is_another(place: Place) -> None:
    first, second = INTERVIEWS["Marco Bellini"], INTERVIEWS["Sara Conti"]

    assert _register(place, "Marco", first) == ("Marco", True)
    assert _register(place, "Marco bis", first) == ("Marco", False)
    assert _register(place, "Marco", second) == ("Marco (2)", True)
    assert place.sources() == ["Marco", "Marco (2)"]


def _add_claims(place: Place, title: str, raw_content: str = "") -> dict:
    result = manage_process_evidence.invoke({
        "operation": "save_interview", "project_id": place.project, "process_id": place.process,
        "title": title, "raw_content": raw_content, "summary": "Controlla il centro di costo.",
        "claims": [{"claim": "Marco controlla il centro di costo.", "source_name": title, "process_area": "other"}],
    })
    return json.loads(result.split("\n", 1)[1])


@pytest.mark.parametrize(
    ("title", "raw_content"),
    [("Marco", ""), ("Marco", INTERVIEWS["Marco Bellini"]), ("Un altro nome", INTERVIEWS["Marco Bellini"]),
     ("Marco", "Marco dice, in breve, che guarda il centro di costo.")],
)
def test_claims_join_the_registered_interview(place: Place, title: str, raw_content: str) -> None:
    _register(place, "Marco", INTERVIEWS["Marco Bellini"])

    assert _add_claims(place, title, raw_content)["status"] != "blocked"

    [episode] = place.episodes()
    assert episode["summary"] == "Controlla il centro di costo."
    assert {f"process:{place.process}", "intake:chat", "graph:claims"} <= set(json.loads(episode["tags"]))
    assert place.sources() == ["Marco"]


def test_an_interview_saved_twice_keeps_its_claims_once(place: Place) -> None:
    """Lo specialista trova il registro ancora vuoto e salva di nuovo la stessa intervista."""
    _register(place, "Marco", INTERVIEWS["Marco Bellini"])
    first = {
        "claim": "Marco controlla il centro di costo.", "source_name": "Marco", "process_area": "control",
        "attributed_to": "Marco Bellini", "quote": "Controllo il centro di costo.", "qualifiers": ["ogni richiesta"],
    }
    again = {**first, "claim": "Il centro di costo lo controlla Marco Bellini.", "qualifiers": ["prima dell'ordine"]}
    added = {
        **first, "claim": "Se manca il centro di costo, la richiesta torna indietro.",
        "quote": "Se manca, rimando la richiesta indietro.", "qualifiers": [],
    }
    for claims in ([first], [again, added]):
        manage_process_evidence.invoke({
            "operation": "save_interview", "project_id": place.project, "process_id": place.process,
            "title": "Marco", "raw_content": "", "claims": claims,
        })
    ids = scope.resolve(place.project, place.process)

    while ingest_worker.drain_once(only_consultant=ids.consultant_id):
        pass  # nello stesso consulente puo' esserci il lavoro lasciato da altre prove

    with canonical_session(ids.consultant_id, ids.client_id) as session:
        rows = session.execute(
            sql("SELECT statement, qualifiers FROM kg_claim WHERE process_id = :p ORDER BY created_at"),
            {"p": ids.process_id},
        ).all()
    assert [row.statement for row in rows] == [first["claim"], added["claim"]]
    assert rows[0].qualifiers == ["ogni richiesta", "prima dell'ordine"]


def _ledger(place: Place) -> dict:
    result = manage_process_evidence.invoke(
        {"operation": "ledger", "project_id": place.project, "process_id": place.process}
    )
    return json.loads(result.split("\n", 1)[1])


def test_a_saved_interview_still_in_the_queue_does_not_read_as_missing(place: Place) -> None:
    """E chi lo indicizza lo stesso, con parole sue, non crea una seconda fonte."""
    _register(place, "Marco", INTERVIEWS["Marco Bellini"])
    assert _ledger(place)["status"] == "empty"
    claim = {
        "claim": "Marco controlla il centro di costo.", "source_name": "Marco", "process_area": "control",
        "attributed_to": "Marco Bellini", "quote": "Controllo il centro di costo.",
    }
    scope_args = {"project_id": place.project, "process_id": place.process}
    manage_process_evidence.invoke({
        "operation": "save_interview", **scope_args, "title": "Marco", "raw_content": "", "claims": [claim],
    })

    waiting = _ledger(place)
    assert waiting["status"] == "processing"
    assert waiting["payload"]["sources_being_registered"] == ["Marco"]

    index_process_evidence_graph.invoke({
        **scope_args, "source_title": "Marco", "reason": "prova", "claims": [claim],
        "raw_content": "Marco riferisce: controllo il centro di costo.",
    })
    ids = scope.resolve(place.project, place.process)
    while ingest_worker.drain_once(only_consultant=ids.consultant_id):
        pass

    ledger = _ledger(place)
    assert ledger["status"] == "ok"
    assert [row["statement"] for row in ledger["payload"]["claims"]] == [claim["claim"]]


def test_claims_for_a_source_nobody_registered_are_refused(place: Place) -> None:
    assert _add_claims(place, "Mai vista")["status"] == "blocked"
    assert place.episodes() == []


class _Specialist(GenericFakeChatModel):
    """Lavora senza chiamare nessuno strumento: il caso in cui il testo si perdeva."""

    def bind_tools(self, tools, **kwargs):
        return self


class _Router:
    def __init__(self, decision: dict) -> None:
        self.decision = decision

    def with_structured_output(self, model, **kwargs):
        return RunnableLambda(lambda _: model.model_validate(self.decision))


def test_pasting_the_interviews_is_enough(place: Place) -> None:
    messages: list = []
    for name, text in INTERVIEWS.items():
        decision = {
            "route": "direct", "confidence": 0.9, "reason": "prova",
            "evidence_in_message": [{
                "kind": "interview", "title": f"Intervista {name}", "speakers": [name],
                "starts_with": " ".join(text.split()[:7]), "ends_with": " ".join(text.split()[-5:]),
            }],
        }
        model = _Specialist(messages=iter([AIMessage(content="Letta.")] * 12))
        app = build_process_subgraph(
            tools=[], llm=model, llm_with_tools=model,
            build_context_messages=lambda state: list(state["messages"]),
            router_llm=_Router(decision),
        )
        messages.append(HumanMessage(content=f"Ecco la prossima.\n\n{text}"))

        result = app.invoke({
            "messages": messages, "project_id": place.project, "process_id": place.process,
            "chat_mode": "agent",
        })

        messages = result["messages"]
        assert result["message_evidence"][0]["status"] == "registered"
        assert name in str([source["participants"] for source in result["evidence_ledger"]["sources"]])

    assert place.sources() == sorted(f"Intervista {name}" for name in INTERVIEWS)
    assert len(place.episodes()) == len(INTERVIEWS)
