"""Lo stesso cliente creato due volte nello stesso istante resta uno solo."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend.security import acting_as  # noqa: E402
from backend.workspace_database import create_client, list_clients  # noqa: E402


def test_simultaneous_requests_create_one_client() -> None:
    tenant, name = f"acct-{uuid.uuid4()}", f"Lavazza {uuid.uuid4().hex[:6]}"

    def create(_: int) -> str:
        with acting_as(tenant):
            return create_client(name=name)["id"]

    with ThreadPoolExecutor(8) as pool:
        ids = set(pool.map(create, range(8)))
    with acting_as(tenant):
        assert [client["id"] for client in list_clients()] == list(ids)
