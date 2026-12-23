"""Un account, o un indirizzo, non puo' fermare il servizio agli altri (SEC-26)."""

from __future__ import annotations

import asyncio
import re
import threading
import time
import uuid
from collections.abc import Iterator

import httpx
import pytest
from fastapi import Depends, FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend import rate_limits
from backend.api.route_limits import limited
from backend.app import app
from backend.rate_limits import RateLimit, Slots, client_address
from backend.security import AuthPrincipal, require_principal
from backend.settings import settings

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture()
def on(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """I limiti accesi, i contatori vuoti prima e dopo."""
    monkeypatch.setattr(settings, "delir_rate_limits_enabled", True)
    for limit in rate_limits.ALL_LIMITS:
        limit.reset()
    yield
    for limit in rate_limits.ALL_LIMITS:
        limit.reset()


@pytest.fixture()
def authenticated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "delir_auth_enabled", True)
    monkeypatch.setattr(settings, "delir_auth_provider", "token")
    monkeypatch.setattr(settings, "delir_api_token", TOKEN)


# --- il secchiello ------------------------------------------------------------


def test_a_burst_passes_then_the_pace_holds(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(rate_limits.time, "monotonic", lambda: clock[0])
    limit = RateLimit("prova", limit=3, per_seconds=30)

    assert [limit.take("a") for _ in range(3)] == [0, 0, 0]
    assert limit.take("a") == pytest.approx(10)
    # Insistere non allunga l'attesa, e un altro non ne risente.
    assert limit.take("a") == pytest.approx(10)
    assert limit.take("b") == 0
    clock[0] += 10
    assert limit.take("a") == 0
    assert limit.take("a") > 0


def test_many_addresses_do_not_fill_the_memory(monkeypatch):
    monkeypatch.setattr(rate_limits, "_MAX_KEYS", 100)
    limit = RateLimit("prova", limit=1, per_seconds=60)
    for number in range(1_000):
        limit.take(str(number))
    assert len(limit._buckets) <= 100
    # Chi ha appena finito il suo gettone non lo ritrova perche' gli altri sono tanti.
    assert limit.take("999") > 0


# --- chi si conta ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("header", "sent", "expected"),
    [
        ("", {"cf-connecting-ip": "203.0.113.9"}, "10.0.0.1"),
        ("CF-Connecting-IP", {"cf-connecting-ip": "203.0.113.9", "x-forwarded-for": "1.1.1.1"}, "203.0.113.9"),
        # Il client si scrive il primo elemento, il proxy aggiunge l'ultimo.
        ("X-Forwarded-For", {"x-forwarded-for": "1.1.1.1, 203.0.113.9"}, "203.0.113.9"),
        ("CF-Connecting-IP", {}, "10.0.0.1"),
        ("CF-Connecting-IP", {"cf-connecting-ip": "2001:db8:1:2:aaaa::1"}, "2001:db8:1:2::"),
        ("CF-Connecting-IP", {"cf-connecting-ip": "::ffff:203.0.113.9"}, "203.0.113.9"),
        ("CF-Connecting-IP", {"cf-connecting-ip": "inventato"}, "sconosciuto"),
    ],
)
def test_the_address_is_the_one_the_proxy_writes(monkeypatch, header, sent, expected):
    monkeypatch.setattr(settings, "delir_client_ip_header", header)
    scope = {"headers": [(k.encode(), v.encode()) for k, v in sent.items()], "client": ("10.0.0.1", 1)}
    assert client_address(scope) == expected


@pytest.mark.parametrize(("environment", "expected"), [("dev", False), ("staging", True), ("prod", True), ("boh", True)])
def test_the_limits_are_on_everywhere_but_in_development(monkeypatch, environment, expected):
    monkeypatch.setattr(settings, "delir_rate_limits_enabled", None)
    monkeypatch.setattr(settings, "delir_environment", environment)
    monkeypatch.setenv("DELIR_ENVIRONMENT", environment)
    assert rate_limits.enabled() is expected


