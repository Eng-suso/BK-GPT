"""Il backup si ripristina davvero: lo dice una prova, non un dump finito senza errori.

Gira gli script veri (`ops/backup/backup.sh`, `restore.sh`) sul Postgres dei test,
con una cartella al posto del bucket: dump dei tre database nella stessa
fotografia del conteggio delle righe, cifratura age, ripristino in database
temporanei e confronto tabella per tabella con il manifesto.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

import pytest

from backend.settings import settings

ROOT = Path(__file__).resolve().parents[2]
BACKUP = ROOT / "ops" / "backup" / "backup.sh"
RESTORE = ROOT / "ops" / "backup" / "restore.sh"
TOOLS = ("age", "age-keygen", "rclone", "pg_dump", "pg_restore", "psql")

pytestmark = pytest.mark.skipif(
    not settings.canonical_migrator_url or any(shutil.which(t) is None for t in TOOLS),
    reason="servono il Postgres dei test e " + ", ".join(TOOLS),
)


def _pg_bin() -> str | None:
    """Gli strumenti Postgres della versione del server, o `None` se mancano.

    Un pg_restore piu' nuovo del server scrive impostazioni che il server rifiuta
    (`SET transaction_timeout`): la prova va fatta con la versione del server, come
    nell'immagine di produzione.
    """
    import psycopg

    with psycopg.connect(settings.canonical_migrator_url.replace("+psycopg", "")) as conn:
        major = conn.info.server_version // 10000
    for candidate in (Path(f"/usr/lib/postgresql/{major}/bin"), Path(f"/usr/pgsql-{major}/bin")):
        if (candidate / "pg_restore").exists():
            return str(candidate)
    out = subprocess.run(["pg_restore", "--version"], capture_output=True, text=True).stdout
    client = int(out.split()[-1].split(".")[0])
    return "" if client == major else None


@pytest.fixture()
def env(tmp_path: Path) -> dict[str, str]:
    url = urlparse(settings.canonical_migrator_url.replace("+psycopg", ""))
    pg_bin = _pg_bin()
    if pg_bin is None:
        pytest.skip("manca pg_restore della versione del server Postgres")
    subprocess.run(["age-keygen", "-o", str(tmp_path / "key.txt")], check=True, capture_output=True)
    public = next(
        line.split(": ", 1)[1]
        for line in (tmp_path / "key.txt").read_text().splitlines()
        if line.startswith("# public key: ")
    )
    appdata = tmp_path / "appdata" / "fonti"
    appdata.mkdir(parents=True)
    (appdata / "intervista.txt").write_text("La seconda firma ferma la pratica.", encoding="utf-8")
    return {
        **os.environ,
        "PGHOST": url.hostname or "127.0.0.1",
        "PGPORT": str(url.port or 5432),
        # Il superuser del cluster: lo stack dei test usa la stessa password della CI.
        "PGUSER": os.environ.get("BACKUP_TEST_PGUSER", "delir_super"),
        "PGPASSWORD": os.environ.get("BACKUP_TEST_PGPASSWORD", "ci-super"),
        "BACKUP_AGE_RECIPIENT": public,
        "BACKUP_AGE_IDENTITY": str(tmp_path / "key.txt"),
        "BACKUP_REMOTE": str(tmp_path / "bucket"),
        "BACKUP_APPDATA_DIR": str(tmp_path / "appdata"),
        "BACKUP_WORK_DIR": str(tmp_path / "work"),
        "BACKUP_STATUS_FILE": str(tmp_path / "status.json"),
        "RCLONE_CONFIG": "/dev/null",
        "PG_BIN": pg_bin,
    }


def _run(script: Path, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run([str(script), *args], env=env, capture_output=True, text=True, timeout=600)


def test_a_backup_restores_with_every_row_of_every_table(env):
    made = _run(BACKUP, env=env)
    assert made.returncode == 0, made.stderr
    archive = Path(env["BACKUP_REMOTE"]) / made.stdout.strip().splitlines()[-1]
    assert archive.exists()
    # Cifrato: nel file non c'e' traccia del contenuto.
    assert b"seconda firma" not in archive.read_bytes()
    assert '"status": "ok"' in Path(env["BACKUP_STATUS_FILE"]).read_text()

    checked = _run(RESTORE, "--check", "latest", env=env)

    assert checked.returncode == 0, checked.stderr
    assert "PROVA RIUSCITA" in checked.stderr
    for db in ("delir", "workspace", "mem0"):
        assert f"{db}: " in checked.stderr and "tutte uguali" in checked.stderr


def test_a_tampered_backup_is_refused(env):
    made = _run(BACKUP, env=env)
    archive = Path(env["BACKUP_REMOTE"]) / made.stdout.strip().splitlines()[-1]
    data = bytearray(archive.read_bytes())
    data[len(data) // 2] ^= 0xFF
    archive.write_bytes(bytes(data))

    assert _run(RESTORE, "--check", str(archive), env=env).returncode != 0


def test_restoring_over_the_live_databases_needs_an_explicit_yes(env):
    refused = _run(RESTORE, "--live", "latest", env=env)

    assert refused.returncode == 2
    assert "--yes" in refused.stderr


def test_an_older_backup_restores_over_a_newer_schema(env):
    """Dopo un rilascio andato male: il database ha viste e tabelle che il backup non conosce."""
    import uuid

    import psycopg

    name = f"delir_live_{uuid.uuid4().hex[:8]}"
    env["BACKUP_DATABASES"] = name
    cluster = {
        "host": env["PGHOST"], "port": env["PGPORT"], "user": env["PGUSER"], "password": env["PGPASSWORD"],
    }

    def sql(dbname: str, *statements: str) -> list:
        with psycopg.connect(**cluster, dbname=dbname, autocommit=True) as conn:
            return [cur.fetchall() if (cur := conn.execute(s)).description else None for s in statements]

    sql("postgres", f"CREATE DATABASE {name}")
    try:
        sql(name, "CREATE TABLE coda (id int PRIMARY KEY)", "INSERT INTO coda VALUES (1), (2)",
            "GRANT SELECT ON coda TO delir_app")
        assert _run(BACKUP, env=env).returncode == 0
        newer = (
            "CREATE VIEW v_coda AS SELECT * FROM coda",
            "CREATE TABLE nuova (id int REFERENCES coda)", "INSERT INTO coda VALUES (3)",
        )
        sql(name, *newer)

        with psycopg.connect(**cluster, dbname=name):
            refused = _run(RESTORE, "--live", "--yes", "latest", env=env)
        assert refused.returncode == 1 and "connessioni aperte" in refused.stderr
        assert sql(name, "SELECT count(*) FROM coda") == [[(3,)]]

        restored = _run(RESTORE, "--live", "--yes", "latest", env=env)
        assert restored.returncode == 0, restored.stderr
        assert sql(
            name, "SELECT count(*) FROM coda", "SELECT to_regclass('v_coda')::text, to_regclass('nuova')::text",
            "SELECT has_table_privilege('delir_app', 'coda', 'SELECT')",
        ) == [[(2,)], [(None, None)], [(True,)]]
    finally:
        sql("postgres", f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
