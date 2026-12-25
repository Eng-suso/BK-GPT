import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AliasChoices, BeforeValidator, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.private_logs import keep_customer_text_out


class Settings(BaseSettings):
    openai_api_key: str | None = None
    # GPT-6 Luna: il modello di conversazione e di ogni compito che non ne sceglie
    # un altro (Haiku per i compiti piccoli: LLM_TASK_MODELS_JSON).
    openai_model: str = "gpt-6-luna"
    # Un endpoint compatibile OpenAI al posto di api.openai.com, per i client di
    # chat. In produzione resta vuoto: lo impostano i test che girano su un
    # modello gratuito o economico (Gemini, Ollama), vedi `tests/live_llm.py`.
    openai_base_url: str | None = None
    # Dove vanno embedding, trascrizione e memoria, che non seguono `openai_base_url`.
    # Vuoto = OpenAI. Lo imposta solo il test di carico, verso il suo modello finto.
    openai_platform_url: str = ""
    # `prompt_cache_key` di OpenAI per compito (backend/llm_config.py): alza il
    # riuso della cache dei prompt fra persone diverse. Spento da solo quando
    # OPENAI_BASE_URL punta a un altro fornitore.
    llm_prompt_cache_key: bool = True
    # Claude (Anthropic), per i compiti del gateway che lo scelgono in
    # `llm_task_models_json`. Senza chiave un compito su Claude non parte, e lo
    # dice: non ricade in silenzio su un altro fornitore.
    anthropic_api_key: str | None = None
    # Il modello di un compito, quando non e' quello di conversazione: JSON
    # {"retrieval_rerank": "claude-haiku-5-5"}. Vedi backend/llm/tasks.py.
    llm_task_models_json: str = ""
    openai_transcription_model: str = "gpt-4o-transcribe-diarize"
    openai_live_transcription_model: str = "gpt-realtime-whisper"
    # Lingua attesa dell'audio (ISO-639-1). Passata all'API su entrambi i path e
    # usata dal guard in backend/services/transcription.py per scartare i pezzi
    # che tornano comunque in un altro alfabeto.
    openai_transcription_language: str = "it"
    # Termini di dominio aggiuntivi, separati da virgola, in coda a
    # DEFAULT_KEYWORDS. Li legge solo un modello che supporta keywords/prompt.
    openai_transcription_keywords: str = ""
    # 0 = decoding deterministico: meno parlato inventato sui silenzi.
    openai_transcription_temperature: float = 0.0
    # Timeout della singola chiamata di trascrizione REST. Un file da 25 MB con
    # diarizzazione ci mette minuti: sotto questo valore si tronca il lavoro,
    # non la latenza.
    openai_transcription_timeout_seconds: float = 300.0
    # VAD server-side sul path live. Il default API per il silenzio e' 500 ms:
    # in un'intervista chiude il turno dentro una pausa di riflessione e spezza
    # la frase in due chunk decodificati separatamente.
    openai_live_vad_silence_ms: int = 800
    openai_live_vad_prefix_padding_ms: int = 300
    openai_live_vad_threshold: float = 0.5

    tavily_api_key: str | None = None

    mem0_api_key: str | None = None
    mem0_user_id: str = "local-consultant"

    # --- Mem0 OSS self-hosted (D1) ---------------------------------------
    # DSN del database mem0 isolato (ruolo delir_mem0). Vuoto = Mem0 disattivato.
    mem0_database_url: str | None = None
    mem0_collection: str = "delir_memories"
    # history interna di Mem0 (change-log ADD/UPDATE/DELETE): in-memory, niente
    # file su disco. Le memorie vere stanno in pgvector, non qui.
    mem0_history_db_path: str = ":memory:"
    # modello per l'estrazione fatti di Mem0: serve JSON mode. Lo stesso della
    # chat, cosi' il listino ha un prezzo solo e nessuna riga si conta al prezzo
    # di ripiego.
    mem0_llm_model: str = "gpt-6-luna"
    # Estrazione fatti su un endpoint compatibile OpenAI diverso da api.openai.com
    # (Gemini, Ollama), per lavorare dati di test senza spendere la chiave vera.
    # L'embedder resta sempre OpenAI: lo schema pgvector e' fisso a 1536
    # dimensioni (INV-4, vedi tests/live_llm.py), un altro provider le romperebbe.
    mem0_llm_base_url: str | None = None
    # Chiave per mem0_llm_base_url. Vuota = usa openai_api_key (comportamento
    # pre-esistente, stesso provider per estrazione ed embedding).
    mem0_llm_api_key: str | None = None
    mem0_embedder_model: str = "text-embedding-3-small"
    # Soglia di similarita' del recall (Mem0 `search(threshold=...)`). Il default
    # della libreria e' 0.1: con quella, qualunque memoria vagamente vicina entra
    # nel contesto e viene riferita al consulente come un suo fatto. Alzarla e' il
    # confine fra "ricordo" e "somiglianza".
    memory_recall_threshold: float = 0.35
    # Un fatto durevole confermato dal consulente si salva verbatim (`infer=False`):
    # con l'inferenza attiva Mem0 riscrive la frase, la spezza in piu' memorie e
    # puo' cancellarne di vecchie che ritiene in conflitto. Per un profilo che il
    # consulente si aspetta di rileggere identico e' esattamente cio' che non deve
    # succedere. False solo per tornare al comportamento pre-fix.
    memory_verbatim_facts: bool = True

    # --- stato operativo su Postgres (workspace / chat / checkpoint / episodic) --
    # DSN come ruolo delir_workspace_app (solo righe, non puo' togliere la RLS).
    # OBBLIGATORIA: senza, l'app non parte. Niente fallback SQLite.
    workspace_database_url: str | None = None
    # DSN come ruolo delir_workspace (owner del database `workspace`). Usata solo dalle
    # migrazioni; vuota in sviluppo, dove `workspace_database_url` e' gia' l'owner.
    workspace_migrator_url: str | None = None
    # Dove stanno i file originali delle fonti. Vuoto: `data/` nella radice
    # del progetto, qualunque sia la cartella da cui parte il processo
    # (backend/workspace_services/blob_store.py).
    source_storage_root: str | None = None

    # --- canonical Postgres (piano "Cervello DeliR", P0) ------------------
    # DSN come ruolo delir_app (solo DML, NOBYPASSRLS, non-owner). Usata dall'app.
    canonical_database_url: str | None = None
    # DSN come ruolo delir_migrator (owner dello schema). Usata solo da Alembic.
    canonical_migrator_url: str | None = None
    # DSN come ruolo delir_worker (drena solo le due code). Usata dai worker outbox.
    canonical_worker_url: str | None = None
    # consulente unico per l'MVP self-hosted; seed in migration 0007
    default_consultant_id: str = "3fcba7a0-4e34-59ed-9937-6879896bbdad"
    # specchia i write dei toolset (project_memory/process_memory) sul canonical
    # oltre al vecchio store; no-op se canonical_database_url non e' configurata
    canonical_ingest_mirror: bool = True
    # P2: prima di inserire una kg_entity, cerca un'entita' gia' nota che sia la
    # stessa cosa (match esatto -> candidati fuzzy -> giudizio LLM). False =
    # solo dedup per nome esatto (comportamento pre-P2).
    canonical_entity_resolution: bool = True
    # P3.2: dopo la fusione RRF, un giudice LLM riordina i chunk di contesto di
    # graph_retrieve per rilevanza alla query. Off di default: aggiunge una
    # chiamata LLM (~1-2s) sul path di grounding dell'agente.
    retrieval_rerank_enabled: bool = False
    # GR-02: l'espansione k-hop di graph_retrieve non attraversa un nodo con piu'
    # archi di cosi' (come estremo del path si', come nodo intermedio no). Un hub
    # intermedio moltiplica i path senza portare fatti vicini alla query.
    graph_expand_degree_cap: int = 100
    # GR-01: oltre quest'eta' della riga piu' vecchia ancora in graph_outbox, o con
    # righe nel dead-letter, graph_retrieve dichiara che il grafo e' indietro.
    graph_staleness_warn_seconds: float = 60.0
    # P5: il tool evidenza accoda su kg_ingest_queue e ritorna subito; il lavoro
    # pesante (embedding + entity resolution + write) lo fa
    # backend/workers/ingest_worker.py. False = write sincrono nel tool call.
    kg_ingest_async: bool = True
    # Quanto il piano di un processo aspetta, dopo l'ultima fonte salvata, prima
    # che il worker lo ricostruisca. Ogni fonte nuova sposta l'attesa in avanti:
    # cinque interviste caricate una dopo l'altra sono una ricostruzione sola,
    # non cinque (ognuna con unificazione e giudizio di qualita' pagati). Chi
    # chiede la bozza prima che l'attesa finisca non aspetta: «Genera BPMN»
    # ricostruisce subito il piano indietro, e la riga in coda poi lo trova
    # aggiornato senza chiamare il modello. 0 = ricostruzione subito.
    plan_rebuild_quiet_seconds: float = Field(default=90.0, ge=0)
    # Il tetto di quell'attesa, contato dalla prima fonte non ancora nel piano:
    # un import che aggiunge una fonte al minuto per un'ora non lascia il piano
    # indietro per un'ora.
    plan_rebuild_max_wait_seconds: float = Field(default=600.0, ge=0)
    # l'app drena graph_outbox + mem0_projection_log + kg_ingest_queue in task
    # di background. False se usi processi worker dedicati (`python -m backend.workers.*`).
    workers_in_process: bool = True
    # Il lettore delle fonti caricate (docling, openpyxl) gira in locale e non
    # spende token: resta acceso anche quando `workers_in_process` e' spento -
    # com'e' in sviluppo, per non far spendere il worker mem0. Spento, un PDF
    # caricato restava "In lettura" per sempre.
    source_worker_in_process: bool = True

    # --- Neo4j Community (projection grafo tipizzato, P0.5+) --------------
    neo4j_url: str = "bolt://127.0.0.1:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str | None = None

    langsmith_api_key: str | None = None
    langsmith_tracing: bool = False
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    langsmith_project: str = "BK-GPT"
    langsmith_provider: str = "openai"
    langsmith_model_name: str | None = None
    langsmith_tags: str = "delir"

    model_temperature: float = 1.0
    model_max_tokens: int = 4096
    # Timeout *minimo* della chiamata al modello: il pavimento per un input
    # corto. Per gli input lunghi lo alza `llm_config.timeout_for_input`.
    model_timeout_seconds: int = 45
    # Un'intervista di 4.000 caratteri non si estrae in 45 s: andava in timeout,
    # e il timeout veniva pagato e ritentato. Il timeout cresce con l'input
    # invece di essere una costante tarata sul caso breve.
    model_timeout_per_1k_chars: int = 15
    # Tetto: oltre questo non e' piu' lentezza, e' un compito che non finisce.
    model_timeout_max_seconds: int = 300
    # 0 = il client del provider non ritenta da solo, per i compiti task-scoped.
    # I retry dell'SDK erano invisibili (non lasciano traccia, non si contano) e
    # si moltiplicavano con quelli applicativi: 2 SDK x 2 per fonte x 5 di coda =
    # 20 tentativi per fonte. Li' ogni classe di guasto e' gia' classificata e
    # ritentata un livello piu' su, dove la si vede.
    #
    # La regola che divide i tre valori qui sotto: il retry dell'SDK si toglie
    # dove esiste gia' qualcosa che ritenta (una coda, un ciclo classificato), e
    # si tiene dove il guasto arriva direttamente a una persona che aspetta.
    # Vedi docs/llm-gateway-plan.md.
    model_max_retries: int = 0
    # Il turno di chat non ha una coda dietro: un rate limit transitorio
    # diventerebbe un errore in faccia al consulente a meta' conversazione.
    agent_max_retries: int = 1
    # Stessa ragione: e' una chiamata singola su un upload che l'utente sta
    # aspettando, e rifare l'upload e' piu' caro che ritentare la chiamata.
    transcription_max_retries: int = 1

    # Listino per il costo stimato nel registro dei consumi: JSON
    # {modello: {"input": x, "output": y, "cached_input": z}}, per **milione** di
    # token. Vuoto = i token si registrano comunque e il costo resta NULL. Non si
    # incolla un listino nel codice: invecchia in silenzio e produce un costo
    # plausibile e falso, su cui poi si fanno i budget. Vedi backend/llm/prices.py.
    llm_prices_json: str = ""

    # --- limiti d'uso della prova (backend/llm/budget.py) ------------------
    # Spenti di default: si accendono quando il budget della prova e' deciso.
    # Le soglie sono in dollari stimati dal listino, cioe' nella stessa unita'
    # in cui il fornitore fattura. Al consulente si mostrano come percentuale.
    usage_limits_enabled: bool = False
    # Il freno d'emergenza (backend/llm/spend_cap.py): tetto di spesa di tutta
    # l'installazione sulle ultime 24 ore, in dollari stimati dal listino. Vale
    # anche con i limiti per consulente spenti, e ferma anche il lavoro in
    # background: le code si fermano e riprendono da sole. 0 = spento.
    usage_hard_cap_daily_usd: float = 0.0
    # Lo stesso freno, in token (letti + prodotti) delle ultime 24 ore: per un
    # piano gratuito del fornitore, che concede token al giorno e non dollari.
    # Il pilota lo tiene a 2.500.000 (decisione di Sohayb del 2026-12-05).
    # Acceso anche di default: un avvio in locale con code arretrate non deve
    # poter svuotare la chiave in background. E' in token, non in dollari,
    # perche' in locale il listino di solito manca e il prezzo di ripiego
    # (pessimista) farebbe scattare un tetto in dollari dopo pochi turni.
    # 5.000.000 token sono ~90 turni di chat al giorno. 0 = spento, ma va
    # scritto: spegnerlo e' una scelta, non un dimenticarsi.
    usage_hard_cap_daily_tokens: int = 5_000_000
    # La quota del tetto delle 24 ore oltre la quale il lavoro in background di un
    # singolo account aspetta: cento file caricati da uno non devono spegnere la
    # chat di tutti. La sua chat continua, la governa il limite per persona.
    usage_hard_cap_account_share: float = Field(default=0.5, gt=0, le=1)
    # La sessione parte dal primo uso e dura queste ore (come Claude e Codex).
    usage_session_hours: float = 5.0
    usage_session_budget_usd: float = 1.5
    # La settimana parte dall'inizio della prova (o dal primo uso) e dura 7 giorni.
    usage_week_budget_usd: float = 6.0
    # Il tetto assoluto della prova, e la sua durata. 0 = nessun tetto.
    usage_trial_budget_usd: float = 20.0
    usage_trial_days: int = 14
    # L'audio (registrazioni dal vivo e file trascritti) ha un tetto in ore,
    # separato dai dollari: e' prevedibile, costa piu' di tutto il resto, e il
    # consulente lo capisce in ore. 0 = nessun tetto.
    usage_week_audio_hours: float = 6.0
    usage_trial_audio_hours: float = 10.0
    # Le righe del registro senza prezzo (modello non nel listino) si contano a
    # questo prezzo per milione di token. E' pessimista di proposito: un costo
    # sconosciuto contato alto fa scattare il limite prima, mai dopo.
    usage_unpriced_usd_per_million_tokens: float = 10.0

    # --- budget del runtime agentico ---------------------------------------
    # L'agente decide cosa fare, il runtime decide per quanto. Senza questi
    # limiti il ciclo agente -> tool -> agente finisce quando il modello decide
    # di aver finito, che non e' una garanzia di terminazione.
    # Da agente e non da chatbot (docs/agents/ANALISI_HARNESS_AGENTI.md, H1):
    # prima 8 passi, 12 tool e 90 s fermavano a meta' ogni lavoro vero. Il
    # limite che conta adesso e' la spesa del compito.
    agent_max_decision_steps: int = 25
    agent_max_tool_calls: int = 40
    agent_run_deadline_seconds: float = 180.0
    # La spesa massima delle decisioni dell'agente in un compito (un turno,
    # tutte le passate dei sottoagenti), in dollari stimati dal listino
    # (`LLM_PRICES_JSON`). Router, riassunto e chiamate dentro i tool restano
    # nel contatore d'uso, non qui. Senza prezzo del modello il tetto non
    # scatta. 0 = nessun tetto. Decisione di Sohayb del 2026-12-05: 1 $.
    agent_max_turn_cost_usd: float = 1.0
    # Token del prompt di scope (regole + artefatti). Oltre, gli artefatti meno
    # importanti si troncano o restano fuori, dichiarato al modello
    # (backend/agents/context_budget.py).
    agent_scope_context_budget_tokens: int = 48_000
    # Token di un singolo risultato di tool come lo legge il modello. Oltre, si
    # tronca e si dichiara (backend/agents/tool_results.py); lo stato del thread
    # conserva l'esito intero.
    agent_tool_result_max_tokens: int = 6_000
    # Token di tutti i risultati di tool nel prompt. Il turno in corso entra
    # intero; oltre questa misura i risultati piu' vecchi diventano una
    # ricevuta (backend/agents/tool_results.py).
    agent_turn_tool_results_budget_tokens: int = 48_000
    # Token di tutto il turno in corso nel prompt (messaggi dell'agente con gli
    # argomenti delle chiamate, e risultati col loro tetto). Oltre, i giri piu'
    # vecchi del turno diventano una ricevuta (backend/agent.py).
    agent_turn_history_max_tokens: int = 96_000

    tavily_max_results: int = 5

    # e2e / CI / dev offline: sostituisce la runtime dell'agente con uno stub
    # deterministico (zero chiamate OpenAI). Solo il seam chat/agente e'
    # interessato; i builder task-scoped restano gia' no-op senza `openai_api_key`.
    # Vedi backend/services/agent_runtime.py::fake_agent_events.
    delir_fake_llm: bool = False

    # Quante richieste sincrone possono essere in lavorazione insieme. Quasi
    # tutte le rotte sono `def` e non `async def`, quindi girano nel threadpool
    # di anyio: il suo default e' 40, non lo dichiarava nessuno, e un turno di
    # chat ne occupa un posto per tutta la sua durata (fino a
    # `agent_run_deadline_seconds`). Il numero va scelto guardando quanti turni
    # lenti si vogliono reggere insieme, non lasciato al caso.
    # La variabile documentata e' DELIR_API_WORKER_THREADS; il nome del campo
    # resta accettato per chi l'aveva gia' messo nel `.env`.
    api_worker_threads: int = Field(
        default=64,
        validation_alias=AliasChoices("DELIR_API_WORKER_THREADS", "API_WORKER_THREADS"),
    )

    # Dove sta girando questo processo: `dev` (la macchina di chi sviluppa),
    # `staging` o `prod`. Non cambia nessun comportamento da solo - decide
    # soltanto quanto e' grave partire senza autenticazione (vedi
    # `backend/app.py::assert_environment_is_defensible`). Il default e' `dev`
    # perche' il caso normale e' una macchina di sviluppo; un ambiente vero lo
    # dichiara, ed e' proprio quella dichiarazione a chiudere la porta.
    delir_environment: str = "dev"

    # Il corpo massimo di una richiesta HTTP, in byte; oltre, 413 prima che una
    # rotta legga qualcosa. Vuoto: il limite dei file caricati piu' il margine
    # del multipart (`backend/app.py::max_request_body_bytes`).
    delir_max_request_body_bytes: int | None = None

    # I limiti di ritmo per account e per indirizzo (`backend/rate_limits.py`).
    # Vuoto: accesi ovunque tranne in sviluppo.
    delir_rate_limits_enabled: bool | None = None
    # L'intestazione in cui il proxy davanti all'app scrive l'indirizzo vero del
    # client. Solo una che il proxy sovrascrive o completa: `CF-Connecting-IP`
    # con Cloudflare, `X-Forwarded-For` con un bilanciatore AWS. Vuota: quello
    # della connessione.
    delir_client_ip_header: str = ""
    # Quanti byte di file (fonti ed event log) puo' tenere un account. 0 = nessun tetto.
    account_storage_max_bytes: int = 5 * 1024 * 1024 * 1024
    # La memoria della macchina: decide quanto possono essere grandi gli event log (`eventlog/limits.py`).
    machine_memory_gb: Annotated[Literal[16, 32], BeforeValidator(int)] = 16

    # Chi porta lo schema a head. In sviluppo l'app, a ogni avvio: comodo. In
    # un deploy due container possono partire insieme e migrare in parallelo lo
    # stesso schema; li' lo fa un solo comando prima dell'app
    # (`python -m scripts.migrate`, sotto lock) e questa riga va a false.
    run_migrations_on_startup: bool = True

    delir_auth_enabled: bool = False
    delir_api_token: str | None = None
    delir_admin_token: str | None = None
    delir_default_tenant_id: str = "local"
    delir_allowed_tenant_ids: str = ""
    delir_cors_origins: str = "http://127.0.0.1:3030,http://localhost:3030"
    # Chi prova l'identita' di chi chiama, quando l'autenticazione e' accesa:
    # `token` = il token condiviso DELIR_API_TOKEN (pilota), `supabase` = un
    # access token di Supabase Auth per persona (Track B,
    # docs/deployment-and-tenancy.md B1). Un valore diverso blocca l'avvio.
    delir_auth_provider: str = "token"
    # L'URL del progetto Supabase, senza `/` finale: `https://<ref>.supabase.co`
    # in cloud, `http://127.0.0.1:54321` con la CLI locale. Da qui derivano
    # l'issuer atteso (`<url>/auth/v1`) e le chiavi pubbliche (JWKS).
    supabase_url: str = ""
    # La chiave *publishable* del progetto (`sb_publishable_...`): sta nel
    # browser per costruzione e il frontend la legge da /v1/auth/config. Mai la
    # secret key: l'avvio la riconosce e si rifiuta di partire.
    supabase_publishable_key: str = ""
    # Chi puo' entrare con un account personale: email esatte o interi domini
    # (`@studio.it`), separati da virgola. E' il cancello del backend, oltre
    # alle registrazioni chiuse in Supabase: un token valido di qualcuno fuori
    # lista riceve 403. Fuori da dev una lista vuota blocca l'avvio.
    delir_allowed_emails: str = ""
    supabase_jwt_audience: str = "authenticated"
    # Ogni quanto si rileggono le chiavi pubbliche. Un `kid` sconosciuto le fa
    # rileggere subito (rotazione), al massimo una volta ogni 30 secondi.
    supabase_jwks_ttl_seconds: int = 600
    # Se Supabase non risponde si usano le chiavi gia' lette per al massimo
    # questo tempo; poi ogni richiesta autenticata viene rifiutata (fail closed).
    supabase_jwks_max_stale_seconds: int = 3600
    # Dopo quante ore dall'accesso si rientra con la password, anche lavorando di
    # continuo. L'ora senza attivita' la conta il browser (`frontend/src/lib/idle.ts`).
    session_max_hours: int = Field(default=24, ge=1)
    # Gli host esterni a cui l'app puo' mandare dati, separati da virgola (es.
    # `api.openai.com,api.smith.langchain.com`). In staging e prod e' la lista
    # dei fornitori registrati: una destinazione attiva fuori lista blocca
    # l'avvio. In sviluppo, vuota = tutto permesso. Vedi `backend/llm/egress.py`.
    delir_egress_allowed_hosts: str = ""

    prosimos_base_url: str = "http://127.0.0.1:5000"
    # Token condiviso con il runner (RUNNER_API_TOKEN): vuoto = nessun header,
    # il runner e' raggiungibile solo dalla rete interna.
    prosimos_api_token: str = ""
    # Quante simulazioni possono girare insieme. Prosimos e' un servizio solo,
    # con sei worker gunicorn (ops/prosimos/README.md) e un worker per
    # simulazione: oltre quel numero le richieste non vengono rifiutate, restano
    # in coda dentro Prosimos e scadono dopo `prosimos_timeout_seconds`. Quattro
    # lascia due posti liberi per non riempire il servizio fino all'orlo.
    simulation_max_concurrent_runs: int = 4
    # Oltre i run in corso, quanti ne aspettano il loro turno nella coda su
    # Postgres (P0.3). Una coda piu' lunga di cosi' e' un segnale, non un
    # servizio: oltre, la richiesta riceve 429 con il motivo.
    simulation_max_queued_runs: int = 100
    # Di quei posti, quanti ne puo' occupare un solo account.
    simulation_max_queued_runs_per_account: int = 50
    # Ogni quanto un run in corso dice "sono vivo". Un run che tace da tre
    # battiti e' di un processo morto: torna in coda (o fallisce al terzo tentativo).
    simulation_heartbeat_seconds: float = 30.0
    # Il giro periodico della coda nel processo dell'API. Spento, i run partono
    # comunque dal drenaggio di ogni richiesta, ma nessuno riprende quelli
    # rimessi in coda dopo un crash: va acceso in almeno un processo.
    simulation_worker_in_process: bool = True
    # Sync Prosimos runs the whole simulation inside the HTTP call, so this must
    # cover the slowest expected simulation, not just connect latency.
    prosimos_timeout_seconds: float = 900.0

    # docling-serve (ops/docker-compose.yml): legge PDF, DOCX e PPTX con layout,
    # tabelle e OCR. Gira in un container perche' porta con se' torch e i
    # modelli; il backend ne riceve solo il DoclingDocument JSON. Un PDF lungo
    # costa minuti: il timeout copre la conversione intera, non la connessione.
    docling_serve_url: str = "http://127.0.0.1:5001"
    docling_timeout_seconds: float = 900.0
    # Il container che apre i file caricati (backend/reader_service.py): senza segreti
    # e senza rete verso i database. Vuoto, in sviluppo, li apre un figlio dell'app.
    file_reader_url: str = ""

    # --- simulation replay artifact (Phase 1) -------------------------------
    # KPIs are always computed from the full Prosimos event log; these bound the
    # *display* representation only (sampled token paths + time buckets).
    sim_replay_max_cases: int = 250
    sim_replay_buckets: int = 120
    sim_replay_schema_version: int = 1

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("delir_auth_provider", mode="before")
    @classmethod
    def _normalise_auth_provider(cls, value: object) -> object:
        # Una sola forma per tutti: `Supabase` o `supabase ` nell'ambiente non
        # devono passare l'avvio e poi far cadere ogni richiesta nel ramo del
        # token condiviso.
        return value.strip().lower() if isinstance(value, str) else value

    @property
    def workspace_owner_url(self) -> str | None:
        """Chi puo' cambiare lo schema del database `workspace`."""
        return self.workspace_migrator_url or self.workspace_database_url