# --- l'app vera -------------------------------------------------------------------


def test_the_client_link_cannot_be_tried_without_end(on):
    client = TestClient(app)
    answers = [
        client.get("/v1/shared/process-dashboard", headers={"X-DeliR-Share-Token": f"codice-{number}"})
        for number in range(rate_limits.SHARED_LINK.limit + 5)
    ]
    assert answers[0].status_code == 404
    last = answers[-1]
    assert last.status_code == 429
    assert int(last.headers["retry-after"]) >= 1
    assert last.json()["error"]["code"] == "rate_limited"
    assert last.json()["error"]["message"].startswith("Troppe richieste in poco tempo. Aspetta")
    # Le stesse intestazioni di sicurezza di ogni risposta.
    assert last.headers["x-content-type-options"] == "nosniff"
    # La pagina e la salute del processo restano raggiungibili.
    assert client.get("/health").status_code == 200


def test_wrong_tokens_are_counted_by_address(on, authenticated, monkeypatch):
    monkeypatch.setattr(rate_limits.ADDRESS, "limit", 5)
    client = TestClient(app)
    codes = [
        client.get("/v1/workspace/clients", headers={"Authorization": f"Bearer {n}"}).status_code for n in range(8)
    ]
    assert codes == [401] * 5 + [429] * 3


def test_live_transcription_connections_are_counted_by_address(on, monkeypatch):
    monkeypatch.setattr(rate_limits.ADDRESS, "limit", 1)
    client = TestClient(app)
    client.get("/v1/auth/config")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/v1/audio/live-transcription"):
            pass


