"""Il request path con DELIR_AUTH_PROVIDER=supabase, senza rete e senza Supabase.

Il verifier vero (`SupabaseTokenVerifier`) gira con un JWKS servito da una
funzione: si prova la catena intera, dall'header HTTP all'`AuthPrincipal`.
"""

from __future__ import annotations

import json
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm

pytestmark = pytest.mark.smoke

SUPABASE_URL = "https://progetto.supabase.co"
SUBJECT = str(uuid.uuid4())
TENANT = "pilot"


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def signing_key():
    private = ec.generate_private_key(ec.SECP256R1())
    public = json.loads(ECAlgorithm.to_jwk(private.public_key()))
    public.update({"kid": "kid-1", "alg": "ES256"})
    return private, public


@pytest.fixture()
def jwks_state(signing_key):
    return {"down": False, "keys": [signing_key[1]]}


@pytest.fixture()
def supabase_api(monkeypatch, jwks_state):
    """Autenticazione Supabase accesa, verifier vero con JWKS finto."""
    from backend.auth import supabase_jwt
    from backend.security import set_current_tenant_id
    from backend.settings import settings

    monkeypatch.setattr(settings, "delir_auth_enabled", True)
    monkeypatch.setattr(settings, "delir_auth_provider", "supabase")
    monkeypatch.setattr(settings, "supabase_url", SUPABASE_URL)
    monkeypatch.setattr(settings, "delir_api_token", "token-condiviso-che-non-deve-bastare-000")
    monkeypatch.setattr(settings, "delir_admin_token", "chiave-admin-distinta-0000000000000000")
    monkeypatch.setattr(settings, "delir_allowed_tenant_ids", TENANT)
    monkeypatch.setattr(settings, "delir_default_tenant_id", TENANT)
    monkeypatch.setattr(settings, "delir_egress_allowed_hosts", "progetto.supabase.co")

    def fetch(_url: str) -> dict:
        if jwks_state["down"]:
            raise OSError("supabase giu'")
        return {"keys": jwks_state["keys"]}

    cache = supabase_jwt.JwksCache("jwks", ttl_seconds=600, max_stale_seconds=0, fetch=fetch)
    verifier = supabase_jwt.SupabaseTokenVerifier(
        SUPABASE_URL, audience="authenticated", jwks=cache
    )
    monkeypatch.setattr(supabase_jwt, "get_verifier", lambda: verifier)
    set_current_tenant_id(TENANT)
    yield
    set_current_tenant_id("local")


def _token(private, **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": f"{SUPABASE_URL}/auth/v1",
        "aud": "authenticated",
        "sub": SUBJECT,
        "role": "authenticated",
        "is_anonymous": False,
        "session_id": "sessione-1",
        "iat": now,
        "exp": now + 1800,
        **overrides,
    }
    return jwt.encode(claims, private, algorithm="ES256", headers={"kid": "kid-1"})


def _headers(token: str, **extra: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-DeliR-Tenant-ID": TENANT, **extra}


def test_a_supabase_session_is_a_person(client, supabase_api, signing_key):
    response = client.get("/v1/auth/me", headers=_headers(_token(signing_key[0])))

    assert response.status_code == 200
    body = response.json()
    assert body["caller_id"] == SUBJECT
    assert body["auth_mode"] == "supabase"
    assert body["has_user_identity"] is True
    # Padrona del proprio account: puo' cancellare le sue cose.
    assert body["is_admin"] is True


def test_the_user_header_cannot_change_who_you_are(client, supabase_api, signing_key):
    response = client.get(
        "/v1/auth/me",
        headers=_headers(_token(signing_key[0]), **{"X-DeliR-User-Id": "qualcun-altro"}),
    )

    assert response.json()["caller_id"] == SUBJECT


def test_the_shared_token_no_longer_opens_the_door(client, supabase_api):
    from backend.settings import settings

    response = client.get("/v1/auth/me", headers=_headers(settings.delir_api_token))

    assert response.status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"exp": int(time.time()) - 600},
        {"iss": "https://altro.supabase.co/auth/v1"},
        {"role": "anon"},
        {"is_anonymous": True},
    ],
)
def test_an_invalid_session_is_refused(client, supabase_api, signing_key, overrides):
    response = client.get("/v1/auth/me", headers=_headers(_token(signing_key[0], **overrides)))

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_without_a_token_nothing_is_served(client, supabase_api):
    assert client.get("/v1/auth/me", headers={"X-DeliR-Tenant-ID": TENANT}).status_code == 401


