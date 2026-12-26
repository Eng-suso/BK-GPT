import asyncio
import contextlib
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal


from anyio import to_thread
from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler as default_http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import FileResponse, JSONResponse, Response

from backend.api.errors import setup_api_error_handlers
from backend.api.http_guards import (
    AddressRateLimitMiddleware,
    BodyLimit,
    BodySizeLimitMiddleware,
    IdentityBeforeBodyMiddleware,
    LongAnswerMiddleware,
    SecurityHeadersMiddleware,
    content_security_policy,
    origin_of,
    security_headers,
    websocket_origin_of,
)
from backend.api.routes.audio import router as audio_router
from backend.api.routes.identity import public_router as auth_config_router
from backend.api.routes.identity import router as identity_router
from backend.api.routes.chat import router as chat_router
from backend.api.routes.macro_processes import router as macro_processes_router
from backend.api.routes.concepts import router as concepts_router
from backend.api.routes.process_handoffs import router as process_handoffs_router
from backend.api.routes.process_split import router as process_split_router
from backend.api.routes.memory import router as memory_router
from backend.api.routes.usage import router as usage_router
from backend.api.routes.observability import router as observability_router
from backend.api.routes.simulation import router as simulation_router
from backend.api.routes.simulation_scenarios import router as simulation_scenarios_router
from backend.api.routes.compliance import router as compliance_router
from backend.api.routes.source_tidy import router as source_tidy_router
from backend.api.routes.eventlog import router as eventlog_router
from backend.api.routes.financial_impact import router as financial_impact_router
from backend.api.routes.performance import router as performance_router
from backend.api.routes.shared import router as shared_router
from backend.api.routes.workspace import router as workspace_router
from backend.llm.egress import assert_egress_is_defensible
from backend.private_logs import learn_routes
from backend.eventlog import workbench
from backend.eventlog import limits as event_log_limits
from backend.workspace_services.source_ingestion import FILE_TOO_LARGE_MESSAGE, MAX_FILE_BYTES
from backend.security import (
    SUPABASE_PROVIDER,
    requested_tenant_id,
    reset_current_tenant_id,
    set_current_tenant_id,
    verify_bearer,
)
from backend.settings import OPEN_ENVIRONMENTS, current_environment, environment_is_open, settings

from fastapi.staticfiles import StaticFiles

logger = logging.getLogger(__name__)


#: Lunghezza minima dei token in un ambiente vero. `local_release.py` ne genera
#: da 48 caratteri e `.env.example` suggerisce `secrets.token_urlsafe(48)` (64):
#: sotto 32 e' quasi sempre un valore scritto a mano ("test", "change-me").
MIN_TOKEN_LENGTH = 32


def _allowed_tenants() -> list[str]:
    return [item.strip() for item in settings.delir_allowed_tenant_ids.split(",") if item.strip()]


AUTH_PROVIDERS = ("token", "supabase")

#: Gli stack di prova dove il token condiviso e' ancora ammesso, con un solo
#: spazio di lavoro (SEC-02). Come `OPEN_ENVIRONMENTS`, dice dove e' lecito.
SHARED_TOKEN_ENVIRONMENTS = frozenset({"staging", "prod-sim"})


def _identity_provider_problems() -> list[str]:
    """Con `DELIR_AUTH_PROVIDER=supabase`: da dove si verificano i token."""
    from urllib.parse import urlparse

    from backend.llm.egress import is_internal_host

    problems: list[str] = []
    publishable = settings.supabase_publishable_key.strip()
    if not publishable:
        problems.append(
            "DELIR_AUTH_PROVIDER=supabase senza SUPABASE_PUBLISHABLE_KEY: il browser non "
            "potrebbe fare il login."
        )
    elif _looks_like_a_secret_key(publishable):
        # Finisce in /v1/auth/config, cioe' in ogni browser: una secret key li'
        # darebbe a chiunque i permessi amministrativi sul progetto Supabase.
        problems.append(
            "SUPABASE_PUBLISHABLE_KEY contiene una chiave segreta (secret o "
            "service_role): usa la publishable key del progetto."
        )

    url = settings.supabase_url.strip()
    if not url:
        return [
            "DELIR_AUTH_PROVIDER=supabase senza SUPABASE_URL: nessun token sarebbe verificabile.",
            *problems,
        ]
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        problems.append("SUPABASE_URL non e' un URL http(s) valido.")
    # In chiaro solo verso un host interno (CLI locale, rete docker): le chiavi
    # pubbliche lette da internet senza TLS si potrebbero sostituire in transito.
    elif parsed.scheme != "https" and not is_internal_host(parsed.hostname):
        problems.append("SUPABASE_URL deve usare https verso un host esterno.")
    return problems


