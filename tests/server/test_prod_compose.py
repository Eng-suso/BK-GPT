"""Le regole del deploy di produzione, controllate a ogni modifica del compose.

La macchina e' una sola (EC2 da 16 o 32 GB, ops/aws.md): un limite di memoria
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

LARGER = ROOT / "ops" / "docker-compose.32gb.yml"

#: Quanto possono chiedere insieme i servizi: il resto e' di sistema, cloudflared e cache.
MEMORY_BUDGET_BYTES = {16: int(13.25 * 1024**3), 32: 26 * 1024**3}

_UNITS = {"k": 1024, "m": 1024**2, "g": 1024**3}


def _bytes(value: str) -> int:
    match = re.fullmatch(r"(\d+)([kmg])b?", str(value).strip().lower())
    assert match, f"limite di memoria illeggibile: {value!r}"
    return int(match.group(1)) * _UNITS[match.group(2)]


def _merged_services(machine: int = 16) -> dict[str, dict]:
    """La produzione intera: dati, app e backup notturno."""
    chosen = (BASE, PROD, BACKUP) if machine == 16 else (BASE, PROD, BACKUP, LARGER)
    files = [yaml.safe_load(f.read_text(encoding="utf-8"))["services"] for f in chosen]
    names = set().union(*(f.keys() for f in files))
    return {name: {k: v for f in files for k, v in f.get(name, {}).items()} for name in names}


def _memory_limit(service: dict) -> str | None:
    return service.get("deploy", {}).get("resources", {}).get("limits", {}).get("memory")


def test_every_service_has_a_memory_limit():
    """Senza limite, un servizio affamato (Docling su un PDF grosso) si prende la VM."""
    missing = sorted(name for name, service in _merged_services().items() if not _memory_limit(service))
    assert missing == []


@pytest.mark.parametrize("machine", MEMORY_BUDGET_BYTES)
def test_the_whole_stack_fits_in_the_vm(machine: int):
    services = _merged_services(machine)
    # `migrate` esce prima che partano app e worker: usa la memoria che sara' loro.
    migrate = _bytes(_memory_limit(services.pop("migrate")))
    assert migrate <= _bytes(_memory_limit(services["app"]))
    total = sum(_bytes(_memory_limit(service)) for service in services.values())
    assert total <= MEMORY_BUDGET_BYTES[machine], f"{total / 1024**3:.1f} GB su {machine}"


@pytest.mark.parametrize("name", ["postgres", "neo4j", "docling", "prosimos", "migrate", "worker", "egress", "file-reader", "app"])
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


def test_uploaded_files_are_opened_where_there_is_nothing_to_steal():
    """Chi prende il container dei file non trova segreti, volumi, database o Internet (SEC-21)."""
    services = _merged_services()
    reader = services["file-reader"]
    assert reader["command"] == ["reader"]
    assert reader["networks"] == ["file_reader"]
    assert not {"environment", "env_file", "volumes", "ports"} & reader.keys()
    assert yaml.safe_load(PROD.read_text(encoding="utf-8"))["networks"]["file_reader"] == {"internal": True}
    neighbours = {name for name, service in services.items() if "file_reader" in service.get("networks", [])}
    assert neighbours == {"file-reader", "app"}
    # Senza questa riga l'app aprirebbe i file in casa.
    assert services["app"]["environment"]["FILE_READER_URL"] == "http://file-reader:8001"
    assert services["app"]["depends_on"]["file-reader"] == {"condition": "service_healthy"}


def test_only_the_gate_and_the_backup_can_leave():
    """La rete dei database non ha un'uscita; app e worker passano dal varco (SEC-25)."""
    services = _merged_services()
    networks = yaml.safe_load(PROD.read_text(encoding="utf-8"))["networks"]
    assert networks["default"]["driver_opts"] == {"com.docker.network.bridge.enable_ip_masquerade": "false"}
    assert {n for n, s in services.items() if "outside" in s.get("networks", [])} == {"egress", "backup"}
    for name in ("egress", "backup"):
        assert services[name]["networks"]["outside"] == {"gw_priority": 1}, f"{name} prenderebbe la rete chiusa"
    # Una rete nuova va classificata qui: chiusa, o fra quelle che escono.
    assert set(networks) == {"default", "outside", "readers", "file_reader"}
    gate = services["egress"]
    assert set(gate["environment"]) == {"DELIR_EGRESS_ALLOWED_HOSTS"}
    assert not {"env_file", "volumes", "ports"} & gate.keys()
    for name in ("app", "worker"):
        environment = services[name]["environment"]
        assert environment["HTTPS_PROXY"] == "http://egress:3128"
        assert environment["DELIR_EGRESS_ALLOWED_HOSTS"] == gate["environment"]["DELIR_EGRESS_ALLOWED_HOSTS"]
        assert set(services) - {"app", "worker", "migrate", "egress", "backup"} <= set(environment["NO_PROXY"].split(","))


@pytest.mark.parametrize("name", ["migrate", "worker", "egress", "file-reader", "app", "backup"])
def test_the_logs_of_delir_have_an_end(name: str):
    options = _merged_services()[name]["logging"]["options"]
    assert options.keys() == {"max-size", "max-file"}


def test_uploads_in_progress_wait_on_disk_and_not_in_the_memory_of_the_app():
    app = _merged_services()["app"]
    volume = next(v.split(":")[1] for v in app["volumes"] if v.startswith("delir_appdata:"))
    assert app["environment"]["TMPDIR"].startswith(f"{volume}/")


