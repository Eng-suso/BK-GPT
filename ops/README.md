# Stack dati — DeliR ("Cervello DeliR")

Un solo `docker-compose` (INV-3): **Postgres** (canonical, INV-1) + **Neo4j
Community** (projection grafo tipizzato). **Mem0 OSS** non è un servizio: è una
libreria in-process nel backend, col vector store nel database `mem0`.

Tutto su `127.0.0.1`. Sulla macchina di produzione ([aws.md](aws.md)) resta sulla rete docker interna,
mai sulla `:443`; l'accesso passa dal gateway applicativo (INV-9).

## Avvio

```bash
cd ops
cp .env.example .env          # cambia TUTTE le password
docker compose up -d
```

Al primo avvio del volume Postgres girano, come superuser:
- `postgres/init/00-bootstrap.sh` — ruoli `delir_migrator` / `delir_app` /
  `delir_worker`, ownership schema `public`, estensioni `vector` + `pg_trgm`
- `postgres/init/01-mem0.sh` — ruolo `delir_mem0`, database `mem0` che possiede,
  estensioni in quel db
- `postgres/init/02-workspace.sh` — ruolo `delir_workspace`, database
  `workspace` che possiede (stato operativo: clienti/progetti/processi/BPMN/
  simulazioni + cronologia chat + indice memoria episodica + checkpoint
  LangGraph); con `DELIR_WORKSPACE_APP_PASSWORD` anche `delir_workspace_app`, il
  ruolo dell'app in produzione: legge e scrive righe, non può togliere la RLS

Gli script di inizializzazione girano solo alla creazione del volume: su un volume nato prima di `delir_workspace_app`
il ruolo va creato a mano con l'SQL di `postgres/init/02-workspace.sh`, più, per le tabelle che ci sono già,
`GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public` e `GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public` a quel ruolo. Non
eliminare il volume DEV per rieseguirli: prima serve un piano di migrazione o
di ripristino dei dati.

Per STAGING locale e PROD-SIM isolati, vedere [local-release.md](local-release.md).

## Stack di test (pytest)

```bash
cd ops
docker compose -f docker-compose.test.yml up -d --wait   # Postgres :55301, Neo4j :7688, in tmpfs
```

pytest non usa mai lo stack di sviluppo: `tests/conftest.py` sposta sulle porte
di test i DSN presi dal `.env` e applica le migrazioni a inizio sessione. Senza
lo stack di test acceso pytest si ferma con un messaggio. Prima i test
scrivevano nel database di sviluppo, e il worker mem0 mandava poi le loro
fixture a OpenAI all'avvio dell'app.

In sviluppo i worker delle code sono spenti (`WORKERS_IN_PROCESS=false` nel
`.env`): accenderli significa svuotare le code, e `mem0` spende token per riga.

## Ruoli Postgres (INV-6)