def _looks_like_a_secret_key(key: str) -> bool:
    """`sb_secret_...`, o una chiave legacy JWT con `role` service_role."""
    if key.startswith("sb_secret_"):
        return True
    if key.count(".") == 2:
        import jwt

        try:
            claims = jwt.decode(key, options={"verify_signature": False})
        except jwt.PyJWTError:
            return False
        return claims.get("role") == "service_role"
    return False


def auth_configuration_problems() -> list[str]:
    """Cosa, nella configurazione d'accesso, renderebbe indifendibile questo processo.

    Fuori da una macchina di sviluppo ogni voce e' un modo concreto di aprire
    la porta: un token che si indovina, un amministratore che coincide con
    chiunque abbia il token API, un tenant scelto dal client senza allowlist,
    un'origine `*`. Le restituisce tutte insieme: chi configura un ambiente
    corregge il file una volta sola invece di scoprirle a una a una a ogni
    riavvio. I messaggi nominano le variabili, mai i valori.

    In sviluppo conta solo che, se l'autenticazione e' accesa, esista il token:
    senza, ogni richiesta riceverebbe 503.
    """
    environment = current_environment()
    api_token = (settings.delir_api_token or "").strip()
    provider = settings.delir_auth_provider

    if settings.delir_auth_enabled and provider not in AUTH_PROVIDERS:
        return [f"DELIR_AUTH_PROVIDER deve essere uno fra {', '.join(AUTH_PROVIDERS)}."]
    uses_shared_token = provider == "token"

    if environment in OPEN_ENVIRONMENTS:
        if not settings.delir_auth_enabled:
            return []
        if not uses_shared_token:
            return _identity_provider_problems()
        if not api_token:
            return [
                "DELIR_AUTH_ENABLED acceso senza DELIR_API_TOKEN: ogni richiesta "
                "riceverebbe 503, che sembra un guasto e invece e' configurazione."
            ]
        return []

    if not settings.delir_auth_enabled:
        permessi = ", ".join(sorted(OPEN_ENVIRONMENTS))
        # Con l'autenticazione spenta il resto non conta: e' gia' tutto aperto.
        return [
            f"DELIR_ENVIRONMENT={environment} con DELIR_AUTH_ENABLED spento: "
            "il prodotto accetterebbe qualunque chiamata, da qualunque origine, "
            "con permessi di amministratore. Accendi l'autenticazione, oppure "
            f"dichiara uno degli ambienti aperti ({permessi}) se questa e' "
            "davvero una macchina di sviluppo."
        ]

    problems: list[str] = []
    admin_token = (settings.delir_admin_token or "").strip()

    if not uses_shared_token:
        problems.extend(_identity_provider_problems())
    elif not api_token:
        problems.append("DELIR_API_TOKEN mancante: ogni richiesta riceverebbe 503.")
    elif len(api_token) < MIN_TOKEN_LENGTH:
        problems.append(
            f"DELIR_API_TOKEN piu' corto di {MIN_TOKEN_LENGTH} caratteri: generane uno "
            "con `python -c \"import secrets; print(secrets.token_urlsafe(48))\"`."
        )

    if uses_shared_token and environment not in SHARED_TOKEN_ENVIRONMENTS:
        problems.append(
            "DELIR_AUTH_PROVIDER=token non e' ammesso qui: chi ha il token condiviso non "
            "ha un'identita' ne' uno spazio suo. Usa DELIR_AUTH_PROVIDER=supabase. Il token "
            f"resta per gli stack di prova ({', '.join(sorted(SHARED_TOKEN_ENVIRONMENTS))})."
        )

    if not admin_token:
        problems.append(
            "DELIR_ADMIN_TOKEN mancante: cancellare clienti, progetti, processi o "
            "l'intero workspace richiede una chiave distinta dal token API."
        )
    elif len(admin_token) < MIN_TOKEN_LENGTH:
        problems.append(f"DELIR_ADMIN_TOKEN piu' corto di {MIN_TOKEN_LENGTH} caratteri.")
    elif api_token and admin_token == api_token:
        problems.append(
            "DELIR_ADMIN_TOKEN uguale a DELIR_API_TOKEN: chiunque usi l'app sarebbe "
            "amministratore."
        )

    allowed = _allowed_tenants()
    if not uses_shared_token:
        # Ogni persona lavora nel suo account: il tenant non lo sceglie il client,
        # ma chi puo' entrare lo decide il backend, non solo Supabase.
        if not settings.delir_allowed_emails.strip():
            problems.append(
                "DELIR_ALLOWED_EMAILS vuota: con gli account personali chiunque abbia "
                "un account nel progetto Supabase entrerebbe e spenderebbe. Elenca le "
                "email (o i domini, `@studio.it`) delle persone ammesse."
            )
    elif not allowed:
        problems.append(
            "DELIR_ALLOWED_TENANT_IDS vuota: il tenant lo sceglierebbe il client "
            "con un header, senza nessun limite."
        )
    elif len(allowed) > 1:
        problems.append(
            "DELIR_ALLOWED_TENANT_IDS con piu' di uno spazio di lavoro: chiunque abbia il "
            "token condiviso li aprirebbe tutti. Lasciane uno."
        )
    elif settings.delir_default_tenant_id.strip() not in allowed:
        problems.append("DELIR_DEFAULT_TENANT_ID non compare in DELIR_ALLOWED_TENANT_IDS.")

    if settings.usage_limits_enabled and not settings.llm_prices_json.strip():
        problems.append(
            "USAGE_LIMITS_ENABLED senza LLM_PRICES_JSON: ogni token si conterebbe al "
            "prezzo pessimista e i limiti di spesa scatterebbero dopo pochi turni. "
            "Imposta il listino dei modelli usati."
        )
    elif settings.usage_limits_enabled:
        from backend.llm.prices import unpriced_models

        missing = unpriced_models()
        if missing:
            problems.append(
                "LLM_PRICES_JSON non ha il prezzo di: " + ", ".join(missing) + ". Le loro "
                "chiamate si conterebbero al prezzo pessimista e i limiti di spesa "
                "scatterebbero per una spesa mai fatta. Aggiungili al listino "
                "(docs/usage-limits/STIMA.md)."
            )

    origins = [o.strip() for o in settings.delir_cors_origins.split(",") if o.strip()]
    if not origins or "*" in origins:
        problems.append(
            "DELIR_CORS_ORIGINS deve elencare le origini del frontend, senza `*`."
        )

    return problems


