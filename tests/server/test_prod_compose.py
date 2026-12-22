"""Le regole del deploy di produzione, controllate a ogni modifica del compose.

La macchina e' una sola (EC2 da 16 GB, ops/aws.md): un limite di memoria
alzato per sbaglio, o una porta pubblicata su 0.0.0.0, non si vedono finche'
la macchina non va in OOM o qualcuno non entra. Qui si vedono prima del merge.
"""
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "ops" / "docker-compose.yml"
PROD = ROOT / "ops" / "docker-compose.prod.yml"
BACKUP = ROOT / "ops" / "docker-compose.backup.yml"

#: La macchina ha 16 GB: 4 restano a sistema, cloudflared e cache.
MEMORY_BUDGET_BYTES = int(11.75 * 1024**3)

_UNITS = {"k": 1024, "m": 1024**2, "g": 1024**3}


def _bytes(value: str) -> int:
    match = re.fullmatch(r"(\d+)([kmg])b?", str(value).strip().lower())
    assert match, f"limite di memoria illeggibile: {value!r}"
    return int(match.group(1)) * _UNITS[match.group(2)]


def _merged_services() -> dict[str, dict]:
    """La produzione intera: dati, app e backup notturno."""
    files = [yaml.safe_load(f.read_text(encoding="utf-8"))["services"] for f in (BASE, PROD, BACKUP)]
    names = set().union(*(f.keys() for f in files))
    return {name: {k: v for f in files for k, v in f.get(name, {}).items()} for name in names}


def _memory_limit(service: dict) -> str | None:
    return service.get("deploy", {}).get("resources", {}).get("limits", {}).get("memory")


def test_every_service_has_a_memory_limit():
    """Senza limite, un servizio affamato (Docling su un PDF grosso) si prende la VM."""
    missing = sorted(name for name, service in _merged_services().items() if not _memory_limit(service))
    assert missing == []


def test_the_whole_stack_fits_in_the_vm():
    total = sum(_bytes(_memory_limit(service)) for service in _merged_services().values())
    assert total <= MEMORY_BUDGET_BYTES, f"{total / 1024**3:.1f} GB su {MEMORY_BUDGET_BYTES / 1024**3:.0f}"


@pytest.mark.parametrize("name", ["postgres", "neo4j", "docling", "prosimos", "migrate", "worker", "app"])
def test_no_service_is_reachable_from_outside_the_vm(name: str):
    """Il traffico entra dal tunnel; una porta su 0.0.0.0 scavalca tutto."""
    for port in _merged_services()[name].get("ports", []):
        assert str(port).startswith("127.0.0.1:"), f"{name} pubblica {port}"


def test_the_document_reader_sees_neither_the_databases_nor_the_internet():
    """Docling apre i file dei clienti: se un file lo prende, da li' non si va da nessuna parte (SEC-17)."""
    services = _merged_services()
    assert services["docling"]["networks"] == ["readers"]
    assert yaml.safe_load(PROD.read_text(encoding="utf-8"))["networks"]["readers"] == {"internal": True}
    neighbours = {name for name, service in services.items() if "readers" in service.get("networks", [])}
    assert neighbours == {"docling", "app"}
    assert "default" in services["app"]["networks"]


def test_the_app_has_room_for_one_file_reader():
    from backend.workspace_services.evidence.confined import MEMORY_BYTES

    measured_peak = 600 * 1024**2  # docs/load-test/, 20 persone insieme
    assert _bytes(_memory_limit(_merged_services()["app"])) >= measured_peak + max(MEMORY_BYTES.values())


def test_the_document_reader_has_the_limits_of_the_app():
    from backend.settings import settings
    from backend.workspace_services.evidence.pdf import MAX_PDF_PAGES
    from backend.workspace_services.source_ingestion import MAX_FILE_BYTES

    limits = yaml.safe_load(PROD.read_text(encoding="utf-8"))["services"]["docling"]["environment"]
    assert int(limits["DOCLING_SERVE_MAX_NUM_PAGES"]) == MAX_PDF_PAGES
    assert int(limits["DOCLING_SERVE_MAX_FILE_SIZE"]) == MAX_FILE_BYTES
    assert int(limits["DOCLING_SERVE_MAX_DOCUMENT_TIMEOUT"]) == settings.docling_timeout_seconds


def test_in_production_the_app_does_not_migrate_by_itself():
    """Lo schema lo porta a head il servizio `migrate`, sotto lock (scripts/migrate.py)."""
    environment = _merged_services()["app"]["environment"]
    assert environment["RUN_MIGRATIONS_ON_STARTUP"] == "false"
    assert environment["DELIR_ENVIRONMENT"] == "prod"
    assert environment["DELIR_AUTH_ENABLED"] == "true"