| Ruolo | Uso | Privilegi |
|---|---|---|
| `delir_super` | solo entrypoint + bootstrap | superuser (mai usato dall'app) |
| `delir_migrator` | Alembic e script di riparazione; in produzione solo il servizio `migrate` | owner schema `public`, `NOCREATEROLE` |
| `delir_app` | backend | solo DML, `NOBYPASSRLS`, non-owner; su `graph_outbox`/`mem0_projection_log` solo `INSERT`; lo stato delle proprie code dalle viste `v_app_*` (0021), mai il payload |
| `delir_worker` | worker delle code; in produzione solo il servizio `worker` | solo `SELECT/UPDATE` sulle due code |
| `delir_mem0` | Mem0 OSS | owner del database `mem0` (isolato dallo schema canonical) |
| `delir_workspace` | stato operativo | owner del database `workspace` (isolato: churn alto; RLS per spazio di lavoro, 0047) |

`delir_app` non possiede le tabelle → `FORCE ROW LEVEL SECURITY` (0005) vale anche per lui.

## Migration

Due tracce Alembic separate:

| | script | ruolo | contenuto |
|---|---|---|---|
| **canonical** | `alembic.ini` / `migrations/` | `delir_migrator` | schema `delir` (RLS, funzioni, pgvector) — scritto a mano |
| **workspace** | `alembic_workspace.ini` / `migrations_workspace/` | `delir_workspace` | database `workspace` — `metadata.create_all` dai modelli |

```bash
export CANONICAL_MIGRATOR_URL="postgresql+psycopg://delir_migrator:<pw>@127.0.0.1:55432/delir"
export WORKSPACE_DATABASE_URL="postgresql+psycopg://delir_workspace:<pw>@127.0.0.1:55432/workspace"
uv run alembic upgrade head
uv run alembic -c alembic_workspace.ini upgrade head
```

La traccia workspace la applica anche da sola l'app allo startup
(`local_store.ensure_schema()` nel lifespan). I checkpoint LangGraph
(`checkpoint_*`) li crea `PostgresSaver.setup()`, fuori Alembic.

## Config app (`.env` alla root del repo)

```
WORKSPACE_DATABASE_URL=postgresql+psycopg://delir_workspace:<pw>@127.0.0.1:55432/workspace
CANONICAL_DATABASE_URL=postgresql+psycopg://delir_app:<pw>@127.0.0.1:55432/delir
CANONICAL_MIGRATOR_URL=postgresql+psycopg://delir_migrator:<pw>@127.0.0.1:55432/delir
CANONICAL_WORKER_URL=postgresql+psycopg://delir_worker:<pw>@127.0.0.1:55432/delir
MEM0_DATABASE_URL=postgresql://delir_mem0:<pw>@127.0.0.1:55432/mem0
MEM0_LLM_MODEL=gpt-4o-mini      # override se il tuo account OpenAI non ce l'ha
NEO4J_PASSWORD=<pw>             # = NEO4J_PASSWORD in ops/.env
```

**Niente SQLite.** `WORKSPACE_DATABASE_URL` è **obbligatoria**: senza, l'app
non parte. Il database `workspace` tiene lo stato operativo (workspace,
cronologia chat, indice memoria episodica + testo grezzo episodi) **e i
checkpoint LangGraph** (`PostgresSaver`). La history interna di Mem0 è
in-memory (`MEM0_HISTORY_DB_PATH=:memory:`, default).

`data/episodic/sources/*.md` resta solo come **cache** su disco: il testo
autoritativo degli episodi è in `sources.content`. Un host nuovo non ha
bisogno di quei file.

Migrazione una tantum dai vecchi file SQLite:

```bash
WORKSPACE_DATABASE_URL=... uv run python -m scripts.migrate_local_sqlite_to_pg --truncate
```

La custodia grezza degli episodi (`data/episodic/sources/*.md`) è su disco,
non nel DB: su un host nuovo va sincronizzata a parte (`rsync data/episodic/`).

L'app tocca il canonical solo via `backend.db.canonical_session(consultant_id, client_id)`
(imposta il contesto RLS). Mem0 solo via `backend.memory.mem0_client.get_memory()`.

## Stato — schema canonical (migration 0001-0010) ✅

| | |
|---|---|
| 0001 | funzioni contesto `app_consultant_id`/`app_client_id`, `set_updated_at`, backbone `consultant → client → project → process`, grant `delir_app` |
| 0002 | `kg_source` (provenance) · `kg_chunk` (`vector(1536)` + HNSW + tsvector) |
| 0003 | `semantic_memory` / `episodic_memory` / `procedural_memory` — scope `client\|consultant`, lifecycle, `guardrail_status` + gate, provenance |
| 0004 | `graph_outbox` + `mem0_projection_log` (delir_app solo INSERT) + view `v_projection_backlog` |
| 0005 | RLS `ENABLE`+`FORCE` su tenant tables; `consultant` solo `ENABLE` |
| 0006 | catalogo struttura KG L1: `kg_entity` / `kg_relation` / `kg_claim` / `kg_gap` / `kg_contradiction` / `kg_impact` + RLS + trigger. Mappa PG→Neo4j in `backend/memory/knowledge_graph/catalog.py` |
| 0007 | ponte workspace Postgres → canonical (`workspace_id`, seed consulente di default) |
| 0008 | dedup `kg_entity`/`kg_relation` su indice unique PARZIALE `WHERE client_id IS NOT NULL` (fix review) |
| 0009 | `delir_worker` può potare (DELETE) le righe processate delle due code |
| 0010 | `procedural_memory`: contatori `used_count` / `outcome_*` / `last_used_at` / `last_outcome_at` (L2 P7.4) |
| 0011 | entity resolution (P2): HNSW coseno parziale su `kg_entity.embedding`, GIN trigram su `lower(canonical_name)`, GIN su `aliases` |
| 0012 | unique key canonical allineate allo scope: `workspace_id` per consultant, `kg_source.content_hash` per client |
| 0013 | `kg_ingest_queue` (P5): coda di ingestione asincrona dell'evidenza (payload = kwargs di `write_evidence`) + RLS strict-client + grant CRUD a `delir_app` |
| 0017 | backoff per riga (`next_attempt_at`, `throttled_count`) sulle due code di proiezione + CHECK `graph_outbox.payload->>'kind'` (`NOT VALID`) + `graph_outbox_dead_letter` |

Test: `tests/evals/l0_deterministic/test_canonical_rls.py` (8) + `tests/evals/l0_deterministic/test_kg_catalog.py` (lint B+ + 1 caso RLS), skip senza le due DSN.

## Mem0 OSS ✅

`backend/memory/mem0_client.py` — `mem0.Memory` in-process, vector store = db
`mem0` (pgvector), LLM + embedder = OpenAI, telemetria off, `custom_instructions`
per non tradurre. Niente graph store (il grafo è Neo4j). Disattivato in silenzio
se `MEM0_DATABASE_URL` non è configurata.

Scope oggi = consultant-level (`mem0_user_id`). Lo scope per cliente arriva con
la migrazione della memoria canonica (INV-13).

## Pipeline di proiezione (P1) — porta di scrittura + worker ✅

**Grafo:** `backend/memory/knowledge_graph/canonical.py` — `write_entity` /
`write_relation` / `write_process_node` / `write_claim` / `write_gap` /
`write_contradiction` / `write_impact`. INSERT tabella + riga `graph_outbox`
(payload B+-safe, `assert_projectable`) nella stessa TX. Archi strutturali
(`HAS_CLAIM`, `BLOCKS`, `AFFECTS`, `BETWEEN`) emessi insieme al nodo.
`backend/workers/graph_worker.py` (ruolo `delir_worker`) drena l'outbox →
`projector.py` (MERGE idempotenti). `neo4j_store.purge_client()` per INV-10.

**Mem0:** `backend/memory/canonical_memory.py` — `write_semantic_memory` /
`write_episodic_memory`. INSERT tabella + riga `mem0_projection_log` nella
stessa TX. `backend/workers/mem0_worker.py` drena → Mem0 OSS (`add`/`update`/
`delete`), scrive indietro `mem0_memory_id`.

**Ingestione async (P5):** `backend/workers/ingest_worker.py` — drena
`kg_ingest_queue` e chiama `canonical.write_evidence(**payload)` (chunk +
embedding + entity resolution + write atomico) **fuori dal giro dell'agente**.
Gira come `delir_app` (`canonical_database_url`): a differenza degli altri due
worker deve eseguire la DML di dominio. Ciclo riga: `pending` → (claim)
`processing` → `done` | `failed` (dopo 5 tentativi). Un `processing` appeso
> 30 min torna `pending`. Il tool evidenza accoda e ritorna subito
(`canonical_write.queued = true`, `job_id`). `KG_INGEST_ASYNC=false` → write
sincrono nel tool call (comportamento pre-P5).

**Avvio dei worker.** Di default l'app li fa girare in-process: il lifespan
FastAPI avvia tre task di background (`backend/workers/supervisor.py`) —
ingest + graph + mem0 — che drenano le code, loggano il backlog ogni ~2 min e
potano le righe processate > 14 giorni ogni ora. Nessun processo separato.

In produzione girano nel servizio `worker` (`python -m backend.workers.canonical_worker`): l'app non ha la password
di `delir_worker` (SEC-11).
`FOR UPDATE SKIP LOCKED` rende sicuro anche farli girare in parallelo.

```bash
uv run python -m backend.workers.ingest_worker  # loop dedicato (delir_app)
uv run python -m backend.workers.graph_worker   # loop dedicato (delir_worker)
uv run python -m backend.workers.mem0_worker    # loop dedicato (delir_worker)
```

**Health + dead-letter.** `GET /v1/observability/queues` → `{pending, stuck}`
per coda (`kg_ingest_queue`, `graph_outbox`, `mem0_projection_log`; `stuck` =
falliti 5 volte), piu' `dead_letter` su `graph_outbox`. Ispezione / requeue delle
due code di proiezione:

```bash
CANONICAL_MIGRATOR_URL=... uv run python -m scripts.queue_admin list
CANONICAL_MIGRATOR_URL=... uv run python -m scripts.queue_admin show <id> [--queue mem0_projection_log]
CANONICAL_MIGRATOR_URL=... uv run python -m scripts.queue_admin requeue-stuck
CANONICAL_MIGRATOR_URL=... uv run python -m scripts.queue_admin purge-invalid [--apply]
```

**Tre esiti, non uno (0017).** Un job fallito non e' sempre la stessa cosa, e
trattarlo come tale era il difetto:

| esito | cosa succede | dove si vede |
|---|---|---|
| `permanent` | payload che il projector non sa applicare: esce dalla coda e va in `graph_outbox_dead_letter`, intero e col motivo | `dead_letter` |
| `throttled` | 429 del provider (tipico su `memory.add()` di Mem0): **non consuma tentativi**, sposta `next_attempt_at` onorando `Retry-After`; oltre `retry.THROTTLE_BUDGET` torna a consumarli | `pending`, "in attesa di backoff" |
| `transient` | guasto momentaneo (Neo4j giu', rete): consuma un tentativo, backoff esponenziale con jitter | `pending` → `stuck` dopo 5 |

Il payload dell'outbox si valida in tre punti, con la stessa regola
(`projector.validate_payload`): a chi accoda (`canonical._emit`,
`kg_resolve_entities._emit`), nel DB (CHECK della 0017) e nel worker. `stuck` e
`dead_letter` sono allarmi diversi: il primo puo' passare da solo, il secondo no.

Test: `tests/knowledge_graph/test_graph_projection.py`, `tests/memory/test_mem0_projection.py`,
`tests/server/test_queue_supervisor.py`, `tests/knowledge_graph/test_kg_ingest_queue.py` (P5: enqueue,
worker, retry/dead-letter, requeue stuck, + **E2E** tool → coda → ingest →
outbox → Neo4j → gateway).

## Scrittura KG sul canonical — cutover ✅

`manage_process_evidence` / `save_process_episode` / `index_process_evidence_graph`
/ `manage_project_evidence` scrivono il knowledge graph **solo** sul canonical
Postgres + outbox tramite `backend/memory/knowledge_graph/mirror.py` →
`canonical.write_evidence` (atomico). Il vecchio `store.py` LlamaIndex è
rimosso. Best-effort, mai un'eccezione verso l'agente; il risultato è nel
payload sotto `"canonical_write"`.

- `backend/memory/scope.py` — ponte "project-1"/"proc-1" (workspace Postgres) →
  `client`/`project`/`process` canonical, upsert idempotente su `workspace_id`
  (migration `0007`, che semina anche il consulente unico di default)
- `write_entity` / `write_relation` ora fanno `ON CONFLICT ... DO UPDATE`
  (idempotenti: la stessa entità/relazione menzionata più volte non duplica)

Test: `tests/knowledge_graph/test_canonical_mirror.py` — chiama il tool vero, verifica i
count del mirror e che l'entità/relazione sia arrivata su Neo4j via il worker.

**Semantic + episodic** (`semantic_store.py` / `episodic_store.py`): la add su
Mem0 resta sincrona e unica (mai due write della stessa memoria); il mirror
scrive la riga `semantic_memory` / `episodic_memory` canonical + una riga di
`mem0_projection_log` **già `applied_at`** con l'`mem0_memory_id` noto — il
worker non deve rifare nulla, è solo audit trail.

**Scope per cliente (INV-13)**: un episodio salvato con `project` risolve il
cliente via `canonical_scope.resolve(project)` e finisce in Mem0 con
`client_id` (uuid canonical) nei metadata + nella riga `episodic_memory` con
`scope='client'`. In lettura `search_episode_memory` / il chat progetto
risolvono il `client_id` (read-only, `canonical_scope.resolve_client_id`) e lo
passano a `gateway.memory_search`: recall = memorie consultant-level + quelle
di quel cliente, mai di altri. Best-effort: senza canonical → consultant-level.
La memoria semantica del consulente resta consultant-level per natura (il
plumbing `client_id` c'è comunque).

Test: `tests/memory/test_semantic_episodic_mirror.py`, `tests/memory/test_client_scoped_recall.py`.
Nota: i test che assertano un marker nel recall Mem0 sono fragili se il DB
`mem0` di dev è pieno di memorie di run precedenti — `TRUNCATE delir_memories,
delir_memories_entities` quando serve.

## Lettura — gateway INV-9 ✅

`backend/memory/gateway/` (il pacchetto, una facciata) è l'unico punto di lettura del cervello. Nessun
tool interroga Neo4j / Postgres-KG / Mem0 direttamente.

- **`graph_retrieve`** (grafo tipizzato, retrieval ibrido P3) — usato da
  `retrieve_process_graph_context` / `retrieve_project_graph_context`:
  (1) seed lessicale su `kg_entity.canonical_name` (RLS per client);
  (2) seed vettoriale — embedding della query → cosine su `kg_chunk` (RLS) →
  `source_id` dei chunk → entità con quella provenance;
  (3) fusione RRF dei due ranking;
  (4) espansione k-hop in Neo4j filtrata per `client_id`;
  (5) idratazione dei nomi da Postgres.
  Payload sotto `"knowledge_graph"` con `matches` (triple) + `chunks`
  (contesto testuale più vicino), status `ok|empty|not_configured|error`.
- **`memory_search`** (recall Mem0) — `semantic_store.search_consultant_memory`
  (e quindi `search_bpmn_preferences`, `episodic_store.search_episode_memory`,
  la route `/memory`) passa da qui. `user_id` Mem0 mappato dal `consultant_id`
  (oggi mono-consulente locale); post-filtro per `client_id` sui metadata: le
  memorie consultant-level restano visibili ovunque, quelle client-scoped solo
  nel loro cliente. Status `ok|empty|not_configured|error`.
- **`workspace_read`** (stato operativo) — snapshot scoped della workspace
  Postgres (SoT operativa, INV-8): project + processi + sources/decisions,
  filtrati per `process_ids` (le righe project-level senza `process_id`
  restano). Usato da `retrieve_project_graph_context` per il grounding.
  Status `ok|not_found`.

Se canonical / Neo4j / Mem0 non sono configurati il gateway torna uno status
esplicito e i tool restano funzionanti sul resto.

Test: `tests/knowledge_graph/test_gateway.py`, `tests/memory/test_gateway_memory.py`,
`tests/knowledge_graph/test_gateway_workspace.py`, `tests/knowledge_graph/test_kg_vector_retrieval.py`.

**Gateway INV-9 completo** (`graph_retrieve` + `memory_search` + `workspace_read`).

## Ingestione vettoriale KG — P3 ✅

Se un tool evidence passa `raw_content`, il mirror lo gira a
`canonical.write_evidence(source_text=...)` che:
- registra una `kg_source` (provenance, dedup su `content_hash`);
- splitta il testo in chunk (~1600 char, overlap 200) e li embedda
  (`backend/memory/embeddings.py`, contract v1 = `text-embedding-3-small` /
  1536, INV-4). Senza `OPENAI_API_KEY` i chunk entrano comunque, `embedding`
  NULL (tsvector di fallback);
- mette il `source_id` nei `source_ids` di ogni nodo scritto (provenance
  che il seed vettoriale usa per risalire dalle chunk alle entità).

`kg_source` / `kg_chunk` sono Postgres-only: NON vengono proiettati su Neo4j
(sono l'indice vettoriale, non struttura del grafo).

## Stato L1 (process-consulting per progetto) — solido ✅

Loop completo e non presidiato: evidence tool → `mirror` → **`kg_ingest_queue`**
(P5) → `ingest_worker` → `write_evidence` (atomico, + `kg_source`/`kg_chunk`) →
`graph_outbox` → `graph_worker` → Neo4j; lettura via `gateway.graph_retrieve`
(ibrido lessicale+vettoriale+RRF). Il tool ritorna subito, il lavoro pesante è
async. Memoria episodica client-scoped. Backlog visibile, dead-letter
ispezionabile, code potate da sole. Stato operativo su Postgres.

## L2 — learning loop (memoria procedurale canonica) ✅

Ciclo: episodio → pattern extraction → candidate → guardrail → playbook `active`
→ runtime (accanto alle repo-skill, INV-12) → usage/outcome → auto-deprecate.
Le skill spedite restano repo/git; i playbook appresi sono Postgres
(`procedural_memory`).

| Fase | Cosa | File |
|---|---|---|
| P7.1 | write/promote/deprecate/get + guardrail (PII + nomi cliente per scope consultant) + `gateway.procedural_retrieve` (ranking lessicale, scope via RLS) + tool `manage_consultant_playbook` + iniezione runtime `playbook_context` | `backend/memory/canonical_memory.py`, `backend/memory/procedural/{guardrail,playbook_context}.py`, `backend/memory/gateway.py`, `backend/toolsets/memory.py` |
| P7.2 | pattern extraction episodi → candidate `scope='client'` (`derived_from`, dedup sul set esatto). LLM iniettabile | `backend/memory/procedural/extraction.py`, tool `extract_playbook_from_episodes` |
| P7.3 | generalizzazione client → consultant (riscrittura, non copia): nuovo candidate consultant-scoped, il guardrail al promote blocca se resta un nome cliente | `canonical_memory.generalize_procedural`, `manage_consultant_playbook operation=generalize` |
| P7.4 | feedback: `used_count` a ogni iniezione + `record_playbook_outcome` (confidence = ratio smussato, auto-deprecate < 0.2 con ≥3 fallimenti) | migration `0010`, `manage_consultant_playbook operation=record_outcome` |

LLM task-scoped via `backend/llm_config.py` (`chat_openai_kwargs`), condiviso con
`process_understanding`.

Test: `tests/test_procedural_{memory,extraction,generalization,feedback}.py`
(gated `CANONICAL_*`; l'LLM di estrazione/generalizzazione e' fake nei test).

**P7.5 (proiezione Mem0 dei playbook) non fatto di proposito**: il retrieval SQL
di `procedural_retrieve` basta per il runtime, e proiettare su Mem0 aggiungerebbe
il costo di tenere in sync deprecation/versioning. `mem0_projection_log` accetta
gia' `memory_kind='procedural'` se in futuro serve il recall semantico.

## Entity resolution — P2 ✅

`backend/memory/knowledge_graph/entity_resolution.py`. Prima di scrivere il
pacchetto di evidenza, `canonical.write_evidence` chiama
`entity_resolution.plan_resolution(...)` che, per ogni nome entita', decide se
e' gia' rappresentato da una `kg_entity` dello stesso cliente:

1. **esatto** — `canonical_name` o un `alias` coincide (whitespace + `lower()`,
   stessa normalizzazione di Postgres). Deciso senza LLM.
2. **shortlist** — `pg_trgm` su `lower(canonical_name)` + coseno su
   `kg_entity.embedding`. Solo recall: la calibrazione su embedding reali mostra
   che coseno/trigram sui nomi nudi NON decidono l'identita' (coppie distinte
   con token discriminante, "Segreto A"/"Segreto B", arrivano a 0.92 coseno).
3. **giudizio** — LLM `temperature=0` + `with_structured_output` (`_Verdict`
   Pydantic, output untrusted validato) decide l'identita'. Nessuna soglia
   fonde da sola. Senza LLM il resolver si ferma al livello 1 (match esatto).

**LLM propone, runtime dispone.** `plan_resolution` fa i read + le chiamate LLM
in una sua `canonical_session` read-only e la CHIUDE prima che `write_evidence`
apra la transazione del pacchetto: nessuna chiamata di rete sotto lock.
`write_entity` riceve il `ResolutionPlan` (`Match | None` per nome) e lo applica
in UPSERT deterministico — su match la riga esistente assorbe alias +
`source_ids` + `confidence` + backfill `embedding` e ne riusa id/tipo; se il
match e' sparito nel frattempo ricade sull'INSERT. Estremi di una relazione che
risolvono alla stessa entita' -> relazione saltata (CHECK `source <> target`).
Il seed lessicale del gateway matcha anche gli `aliases`. Flag
`settings.canonical_entity_resolution`.

`scripts/kg_resolve_entities.py` (come `delir_app`, `--apply`, default dry-run):
backfill dell'`embedding` sulle righe pre-P2 + **sweep** che rifonde i doppioni
gia' nel grafo (relazioni ripuntate sul survivor, loser `deprecated` con
`supersedes_id` → survivor, nodo rimosso da Neo4j via outbox).

Test: `tests/knowledge_graph/test_entity_resolution.py` — livelli esatto/trgm/coseno/LLM
(fake), `TestWriteEvidenceResolution` (due interviste, sinonimo, un'entita'
sola), `TestSweep` (grafo sporco → rifuso + Neo4j).

## Non ancora fatto

- `semantic_store.py` / `episodic_store.py`: la add su Mem0 resta autoritativa,
  il canonical è mirror audit-only. Ridurli a canonical-first.
- memoria **semantica** client-scoped (l'episodica c'è; la semantica del
  consulente è consultant-level per natura, manca un writer client-scoped)
- **L3** — flusso di ingestione documenti KB cliente (`kg_source`/`kg_chunk`
  ci sono, manca l'upload → chunk → grafo dedicato)
- reranker sul risultato ibrido (oggi RRF puro, nessun cross-encoder)

## Produzione (pilota, una VM)

Un'immagine sola (`Dockerfile` alla radice): frontend compilato + backend.
Sulla VM si avvia il compose dei dati con l'overlay di produzione:

```bash
cd ops
cp .env.example .env    # cambia TUTTO; password solo lettere e cifre
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps   # app "healthy"
curl -s http://127.0.0.1:8000/health/ready
```

Sulla macchina da 32 GB (`r7g.xlarge`) a ogni comando si aggiunge `-f docker-compose.32gb.yml`: più memoria ai servizi e
limiti più alti per gli event log, nient'altro. Senza, valgono i limiti per 16 GB.

| Cosa | Dove |
|---|---|
| Migrazioni | servizio `migrate`: `python -m scripts.migrate` (entrambe le tracce, sotto advisory lock), poi esce. `app` e `worker` partono solo se e' andato bene; `docker compose logs migrate` dice perche' no. L'app non migra (`RUN_MIGRATIONS_ON_STARTUP=false`) |
| Password del database | `delir_migrator` solo in `migrate`, `delir_worker` solo in `worker` (SEC-11). `delir_app` e `delir_mem0` in `app` e `worker`; `delir_workspace` in tutti e tre: se l'app e' compromessa si cambiano queste tre. `queue_admin` e `kg_reproject` si lanciano a mano, mai dal container dell'app |
| Code del canonical | servizio `worker` (ingestion, Neo4j, Mem0). Fermo o bloccato: `docker compose ps` lo dice `unhealthy`, il pannello Stato mostra `canonical_worker:stopped` o `stalled`. Il pannello conta solo le code di chi guarda: per tutti, `queue_admin list` |
| Processi | un solo worker uvicorn: i lock dei turni di chat sono in memoria (B4) |
| File caricati | volume `delir_appdata` → `/app/data`. Va nel backup insieme ai tre database |
| Lettura dei file | `file-reader`: apre i file dei clienti senza segreti e senza rete verso i database (SEC-21). Prova: `ops/container_check.sh` |
| Uscita verso Internet | la rete `default` non ne ha una. `app` e `worker` passano da `egress`, che apre solo gli host di `DELIR_EGRESS_ALLOWED_HOSTS` (SEC-25); il backup sta su `outside` per S3. Un rifiuto si legge in `docker compose logs egress`. `cloudflared`, se gira in un container, va messo su **entrambe** le reti: `default` per l'app, `outside` per Cloudflare, con `gw_priority: 1` su questa. Serve Docker 28 o piu' recente |
| Limiti di richieste | per account e per indirizzo (`backend/rate_limits.py`, SEC-26), sempre accesi in produzione. Contano l'indirizzo di `DELIR_CLIENT_IP_HEADER`: `CF-Connecting-IP` con Cloudflare, `X-Forwarded-For` con un bilanciatore AWS. Un limite raggiunto si legge nei log dell'app: "limite di richieste raggiunto" |
| Log | senza testi dei clienti (`backend/private_logs.py`): di un errore resta il tipo e la riga di codice. Al massimo 50 MB per servizio, poi Docker toglie i piu' vecchi. Le tracce locali (tempi e token) durano 30 giorni |
| Simulazioni | `prosimos` (runner di `ops/prosimos/runner`), 2 worker, solo rete interna |
| Memoria | ogni servizio ha un tetto, totale 13,2 GB su 16 oppure 25,4 su 32, `migrate` esclusa (`tests/server/test_prod_compose.py`) |
| Salute | `/health` = processo vivo; `/health/ready` = database raggiungibili e a head |
| Tenant | `DELIR_TENANT_ID` e' sia il default sia l'unico ammesso: un altro tenant riceve 403 |

**Attenzione sulla macchina di sviluppo:** non avviare questo overlay da solo.
Riusa i nomi e i volumi DEV. Per prove locali usare sempre l'overlay isolato e
la configurazione validata di [local-release.md](local-release.md).

Aggiornamento: `git pull` + lo stesso `up -d --build`. Il container vecchio si
ferma prima che parta il nuovo (pochi secondi di interruzione): per un
consulente e' accettabile, il rilascio senza interruzione e' Kamal (A5).