def test_every_authenticated_route_counts_for_the_account(on, monkeypatch):
    monkeypatch.setattr(rate_limits.ACCOUNT, "limit", 3)
    client = TestClient(app)
    codes = [client.get("/v1/workspace/clients").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def _routes():
    def calls(dependant):
        for child in dependant.dependencies:
            yield child.call
            yield from calls(child)

    for route in app.routes:
        if hasattr(route, "dependant"):
            yield route, {getattr(call, "__qualname__", "") for call in calls(route.dependant)}


#: Le sole rotte senza account: si contano per indirizzo, o non fanno niente.
OPEN_ROUTES = {
    "/v1/shared/process-dashboard",
    "/v1/shared/process-dashboard/feedback",
    "/v1/auth/config",
    # Verifica chi chiama nel primo messaggio, poi conta da se'.
    "/v1/audio/live-transcription",
}
#: Una rotta nuova che chiama un modello, legge un file o simula va aggiunta qui.
COSTLY = re.compile(
    r"/chat$|/messages(/stream)?$|/transcriptions$|/upload$|/event-logs$|/bpmn-draft$|/conformance/repair$"
    r"|/conformance-audit$|/simulation-(runs|model-runs|sensitivity|what-if|narrative|claims)$|/v1/memory/"
)


def test_no_api_route_escapes_the_limits():
    seen = 0
    for route, calls in _routes():
        if not route.path.startswith(("/v1/", "/chat")):
            continue
        if route.path not in OPEN_ROUTES:
            assert "require_principal" in calls, f"{route.path} non passa dal limite per account"
        # Chi chiede il permesso di spendere chiama un modello, anche se manca dall'elenco.
        spends = "require_usage_available" in calls
        if "POST" in getattr(route, "methods", ()) and (spends or COSTLY.search(route.path)):
            seen += 1
            assert any("limited" in call for call in calls), f"{route.path} costa e non ha un ritmo suo"
    assert seen >= 18


# --- un corpo grande senza credenziali ------------------------------------------


@pytest.mark.parametrize("path", ["/v1/workspace/projects/x/sources/upload", "/v1/audio/transcriptions"])
@pytest.mark.parametrize(
    "framing",
    [
        {"content-length": "20000000"},
        {"transfer-encoding": "chunked"},
        # Tutte e due: il server legge a pezzi, la lunghezza dichiarata e' una bugia.
        {"content-length": "1", "transfer-encoding": "chunked"},
    ],
)
def test_a_stranger_cannot_make_the_app_read_a_large_body(authenticated, path, framing):
    sent = 0

    async def body():
        nonlocal sent
        for _ in range(20):
            sent += 1
            yield b"x" * 1_000_000

    async def post(headers: dict[str, str]) -> httpx.Response:
        headers = {"content-type": "multipart/form-data; boundary=b", **headers, **framing}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
            return await client.post(path, content=body(), headers=headers)

    for headers in ({}, {"Authorization": "Bearer sbagliato"}, {"Authorization": f"Basic {TOKEN}"}):
        response = asyncio.run(post(headers))
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"
        assert sent == 0
    # Con le credenziali giuste il corpo si legge, e la rotta dice cosa non va.
    assert asyncio.run(post(AUTH)).status_code in {400, 422}
    assert sent > 0


# --- i posti ----------------------------------------------------------------------


@pytest.fixture()
def slow_app(on) -> tuple[FastAPI, Slots, asyncio.Event]:
    api = FastAPI()
    slots = Slots("prova", at_once=2, wait_seconds=0, message="Aspetta che una finisca.")
    release = asyncio.Event()
    guard = Depends(limited(RateLimit("prova", 100, 60), slots))

    @api.post("/turno", dependencies=[guard])
    async def turn() -> StreamingResponse:
        async def words():
            yield b"inizio"
            await release.wait()
            yield b"fine"

        return StreamingResponse(words())

    @api.post("/rotto", dependencies=[guard])
    async def broken() -> None:
        raise RuntimeError("rotto")

    async def principal(x_account: str = "a") -> AuthPrincipal:
        return AuthPrincipal(user_id=x_account, tenant_id=x_account, auth_mode="local")

    api.dependency_overrides[require_principal] = principal
    return api, slots, release


def test_a_streaming_turn_keeps_its_place_until_it_ends(slow_app):
    api, slots, release = slow_app

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://t") as client:
            turns = [asyncio.create_task(client.post("/turno")) for _ in range(2)]
            while slots._busy.get("a") != 2:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.05)  # le risposte sono partite, i turni no: il posto resta preso
            refused = await client.post("/turno")
            assert refused.status_code == 429
            assert refused.json()["detail"] == "Aspetta che una finisca."
            other = asyncio.create_task(client.post("/turno?x_account=b"))
            await asyncio.sleep(0.05)
            release.set()
            assert [(await turn).status_code for turn in (*turns, other)] == [200] * 3
            assert (await client.post("/turno")).status_code == 200

    asyncio.run(scenario())
    assert slots._busy == {}


def test_a_failure_gives_the_place_back(slow_app):
    api, slots, _release = slow_app
    client = TestClient(api, raise_server_exceptions=False)
    assert [client.post("/rotto").status_code for _ in range(5)] == [500] * 5
    assert slots._busy == {}


def test_a_client_that_leaves_gives_the_place_back(slow_app):
    api, slots, _release = slow_app

    async def scenario() -> None:
        body_sent = False

        async def receive():
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.sleep(0.05)
            return {"type": "http.disconnect"}

        async def send(_message):
            return None

        scope = {
            "type": "http", "method": "POST", "path": "/turno", "raw_path": b"/turno", "query_string": b"",
            "headers": [], "client": ("1.1.1.1", 1), "server": ("t", 80), "scheme": "http", "http_version": "1.1",
        }
        await asyncio.wait_for(api(scope, receive, send), timeout=3)

    asyncio.run(scenario())
    assert slots._busy == {}


