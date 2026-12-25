"""Protezioni HTTP valide per ogni richiesta: quante ne arrivano da un
indirizzo, quanto possono essere grandi, chi puo' mandare un corpo grande, e
quali intestazioni di sicurezza porta ogni risposta.

Sono middleware ASGI puri e non `@app.middleware("http")`: il limite sul corpo
deve contare i byte mentre arrivano, prima che una rotta li legga, e le
intestazioni devono stare anche sulle risposte in streaming della chat.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend import rate_limits
from backend.api.errors import api_error_response


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class BodyLimit:
    """Un limite proprio per le POST a certi indirizzi (``path`` intero).

    Un limite piu' largo va dato solo a rotte che leggono il corpo **dopo** aver
    verificato chi chiama: altrimenti chiunque riempie il disco.
    """

    path: re.Pattern[str]
    max_bytes: int
    message: str


class BodySizeLimitMiddleware:
    """Rifiuta con 413 le richieste HTTP il cui corpo supera `max_bytes`.

    Il controllo su `Content-Length` ferma subito chi dichiara un corpo enorme;
    il conteggio dei byte ferma chi non lo dichiara (chunked) o mente. Senza,
    ogni upload veniva scritto per intero in un file temporaneo prima che una
    rotta potesse guardarne la dimensione: bastavano poche richieste grandi per
    riempire il disco o la memoria del container.

    Oltre il limite l'app non riceve altri byte: vede il client disconnesso, e
    quello che prova a rispondere si scarta. Il 413 lo scrive questo
    middleware. Un'eccezione sollevata dentro `receive` non bastava: FastAPI la
    trasforma in un 400 ("error parsing the body") e i middleware `http` la
    avvolgono in un gruppo di eccezioni.
    """

    def __init__(
        self, app: ASGIApp, *, max_bytes: int, message: str, exceptions: Sequence[BodyLimit] = ()
    ) -> None:
        self.app = app
        self.general = BodyLimit(re.compile(""), max_bytes, message)
        self.exceptions = tuple(exceptions)

    def _limit(self, scope: Scope) -> BodyLimit:
        if scope["method"] == "POST":
            for limit in self.exceptions:
                if limit.path.fullmatch(scope["path"]):
                    return limit
        return self.general

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self._limit(scope)
        declared = _content_length(scope)
        if declared is not None and declared > limit.max_bytes:
            await self._reject(scope, receive, send, limit)
            return

        received = 0
        exceeded = False
        response_started = False

        async def counting_receive() -> Message:
            nonlocal received, exceeded
            if exceeded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit.max_bytes:
                    exceeded = True
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started
            if exceeded and not response_started:
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except Exception:  # noqa: BLE001 - qualunque forma prenda la disconnessione simulata
            # Il "client disconnesso" che l'app ha visto non e' un guasto: la
            # risposta e' il 413. Resta nei log, se fosse altro.
            if not exceeded or response_started:
                raise
            logger.debug("richiesta oltre il limite interrotta", exc_info=True)
        if exceeded and not response_started:
            await self._reject(scope, receive, send, limit)

    async def _reject(self, scope: Scope, receive: Receive, send: Send, limit: BodyLimit) -> None:
        response = api_error_response(
            Request(scope, receive),
            status_code=413,
            code="payload_too_large",
            message=limit.message,
            headers={"Connection": "close"},
        )
        await response(scope, receive, send)


async def _refuse(exc: HTTPException, scope: Scope, receive: Receive, send: Send) -> None:
    """Un rifiuto prima delle rotte, con la stessa forma degli errori delle rotte."""
    response = api_error_response(
        Request(scope, receive),
        status_code=exc.status_code,
        code={401: "unauthorized", 403: "forbidden", 429: "rate_limited"}.get(exc.status_code, "service_unavailable"),
        message=str(exc.detail),
        retryable=exc.status_code in {429, 503},
        headers=dict(exc.headers or {}),
    )
    await response(scope, receive, send)


class AddressRateLimitMiddleware:
    """Il ritmo per indirizzo di rete, prima di sapere chi chiama.

    Copre cio' che il limite per account non vede: il link del cliente, i token
    sbagliati, le connessioni della trascrizione dal vivo. Le pagine e i file
    del frontend non contano.
    """

    PREFIXES = ("/v1/", "/chat", "/health/ready")

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"} and scope["path"].startswith(self.PREFIXES):
            address = rate_limits.client_address(scope)
            try:
                rate_limits.ADDRESS.check(address)
                if scope["path"].startswith("/v1/shared/"):
                    rate_limits.SHARED_LINK.check(address)
            except HTTPException as exc:
                if scope["type"] == "websocket":
                    # Chiuso prima di accettarlo: il server risponde 403.
                    await receive()
                    await send({"type": "websocket.close", "code": 1013})
                else:
                    await _refuse(exc, scope, receive, send)
                return
        await self.app(scope, receive, send)


class LongAnswerMiddleware:
    """Tiene aperta la connessione mentre si legge o si misura un event log grande.

    Il proxy davanti all'app chiude una richiesta che tace per cento secondi: il lavoro finirebbe, ma chi aspetta
    leggerebbe un errore. Oltre ``after`` secondi si risponde 200 e si manda uno spazio ogni ``every``: davanti a un
    JSON non conta. L'esito, se poi e' un errore, sta nel corpo con il suo stato in ``late_status``, che
    ``frontend/src/lib/http.ts`` legge come ogni altro errore.
    """

    def __init__(self, app: ASGIApp, *, paths: re.Pattern[str], after: float = 30.0, every: float = 15.0) -> None:
        self.app = app
        self.paths = paths
        self.after = after
        self.every = every

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.paths.fullmatch(scope["path"]):
            await self.app(scope, receive, send)
            return

        # Rispondere mentre il file sta ancora arrivando interromperebbe l'invio.
        arrived = asyncio.Event()
        if not _header(scope, b"content-length") and not _header(scope, b"transfer-encoding"):
            arrived.set()

        async def watched_receive() -> Message:
            message = await receive()
            if message["type"] != "http.request" or not message.get("more_body"):
                arrived.set()
            return message

        answer = _LateAnswer(send)
        waiting = asyncio.create_task(self._keep_alive(arrived, answer))
        try:
            await self.app(scope, watched_receive, answer.send)
        except Exception:
            await answer.fail(scope)
            raise
        finally:
            waiting.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await waiting

    async def _keep_alive(self, arrived: asyncio.Event, answer: _LateAnswer) -> None:
        await arrived.wait()
        await asyncio.sleep(self.after)
        while await answer.keep_alive():
            await asyncio.sleep(self.every)


class _LateAnswer:
    """La risposta dell'app; se la connessione e' gia' stata aperta, solo il corpo."""

    def __init__(self, send: Send) -> None:
        self._send = send
        self._lock = asyncio.Lock()
        self._opened = False
        self._status: int | None = None
        self._error = b""

    async def keep_alive(self) -> bool:
        """Un segno di vita; falso se la risposta vera e' iniziata."""
        async with self._lock:
            if self._status is not None:
                return False
            if not self._opened:
                self._opened = True
                await self._send({
                    "type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"application/json"), (b"x-accel-buffering", b"no")],
                })
            await self._send({"type": "http.response.body", "body": b" ", "more_body": True})
            return True

    async def send(self, message: Message) -> None:
        async with self._lock:
            if message["type"] == "http.response.start":
                self._status = message["status"]
                if self._opened:
                    return
            if not self._opened or message["type"] != "http.response.body" or (self._status or 0) < 400:
                await self._send(message)
                return
            self._error += message.get("body", b"")
            if not message.get("more_body"):
                await self._refuse(json.loads(self._error), self._status or 500)

    async def fail(self, scope: Scope) -> None:
        """Un guasto dopo aver aperto la risposta: chi aspetta lo deve sapere."""
        async with self._lock:
            if self._opened and self._status is None:
                self._status = 500
                response = api_error_response(
                    Request(scope), status_code=500, code="server_error", message="Errore del server. Riprova.", retryable=True
                )
                await self._refuse(json.loads(bytes(response.body)), 500)

    async def _refuse(self, body: dict[str, object], status: int) -> None:
        await self._send({"type": "http.response.body", "body": json.dumps({**body, "late_status": status}).encode()})


