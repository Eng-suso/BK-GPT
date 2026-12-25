#!/usr/bin/env bash
# Prova sui container veri che nessuno ha privilegi, e che chi apre i file dei clienti
# non raggiunge niente (SEC-21), e che verso Internet si passa solo dal varco (SEC-25). La configurazione la controlla tests/server/test_prod_compose.py;
# qui si guarda cosa succede quando gira. Usa lo stack `staging` locale, senza docling.
#
#   ops/container_check.sh            le immagini `delir:delir-staging` e
#                                     `delir-prosimos-runner:staging` devono esistere
#
# Con lo stack staging gia' acceso si rifiuta: alla fine lo spegne e ne toglie i volumi.
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-.venv/bin/python}"

compose() {
  docker compose --env-file ops/.env.staging -f ops/docker-compose.yml \
    -f ops/docker-compose.prod.yml -f ops/docker-compose.staging.yml "$@"
}
fail() { echo "NO  $*" >&2; exit 1; }

if [ -n "$(docker volume ls -q --filter name=delir_staging_)" ]; then
  fail "lo stack staging ha gia' dei dati: questa prova li cancellerebbe"
fi
"$PYTHON" -m ops.local_release init staging
# Un indirizzo, non un nome: la prova del varco non dipende dal DNS di chi la lancia.
export DELIR_EGRESS_ALLOWED_HOSTS=api.openai.com,1.1.1.1
trap 'code=$?; [ $code = 0 ] || compose logs --tail 25 || true; compose down -v >/dev/null 2>&1 || true; exit $code' EXIT

compose up -d --no-build --quiet-pull --wait --wait-timeout 240 postgres neo4j prosimos file-reader egress
compose up --no-build --no-deps --exit-code-from migrate migrate
compose up -d --no-build --no-deps --wait --wait-timeout 240 app

for service in postgres neo4j prosimos file-reader egress app; do
  status="$(compose exec -T "$service" cat /proc/1/status)"
  [ "$(awk '/^Uid:/ {print $3}' <<<"$status")" != 0 ] || fail "$service gira da root"
  [ "$(awk '/^CapEff:/ {print $2}' <<<"$status")" = 0000000000000000 ] || fail "$service ha delle capability"
  [ "$(awk '/^NoNewPrivs:/ {print $2}' <<<"$status")" = 1 ] || fail "$service puo' prendere privilegi"
  echo "ok  $service: utente senza privilegi"
done

for service in file-reader egress app; do
  ! compose exec -T "$service" touch /app/backend/x 2>/dev/null || fail "$service puo' riscrivere il suo codice"
done
echo "ok  l'immagine non si puo' riscrivere"

# Dal container dei file: nessun database, nessun motore, niente Internet, nessun segreto.
compose exec -T file-reader python - <<'PY'
import os, socket, sys
for host, port in (("postgres", 5432), ("neo4j", 7687), ("prosimos", 5000), ("1.1.1.1", 443)):
    try:
        socket.create_connection((host, port), timeout=3).close()
    except OSError:
        continue
    sys.exit(f"NO  il container dei file raggiunge {host}")
secrets = [name for name in os.environ.keys() - {"TIKTOKEN_CACHE_DIR"} if any(w in name for w in ("PASSWORD", "TOKEN", "KEY", "DATABASE", "_URL"))]
if secrets:
    sys.exit(f"NO  il container dei file ha {secrets}")
print("ok  il container dei file non raggiunge niente e non ha segreti")
PY

# Dalla rete dei database: Internet non risponde, se non attraverso il varco e solo per chi
# e' in elenco. `httpx` e' il client dei fornitori: trova il varco da solo.
compose exec -T app python - <<'PY'
import socket, sys, httpx
try:
    socket.create_connection(("1.1.1.1", 443), timeout=5).close()
    sys.exit("NO  l'app esce senza passare dal varco")
except OSError:
    print("ok  nessuna uscita diretta dalla rete dei database")
def connect(host):
    with socket.create_connection(("egress", 3128), timeout=20) as gate:
        gate.sendall(f"CONNECT {host}:443 HTTP/1.1\r\n\r\n".encode())
        return gate.recv(100).split()[1].decode()
if (seen := connect("1.1.1.1")) != "200":
    sys.exit(f"NO  il varco non lascia passare un host autorizzato: {seen}")
try:
    httpx.get("https://example.com/", timeout=20)
    sys.exit("NO  un host fuori elenco e' stato raggiunto")
except httpx.ProxyError as refused:
    if "403" not in str(refused):
        sys.exit(f"NO  rifiuto inatteso: {refused}")
print("ok  il varco apre gli host autorizzati e rifiuta gli altri")
from backend.agents import context_budget
if context_budget._encoding() is None:
    sys.exit("NO  il vocabolario dei token non e' nell'immagine")
print("ok  i token si contano senza scaricare niente")
PY

# Dall'app: la lettura passa davvero di li'.
compose exec -T app python - <<'PY'
import sys
from backend.workspace_services.evidence import confined
def here(*_): sys.exit("NO  l'app ha aperto il file in casa")
confined.read_here = here
about, rows, last = confined.read("event_log", b"caso;passo\n1;Ordine\n2;Paga\n", filename="log.csv", delimiter=None)
assert last["header"] == ["caso", "passo"] and rows == [["1", "Ordine"], ["2", "Paga"]], (about, rows, last)
print("ok  l'app legge i file attraverso il container dei file")

# Un log grande: la risposta non sta nella /tmp in memoria del container, serve il suo disco.
row = b"caso-1;Registra fattura;2026-01-05T10:00:00;Anna;" + b"nota " * 10 + b"\n"
log = b"caso;passo;quando;chi;nota\n" + row * (190 * 1024 * 1024 // len(row))
blocks = confined.read("large_event_log", log, filename="log.csv", delimiter=None)
assert sum(len(block) for block in blocks if isinstance(block, list)) == log.count(b"\n") - 1
print("ok  un log da 190 MB passa dal container dei file")
PY