def test_large_answers_wait_on_the_disk_of_the_file_reader():
    """La risposta di un log grande supera la /tmp in memoria del container."""
    entrypoint = (ROOT / "ops" / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    folder = re.search(r"= reader \]; then\n\s+export TMPDIR=(\S+)", entrypoint)
    volume = re.search(r'^VOLUME \["(\S+)"\]', (ROOT / "Dockerfile").read_text(encoding="utf-8"), re.MULTILINE)
    assert folder and volume and folder[1].startswith(f"{volume[1]}/")


def test_the_file_reader_takes_the_largest_event_log():
    from backend.eventlog.limits import _BY_MACHINE
    from backend.workspace_services.evidence.confined import LARGE_FILE_BYTES

    # Viaggia compresso: un Excel, che compresso lo e' gia', e' il caso peggiore.
    assert LARGE_FILE_BYTES >= max(limits.workbook for limits in _BY_MACHINE.values())


@pytest.mark.parametrize("machine", MEMORY_BUDGET_BYTES)
def test_the_file_reader_has_room_for_one_reading(machine: int):
    from backend.workspace_services.evidence.confined import MEMORY_BYTES

    service_and_file = 160 * 1024**2
    reader = _merged_services(machine)["file-reader"]
    large = int(reader.get("environment", {}).get("DELIR_READER_LARGE_MB", 0)) * 1024**2
    assert _bytes(_memory_limit(reader)) >= service_and_file + max(large, *MEMORY_BYTES.values())


def test_the_larger_machine_only_adds_memory():
    """Chi passa a 32 GB non cambia altro: stessi servizi, reti, privilegi e segreti."""
    larger = yaml.safe_load(LARGER.read_text(encoding="utf-8"))
    assert set(larger) == {"services"}
    for name, service in larger["services"].items():
        assert set(service) <= {"environment", "deploy"}, name
    assert {key for service in larger["services"].values() for key in service.get("environment", {})} == {
        "DELIR_READER_LARGE_MB", "MACHINE_MEMORY_GB"
    }


def test_the_app_knows_its_machine():
    from backend.settings import Settings

    assert Settings.model_validate({"machine_memory_gb": "32"}).machine_memory_gb == 32
    assert Settings.model_fields["machine_memory_gb"].default == 16


@pytest.mark.parametrize("name", sorted(_merged_services()))
def test_no_container_can_gain_privileges(name: str):
    service = _merged_services()[name]
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert not service.get("privileged")
    # Solo Postgres parte da root, per passare al suo utente.
    expected = ["CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"] if name == "postgres" else []
    assert service.get("cap_add", []) == expected


@pytest.mark.parametrize("name", ["migrate", "worker", "egress", "file-reader", "app"])
def test_the_image_of_delir_cannot_rewrite_itself(name: str):
    assert _merged_services()[name]["read_only"] is True


@pytest.mark.parametrize("dockerfile", ["Dockerfile", "ops/backup/Dockerfile", "ops/prosimos/runner/Dockerfile"])
def test_our_images_do_not_run_as_root(dockerfile: str):
    users = re.findall(r"^USER (\S+)", (ROOT / dockerfile).read_text(encoding="utf-8"), re.MULTILINE)
    assert users and users[-1] not in ("root", "0")


def test_every_image_and_action_is_pinned_by_its_fingerprint():
    """Un tag si puo' riscrivere: chi lo fa mette il suo codice nella nostra produzione (SEC-21)."""
    images = [
        line.split()[-1]
        for path in (*ROOT.glob("ops/docker-compose*.yml"),)
        for line in path.read_text(encoding="utf-8").splitlines()
        if re.match(r"\s+image:", line) and not re.search(r"image: (delir|\$\{DELIR_IMAGE)", line)
    ]
    for path in (ROOT / "Dockerfile", ROOT / "ops/backup/Dockerfile", ROOT / "ops/prosimos/runner/Dockerfile"):
        text = path.read_text(encoding="utf-8")
        images += re.findall(r"^FROM (?:--platform=\S+ )?(\S+)", text, re.MULTILINE)
        images += [source for source in re.findall(r"--from=(\S+)", text) if "/" in source]
    assert len(images) >= 10
    assert [image for image in images if not re.search(r"@sha256:[0-9a-f]{64}$", image)] == []

    actions = [
        action
        for path in (ROOT / ".github" / "workflows").glob("*.yml")
        for action in re.findall(r"uses:\s*(\S+)", path.read_text(encoding="utf-8"))
    ]
    assert actions
    assert [action for action in actions if not re.search(r"@[0-9a-f]{40}$", action)] == []


def test_the_simulator_installs_the_locked_versions():
    runner = ROOT / "ops" / "prosimos" / "runner"
    lock = (runner / "requirements.lock").read_text(encoding="utf-8")
    wanted = re.findall(r"^\S+==\S+", (runner / "requirements.txt").read_text(encoding="utf-8"), re.MULTILINE)
    assert wanted
    assert [pin for pin in wanted if f"\n{pin} " not in lock] == []
    assert "--require-hashes" in (runner / "Dockerfile").read_text(encoding="utf-8")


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


def test_production_counts_the_address_cloudflare_writes_and_never_turns_the_limits_off():
    """SEC-26: l'indirizzo non lo sceglie chi chiama; i limiti seguono l'ambiente, accesi."""
    text = PROD.read_text(encoding="utf-8")
    prod = yaml.safe_load(text)["services"]["app"]["environment"]
    assert prod["DELIR_CLIENT_IP_HEADER"] == "${DELIR_CLIENT_IP_HEADER:-CF-Connecting-IP}"
    assert "DELIR_RATE_LIMITS_ENABLED" not in text
    assert int(prod["ACCOUNT_STORAGE_MAX_BYTES"].split(":-")[1].rstrip("}")) == 5 * 1024**3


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

