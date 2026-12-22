"""Engine per lo stato operativo (workspace / chat / indice episodico).

Vive su Postgres — database `workspace`, ruolo `delir_workspace` — punto e
basta. Niente fallback SQLite: e' un prodotto, non deve avere il single-writer
e i lock su file di SQLite.

`WORKSPACE_DATABASE_URL` e' obbligatoria; senza, l'app non parte. I tre moduli
(`workspace_storage`, `database`, `episodic_store`) condividono UN engine /
pool: tabelle distinte per nome nello stesso database.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.security import get_current_tenant_id
from backend.settings import settings

_MISSING = (
    "WORKSPACE_DATABASE_URL non configurata. Lo stato operativo gira su "
    "Postgres (database `workspace`): avvia lo stack (`cd ops && docker compose "
    "up -d`) e imposta la DSN. Vedi ops/README.md."
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_ALEMBIC_INI = _REPO_ROOT / "alembic_workspace.ini"


@lru_cache(maxsize=1)
def local_engine() -> Engine:
    """Engine condiviso verso il database operativo Postgres.

    Pool contenuto: e' un solo processo app, e i connection budget vanno divisi
    con il canonical, Mem0 e il checkpointer LangGraph."""
    if not settings.workspace_database_url:
        raise RuntimeError(_MISSING)
    engine = create_engine(
        settings.workspace_database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_recycle=1800,
        future=True,
    )
    event.listen(engine, "begin", _bind_tenant)
    return engine


def _bind_tenant(connection: Connection) -> None:
    """Ogni transazione dice al database di chi e': le policy RLS (0047) leggono questo.

    Vale fino al commit, quindi non resta sulla connessione che torna nel pool.
    """
    connection.execute(
        text("SELECT set_config('app.current_tenant_id', :tenant, true)"),
        {"tenant": get_current_tenant_id()},
    )


@contextmanager
def across_tenants(session: Session) -> Iterator[None]:
    """Il blocco vede le righe di tutti gli spazi di lavoro.

    Serve solo a chi non ha ancora un proprietario: una coda che cerca il prossimo
    lavoro, un link pubblico che cerca di chi e', un conto di tutta la
    piattaforma. Il lavoro vero si fa dopo, nello spazio trovato.
    """
    if session.info.get("across_tenants"):
        yield
        return
    session.execute(text("SELECT set_config('app.across_tenants', 'on', true)"))
    session.info["across_tenants"] = True
    close = text("SELECT set_config('app.across_tenants', 'off', true)")
    try:
        yield
        session.flush()
        session.execute(close)
    except BaseException:
        # Chi chiama puo' gestire l'errore e continuare nella stessa transazione: la
        # vista larga si chiude anche qui. Se e' il database ad aver rifiutato, la
        # transazione e' gia' annullata e l'impostazione con lei.
        with contextlib.suppress(SQLAlchemyError), session.no_autoflush:
            session.execute(close)
        raise
    finally:
        session.info.pop("across_tenants")


@lru_cache(maxsize=1)
def ensure_schema() -> None:
    """Porta il database operativo a head (Alembic `migrations_workspace`).

    Idempotente e veloce quando gia' aggiornato. Chiamato dal lifespan
    dell'app e dai test; niente DDL all'import dei moduli."""
    if not settings.workspace_database_url:
        raise RuntimeError(_MISSING)
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(_ALEMBIC_INI))
    # I log restano quelli dell'app: vedi `migrations_workspace/env.py`.
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