class IdentityBeforeBodyMiddleware:
    """Un corpo grande si legge solo dopo aver verificato chi lo manda.

    FastAPI legge tutto il corpo **prima** delle dipendenze della rotta, quindi
    prima del 401: chiunque poteva far scrivere all'app decine di MB a richiesta
    senza credenziali. Sotto `max_anonymous_bytes` non cambia niente.
    """

    def __init__(self, app: ASGIApp, *, max_anonymous_bytes: int, verify: Callable[[str], None]) -> None:
        self.app = app
        self.max_anonymous_bytes = max_anonymous_bytes
        self.verify = verify

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and self._may_be_large(scope):
            try:
                await run_in_threadpool(self.verify, _header(scope, b"authorization"))
            except HTTPException as exc:
                headers = {**(exc.headers or {}), "Connection": "close"}
                await _refuse(HTTPException(exc.status_code, exc.detail, headers), scope, receive, send)
                return
        await self.app(scope, receive, send)

    def _may_be_large(self, scope: Scope) -> bool:
        # Un corpo a pezzi puo' essere di qualunque misura. Prima della lunghezza: chi
        # le manda tutte e due mente sulla seconda, e il server legge a pezzi.
        if _header(scope, b"transfer-encoding"):
            return True
        return (_content_length(scope) or 0) > self.max_anonymous_bytes


