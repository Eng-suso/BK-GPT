"""Le sessioni di accesso delle persone: finiscono quando una persona esce.

Supabase dice che un token e' autentico, ma un token emesso resta valido fino alla
sua scadenza (un'ora) anche dopo l'uscita, e chi avesse copiato una sessione la
rinnoverebbe all'infinito. Qui DeliR tiene la sua parte: la prima volta che vede
una sessione ne scrive l'inizio, e da allora la rifiuta se la persona e' uscita o
se dura da piu' di `session_max_hours`.

L'esito si ricorda per `_RECHECK_SECONDS`: con piu' processi (o una riga cambiata
a mano) un'uscita vale ovunque entro quel tempo. In questo processo vale subito.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from backend.security import acting_as
from backend.settings import settings
from backend.workspace_storage import WorkspaceLoginSession, workspace_connection

_RECHECK_SECONDS = 30.0
_MAX_REMEMBERED = 10_000
#: La riga che segna "uscita da tutti i dispositivi": un token emesso prima non vale piu',
#: anche se DeliR non aveva ancora visto la sua sessione. Nessuna sessione si chiama cosi'.
_EVERYWHERE = "*"

_seen: dict[tuple[str, str], float] = {}
#: Quante uscite ha visto questo processo: una lettura fatta a cavallo di una non si ricorda.
_closures = 0
_lock = threading.Lock()


class SessionEnded(Exception):
    """La persona e' uscita, o la sessione dura da troppo."""


def _now() -> datetime:
    return datetime.now(UTC)


def require_open_session(tenant_id: str, session_id: str | None, issued_at: int) -> None:
    """La sessione del token e' ancora aperta?

    Raises:
        SessionEnded: se e' chiusa, scaduta, o se il token non dice quale sia.
    """
    if not session_id or session_id == _EVERYWHERE:
        raise SessionEnded
    key = (tenant_id, session_id)
    clock = time.monotonic()
    with _lock:
        checked = _seen.get(key)
        closures = _closures
    if checked is not None and clock - checked < _RECHECK_SECONDS:
        return
    _check(tenant_id, session_id, issued_at)
    with _lock:
        if closures != _closures:
            return
        if len(_seen) >= _MAX_REMEMBERED:
            _seen.clear()
        _seen[key] = clock


def _check(tenant_id: str, session_id: str, issued_at: int) -> None:
    now = _now()
    with acting_as(tenant_id), workspace_connection() as session:
        session.execute(
            insert(WorkspaceLoginSession)
            .values(tenant_id=tenant_id, session_id=session_id, started_at=now.isoformat())
            .on_conflict_do_nothing()
        )
        rows = {
            row.session_id: row
            for row in session.execute(
                select(WorkspaceLoginSession)
                .where(WorkspaceLoginSession.tenant_id == tenant_id)
                .where(WorkspaceLoginSession.session_id.in_([session_id, _EVERYWHERE]))
            ).scalars()
        }
        current, everywhere = rows[session_id], rows.get(_EVERYWHERE)
        started = datetime.fromisoformat(current.started_at)
        # Il token porta i secondi interi: chi rientra nello stesso secondo entra.
        if (
            current.closed_at is not None
            or now - started >= timedelta(hours=settings.session_max_hours)
            or (
                everywhere is not None
                and everywhere.closed_at is not None
                and issued_at < int(datetime.fromisoformat(everywhere.closed_at).timestamp())
            )
        ):
            raise SessionEnded


def close_session(tenant_id: str, session_id: str, *, everywhere: bool = False) -> None:
    """La persona esce, da qui o da tutti i dispositivi."""
    global _closures
    now = _now().isoformat()
    with acting_as(tenant_id), workspace_connection() as session:
        closing = (
            update(WorkspaceLoginSession)
            .where(WorkspaceLoginSession.tenant_id == tenant_id)
            .where(WorkspaceLoginSession.closed_at.is_(None))
            .values(closed_at=now)
        )
        if everywhere:
            session.execute(
                insert(WorkspaceLoginSession)
                .values(tenant_id=tenant_id, session_id=_EVERYWHERE, started_at=now, closed_at=now)
                .on_conflict_do_update(
                    index_elements=["tenant_id", "session_id"], set_={"closed_at": now}
                )
            )
        else:
            closing = closing.where(WorkspaceLoginSession.session_id == session_id)
        session.execute(closing)
    with _lock:
        _closures += 1
        for key in [k for k in _seen if k[0] == tenant_id and (everywhere or k[1] == session_id)]:
            del _seen[key]


def forget_checks() -> None:
    """Per i test: la prossima richiesta rilegge il database."""
    with _lock:
        _seen.clear()