def assert_environment_is_defensible() -> Literal["open", "guarded"]:
    """Rifiuta di avviare un processo la cui configurazione d'accesso lascia la porta aperta.

    Con `delir_auth_enabled` a falso il prodotto accetta qualunque chiamata, con
    CORS `*` e `is_admin` acceso per tutti - cancellazioni comprese. In
    sviluppo e' comodo ed e' il default. In un ambiente dichiarato staging o
    prod e' un deploy senza porta, e il difetto di prima era che non lo diceva
    nessuno: partiva e basta. Lo stesso vale per una porta chiusa male: senza
    chiave amministrativa, con un token debole o senza allowlist dei tenant il
    processo partiva con un warning. Ora non parte (fail closed): vedi
    `auth_configuration_problems`.

    Returns:
        Literal["open", "guarded"]: `"guarded"` quando una richiesta deve
            portare una credenziale, `"open"` quando chiunque puo' chiamare.
            E' un valore e non solo una riga di log, cosi' si puo' verificare
            in un test e, domani, mostrare in `/health`.

    Raises:
        RuntimeError: Con l'elenco completo dei problemi, quando ce n'e' almeno uno.
    """
    environment = current_environment()
    problems = auth_configuration_problems()
    if problems:
        raise RuntimeError(
            f"Configurazione d'accesso non difendibile (DELIR_ENVIRONMENT={environment}):\n- "
            + "\n- ".join(problems)
        )

    if not settings.delir_auth_enabled:
        logger.warning(
            "Autenticazione spenta (DELIR_ENVIRONMENT=%s): CORS aperto a tutti e "
            "permessi di amministratore a chiunque chiami. Va bene solo su una "
            "macchina di sviluppo.",
            environment,
        )
        return "open"

    return "guarded"


