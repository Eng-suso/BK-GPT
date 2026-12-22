"""Il proprietario del database operativo, per i test che provano una migrazione."""

from sqlalchemy import Engine, create_engine

from backend.settings import settings


def owner_engine() -> Engine:
    """In CI l'app gira con un ruolo che non puo' creare tabelle (SEC-30)."""
    return create_engine(settings.workspace_owner_url)