@pytest.mark.parametrize("asked", ["altro", f"acct-{uuid.uuid4()}", "pilot"])
def test_the_tenant_header_cannot_move_a_person_out_of_their_account(
    client, supabase_api, signing_key, asked
):
    """Lo spazio di lavoro e' l'account della persona: l'header non lo sposta."""
    response = client.get(
        "/v1/auth/me",
        headers={**_headers(_token(signing_key[0])), "X-DeliR-Tenant-ID": asked},
    )

    assert response.status_code == 200
    assert response.json()["tenant_id"] == f"acct-{SUBJECT}"


def test_two_people_get_two_accounts(client, supabase_api, signing_key):
    other = str(uuid.uuid4())
    mine = client.get("/v1/auth/me", headers=_headers(_token(signing_key[0])))
    theirs = client.get("/v1/auth/me", headers=_headers(_token(signing_key[0], sub=other)))

    assert mine.json()["tenant_id"] == f"acct-{SUBJECT}"
    assert theirs.json()["tenant_id"] == f"acct-{other}"


def test_a_subject_that_is_not_a_uuid_is_refused(client, supabase_api, signing_key):
    """Il `sub` di Supabase e' un UUID; il verifier lo controlla gia', qui si ricontrolla."""
    from backend.auth.supabase_jwt import VerifiedIdentity
    from backend.security import _account_principal
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as refused:
        _account_principal(VerifiedIdentity("non-un-uuid", "sessione-1", None, int(time.time())))

    assert refused.value.status_code == 401


def test_when_supabase_cannot_be_verified_the_answer_is_503_not_open(
    client, supabase_api, jwks_state, signing_key
):
    jwks_state["down"] = True

    response = client.get("/v1/auth/me", headers=_headers(_token(signing_key[0])))

    assert response.status_code == 503


def test_a_person_governs_their_own_account(client, supabase_api, signing_key):
    """Lo spazio e' solo suo: cancellare le proprie chat non chiede la chiave admin."""
    response = client.delete(
        "/v1/consultant-chat/sessions", headers=_headers(_token(signing_key[0]))
    )

    assert response.status_code == 200


def test_spending_limits_still_need_the_platform_admin_key(client, supabase_api, signing_key):
    """Il proprio limite di spesa non lo decide la persona: serve DELIR_ADMIN_TOKEN."""
    from backend.settings import settings

    token = _token(signing_key[0])
    path = f"/v1/usage/plans/{SUBJECT}"
    blocked = client.put(path, headers=_headers(token), json={"week_budget_usd": 1000})
    allowed = client.get(
        path, headers=_headers(token, **{"X-DeliR-Admin-Token": settings.delir_admin_token})
    )

    assert blocked.status_code == 403
    assert allowed.status_code == 200
    assert allowed.json()["user_id"] == SUBJECT


def test_a_plan_is_addressed_by_the_account_id(client, supabase_api, signing_key):
    from backend.settings import settings

    response = client.get(
        "/v1/usage/plans/non-un-uuid",
        headers=_headers(
            _token(signing_key[0]), **{"X-DeliR-Admin-Token": settings.delir_admin_token}
        ),
    )

    assert response.status_code == 422


def test_a_websocket_authenticates_with_the_same_session(supabase_api, signing_key):
    import asyncio

    from backend.security import authenticate_websocket

    class FakeSocket:
        def __init__(self, message: str) -> None:
            self.message = message
            self.closed_with: int | None = None

        async def accept(self) -> None:
            return None

        async def receive_text(self) -> str:
            return self.message

        async def close(self, code: int) -> None:
            self.closed_with = code

    def run(token: str) -> tuple:
        socket = FakeSocket(json.dumps({"type": "auth", "tenant_id": TENANT, "api_token": token}))
        principal = asyncio.run(authenticate_websocket(socket))
        return principal, socket.closed_with

    principal, closed = run(_token(signing_key[0]))
    assert principal is not None and principal.user_id == SUBJECT and closed is None

    principal, closed = run(_token(signing_key[0], role="anon"))
    assert principal is None and closed == 1008


def test_the_browser_learns_how_to_log_in_without_credentials(client, supabase_api, monkeypatch):
    from backend.settings import settings

    monkeypatch.setattr(settings, "supabase_publishable_key", "sb_publishable_chiave-del-browser")

    response = client.get("/v1/auth/config")

    assert response.status_code == 200
    assert response.json() == {
        "provider": "supabase",
        "supabase_url": SUPABASE_URL,
        "supabase_publishable_key": "sb_publishable_chiave-del-browser",
    }
    # Niente che il browser non debba vedere.
    assert settings.delir_admin_token not in response.text
    assert settings.delir_api_token not in response.text