def size_request_threadpool() -> int:
    """Dichiara quante richieste sincrone possono essere in lavorazione insieme.

    Settantatre rotte su settantasei sono `def` e non `async def`: Starlette le
    esegue nel threadpool di anyio, il cui default e' 40 e non lo aveva scelto
    nessuno. Un turno di chat occupa un posto per tutta la sua durata (fino a
    `agent_run_deadline_seconds`, 180 secondi), una simulazione fino a
    `prosimos_timeout_seconds`: con quaranta turni insieme l'intera API si
    fermava, e prima di questa versione si fermava anche `/health`.

    Il numero non risolve la causa - le rotte lente restano sincrone - ma smette
    di essere un caso: si sceglie guardando quanti turni lenti si vogliono
    reggere, e si puo' alzare senza toccare il codice.

    Returns:
        int: I posti configurati.
    """
    limiter = to_thread.current_default_thread_limiter()
    limiter.total_tokens = max(8, int(settings.api_worker_threads))
    logger.info("threadpool delle richieste: %d posti", limiter.total_tokens)
    return limiter.total_tokens


@asynccontextmanager
async def lifespan(_app: FastAPI):
    assert_environment_is_defensible()
    assert_egress_is_defensible()
    size_request_threadpool()

    from backend.local_store import ensure_schema
    from backend.workers.simulation_worker import run_simulation_queue
    from backend.workers.supervisor import run_queue_workers

    if settings.workspace_database_url and settings.run_migrations_on_startup:
        await asyncio.to_thread(ensure_schema)  # migra il DB operativo a head

    worker_task = asyncio.create_task(run_queue_workers(), name="queue_workers")
    # La coda delle simulazioni gira sempre: e' il prodotto, non una proiezione.
    simulation_task = asyncio.create_task(run_simulation_queue(), name="simulation_queue")
    try:
        yield
    finally:
        simulation_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await simulation_task
        worker_task.cancel()
        try:
            await worker_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        workbench.close()


def api_docs_settings() -> dict[str, str | None]:
    """`/docs`, `/redoc` e `/openapi.json` solo dove partire aperti e' lecito.

    Elencano ogni rotta coi suoi parametri: in sviluppo servono, su internet
    sono la mappa per chi cerca da dove entrare. Lo schema resta disponibile al
    codice (`app.openapi()`, usato da `scripts/dump_openapi.py`).
    """
    environment = (settings.delir_environment or "dev").strip().lower()
    if environment in OPEN_ENVIRONMENTS:
        return {}
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}


app = FastAPI(lifespan=lifespan, **api_docs_settings())
setup_api_error_handlers(app)


def configured_cors_origins() -> list[str]:
    if not settings.delir_auth_enabled:
        return ["*"]

    origins = [
        origin.strip()
        for origin in settings.delir_cors_origins.split(",")
        if origin.strip()
    ]
    return origins or ["http://127.0.0.1:3030", "http://localhost:3030"]



#: Rotte che si leggono prima di avere uno spazio di lavoro: come entrare.
#: Un tenant sbagliato rimasto in sessione non deve impedire di rifare il login.
PUBLIC_PATHS = frozenset({"/v1/auth/config"})


@app.middleware("http")
async def tenant_context_middleware(request: Request, call_next):
    # Il cliente che apre il link non manda lo spazio di lavoro: lo decide il
    # link stesso, nel servizio. Qui non c'e' nulla da controllare.
    if request.url.path.startswith("/v1/shared/") or request.url.path in PUBLIC_PATHS:
        return await call_next(request)
    # Con gli account personali lo spazio di lavoro lo decide il token, in
    # `require_principal`: l'header, se c'e', non conta e non si valida.
    if settings.delir_auth_enabled and settings.delir_auth_provider == SUPABASE_PROVIDER:
        return await call_next(request)
    try:
        tenant_id = requested_tenant_id(request.headers.get("X-DeliR-Tenant-ID"))
    except HTTPException as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=exc.headers,
        )

    token = set_current_tenant_id(tenant_id)
    try:
        return await call_next(request)
    finally:
        reset_current_tenant_id(token)


def _connect_origins() -> list[str]:
    """Le origini, oltre `'self'`, con cui il browser parla.

    Il progetto Supabase del login e, per ogni origine del frontend, il suo
    WebSocket (trascrizione live): i Safari prima della 15.4 non lo contano in
    `'self'`.
    """
    origins: list[str] = []
    if settings.delir_auth_enabled:
        origins.extend(filter(None, (websocket_origin_of(origin) for origin in configured_cors_origins())))
        if settings.delir_auth_provider == SUPABASE_PROVIDER:
            supabase = origin_of(settings.supabase_url)
            if supabase:
                origins.append(supabase)
    return origins