settings = Settings()


#: Gli ambienti in cui partire senza autenticazione, e scrivere su disco i testi
#: dei prompt, non e' un incidente. La lista dice dove e' lecito, non dove e'
#: vietato: elencare gli ambienti da proteggere lascerebbe passare tutto il
#: resto, e `DELIR_ENVIRONMENT=produzione` - la parola giusta, in italiano -
#: sarebbe un deploy aperto per un refuso.
OPEN_ENVIRONMENTS = frozenset({"dev", "local", "test"})


def current_environment() -> str:
    return (settings.delir_environment or "dev").strip().lower()


def environment_is_open() -> bool:
    """Vero su una macchina di sviluppo; falso in staging, prod e ogni nome sconosciuto."""
    return current_environment() in OPEN_ENVIRONMENTS


def truthy_env(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


#: I quattro nomi con cui la libreria LangSmith si accende da sola, senza chiederlo a noi.
LANGSMITH_SWITCHES = (
    "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING", "LANGCHAIN_TRACING",
)


def langsmith_tracing_enabled() -> bool:
    return settings.langsmith_tracing or any(truthy_env(name) for name in LANGSMITH_SWITCHES)


def effective_langsmith_model_name(model_name: str | None = None) -> str:
    return (settings.langsmith_model_name or model_name or settings.openai_model).strip()


def langsmith_metadata(model_name: str | None = None, **extra: str | None) -> dict[str, str]:
    metadata = {
        "ls_provider": settings.langsmith_provider.strip() or "openai",
        "ls_model_name": effective_langsmith_model_name(model_name),
    }
    metadata.update({key: value for key, value in extra.items() if value})
    return metadata


def langsmith_tags(*extra_tags: str | None) -> list[str]:
    tags: list[str] = []

    for tag in [
        *(settings.langsmith_tags.split(",") if settings.langsmith_tags else []),
        *extra_tags,
    ]:
        normalized = (tag or "").strip()
        if normalized and normalized not in tags:
            tags.append(normalized)

    return tags


#: Variabili con cui una libreria manda i dati a un host che l'inventario delle
#: destinazioni non vede: LangChain e Mem0 a un altro endpoint, LangSmith a piu' d'uno.
_SIDE_DOORS = (
    "OPENAI_API_BASE", "OPENROUTER_API_KEY", "LANGSMITH_RUNS_ENDPOINTS", "LANGCHAIN_RUNS_ENDPOINTS",
)


def configure_langsmith_environment() -> None:
    for name in _SIDE_DOORS:
        os.environ.pop(name, None)
    enabled = langsmith_tracing_enabled()
    for name in LANGSMITH_SWITCHES:
        os.environ[name] = "true" if enabled else "false"
    if not enabled:
        return

    if settings.langsmith_api_key:
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
        os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key

    if settings.langsmith_endpoint:
        os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
        os.environ["LANGCHAIN_ENDPOINT"] = settings.langsmith_endpoint

    if settings.langsmith_project:
        os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
        os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project


configure_langsmith_environment()

if not environment_is_open():
    keep_customer_text_out()

DEFAULT_OPENAI_MODEL = os.getenv("OPENAI_MODEL", settings.openai_model)

# I modelli che una richiesta di chat puo' nominare. Solo OpenAI: chi chiama non
# puo' scegliere un altro fornitore, cioe' un'altra destinazione dei dati.
ALLOWED_MODELS = {
    # Un solo modello per chat, code e Mem0 (Sohayb, 2026-12-19). Un nome non in
    # elenco, come quello delle conversazioni aperte prima, ricade su OPENAI_MODEL.
    "gpt-6-luna",
}

# I modelli che chi installa puo' scegliere per la chat in LLM_TASK_MODELS_JSON.
# Claude sta qui e non sopra: e' una scelta della configurazione, dichiarata
# nell'inventario delle destinazioni (llm_claude), mai della richiesta.
CHAT_MODELS = ALLOWED_MODELS | {
    "claude-haiku-5-5",
}

Path("data").mkdir(exist_ok=True)
