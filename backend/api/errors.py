import logging
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.schemas.api import ApiEnvelope, ApiError, ApiMeta


logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"


def _request_id(request: Request) -> str:
    request_id = getattr(request.state, "request_id", None)
    if request_id:
        return request_id

    return request.headers.get(REQUEST_ID_HEADER) or str(uuid4())


def _duration_ms(request: Request) -> int | None:
    started_at = getattr(request.state, "started_at", None)
    if started_at is None:
        return None

    return int((perf_counter() - started_at) * 1000)


def _error_code(status_code: int) -> str:
    if status_code == 400:
        return "bad_request"
    if status_code == 401:
        return "unauthorized"
    if status_code == 403:
        return "forbidden"
    if status_code == 404:
        return "not_found"
    if status_code == 409:
        return "conflict"
    if status_code == 413:
        return "payload_too_large"
    if status_code == 422:
        return "validation_error"
    if status_code == 429:
        return "rate_limited"
    if status_code == 503:
        return "service_unavailable"
    return "server_error" if status_code >= 500 else "api_error"


def api_error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    detail: str | None = None,
    retryable: bool = False,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = _request_id(request)
    envelope = ApiEnvelope(
        ok=False,
        data=None,
        error=ApiError(
            code=code,
            message=message,
            detail=detail,
            request_id=request_id,
            origin="server",
            retryable=retryable,
        ),
        meta=ApiMeta(
            request_id=request_id,
            duration_ms=_duration_ms(request),
        ),
    )
    return JSONResponse(
        status_code=status_code,
        content=envelope.model_dump(mode="json"),
        # Gli header dell'eccezione (WWW-Authenticate sui 401, Retry-After)
        # fanno parte della risposta: l'envelope non li deve perdere.
        headers={**(headers or {}), REQUEST_ID_HEADER: request_id},
    )


def setup_api_error_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        request_id = request.headers.get(REQUEST_ID_HEADER) or str(uuid4())
        request.state.request_id = request_id
        request.state.started_at = perf_counter()

        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - confine HTTP: risposta 500 esplicita
            # Starlette risponde ai guasti imprevisti fuori da ogni middleware, CORS
            # compreso: senza intestazioni il browser legge «rete irraggiungibile»
            # e la causa sparisce. Qui la risposta passa ancora dal CORS.
            logger.exception("guasto non gestito (request_id=%s)", request_id)
            return api_error_response(
                request,
                status_code=500,
                code="server_error",
                message="Errore interno del server.",
                detail=exc.__class__.__name__,
            )
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "Richiesta non valida."
        return api_error_response(
            request,
            status_code=exc.status_code,
            code=_error_code(exc.status_code),
            message=message,
            retryable=exc.status_code in {429, 503},
            headers=dict(exc.headers or {}),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return api_error_response(
            request,
            status_code=422,
            code="validation_error",
            message="La richiesta non rispetta il contratto API.",
            detail=str(exc.errors()),
        )

    from backend.llm.budget import UsageLimitReached

    @app.exception_handler(UsageLimitReached)
    async def usage_limit_handler(request: Request, exc: UsageLimitReached):
        """Il limite d'uso della prova: un 429 con un messaggio per il consulente.

        Non e' ritentabile a breve: si ripristina con la sessione o la settimana,
        e il pannello Utilizzo dice quando.
        """
        return api_error_response(
            request,
            status_code=429,
            code="usage_limit_reached",
            message=str(exc),
            detail=f"window={exc.window}",
        )

    from backend.workspace_database.storage_quota import StorageQuotaExceeded

    @app.exception_handler(StorageQuotaExceeded)
    async def storage_quota_handler(request: Request, exc: StorageQuotaExceeded):
        return api_error_response(request, status_code=413, code="storage_full", message=str(exc))

    from backend.eventlog.service import ConformanceUnavailable
    from backend.eventlog.workbench import WorkbenchLost
    from backend.database import ChatSessionBusy, ChatSessionNotAvailable
    from backend.memory.person_confirmed import ProposalGone
    from backend.simulation.ir.soundness import UnsoundProcessError
    from backend.workspace_database import UnreadableReviewError
    from backend.workspace_services.evidence.confined import ReaderInterrupted

    @app.exception_handler(ReaderInterrupted)
    async def reader_interrupted_handler(request: Request, exc: ReaderInterrupted):
        """Il file caricato puo' essere a posto: la lettura e' stata fermata, si riprova."""
        return api_error_response(
            request, status_code=503, code="service_unavailable", message=str(exc), retryable=True
        )

    @app.exception_handler(UnsoundProcessError)
    async def unsound_process_handler(request: Request, exc: UnsoundProcessError):
        """VAL-01: lo scenario non si importa perche' qualche caso non finirebbe.

        Il messaggio e' per il consulente; gli id del BPMN restano nel dettaglio.
        """
        return api_error_response(
            request,
            status_code=400,
            code="process_cannot_finish",
            message=str(exc),
            detail=exc.detail,
        )

    @app.exception_handler(ChatSessionNotAvailable)
    async def chat_session_not_available_handler(request: Request, exc: ChatSessionNotAvailable):
        """La conversazione di un altro account: si risponde come se non esistesse."""
        return api_error_response(
            request, status_code=404, code="not_found", message="Conversazione non trovata."
        )

    @app.exception_handler(ChatSessionBusy)
    async def chat_session_busy_handler(request: Request, exc: ChatSessionBusy):
        """Un agente sta rispondendo: la cancellazione si riprova fra poco."""
        return api_error_response(
            request, status_code=409, code="agent_thread_busy", message=str(exc), retryable=True
        )

    @app.exception_handler(ProposalGone)
    async def proposal_gone_handler(request: Request, exc: ProposalGone):
        """Scaduta, gia' risolta o cambiata da quando la pagina l'ha mostrata."""
        return api_error_response(
            request, status_code=409, code="deletion_request_gone", message=str(exc)
        )

    @app.exception_handler(WorkbenchLost)
    async def workbench_lost_handler(request: Request, exc: WorkbenchLost):
        """Il calcolo di un log grande si e' fermato; il server no."""
        return api_error_response(
            request, status_code=503, code="event_log_too_heavy", message=str(exc), retryable=True
        )

    @app.exception_handler(ConformanceUnavailable)
    async def conformance_unavailable_handler(request: Request, exc: ConformanceUnavailable):
        """Manca il mapping o il modello: e' uno stato, con un codice che il client traduce."""
        return api_error_response(request, status_code=409, code=exc.code, message=str(exc))

    @app.exception_handler(UnreadableReviewError)
    async def unreadable_review_handler(request: Request, exc: UnreadableReviewError):
        """Un piano salvato che non si legge non e' un errore del server.

        E' uno stato del dato: la review esiste ma e' nata da un'estrazione
        fallita, o e' anteriore al modello semantico canonicale. Chi la chiede
        deve sapere che va rigenerata, non vedere un 500 e riprovare - come la
        coda dei confronti riprovava, fino a riempire il log.
        """
        # Il testo dell'eccezione porta l'errore di validazione del piano salvato:
        # serve a chi indaga, non a chi legge il pannello. Va nel log, con la
        # richiesta per ritrovarlo.
        logger.warning(
            "piano non leggibile (request_id=%s): %s", _request_id(request), exc
        )
        return api_error_response(
            request,
            status_code=409,
            code="unreadable_plan",
            message="Il piano di questo processo non e' leggibile: va rigenerato.",
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        return api_error_response(
            request,
            status_code=500,
            code="server_error",
            message="Errore interno del server.",
            detail=exc.__class__.__name__,
        )
