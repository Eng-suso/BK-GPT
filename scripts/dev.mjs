#!/usr/bin/env node
// DEV con un comando, su Windows, macOS e Linux: `npm run dev`.
//
//   1. crea ops/.env al primo avvio (password casuali, solo lettere e cifre);
//   2. accende lo stack dati DEV (Postgres, Neo4j, Docling) e aspetta che sia sano;
//   3. porta a head i due database (scripts/migrate.py, sotto advisory lock);
//   4. avvia FastAPI con --reload e Vite, sulla prima porta libera da 8000 e 3030.
//
// Le variabili del backend (DSN, Neo4j, CORS) si ricavano da ops/.env. Una
// chiave gia' scritta nel .env della radice, o gia' nella shell, vince: chi ha
// una configurazione sua non la vede cambiare. Opzioni:
//   --no-stack   non tocca Docker (stack gia' acceso, o dati altrove)
//   --no-migrate salta le migrazioni
// Ctrl+C ferma backend e frontend; lo stack dati resta acceso, con i suoi dati.

import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const OPS_ENV = path.join(ROOT, "ops", ".env");
const ROOT_ENV = path.join(ROOT, ".env");
const IS_WINDOWS = process.platform === "win32";
const args = new Set(process.argv.slice(2));

function log(message) {
  console.log(`[dev] ${message}`);
}

function fail(message) {
  console.error(`[dev] ${message}`);
  process.exit(1);
}

function parseEnvFile(file) {
  const values = {};
  if (!existsSync(file)) return values;
  for (const raw of readFileSync(file, "utf8").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const eq = line.indexOf("=");
    if (eq <= 0) continue;
    let value = line.slice(eq + 1).trim();
    if (/^(["']).*\1$/.test(value)) value = value.slice(1, -1);
    values[line.slice(0, eq).trim()] = value;
  }
  return values;
}

// Le password finiscono dentro gli URL dei database: solo lettere e cifre.
function password() {
  const alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
  return Array.from(randomBytes(24), (byte) => alphabet[byte % alphabet.length]).join("");
}

function ensureOpsEnv() {
  if (existsSync(OPS_ENV)) return;
  const lines = [
    "# Generato da scripts/dev.mjs per lo stack DEV locale. Git-ignored.",
    "# Per la produzione vedere ops/.env.example.",
    "POSTGRES_PORT=5432",
    "NEO4J_HTTP_PORT=7474",
    "NEO4J_BOLT_PORT=7687",
    `POSTGRES_SUPER_PASSWORD=${password()}`,
    `DELIR_MIGRATOR_PASSWORD=${password()}`,
    `DELIR_APP_PASSWORD=${password()}`,
    `DELIR_WORKER_PASSWORD=${password()}`,
    `DELIR_MEM0_PASSWORD=${password()}`,
    `DELIR_WORKSPACE_PASSWORD=${password()}`,
    `NEO4J_PASSWORD=${password()}`,
    "PROSIMOS_API_TOKEN=",
    "",
  ];
  writeFileSync(OPS_ENV, lines.join("\n"), { encoding: "utf8", mode: 0o600 });
  log("creato ops/.env con password nuove (primo avvio)");
}

function requireTool(command, versionArgs, hint) {
  const result = spawnSync(command, versionArgs, { stdio: "ignore", shell: IS_WINDOWS });
  if (result.status !== 0) fail(`manca ${command}: ${hint}`);
}

function run(command, commandArgs, options = {}) {
  const result = spawnSync(command, commandArgs, {
    cwd: ROOT,
    stdio: "inherit",
    shell: IS_WINDOWS,
    ...options,
  });
  if (result.status !== 0) fail(`comando fallito: ${command} ${commandArgs.join(" ")}`);
}

function freePort(start) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once("error", () => resolve(freePort(start + 1)));
    server.listen(start, "127.0.0.1", () => server.close(() => resolve(start)));
  });
}

function backendEnv(ops, rootEnv, frontendPort) {
  const pgPort = ops.POSTGRES_PORT || "5432";
  const pg = (role, pw, db, driver = "postgresql+psycopg") =>
    `${driver}://${role}:${pw}@127.0.0.1:${pgPort}/${db}`;
  const derived = {
    WORKSPACE_DATABASE_URL: pg("delir_workspace", ops.DELIR_WORKSPACE_PASSWORD, "workspace"),
    CANONICAL_DATABASE_URL: pg("delir_app", ops.DELIR_APP_PASSWORD, "delir"),
    CANONICAL_MIGRATOR_URL: pg("delir_migrator", ops.DELIR_MIGRATOR_PASSWORD, "delir"),
    CANONICAL_WORKER_URL: pg("delir_worker", ops.DELIR_WORKER_PASSWORD, "delir"),
    MEM0_DATABASE_URL: pg("delir_mem0", ops.DELIR_MEM0_PASSWORD, "mem0", "postgresql"),
    NEO4J_URL: `bolt://127.0.0.1:${ops.NEO4J_BOLT_PORT || "7687"}`,
    NEO4J_PASSWORD: ops.NEO4J_PASSWORD,
    DOCLING_SERVE_URL: `http://127.0.0.1:${ops.DOCLING_PORT || "5001"}`,
    // Le code (grafo, piano, Mem0) girano anche in sviluppo: provare il prodotto
    // con le code spente non dice niente. Il costo lo tengono basso la quiete
    // prima di ricostruire il piano e Mem0 che salva i fatti senza estrarli.
    // Chi le vuole spente mette WORKERS_IN_PROCESS=false nel .env alla radice.
  };
  const env = { ...process.env };
  for (const [key, value] of Object.entries(derived)) {
    if (value && !(key in process.env) && !(key in rootEnv)) env[key] = value;
  }
  // L'origine vera del frontend va sempre ammessa: la porta la sceglie lo script.
  const origins = `http://127.0.0.1:${frontendPort},http://localhost:${frontendPort}`;
  const configured = process.env.DELIR_CORS_ORIGINS ?? rootEnv.DELIR_CORS_ORIGINS;
  env.DELIR_CORS_ORIGINS = configured ? `${configured},${origins}` : origins;
  return env;
}

