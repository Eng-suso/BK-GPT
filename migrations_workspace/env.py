"""Alembic environment per il database operativo `workspace`.

Le migration si appoggiano ai modelli SQLAlchemy (`metadata.create_all` dentro la
revision). Girano come `delir_workspace`, che possiede il database; l'app in
produzione usa `delir_workspace_app`, che non puo' fare DDL (SEC-30).
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool, text

from backend.agent_checkpoint import create_checkpoint_tables
from backend.settings import settings

# lock advisory: `ensure_schema()` gira allo startup dell'app; se partono due
# istanze insieme, la seconda aspetta invece di correre in parallelo sul DDL.
_MIGRATION_LOCK_KEY = 0x44454C4952_5753  # "DELIR_WS"

config = context.config

# Dalla CLI Alembic configura i propri log. Dentro l'app (`ensure_schema` allo
# startup) no: i log sono dell'app, e `fileConfig` con il default
# `disable_existing_loggers=True` spegneva ogni logger del backend gia' creato.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = None


def _workspace_url() -> str:
    url = settings.workspace_owner_url
    if not url:
        raise RuntimeError(
            "workspace_database_url non configurata: serve il DSN del database "
            "operativo (postgresql+psycopg://delir_workspace:...@host:port/workspace)."
        )
    return url


def run_migrations_offline() -> None:
    context.configure(
        url=_workspace_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _workspace_url()
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            connection.execute(
                text("SELECT pg_advisory_xact_lock(:k)"), {"k": _MIGRATION_LOCK_KEY}
            )
            # Una migration lavora sulle righe di tutti: senza questo, le policy
            # RLS (0047) gliele nasconderebbero e un UPDATE non toccherebbe niente.
            connection.execute(text("SELECT set_config('app.across_tenants', 'on', true)"))
            context.run_migrations()
    create_checkpoint_tables(_workspace_url())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
