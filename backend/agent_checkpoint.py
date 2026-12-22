"""Checkpointer LangGraph su Postgres — stato delle conversazioni.

Vive nel database operativo `workspace` (stessa DSN di `local_store`). Niente
SQLite: lo stato di una conversazione non puo' stare su un file single-writer.
"""

from __future__ import annotations

import atexit
import logging
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.security import get_current_tenant_id
from backend.settings import settings

logger = logging.getLogger(__name__)

_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")


def agent_checkpoint_thread_id(thread_id: str, scope_key: str | None) -> str:
    """La chiave della conversazione nel checkpointer: spazio di lavoro, scope, thread.

    Il checkpointer conosce solo questa chiave. Porta sempre lo spazio di lavoro,
    cosi' l'id di un thread altrui non ricarica la sua conversazione.
    """
    return f"{get_current_tenant_id()}:{scope_key or 'consultant'}:{thread_id}"


def conversation_keys(session: Session, thread_id: str) -> list[str]:
    """Le chiavi con cui l'agente ricorda una conversazione, una per scope usato."""
    return list(
        session.execute(
            text(
                "SELECT DISTINCT thread_id FROM checkpoints WHERE starts_with(thread_id, :owner) "
                "AND right(thread_id, length(:thread)) = :thread"
            ),
            {"owner": f"{get_current_tenant_id()}:", "thread": f":{thread_id}"},
        ).scalars()
    )


def delete_checkpoints(session: Session, keys: list[str]) -> None:
    """Toglie quello che l'agente ricorda sotto queste chiavi.

    Lavora nella transazione di chi cancella la conversazione (stesso database):
    o spariscono insieme, o resta tutto e si riprova.
    """
    if keys:
        for table in _TABLES:
            session.execute(text(f"DELETE FROM {table} WHERE thread_id = ANY(:keys)"), {"keys": keys})


def create_checkpoint_tables(url: str) -> None:
    """Crea o aggiorna le tabelle di LangGraph. Idempotente, la chiama ogni migrazione.

    Non l'app: il suo ruolo non puo' creare tabelle.
    """
    from langgraph.checkpoint.postgres import PostgresSaver

    with PostgresSaver.from_conn_string(_psycopg(url)) as saver:
        saver.setup()


def _psycopg(url: str) -> str:
    """psycopg vuole lo scheme puro, senza il dialetto SQLAlchemy."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _conninfo() -> str:
    url = settings.workspace_database_url
    if not url:
        raise RuntimeError(
            "WORKSPACE_DATABASE_URL non configurata: serve per il checkpointer "
            "LangGraph (stato conversazioni). Vedi ops/README.md."
        )
    return _psycopg(url)


@lru_cache(maxsize=1)
def get_checkpointer():
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    # pool contenuto: il budget connessioni si divide con local_engine, il
    # canonical e Mem0. Un pool piccolo basta per un solo processo app.
    pool = ConnectionPool(
        conninfo=_conninfo(),
        min_size=1,
        max_size=5,
        open=True,
        kwargs={"autocommit": True, "row_factory": dict_row},
    )
    return PostgresSaver(pool)


@atexit.register
def _close() -> None:
    if get_checkpointer.cache_info().currsize == 0:
        return
    try:
        get_checkpointer().conn.close()
    except Exception:  # noqa: BLE001
        pass