# L'ordine conta: l'ultimo aggiunto e' il piu' esterno. Il limite sul corpo
# dentro le intestazioni di sicurezza (anche un 413 le porta), entrambi dentro
# CORS (anche un 413 porta le intestazioni CORS e il browser lo legge per
# quello che e').
#: Quanto il multipart aggiunge, al massimo, a un file del limite consentito.
MULTIPART_MARGIN_BYTES = 2 * 1024 * 1024


def max_request_body_bytes() -> int:
    """Il corpo massimo di una richiesta: il file piu' grande ammesso, piu' il multipart."""
    return settings.delir_max_request_body_bytes or MAX_FILE_BYTES + MULTIPART_MARGIN_BYTES


#: Quanto corpo si legge prima di sapere chi chiama: basta per un messaggio di chat.
MAX_ANONYMOUS_BODY_BYTES = 1024 * 1024


def verify_large_body_sender(authorization: str) -> None:
    """Con l'autenticazione spenta (sviluppo) non c'e' niente da verificare."""
    if settings.delir_auth_enabled:
        verify_bearer(authorization)


# Le schermate di un event log e il modello a oggetti; l'OCEL si scarica come file e la sua risposta non e' JSON.
app.add_middleware(
    LongAnswerMiddleware,
    paths=re.compile(r"/v1/workspace/(event-log|processes/[^/]+/(event-log|measured|financial-impact)|clients/[^/]+/process-links|projects/[^/]+/object-model/(comparison|read)).*(?<!/ocel)"),
)
app.add_middleware(
    IdentityBeforeBodyMiddleware,
    max_anonymous_bytes=MAX_ANONYMOUS_BODY_BYTES,
    verify=verify_large_body_sender,
)
app.add_middleware(
    BodySizeLimitMiddleware,
    max_bytes=max_request_body_bytes(),
    # Le uniche richieste cosi' grandi sono upload: lo stesso messaggio delle rotte.
    message=FILE_TOO_LARGE_MESSAGE,
    exceptions=[
        BodyLimit(
            re.compile(r"/v1/workspace/processes/[^/]+/(event-logs|event-log-tables)"),
            event_log_limits.current().largest() + MULTIPART_MARGIN_BYTES,
            "Il file supera il limite per gli event log.",
        ),
        # Di un Excel si leggono i fogli prima di sceglierne uno: arriva intero, da solo o con le altre tabelle.
        BodyLimit(
            re.compile(r"/v1/workspace/event-log-tables/columns"),
            max(event_log_limits.current().workbook, event_log_limits.current().linked) + MULTIPART_MARGIN_BYTES,
            "Il file supera il limite per gli event log.",
        ),
    ],
)
app.add_middleware(AddressRateLimitMiddleware)
app.add_middleware(
    SecurityHeadersMiddleware,
    headers=security_headers(enforce_https=not environment_is_open()),
)


# CORS per ultimo, cioe' piu' esterno: in Starlette l'ultimo middleware aggiunto
# avvolge gli altri. Prima il 403 del tenant usciva dal middleware qui sopra
# senza intestazioni CORS, e il browser lo leggeva come "backend irraggiungibile".
app.add_middleware(
    CORSMiddleware,
    allow_origins=configured_cors_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    # Senza questa riga il browser vede le intestazioni ma non le lascia
    # leggere al codice della pagina: l'elenco saprebbe di essere tagliato e
    # non potrebbe dirlo.
    expose_headers=["Retry-After", "X-DeliR-Total", "X-DeliR-Returned", "X-DeliR-Limit", "X-Request-ID"],
)


app.include_router(workspace_router)
app.include_router(macro_processes_router)
app.include_router(process_split_router)
app.include_router(process_handoffs_router)
app.include_router(concepts_router)
app.include_router(shared_router)
app.include_router(simulation_router)
app.include_router(simulation_scenarios_router)
app.include_router(eventlog_router)
app.include_router(compliance_router)
app.include_router(performance_router)
app.include_router(source_tidy_router)
app.include_router(financial_impact_router)
app.include_router(memory_router)
app.include_router(usage_router)
app.include_router(observability_router)
app.include_router(auth_config_router)
app.include_router(identity_router)
app.include_router(chat_router)
app.include_router(audio_router)
learn_routes(getattr(route, "path", "") for route in app.routes)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
#: Solo il build. Il sorgente (`frontend/src`) non si pubblica: in sviluppo lo
#: serve Vite, e qui sarebbe stato codice leggibile da chiunque.
DIST_DIR = PROJECT_ROOT / "frontend" / "dist"
FRONTEND_INDEX = DIST_DIR / "index.html"