@pytest.mark.parametrize(
    ("enabled", "provider", "expected"),
    [(False, "supabase", "local"), (True, "token", "token")],
)
def test_without_supabase_the_config_says_nothing_more(client, monkeypatch, enabled, provider, expected):
    from backend.settings import settings

    monkeypatch.setattr(settings, "delir_auth_enabled", enabled)
    monkeypatch.setattr(settings, "delir_auth_provider", provider)
    monkeypatch.setattr(settings, "supabase_url", SUPABASE_URL)
    monkeypatch.setattr(settings, "supabase_publishable_key", "sb_publishable_x")

    body = client.get("/v1/auth/config").json()

    assert body == {"provider": expected, "supabase_url": "", "supabase_publishable_key": ""}


def test_a_refusal_reaches_the_browser_with_cors_not_as_a_network_error(client, supabase_api, monkeypatch):
    """Senza intestazioni CORS il browser non legge il rifiuto e mostra "backend irraggiungibile".

    Con gli account personali il tenant sbagliato non conta piu': si rifiuta la
    richiesta senza token (401), e il rifiuto deve arrivare leggibile.
    """
    from backend.app import app

    origin = "http://127.0.0.1:3030"
    cors = next(m for m in app.user_middleware if m.cls.__name__ == "CORSMiddleware")
    assert origin in cors.kwargs["allow_origins"] or cors.kwargs["allow_origins"] == ["*"]

    response = client.get(
        "/v1/auth/me", headers={"X-DeliR-Tenant-ID": "altro", "Origin": origin}
    )

    assert response.status_code == 401
    assert response.headers.get("access-control-allow-origin") in {origin, "*"}


def test_how_to_log_in_is_readable_even_with_a_wrong_tenant_in_the_session(client, supabase_api):
    response = client.get("/v1/auth/config", headers={"X-DeliR-Tenant-ID": "altro"})

    assert response.status_code == 200
    assert response.json()["provider"] == "supabase"


@pytest.mark.parametrize("raw", ["Supabase", " supabase ", "SUPABASE"])
def test_the_provider_is_read_in_one_form_everywhere(monkeypatch, raw):
    """Avvio, /v1/auth/config, verifica delle richieste ed egress leggono lo stesso valore."""
    from backend.settings import Settings

    monkeypatch.setenv("DELIR_AUTH_PROVIDER", raw)

    assert Settings(_env_file=None).delir_auth_provider == "supabase"


def test_the_account_is_named_by_the_persons_email(client, supabase_api, signing_key):
    """Il menu chiama l'account con l'email: `acct-<id>` non dice niente al consulente."""
    response = client.get(
        "/v1/auth/me", headers=_headers(_token(signing_key[0], email="anna@studio.it"))
    )

    assert response.json()["email"] == "anna@studio.it"


@pytest.mark.parametrize(
    ("rules", "email", "allowed"),
    [
        ("anna@studio.it", "anna@studio.it", True),
        ("anna@studio.it", "ANNA@Studio.it", True),
        ("@studio.it", "bruno@studio.it", True),
        ("anna@studio.it,@partner.it", "carla@partner.it", True),
        ("anna@studio.it", "bruno@studio.it", False),
        ("@studio.it", "anna@studio.it.evil.com", False),
        ("anna@studio.it", None, False),
    ],
)
def test_only_the_admitted_people_get_in(
    client, supabase_api, signing_key, monkeypatch, rules, email, allowed
):
    """Il cancello del backend: un token Supabase valido non basta, serve essere in lista."""
    monkeypatch.setattr(settings_module(), "delir_allowed_emails", rules)
    claims = {"email": email} if email else {}
    response = client.get("/v1/auth/me", headers=_headers(_token(signing_key[0], **claims)))

    assert response.status_code == (200 if allowed else 403)


def test_outside_dev_an_empty_list_lets_nobody_in(monkeypatch):
    from backend.security import email_is_allowed

    monkeypatch.setattr(settings_module(), "delir_allowed_emails", "")
    monkeypatch.setattr(settings_module(), "delir_environment", "prod")

    assert email_is_allowed("anna@studio.it") is False


def test_a_person_in_their_account_is_told_they_can_delete(client, supabase_api, signing_key):
    """Settings deve dire il vero: nel proprio account si cancellano le proprie cose."""
    response = client.get("/v1/auth/me", headers=_headers(_token(signing_key[0])))

    assert response.json()["is_admin"] is True


def test_a_plan_id_is_normalised_like_the_token_writes_it(client, supabase_api, signing_key):
    from backend.settings import settings

    admin = {"X-DeliR-Admin-Token": settings.delir_admin_token}
    response = client.put(
        f"/v1/usage/plans/{SUBJECT.upper()}",
        headers=_headers(_token(signing_key[0]), **admin),
        json={"week_budget_usd": "33"},
    )

    assert response.status_code == 200
    assert response.json()["user_id"] == SUBJECT


def settings_module():
    from backend.settings import settings

    return settings
