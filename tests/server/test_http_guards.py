"""Le protezioni HTTP di ogni risposta: corpo massimo e intestazioni di sicurezza."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator

import pytest
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.testclient import TestClient

from backend.api.errors import setup_api_error_handlers
from backend.api.http_guards import (
    BodySizeLimitMiddleware,
    LongAnswerMiddleware,
    SecurityHeadersMiddleware,
    content_security_policy,
    origin_of,
    security_headers,
    websocket_origin_of,
)

LIMIT = 1_000


@pytest.fixture()
def guarded() -> TestClient:
    app = FastAPI()
    setup_api_error_handlers(app)

    @app.post("/upload")
    async def upload(file: UploadFile = File(...)) -> dict[str, int]:
        return {"bytes": len(await file.read())}

    @app.post("/raw")
    async def raw(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}

    @app.get("/shared")
    async def shared() -> dict[str, str]:
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": "yes"}, headers={"Referrer-Policy": "no-referrer"})

    # Lo stesso ordine di `backend.app`: il limite dentro le intestazioni.
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=LIMIT, message="Troppo grande.")
    app.add_middleware(SecurityHeadersMiddleware, headers=security_headers(enforce_https=True))
    return TestClient(app)


def _chunks(total: int, size: int = 250) -> Iterator[bytes]:
    for _ in range(total // size):
        yield b"x" * size


def test_a_body_within_the_limit_reaches_the_route(guarded: TestClient):
    response = guarded.post("/upload", files={"file": ("a.txt", b"x" * 100)})

    assert response.status_code == 200
    assert response.json() == {"bytes": 100}


def test_a_declared_oversized_body_is_refused_before_it_is_read(guarded: TestClient):
    response = guarded.post("/upload", files={"file": ("a.txt", b"x" * (LIMIT * 5))})

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert response.json()["error"]["message"] == "Troppo grande."
    assert response.headers["x-frame-options"] == "DENY"


def test_an_undeclared_oversized_body_is_cut_while_it_arrives(guarded: TestClient):
    response = guarded.post("/raw", content=_chunks(LIMIT * 4))

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_an_undeclared_oversized_upload_is_a_413_not_a_parse_error(guarded: TestClient):
    # FastAPI trasforma gli errori letti dal corpo di un form in un 400: il
    # limite deve restare riconoscibile.
    response = guarded.post(
        "/upload",
        content=_chunks(LIMIT * 4),
        headers={"content-type": "multipart/form-data; boundary=zz"},
    )

    assert response.status_code == 413


def test_every_response_carries_the_security_headers(guarded: TestClient):
    response = guarded.post("/upload", files={"file": ("a.txt", b"x")})

    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["strict-transport-security"].startswith("max-age=")


def test_a_header_chosen_by_the_route_is_kept(guarded: TestClient):
    response = guarded.get("/shared")

    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers.get_list("referrer-policy") == ["no-referrer"]


def test_hsts_only_where_the_app_is_behind_https():
    assert "Strict-Transport-Security" not in security_headers(enforce_https=False)
    assert "Strict-Transport-Security" in security_headers(enforce_https=True)


def test_the_policy_never_allows_inline_or_evaluated_scripts():
    policy = content_security_policy()
    scripts = next(part for part in policy.split("; ") if part.startswith("script-src"))

    assert "'unsafe-inline'" not in scripts
    assert "'unsafe-eval'" not in scripts
    assert "object-src 'none'" in policy


def test_the_login_provider_is_the_only_extra_connect_origin():
    policy = content_security_policy(["https://abc.supabase.co"])

    assert "connect-src 'self' https://abc.supabase.co" in policy


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        ("https://abc.supabase.co", "https://abc.supabase.co"),
        ("https://abc.supabase.co/auth/v1", "https://abc.supabase.co"),
        ("http://127.0.0.1:54321/", "http://127.0.0.1:54321"),
        ("", None),
        ("javascript:alert(1)", None),
        # Utente e password dell'URL non finiscono in un'intestazione.
        ("https://user:secret@abc.supabase.co", "https://abc.supabase.co"),
    ],
)
def test_origin_of(url: str, origin: str | None):
    assert origin_of(url) == origin


def test_the_websocket_of_a_frontend_origin():
    assert websocket_origin_of("https://app.example.it") == "wss://app.example.it"
    assert websocket_origin_of("http://127.0.0.1:3030") == "ws://127.0.0.1:3030"
    assert websocket_origin_of("*") is None


def test_the_real_app_sends_the_security_headers():
    from backend.app import app

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["x-frame-options"] == "DENY"
    # La CSP e' delle pagine della PWA, non delle risposte JSON.
    assert "content-security-policy" not in response.headers


def test_the_pages_of_the_app_carry_the_csp():
    from backend.app import PAGE_HEADERS, SHARE_PAGE_HEADERS

    for headers in (PAGE_HEADERS, SHARE_PAGE_HEADERS):
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert SHARE_PAGE_HEADERS["Referrer-Policy"] == "no-referrer"


def test_the_real_app_refuses_an_oversized_body():
    from backend.app import app, max_request_body_bytes

    with TestClient(app) as client:
        response = client.post(
            "/v1/workspace/sources",
            content=b"",
            headers={"content-length": str(max_request_body_bytes() + 1)},
        )

    assert response.status_code == 413
    assert response.json()["error"]["message"] == "Il file supera il limite di 25 MB."
    assert response.headers["x-frame-options"] == "DENY"


def test_a_queue_that_fails_does_not_show_its_error_text(monkeypatch):
    from backend.api.routes import observability
    from backend.settings import settings
    from backend.memory import projection_queues

    def broken() -> dict[str, int]:
        raise RuntimeError("password authentication failed for user delir_worker@db-host")

    monkeypatch.setattr(settings, "canonical_database_url", "postgresql://set")
    for name in ("my_ingest_stats", "my_graph_stats", "my_mem0_stats"):
        monkeypatch.setattr(projection_queues, name, broken)

    out = observability.get_queue_health()

    assert out["kg_ingest_queue"] == {"error": "Coda non raggiungibile."}
    assert "delir_worker" not in str(out)


@pytest.fixture()
def slow() -> TestClient:
    app = FastAPI()
    setup_api_error_handlers(app)

    @app.get("/logs/{outcome}")
    def answer(outcome: str, wait: float = 0) -> dict[str, str]:
        time.sleep(wait)
        if outcome == "refused":
            raise HTTPException(status_code=422, detail="Il file ha troppi eventi.")
        if outcome == "broken":
            raise RuntimeError("dettaglio interno")
        return {"outcome": outcome}

    @app.post("/logs/file")
    async def upload(file: UploadFile = File(...)) -> dict[str, int]:
        return {"bytes": len(await file.read())}

    app.add_middleware(LongAnswerMiddleware, paths=re.compile("/logs/.*"), after=0.05, every=0.02)
    app.add_middleware(SecurityHeadersMiddleware, headers=security_headers(enforce_https=True))
    return TestClient(app, raise_server_exceptions=False)


def test_a_quick_answer_is_untouched(slow: TestClient) -> None:
    assert slow.get("/logs/done").text == '{"outcome":"done"}'
    refused = slow.get("/logs/refused")
    assert refused.status_code == 422 and "late_status" not in refused.json()
    assert slow.post("/logs/file", files={"file": b"x" * 500}).json() == {"bytes": 500}


def test_a_long_answer_shows_signs_of_life_and_is_still_json(slow: TestClient) -> None:
    done = slow.get("/logs/done?wait=0.3")
    assert done.status_code == 200 and done.text.startswith("   ")
    assert done.json() == {"outcome": "done"}
    assert done.headers["x-content-type-options"] == "nosniff"


def test_a_late_error_keeps_its_status_and_its_message(slow: TestClient) -> None:
    late = slow.get("/logs/refused?wait=0.2").json()
    assert (late["late_status"], late["ok"], late["error"]["message"]) == (422, False, "Il file ha troppi eventi.")
    broken = slow.get("/logs/broken?wait=0.2")
    assert broken.json()["late_status"] == 500 and "dettaglio interno" not in broken.text
