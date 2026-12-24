"""Gli attrezzi che ogni aggregato del workspace usa: liste e milestone
serializzate, ora, tenant, id e slug.
"""

import json
import re
import secrets
from datetime import UTC, datetime
from typing import TypeVar

from sqlalchemy.orm import Session

from backend.security import get_current_tenant_id
from backend.workspace_milestones import normalise_milestones
from backend.workspace_storage import WorkspaceBase


def encode_list(values: list[str]) -> str:
    return json.dumps(values, ensure_ascii=False)


def decode_list(value: str) -> list[str]:
    parsed = json.loads(value or "[]")
    return parsed if isinstance(parsed, list) else []


def decode_milestones(value: str) -> list[dict]:
    """Read the stored milestones, upgrading rows written as plain titles.

    Args:
        value: The project's stored ``milestones_json`` payload.

    Returns:
        list[dict]: The milestones as ``{title, status, completed_at}``.
    """
    return normalise_milestones(decode_list(value))


def encode_milestones(values: list[dict]) -> str:
    return json.dumps(values, ensure_ascii=False)


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def parse_iso(value: str | None) -> datetime | None:
    """Un istante scritto da `now_iso`; senza fuso si legge come UTC."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def tenant_id() -> str:
    return get_current_tenant_id()


_Row = TypeVar("_Row", bound=WorkspaceBase)


def tenant_row(session: Session, model: type[_Row], row_id: str) -> _Row | None:
    row = session.get(model, row_id)
    if row is None or getattr(row, "tenant_id", "local") != tenant_id():
        return None
    return row


def slugify(value: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or fallback


def bpmn_process_id(process_name: str) -> str:
    """L'id BPMN del processo: uno solo, o le versioni del canvas non si confrontano piu'."""
    return f"Process_{slugify(process_name, 'process').replace('-', '_')}"


def normalize_name(value: str) -> str:
    return " ".join(value.casefold().split())


def new_id(readable: str) -> str:
    """Un id leggibile con una coda casuale, che non dice niente degli altri spazi.

    Le chiavi sono uniche fra tutti i consulenti: con un numero progressivo, chi si
    vedeva dare `lavazza-2` sapeva che un altro segue gia' quel cliente.
    """
    return f"{readable}-{secrets.token_hex(5)}"
