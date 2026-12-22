"""Il ruolo con cui gira l'app non puo' spegnere l'isolamento fra spazi (SEC-30).

La RLS di 0047 vale finche' chi la subisce non puo' toglierla: l'app usa un ruolo che
legge e scrive righe, e il proprietario delle tabelle resta alle migrazioni.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from backend.settings import settings

if not (settings.workspace_database_url and settings.workspace_migrator_url):
    pytest.skip("servono WORKSPACE_DATABASE_URL e WORKSPACE_MIGRATOR_URL", allow_module_level=True)

from backend.local_store import local_engine  # noqa: E402


def test_the_app_role_owns_nothing_and_has_no_way_around_the_policies() -> None:
    with local_engine().connect() as conn:
        role = conn.execute(
            text(
                "SELECT rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb AS powerful,"
                " (SELECT count(*) FROM pg_class WHERE relowner = r.oid) AS owned,"
                " (SELECT count(*) FROM pg_auth_members WHERE member = r.oid) AS memberships,"
                " has_schema_privilege(current_user, 'public', 'CREATE') AS creates"
                " FROM pg_roles r WHERE rolname = current_user"
            )
        ).one()
    assert tuple(role) == (False, 0, 0, False)


def test_the_app_role_reads_and_writes_every_table() -> None:
    """Un permesso che manca si vedrebbe solo in produzione, sulla tabella nuova."""
    with local_engine().connect() as conn:
        missing = conn.execute(
            text(
                "SELECT relname FROM pg_class WHERE relkind = 'r'"
                " AND relnamespace = 'public'::regnamespace AND NOT ("
                "   has_table_privilege(oid, 'SELECT') AND has_table_privilege(oid, 'INSERT')"
                "   AND has_table_privilege(oid, 'UPDATE') AND has_table_privilege(oid, 'DELETE'))"
            )
        ).scalars().all()
    assert missing == []


@pytest.mark.parametrize(
    "statement",
    [
        "ALTER TABLE workspace_projects DISABLE ROW LEVEL SECURITY",
        "ALTER TABLE workspace_projects NO FORCE ROW LEVEL SECURITY",
        "DROP POLICY workspace_projects_tenant ON workspace_projects",
        "CREATE POLICY aperta ON workspace_projects USING (true)",
        "DROP TABLE workspace_projects CASCADE",
        "TRUNCATE workspace_projects CASCADE",
        "SET ROLE delir_workspace",
    ],
)
def test_the_app_role_cannot_switch_the_isolation_off(statement: str) -> None:
    with local_engine().connect() as conn, pytest.raises(ProgrammingError):
        conn.execute(text(statement))