def test_each_database_password_lives_in_one_service():
    """Chi entra nell'app non trova le chiavi dello schema ne' delle code di tutti (SEC-11)."""
    services = _merged_services()
    app_services = ("app", "migrate", "worker")
    holders = {
        role: {name for name in app_services if role in str(services[name].get("environment", {}))}
        for role in (
            "delir_migrator", "delir_worker", "MIGRATOR", "WORKER_PASSWORD",
            # Chi possiede le tabelle puo' togliere la RLS fra gli spazi (SEC-30).
            "delir_workspace:", "WORKSPACE_PASSWORD",
        )
    }
    assert holders == {
        "delir_migrator": {"migrate"},
        "MIGRATOR": {"migrate"},
        "delir_worker": {"worker"},
        "WORKER_PASSWORD": {"worker"},
        "delir_workspace:": {"migrate"},
        "WORKSPACE_PASSWORD": {"migrate"},
    }
    assert not any("env_file" in services[name] for name in app_services)


def test_nothing_starts_before_the_schema_is_ready():
    services = _merged_services()
    for name in ("app", "worker"):
        assert services[name]["depends_on"]["migrate"] == {"condition": "service_completed_successfully"}
    assert services["migrate"]["restart"] == "no"
    assert [services[n]["command"] for n in ("migrate", "worker", "app")] == [["migrate"], ["worker"], ["app"]]


def test_an_unknown_role_does_not_start_the_app():
    entrypoint = ROOT / "ops" / "docker" / "entrypoint.sh"
    refused = subprocess.run(["sh", str(entrypoint), "altro"], capture_output=True, text=True, check=False)
    assert refused.returncode == 64
    assert "ruolo sconosciuto" in refused.stderr


def test_the_app_runs_a_single_process():
    """I lock dei turni di chat stanno in memoria di processo (fragilita-status B4)."""
    entrypoint = (ROOT / "ops" / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert re.search(r"--workers 1\b", entrypoint)


def test_the_image_carries_no_secrets():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "**/.env" in ignored
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert not re.search(r"(?i)(api_key|token|password)\s*=", dockerfile)


def test_production_does_not_start_without_an_admin_token():
    """Senza chiave admin Compose si ferma prima ancora che l'app rifiuti di partire."""
    prod = yaml.safe_load(PROD.read_text(encoding="utf-8"))["services"]["app"]["environment"]
    assert prod["DELIR_ADMIN_TOKEN"].startswith("${DELIR_ADMIN_TOKEN:?")
    assert prod["DELIR_CORS_ORIGINS"].startswith("${DELIR_PUBLIC_ORIGIN:?")


def test_production_does_not_start_the_simulator_without_its_token():
    """Il runner Prosimos e l'app condividono un token obbligatorio, non solo la rete."""
    services = yaml.safe_load(PROD.read_text(encoding="utf-8"))["services"]
    assert services["prosimos"]["environment"]["RUNNER_API_TOKEN"].startswith("${PROSIMOS_API_TOKEN:?")
    assert services["app"]["environment"]["PROSIMOS_API_TOKEN"].startswith("${PROSIMOS_API_TOKEN:?")


def test_production_gives_every_person_an_account_and_a_spending_limit():
    """In produzione si entra da persona (Supabase) e ognuno ha il suo limite."""
    prod = yaml.safe_load(PROD.read_text(encoding="utf-8"))["services"]["app"]["environment"]
    assert prod["DELIR_AUTH_PROVIDER"] == "${DELIR_AUTH_PROVIDER:-supabase}"
    assert prod["USAGE_LIMITS_ENABLED"] == "${USAGE_LIMITS_ENABLED:-true}"


def test_local_stacks_keep_the_shared_token_unless_told_otherwise():
    """STAGING e PROD-SIM locali non hanno un progetto Supabase: restano col token."""
    staging_path = PROD.with_name("docker-compose.staging.yml")
    staging = yaml.safe_load(staging_path.read_text(encoding="utf-8"))["services"]["app"]["environment"]
    assert staging["DELIR_AUTH_PROVIDER"] == "${DELIR_AUTH_PROVIDER:-token}"
    assert staging["USAGE_LIMITS_ENABLED"] == "${USAGE_LIMITS_ENABLED:-false}"


def test_production_is_backed_up_every_night_and_encrypted_for_someone_else():
    """Il backup cifra con una chiave pubblica: chi entra nella VM non sa decifrarlo."""
    backup = yaml.safe_load(BACKUP.read_text(encoding="utf-8"))["services"]["backup"]
    env = backup["environment"]
    assert env["BACKUP_AGE_RECIPIENT"].startswith("${BACKUP_AGE_RECIPIENT:?")
    assert "BACKUP_AGE_IDENTITY" not in env
    assert "delir_appdata:/appdata:ro" in backup["volumes"]
    assert backup["healthcheck"]["test"] == ["CMD", "/backup/run.sh", "health"]

