"""Il selettore "Ragionamento" arriva al modello, invece di fermarsi nella UI.

Il controllo esisteva nella chat da mesi: cambiava uno stato locale che nessuno
inviava, e il grafo costruiva comunque l'LLM con `reasoning_effort="none"`.
Chiedere "Profondo" e ricevere la stessa risposta rapida e' peggio di non avere
il controllo, perche' il consulente crede di aver cambiato qualcosa.

Qui si verifica la catena: la richiesta porta il livello, il runtime lo passa al
grafo, e il grafo lo traduce nel valore del fornitore. Il riassunto del thread
resta al minimo in ogni caso: e' manutenzione, non la risposta.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.schemas.chat import (
    DEFAULT_REASONING_EFFORT,
    PROVIDER_REASONING_EFFORT,
)
from backend.schemas.chat_api import ChatRequest, SendMessageRequest
from backend.settings import settings


_needs_db = pytest.mark.skipif(
    not settings.workspace_database_url, reason="serve WORKSPACE_DATABASE_URL"
)


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
@pytest.mark.parametrize("schema", [ChatRequest, SendMessageRequest])
def test_the_request_carries_the_level_the_consultant_picked(schema, effort):
    payload = (
        {"messages": [], "thread_id": "contract-test"}
        if schema is ChatRequest
        else {"message": "Analizza le contraddizioni fra le interviste"}
    )

    assert schema(**payload, reasoning_effort=effort).reasoning_effort == effort


@pytest.mark.parametrize("schema", [ChatRequest, SendMessageRequest])
def test_a_request_without_the_field_reasons_at_the_product_default(schema):
    payload = (
        {"messages": [], "thread_id": "contract-test"}
        if schema is ChatRequest
        else {"message": "Ciao"}
    )

    # Il default e' "medium" dal 2026-12-10 (H1.4): con l'API Responses il
    # ragionamento e i tool funzionano insieme, e "Rapido" resta una scelta.
    assert schema(**payload).reasoning_effort == DEFAULT_REASONING_EFFORT == "medium"
    assert PROVIDER_REASONING_EFFORT["low"] == "none"


def test_an_unknown_level_is_refused_at_the_boundary():
    with pytest.raises(ValidationError):
        SendMessageRequest(message="Test", reasoning_effort="massimo")


def test_the_graph_is_built_once_per_level_and_reused(monkeypatch):
    from backend import agent as agent_module

    built: list[tuple[str, str]] = []

    def _fake_build(model_name=None, reasoning_effort=DEFAULT_REASONING_EFFORT):
        built.append((model_name, reasoning_effort))
        return object()

    monkeypatch.setattr(agent_module, "build_agent", _fake_build)
    monkeypatch.setattr(agent_module, "_AGENT_CACHE", {})

    first = agent_module.get_agent("gpt-6-luna", reasoning_effort="high")
    again = agent_module.get_agent("gpt-6-luna", reasoning_effort="high")
    other = agent_module.get_agent("gpt-6-luna", reasoning_effort="low")

    assert first is again, "lo stesso livello non deve ricompilare il grafo"
    assert other is not first, "livelli diversi sono grafi diversi"
    assert [effort for _model, effort in built] == ["high", "low"]


def test_an_unknown_level_falls_back_instead_of_building_a_broken_graph(monkeypatch):
    from backend import agent as agent_module

    built: list[str] = []

    def _fake_build(model_name=None, reasoning_effort=DEFAULT_REASONING_EFFORT):
        built.append(reasoning_effort)
        return object()

    monkeypatch.setattr(agent_module, "build_agent", _fake_build)
    monkeypatch.setattr(agent_module, "_AGENT_CACHE", {})

    # Il confine Pydantic lo rifiuta, ma `get_agent` e' chiamabile anche da
    # codice interno: un livello inventato non deve arrivare al fornitore.
    agent_module.get_agent("gpt-6-luna", reasoning_effort="massimo")

    assert built == [DEFAULT_REASONING_EFFORT]


def test_the_runtime_hands_the_level_to_the_graph(monkeypatch):
    from backend.services import agent_runtime

    seen: dict[str, object] = {}

    class _Agent:
        def stream(self, *args, **kwargs):
            return iter(())

    def _fake_get_agent(model_name=None, scope_type=None, reasoning_effort=None):
        seen["model"] = model_name
        seen["effort"] = reasoning_effort
        return _Agent()

    monkeypatch.setattr(agent_runtime, "get_agent", _fake_get_agent)
    monkeypatch.setattr(agent_runtime.settings, "delir_fake_llm", False)

    events = agent_runtime.stream_agent_events(
        thread_id="thread-effort",
        model_name="gpt-6-luna",
        messages=[{"role": "user", "content": "Analizza"}],
        reasoning_effort="high",
    )
    # Basta la prima fase: il grafo viene scelto prima di qualunque token.
    next(events)
    events.close()

    assert seen["effort"] == "high"


@_needs_db
def test_the_endpoint_passes_the_level_on_to_the_runtime(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.api.routes import chat as chat_routes

    seen: dict[str, object] = {}

    def _fake_stream_agent_text(**kwargs):
        seen.update(kwargs)
        return "risposta"

    monkeypatch.setattr(chat_routes, "stream_agent_text", _fake_stream_agent_text)

    from backend.app import app

    with TestClient(app) as client:
        created = client.post(
            "/v1/consultant-chat/sessions",
            json={"model_name": "gpt-test", "scope": {"type": "consultant"}},
        ).json()
        response = client.post(
            f"/v1/consultant-chat/sessions/{created['thread_id']}/messages",
            json={"message": "Analizza", "reasoning_effort": "medium"},
        )

    assert response.status_code == 200
    # Senza questo anello il livello si fermava al confine Pydantic: accettato
    # dalla richiesta e mai passato a chi costruisce il grafo.
    assert seen["reasoning_effort"] == "medium"


def test_the_answering_model_thinks_as_asked_and_routers_and_summary_do_not(monkeypatch):
    from backend import agent as agent_module

    built: list[dict] = []

    class _Recorder:
        def __init__(self, **kwargs):
            built.append(kwargs)

        def __getattr__(self, name):  # pragma: no cover - il grafo non gira qui
            raise AssertionError(f"il test non costruisce il grafo: {name}")

    import importlib

    # `backend.llm` esporta la funzione `chat_client`, che oscura il modulo.
    chat_client_module = importlib.import_module("backend.llm.chat_client")

    # Il client si costruisce dal profilo in `backend.llm.chat_client`.
    monkeypatch.setattr(chat_client_module, "DeliRChatOpenAI", _Recorder)
    monkeypatch.setattr(chat_client_module.settings, "openai_api_key", "sk-test")

    try:
        # La costruzione del grafo si ferma appena oltre i due LLM - il finto
        # client non sa fare altro. Cio' che si verifica e' come sono stati
        # creati, non che il grafo compili, quindi il resto non interessa.
        agent_module.build_agent("gpt-6-luna", "high")
    except Exception:  # noqa: BLE001 - oltre i due LLM il finto client si ferma
        pass

    # H1.4: chi risponde, i router degli scope (un client loro) e il riassunto.
    assert len(built) >= 3, "il grafo costruisce chi risponde, i router e il riassunto"

    efforts = {
        tuple(kwargs["tags"])[-1] if kwargs.get("tags") else "": kwargs["reasoning_effort"]
        for kwargs in built
    }
    assert built[0]["reasoning_effort"] == "high", "chi risponde pensa quanto richiesto"
    # Con il ragionamento acceso l'endpoint chat completions rifiuta gli
    # strumenti (400): chi risponde passa all'API Responses, router e riassunto no.
    assert built[0].get("use_responses_api") is True
    assert not built[1].get("use_responses_api") and not built[2].get("use_responses_api")
    # Responses conserva le risposte di default: i dati del cliente non restano
    # presso il fornitore, e il ragionamento torna cifrato fra un passo e l'altro.
    assert built[0].get("store") is False
    assert built[0].get("include") == ["reasoning.encrypted_content"]
    assert built[1]["reasoning_effort"] == "none", "i router non pensano prima della prima parola"
    assert "scope-router" in built[1]["tags"]
    # Il router legge la decisione dallo stream: senza streaming la chiamata con
    # gli strumenti torna vuota e parte il ripiego JSON, due chiamate per turno.
    assert built[1]["streaming"] is True
    assert built[2]["reasoning_effort"] == "none", "il riassunto del thread resta al profilo"
    assert efforts  # i tag distinguono i due client nel tracing


def test_a_compatible_endpoint_answers_without_reasoning_instead_of_failing(monkeypatch):
    # Con OPENAI_BASE_URL (proxy, modello dei test) si resta su chat completions,
    # dove ragionamento e tool insieme tornano 400: meglio una risposta senza
    # ragionamento che un errore a ogni turno con il default "medium".
    import importlib

    from backend.llm import LlmTask

    chat_client_module = importlib.import_module("backend.llm.chat_client")
    built: list[dict] = []
    monkeypatch.setattr(chat_client_module, "DeliRChatOpenAI", lambda **kwargs: built.append(kwargs))
    monkeypatch.setattr(chat_client_module.settings, "openai_api_key", "sk-test")
    monkeypatch.setattr(chat_client_module.settings, "openai_base_url", "http://compatibile.local/v1")

    chat_client_module.chat_client(
        LlmTask.CHAT_TURN, model_name="gpt-6-luna", streaming=True, tag="t", reasoning_effort="medium"
    )

    assert built[0]["reasoning_effort"] == "none"
    assert not built[0].get("use_responses_api")


def test_the_thread_summary_reads_only_the_text_of_a_reasoning_answer():
    from langchain_core.messages import AIMessage

    from backend.agent import message_to_summary_line

    answer = AIMessage(content=[
        {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "gAAAA-segreto"},
        {"type": "text", "text": "La soglia e' 5.000 euro."},
    ])

    line = message_to_summary_line(answer)

    assert "5.000 euro" in line and "gAAAA" not in line and "reasoning" not in line


def test_each_level_gives_the_answer_more_room(monkeypatch):
    """Con un tetto solo "Profondo" finiva i token pensando e la risposta usciva tronca."""
    from backend import agent as agent_module
    from backend.llm import LlmTask
    from backend.schemas.chat import OUTPUT_TOKENS

    assert settings.model_max_tokens < OUTPUT_TOKENS["low"] < OUTPUT_TOKENS["medium"] < OUTPUT_TOKENS["high"]

    seen: dict[object, int | None] = {}

    class _Stop(Exception):
        pass

    def _fake_client(task, **kwargs):
        seen[task] = kwargs.get("max_output_tokens")
        if task is LlmTask.THREAD_SUMMARY:
            raise _Stop
        return object()

    monkeypatch.setattr(agent_module, "chat_client", _fake_client)
    with pytest.raises(_Stop):
        agent_module.build_agent("gpt-6-luna", reasoning_effort="high")

    assert seen[LlmTask.CHAT_TURN] == OUTPUT_TOKENS["high"]
    # Instradamento e riassunto restano al tetto del loro profilo.
    assert seen[LlmTask.CONTEXT_ROUTING] is None
    assert seen[LlmTask.THREAD_SUMMARY] is None
