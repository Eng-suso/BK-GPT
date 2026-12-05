"""Protezioni HTTP valide per ogni risposta: quanto puo' essere grande una
richiesta e quali intestazioni di sicurezza porta ogni risposta.

Sono middleware ASGI puri e non `@app.middleware("http")`: il limite sul corpo
deve contare i byte mentre arrivano, prima che una rotta li legga, e le
intestazioni devono stare anche sulle risposte in streaming della chat.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.api.errors import api_error_response


logger = logging.getLogger(__name__)

PAYLOAD_TOO_LARGE_MESSAGE = "Richiesta troppo grande."

#: Le pagine della documentazione API (solo negli ambienti aperti): FastAPI le
#: costruisce con uno script inline e i file di Swagger da un CDN, che la CSP
#: della PWA bloccherebbe.
API_DOCS_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc"})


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

    def __init__(self, app: ASGIApp, *, max_bytes: int, message: str = PAYLOAD_TOO_LARGE_MESSAGE) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.message = message

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = _content_length(scope)
        if declared is not None and declared > self.max_bytes:
            await self._reject(scope, receive, send)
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
                if received > self.max_bytes:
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
            await self._reject(scope, receive, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = api_error_response(
            Request(scope, receive),
            status_code=413,
            code="payload_too_large",
            message=self.message,
            headers={"Connection": "close"},
        )
        await response(scope, receive, send)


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
    sovrascrive. Sui percorsi in `csp_exempt_paths` la CSP non si manda.
    """

    def __init__(
        self, app: ASGIApp, *, headers: dict[str, str], csp_exempt_paths: frozenset[str] = frozenset()
    ) -> None:
        self.app = app
        self.headers = [(name.lower().encode("latin-1"), value.encode("latin-1")) for name, value in headers.items()]
        self.csp_exempt_paths = csp_exempt_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = self.headers
        if scope.get("path") in self.csp_exempt_paths:
            headers = [(name, value) for name, value in headers if name != b"content-security-policy"]

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                present = {name.lower() for name, _ in message.get("headers", ())}
                extra = [(name, value) for name, value in headers if name not in present]
                message = {**message, "headers": [*message.get("headers", ()), *extra]}
            await send(message)

        await self.app(scope, receive, send_with_headers)


def security_headers(*, enforce_https: bool, connect_origins: Iterable[str] = ()) -> dict[str, str]:
    """Le intestazioni per questo ambiente. HSTS solo dove si e' davvero dietro HTTPS."""
    headers = {
        "Content-Security-Policy": content_security_policy(connect_origins),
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