async function main() {
  requireTool("uv", ["--version"], "https://docs.astral.sh/uv/ (poi `uv sync --locked`)");
  if (!existsSync(path.join(ROOT, "frontend", "node_modules"))) {
    log("installo le dipendenze del frontend (npm ci)");
    run("npm", ["ci", "--legacy-peer-deps", "--no-audit", "--no-fund"], {
      cwd: path.join(ROOT, "frontend"),
    });
  }
  log("allineo le dipendenze Python a uv.lock");
  run("uv", ["sync", "--locked"]);

  ensureOpsEnv();
  const ops = parseEnvFile(OPS_ENV);
  const missing = [
    "DELIR_WORKSPACE_PASSWORD", "DELIR_APP_PASSWORD", "DELIR_MIGRATOR_PASSWORD",
    "DELIR_WORKER_PASSWORD", "DELIR_MEM0_PASSWORD", "NEO4J_PASSWORD",
  ].filter((key) => !ops[key]);
  if (missing.length) fail(`in ops/.env mancano: ${missing.join(", ")} (vedi ops/.env.example)`);
  const rootEnv = parseEnvFile(ROOT_ENV);

  if (!args.has("--no-stack")) {
    requireTool("docker", ["compose", "version"], "installa Docker Desktop o Docker Engine con Compose");
    log("accendo lo stack dati DEV (Postgres, Neo4j, Docling)");
    run("docker", [
      // Percorsi relativi (cwd = ROOT): con shell:true su Windows un percorso
      // assoluto con spazi verrebbe spezzato.
      "compose", "-p", "ops", "--env-file", "ops/.env",
      "-f", "ops/docker-compose.yml",
      "up", "-d", "--wait", "--wait-timeout", "300",
    ]);
  }

  const backendPort = await freePort(8000);
  const frontendPort = await freePort(3030);
  const env = backendEnv(ops, rootEnv, frontendPort);

  if (!args.has("--no-migrate")) {
    log("porto a head i database (canonical + workspace)");
    run("uv", ["run", "python", "-m", "scripts.migrate"], { env });
  }

  const children = [
    spawn("uv", [
      "run", "uvicorn", "backend.app:app",
      "--host", "127.0.0.1", "--port", String(backendPort), "--reload",
    ], { cwd: ROOT, env, stdio: "inherit", shell: IS_WINDOWS, detached: !IS_WINDOWS }),
    spawn("npm", [
      "--prefix", "frontend", "run", "dev", "--",
      "--host", "127.0.0.1", "--port", String(frontendPort), "--strictPort",
    ], {
      cwd: ROOT,
      env: { ...process.env, VITE_API_BASE_URL: `http://127.0.0.1:${backendPort}` },
      stdio: "inherit",
      shell: IS_WINDOWS,
      detached: !IS_WINDOWS,
    }),
  ];

  log(`backend  http://127.0.0.1:${backendPort}/  (pronto: /health/ready)`);
  log(`frontend http://127.0.0.1:${frontendPort}/`);

  let stopping = false;
  const stop = (code = 0) => {
    if (stopping) return;
    stopping = true;
    for (const child of children) {
      if (child.exitCode !== null) continue;
      // Su Windows il figlio e' la shell: kill() lascerebbe vivi uvicorn e Vite.
      if (IS_WINDOWS) spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" });
      // Altrove ogni figlio ha il suo gruppo: si ferma il gruppo, non solo npm
      // (che lascerebbe Vite vivo sulla porta).
      else {
        try {
          process.kill(-child.pid, "SIGTERM");
        } catch {
          child.kill();
        }
      }
    }
    process.exitCode = code;
  };
  process.on("SIGINT", () => stop(0));
  process.on("SIGTERM", () => stop(0));
  // I figli hanno il loro gruppo: chiudere il terminale non li raggiunge piu'.
  if (!IS_WINDOWS) process.on("SIGHUP", () => stop(0));
  for (const child of children) {
    child.on("error", (error) => {
      log(`processo non avviato: ${error.message}`);
      stop(1);
    });
    child.on("exit", (code) => {
      if (!stopping) log("un processo si e' fermato: fermo anche l'altro");
      stop(code ?? 1);
    });
  }
}

main().catch((error) => fail(error instanceof Error ? error.message : String(error)));