if (DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")


@app.get("/health")
async def health():
    """Dice che il processo risponde, anche quando e' occupato.

    `async` non e' un dettaglio: una rotta sincrona viene eseguita nel
    threadpool, lo stesso che serve i turni di chat e le simulazioni. Con quei
    posti tutti occupati - ed e' esattamente il momento in cui qualcuno guarda
    `/health` - la risposta restava in coda e il controllo scadeva: il processo
    veniva dichiarato morto mentre stava lavorando. Qui gira nell'event loop,
    quindi risponde sempre.
    """
    return {"status": "ok"}


@app.get("/health/ready", include_in_schema=False)
async def health_ready():
    """Puo' servire richieste: database raggiungibili e allo schema del codice.

    `/health` resta vivo anche con il database spento; questa e' la domanda di
    chi decide se mandare traffico (uptime check, rilascio senza
    interruzione). Gira in un thread suo, fuori dal threadpool delle richieste,
    e ogni controllo ha un timeout breve: risponde anche sotto carico.
    """
    from backend.readiness import readiness_checks

    checks = await asyncio.to_thread(readiness_checks)
    ready = all(result == "ok" for result in checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready", "checks": checks},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


#: Il primo pezzo dei percorsi che non sono pagine: un `GET /v1/...` sbagliato
#: deve ricevere il suo 404, non la pagina dell'app.
NOT_PAGE_ROOTS = {"v1", "chat", "health", "docs", "redoc", "openapi.json", "assets"}
#: La CSP sta sulle pagine della PWA, le sole che la sanno rispettare: la
#: documentazione API di sviluppo e' costruita con script inline e un CDN.
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": content_security_policy(_connect_origins()),
}
#: Il cruscotto che il consulente manda al suo cliente: il codice del link sta
#: dopo `#`, e la pagina non deve passarlo a nessuno ne' finire in un indice.
SHARE_PAGE_HEADERS = {
    **PAGE_HEADERS,
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
}


def built_frontend_file(path: str) -> Path | None:
    """Un file del build (`share.html`, `favicon.svg`, ...), mai fuori dalla sua cartella."""
    if not DIST_DIR.is_dir():
        return None
    root = DIST_DIR.resolve()
    candidate = (root / path.lstrip("/")).resolve()
    if root not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def is_app_page(path: str) -> bool:
    """`/projects/abc` e' una pagina di React; `/v1/...` e `/x.js` non lo sono."""
    parts = [part for part in path.split("/") if part]
    if not parts:
        return True
    return parts[0] not in NOT_PAGE_ROOTS and "." not in parts[-1]


@app.exception_handler(StarletteHTTPException)
async def frontend_page_fallback(request: Request, exc: StarletteHTTPException):
    """Le pagine dell'app si aprono anche dopo un refresh o da un link salvato.

    In sviluppo ci pensa Vite. In produzione le serve il backend, che conosceva
    solo `/`: ogni altra pagina dava 404, e il link del cruscotto per il
    cliente (`/share.html#codice`) non si apriva. Qui arrivano solo i 404 di
    instradamento - nessuna rotta corrisponde - di un `GET`; le API che dicono
    "non trovato" da sole passano dal gestore di `backend.api.errors`, e ogni
    altro caso riceve la risposta di sempre.
    """
    if exc.status_code == 404 and request.method in {"GET", "HEAD"}:
        path = request.url.path
        built = built_frontend_file(path)
        if built is not None:
            if built.name == "share.html":
                return FileResponse(built, headers=SHARE_PAGE_HEADERS)
            headers = PAGE_HEADERS if built.suffix == ".html" else None
            return FileResponse(built, headers=headers)
        if is_app_page(path):
            return app_page_response()
    return await default_http_exception_handler(request, exc)


def app_page_response() -> Response:
    """La pagina dell'app; senza build lo dice, invece di una pagina bianca."""
    if FRONTEND_INDEX.is_file():
        return FileResponse(FRONTEND_INDEX, headers=PAGE_HEADERS)
    return JSONResponse(
        status_code=404,
        content={
            "detail": "Frontend non compilato: esegui `npm run build`, "
            "oppure apri l'app da Vite (`npm run dev`)."
        },
    )


