"""Una sessione finisce quando la persona esce, non quando scade il token (SEC-27)."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from backend.auth import sessions
from backend.auth.supabase_jwt import VerifiedIdentity
from backend.security import acting_as
from backend.settings import settings
from backend.workspace_storage import WorkspaceLoginSession, workspace_connection
from tests.server.test_supabase_auth import (  # noqa: F401 - fixture dell'accesso
    _headers,
    _token,
    client,
    jwks_state,
    signing_key,
    supabase_api,
)


@pytest.fixture()
def person(client, supabase_api, signing_key):  # noqa: F811
    """Le richieste di una persona nuova: `person(sessione)` risponde lo stato di `/auth/me`."""
    sessions.forget_checks()
    subject = str(uuid.uuid4())

    class Person:
        tenant = f"acct-{subject}"

        def headers(self, session: str, **claims) -> dict[str, str]:
            return _headers(_token(signing_key[0], sub=subject, session_id=session, **claims))

        def status(self, session: str, **claims) -> int:
            return client.get("/v1/auth/me", headers=self.headers(session, **claims)).status_code

        def leave(self, session: str, everywhere: bool = False) -> int:
            return client.post(
                "/v1/auth/sign-out", headers=self.headers(session), json={"everywhere": everywhere}
            ).status_code

    return Person()


def test_after_leaving_the_token_opens_nothing(person, client, signing_key):  # noqa: F811
    assert person.status("portatile") == 200
    assert person.status("telefono") == 200
    assert person.leave("portatile") == 204
    assert person.status("portatile") == 401
    # Nemmeno un token rinnovato della stessa sessione, e nemmeno rileggendo il database.
    sessions.forget_checks()
    assert person.status("portatile", iat=int(time.time()) + 30) == 401
    assert person.status("telefono") == 200


def test_leaving_everywhere_closes_every_device(person):
    assert person.status("portatile") == 200
    assert person.status("telefono") == 200
    assert person.leave("portatile", everywhere=True) == 204
    assert (person.status("portatile"), person.status("telefono")) == (401, 401)
    # Un token emesso prima, di una sessione che DeliR non aveva mai visto.
    assert person.status("tablet", iat=int(time.time()) - 60) == 401
    # Chi rientra entra.
    assert person.status("nuova") == 200


def test_a_request_that_was_reading_does_not_reopen_the_session(person, monkeypatch):
    """L'uscita arriva mentre un'altra richiesta ha gia' letto "aperta"."""
    assert person.status("portatile") == 200
    sessions.forget_checks()
    read = sessions._check

    def read_then_leave(*args):
        read(*args)
        sessions.close_session(person.tenant, "portatile")

    monkeypatch.setattr(sessions, "_check", read_then_leave)
    assert person.status("portatile") == 200
    monkeypatch.setattr(sessions, "_check", read)
    assert person.status("portatile") == 401


def test_one_person_cannot_close_the_session_of_another(person, client, signing_key):  # noqa: F811
    assert person.status("condivisa") == 200
    stranger = _headers(_token(signing_key[0], sub=str(uuid.uuid4()), session_id="condivisa"))
    for everywhere in (False, True):
        client.post("/v1/auth/sign-out", headers=stranger, json={"everywhere": everywhere})
    sessions.forget_checks()
    assert person.status("condivisa") == 200


def test_a_session_does_not_last_forever(person):
    assert person.status("lunga") == 200
    old = datetime.now(UTC) - timedelta(hours=settings.session_max_hours, minutes=1)
    with acting_as(person.tenant), workspace_connection() as session:
        session.get(WorkspaceLoginSession, (person.tenant, "lunga")).started_at = old.isoformat()
    sessions.forget_checks()
    assert person.status("lunga") == 401


@pytest.mark.parametrize("session_id", [None, "", "*"])
def test_a_token_without_a_session_is_refused(session_id):
    from fastapi import HTTPException

    from backend.security import _account_principal

    with pytest.raises(HTTPException) as refused:
        _account_principal(VerifiedIdentity(str(uuid.uuid4()), session_id, None, int(time.time())))
    assert refused.value.status_code == 401


def test_the_websocket_and_the_large_body_check_know_it_too(person):
    from fastapi import HTTPException

    from backend.security import _websocket_principal, verify_bearer

    header = person.headers("voce")["Authorization"]
    verify_bearer(header)
    assert person.leave("voce") == 204
    for attempt in (lambda: verify_bearer(header), lambda: _websocket_principal("x", header.split()[1])):
        with pytest.raises(HTTPException) as refused:
            attempt()
        assert refused.value.status_code == 401


def test_a_shared_token_has_no_session_to_close(client):  # noqa: F811
    assert client.post("/v1/auth/sign-out", json={}).status_code == 204