def test_the_place_stays_taken_while_the_agent_still_works(slow_app):
    """Chi chiude la connessione a meta' turno non ne puo' aprire un altro."""
    api, slots, _release = slow_app
    done = threading.Event()

    @api.post("/agente", dependencies=[Depends(limited(RateLimit("prova", 100, 60), slots))])
    def agent() -> StreamingResponse:
        def words():
            place = rate_limits.current_place.get()
            assert place is not None
            place.hold()
            threading.Thread(target=lambda: (done.wait(5), place.release())).start()
            yield b"inizio"

        return StreamingResponse(words())

    client = TestClient(api)
    assert [client.post("/agente").status_code for _ in range(3)] == [200, 200, 429]
    done.set()
    deadline = time.monotonic() + 3
    while slots._busy and time.monotonic() < deadline:
        time.sleep(0.01)
    assert slots._busy == {}


def test_a_chat_turn_keeps_its_place_after_the_client_left(monkeypatch):
    from backend.services import agent_runtime

    started, answered = threading.Event(), threading.Event()

    class SlowAgent:
        def stream(self, *_args, **_kwargs):
            started.set()
            answered.wait(5)
            return iter(())

    monkeypatch.setattr(agent_runtime, "get_agent", lambda *_a, **_k: SlowAgent())
    monkeypatch.setattr(agent_runtime, "KEEPALIVE_SECONDS", 0)
    monkeypatch.setattr(settings, "delir_fake_llm", False)
    slots = Slots("prova", at_once=4, wait_seconds=0, message="no")
    place = asyncio.run(slots.enter("a"))
    token = rate_limits.current_place.set(place)
    try:
        events = agent_runtime.stream_agent_events(
            thread_id=f"posto-{uuid.uuid4()}", model_name="gpt-6-luna", messages=[{"role": "user", "content": "ciao"}]
        )
        while not started.is_set():
            next(events)
        events.close()
    finally:
        rate_limits.current_place.reset(token)
    place.release()  # la risposta e' finita
    assert slots._busy == {"a": 1}
    answered.set()
    deadline = time.monotonic() + 5
    while slots._busy and time.monotonic() < deadline:
        time.sleep(0.01)
    assert slots._busy == {}


def test_a_file_waits_for_its_turn_instead_of_failing():
    slots = Slots("file", at_once=1, wait_seconds=5, message="no")

    async def scenario() -> None:
        await slots.enter("a")
        waiting = asyncio.create_task(slots.enter("a"))
        await asyncio.sleep(0.05)
        assert not waiting.done()
        slots.leave("a")
        await asyncio.wait_for(waiting, timeout=2)

    asyncio.run(scenario())


# --- lo spazio dei file -------------------------------------------------------------


def test_an_account_cannot_fill_the_disk(monkeypatch):
    api_client = TestClient(app)
    client = api_client.post("/v1/workspace/clients", json={"name": f"Quota {uuid.uuid4().hex[:8]}"}).json()
    url = f"/v1/workspace/clients/{client['id']}/sources/upload"
    form = {"roles": '["context"]', "retention": "persistent"}

    from backend.workspace_database.storage_quota import used_storage_bytes

    # Un contenuto nuovo a ogni giro: lo stesso file conta una volta sola.
    one = uuid.uuid4().hex.encode() * 2 + b"a" * 16
    before = used_storage_bytes()
    monkeypatch.setattr(settings, "account_storage_max_bytes", before + 100)
    first = api_client.post(url, data=form, files={"file": ("a.txt", one, "text/plain")})
    assert first.status_code == 201, first.text
    assert used_storage_bytes() == before + 80
    second = api_client.post(url, data=form, files={"file": ("b.txt", uuid.uuid4().hex.encode() * 2 + b"b" * 16, "text/plain")})
    assert second.status_code == 413
    assert second.json()["error"]["code"] == "storage_full"
    assert "elimina un progetto" in second.json()["error"]["message"]
    # Lo stesso file non occupa altro spazio: ricaricarlo serve a farlo rileggere.
    again = api_client.post(url, data=form, files={"file": ("a.txt", one, "text/plain")})
    assert again.status_code in {200, 201}, again.text
    assert used_storage_bytes() == before + 80