def _header(scope: Scope, wanted: bytes) -> str:
    return next((value.decode("latin-1") for name, value in scope.get("headers", ()) if name == wanted), "")


def _content_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", ()):
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


def content_security_policy(connect_origins: Iterable[str] = ()) -> str:
    """La CSP della PWA servita dal backend.

    - script solo dal proprio origine, piu' `blob:` per l'AudioWorklet della
      trascrizione live (si carica da un Blob creato nella pagina);
    - stili inline ammessi: bpmn-js e Radix li scrivono a runtime;
    - `connect-src` il proprio origine (fetch e WebSocket) e, con gli account
      personali, il progetto Supabase che fa il login;
    - nessuna cornice altrui (`frame-ancestors 'none'`): niente clickjacking.

    E' la seconda difesa sotto la sanitizzazione del markdown della chat, che
    mostra testo generato dal modello e quindi pilotabile dai documenti caricati.
    """
    connect = " ".join(["'self'", *sorted(set(connect_origins))])
    return "; ".join(
        (
            "default-src 'self'",
            "script-src 'self' blob:",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "font-src 'self' data:",
            f"connect-src {connect}",
            "worker-src 'self' blob:",
            "media-src 'self' blob:",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        )
    )


def origin_of(url: str) -> str | None:
    """`https://x.supabase.co/qualcosa` -> `https://x.supabase.co`; `None` se non e' un URL."""
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    # Mai `netloc`: porterebbe utente e password dell'URL in ogni risposta.
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname}{port}"


def websocket_origin_of(origin: str) -> str | None:
    """`https://app.x` -> `wss://app.x`: i Safari prima della 15.4 non contano ws/wss in `'self'`."""
    parsed = origin_of(origin)
    if parsed is None:
        return None
    scheme, rest = parsed.split("://", 1)
    return f"{'wss' if scheme == 'https' else 'ws'}://{rest}"


class SecurityHeadersMiddleware:
    """Le intestazioni di sicurezza su ogni risposta HTTP.

    Una rotta che ha gia' scelto un valore (per esempio `Referrer-Policy:
    no-referrer` del cruscotto condiviso) lo tiene: qui si aggiunge, non si
    sovrascrive.
    """

    def __init__(self, app: ASGIApp, *, headers: dict[str, str]) -> None:
        self.app = app
        self.headers = [(name.lower().encode("latin-1"), value.encode("latin-1")) for name, value in headers.items()]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                present = {name.lower() for name, _ in message.get("headers", ())}
                extra = [(name, value) for name, value in self.headers if name not in present]
                message = {**message, "headers": [*message.get("headers", ()), *extra]}
            await send(message)

        await self.app(scope, receive, send_with_headers)


def security_headers(*, enforce_https: bool) -> dict[str, str]:
    """Le intestazioni di ogni risposta. HSTS solo dove si e' davvero dietro HTTPS.

    La CSP non e' qui: e' la politica delle pagine della PWA e la portano solo
    loro (`backend/app.py::PAGE_HEADERS`). Le altre pagine HTML, come la
    documentazione API in sviluppo, hanno bisogno di altro.
    """
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), geolocation=(), payment=(), usb=(), microphone=(self)",
    }
    if enforce_https:
        # Senza `includeSubDomains`: gli altri sottodomini del dominio non sono
        # di DeliR e non tocca a lei decidere come si aprono.
        headers["Strict-Transport-Security"] = "max-age=31536000"
    return headers
