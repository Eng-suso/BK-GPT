"""Il database separa gli spazi di lavoro anche per una query senza filtro (SEC-06)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.local_store import across_tenants, local_engine  # noqa: E402
from backend.security import account_tenant_id, acting_as  # noqa: E402
from backend.workspace_storage import WorkspaceClient, workspace_connection  # noqa: E402


@pytest.fixture()
def owners() -> Iterator[tuple[str, str]]:
    """Due account, ognuno con un cliente."""
    tenants = tuple(account_tenant_id(str(uuid.uuid4())) for _ in range(2))
    clients = []
    for tenant in tenants:
        with acting_as(tenant):
            clients.append(wd.create_client(name=f"Cliente {uuid.uuid4().hex[:6]}")["id"])
    yield tenants[0], tenants[1]
    for tenant, client in zip(tenants, clients, strict=True):
        with acting_as(tenant):
            wd.delete_client(client)


def test_every_table_with_an_owner_is_protected() -> None:
    """Una tabella nuova con `tenant_id` e senza policy fa fallire questo test."""
    with local_engine().connect() as connection:
        unprotected = connection.execute(
            text(
                "SELECT t.relname FROM pg_class t "
                "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attname = 'tenant_id' "
                "WHERE t.relkind = 'r' AND t.relnamespace = 'public'::regnamespace "
                "AND NOT (t.relrowsecurity AND t.relforcerowsecurity "
                "         AND EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = t.oid))"
            )
        ).scalars().all()
    assert unprotected == []


def test_a_query_that_forgets_the_filter_sees_only_its_own_rows(owners: tuple[str, str]) -> None:
    for tenant in owners:
        with acting_as(tenant), workspace_connection() as session:
            assert set(session.scalars(select(WorkspaceClient.tenant_id))) == {tenant}


def test_a_connection_without_an_owner_sees_nothing(owners: tuple[str, str]) -> None:
    with local_engine().connect() as connection:
        connection.execute(text("SELECT set_config('app.current_tenant_id', '', true)"))
        assert connection.execute(text("SELECT count(*) FROM workspace_clients")).scalar_one() == 0


def test_writing_into_another_account_is_refused(owners: tuple[str, str]) -> None:
    mine, theirs = owners
    with pytest.raises(ProgrammingError, match="row-level security"):
        with acting_as(mine), workspace_connection() as session:
            session.execute(text("UPDATE workspace_clients SET tenant_id = :t"), {"t": theirs})
    with acting_as(mine), workspace_connection() as session:
        assert session.execute(
            text("UPDATE workspace_clients SET name = 'x' WHERE tenant_id = :t"), {"t": theirs}
        ).rowcount == 0


def test_looking_across_accounts_is_explicit_and_ends_with_the_block(owners: tuple[str, str]) -> None:
    query = select(WorkspaceClient.tenant_id)
    with acting_as(owners[0]), workspace_connection() as session:
        with across_tenants(session):
            with across_tenants(session):
                assert set(owners) <= set(session.scalars(query))
            assert set(owners) <= set(session.scalars(query))
        assert set(session.scalars(query)) == {owners[0]}


def test_an_error_inside_the_block_closes_the_wide_view(owners: tuple[str, str]) -> None:
    """Chi gestisce l'errore e continua nella stessa transazione rivede solo le sue righe (SEC-30)."""
    with acting_as(owners[0]), workspace_connection() as session:
        with pytest.raises(ValueError), across_tenants(session):
            raise ValueError
        assert set(session.scalars(select(WorkspaceClient.tenant_id))) == {owners[0]}


def test_the_same_name_in_two_accounts_gets_two_ids(owners: tuple[str, str]) -> None:
    """Gli id sono unici fra tutti: chi ne sceglie uno deve vedere anche quelli occupati altrove."""
    name = f"Rossi {uuid.uuid4().hex[:6]}"
    created = []
    for tenant in owners:
        with acting_as(tenant):
            created.append(wd.create_client(name=name)["id"])
    assert len(set(created)) == 2
    for tenant, client in zip(owners, created, strict=True):
        with acting_as(tenant):
            assert client in {row["id"] for row in wd.list_clients()}
            wd.delete_client(client)


def test_the_owner_does_not_stay_on_a_pooled_connection(owners: tuple[str, str]) -> None:
    for tenant in (*owners, *owners):
        with acting_as(tenant), workspace_connection() as session:
            assert session.execute(
                text("SELECT current_setting('app.current_tenant_id', true)")
            ).scalar_one() == tenant
