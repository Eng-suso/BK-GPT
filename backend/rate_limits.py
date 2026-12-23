"""Quante richieste puo' fare un account, o un indirizzo di rete, in poco tempo.

Il contatore d'uso (`llm/budget.py`) limita la **spesa**; qui si limita il
**ritmo** e quanto lavoro lento gira insieme. Servono entrambi: sessantaquattro
turni di chat aperti dallo stesso account occupano tutti i posti dell'app
(`api_worker_threads`) molto prima di consumare un budget.

- `RateLimit`: un secchiello di gettoni per chiave. Lascia passare una raffica
  fino al limite, poi il ritmo medio.
- `Slots`: quante operazioni lente insieme per account. Chi arriva dopo aspetta
  un posto per `wait_seconds`, poi riceve 429.

I conteggi stanno in memoria: l'app gira in un solo processo (vedi
`ops/docker/entrypoint.sh`). Un riavvio li azzera. Con piu' processi ognuno
conterebbe per se': andrebbero spostati in un archivio comune.

La chiave e' lo spazio di lavoro, che con gli account personali coincide con la
persona: e' provato dal token, non da un'intestazione scelta da chi chiama.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import math
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass, field

from fastapi import HTTPException
from starlette.types import Scope

from backend.private_logs import Plain
from backend.settings import environment_is_open, settings

logger = logging.getLogger(__name__)

#: Oltre queste chiavi si buttano quelle tornate piene, che non dicono piu' nulla.
_MAX_KEYS = 10_000
#: Ogni quanto chi aspetta un posto ricontrolla.
_SLOT_POLL_SECONDS = 0.1
#: Un avviso per limite ogni tanto: chi insiste non deve riempire anche i log.
_LOG_EVERY_SECONDS = 60.0


def enabled() -> bool:
    """Accesi ovunque tranne in sviluppo, se la configurazione non dice altro."""
    if settings.delir_rate_limits_enabled is not None:
        return settings.delir_rate_limits_enabled
    return not environment_is_open()


def _seconds(count: int) -> str:
    return "un secondo" if count == 1 else f"{count} secondi"


def too_many_requests(wait: float) -> HTTPException:
    """Il 429, con quanto aspettare detto alla persona e al client."""
    seconds = max(1, math.ceil(wait))
    return HTTPException(
        status_code=429,
        detail=f"Troppe richieste in poco tempo. Aspetta {_seconds(seconds)} e riprova.",
        headers={"Retry-After": str(seconds)},
    )


@dataclass
class RateLimit:
    """Al massimo `limit` richieste ogni `per_seconds`, per chiave."""

    name: str
    limit: int
    per_seconds: float
    _buckets: dict[str, tuple[float, float]] = field(default_factory=dict, repr=False)
    _logged_at: float = field(default=-math.inf, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def take(self, key: str) -> float:
        """Prende un gettone. Zero: si passa; altrimenti i secondi da aspettare."""
        rate = self.limit / self.per_seconds
        with self._lock:
            # Letto sotto il lucchetto: un orologio letto prima potrebbe tornare indietro.
            now = time.monotonic()
            tokens, last = self._buckets.get(key, (float(self.limit), now))
            tokens = min(float(self.limit), tokens + (now - last) * rate)
            allowed = tokens >= 1
            self._buckets[key] = (tokens - 1 if allowed else tokens, now)
            if len(self._buckets) > _MAX_KEYS:
                self._forget(now)
        if allowed:
            return 0.0
        return (1 - tokens) / rate

    def _forget(self, now: float) -> None:
        """Via i secchielli tornati pieni; se non basta, i meno recenti.

        Chi cambia indirizzo a ogni richiesta non deve poter riempire la memoria.
        """
        self._buckets = {key: bucket for key, bucket in self._buckets.items() if now - bucket[1] < self.per_seconds}
        if len(self._buckets) > _MAX_KEYS:
            recent = sorted(self._buckets.items(), key=lambda item: item[1][1], reverse=True)
            self._buckets = dict(recent[: _MAX_KEYS // 2])

    def check(self, key: str) -> None:
        """Come `take`, ma solleva il 429."""
        if not enabled():
            return
        wait = self.take(key)
        if wait > 0:
            now = time.monotonic()
            if now - self._logged_at >= _LOG_EVERY_SECONDS:
                self._logged_at = now
                # Il nome del limite, mai la chiave: e' una persona o il suo indirizzo.
                logger.warning("limite di richieste raggiunto: %s", Plain(self.name))
            raise too_many_requests(wait)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class Place:
    """Un posto preso. Si libera quando l'ultimo che ci lavora ha finito.

    La richiesta puo' chiudersi prima del lavoro che ha avviato: chi stacca la
    connessione a meta' di un turno non deve liberare il posto, altrimenti ne
    aprirebbe quanti ne vuole. Chi avvia un thread chiama `hold`, e alla fine `release`.
    """

    def __init__(self, slots: Slots, key: str) -> None:
        self._slots = slots
        self._key = key
        self._workers = 1
        self._lock = threading.Lock()

    def hold(self) -> None:
        with self._lock:
            self._workers += 1

    def release(self) -> None:
        with self._lock:
            self._workers -= 1
            last = self._workers == 0
        if last:
            self._slots.leave(self._key)


#: Il posto della richiesta in corso, per chi avvia un thread che le sopravvive.
current_place: ContextVar[Place | None] = ContextVar("current_place", default=None)


@dataclass
class Slots:
    """Quante operazioni lente insieme per chiave; le altre aspettano, poi 429."""

    name: str
    at_once: int
    wait_seconds: float
    message: str
    _busy: dict[str, int] = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def try_enter(self, key: str) -> bool:
        with self._lock:
            busy = self._busy.get(key, 0)
            if busy >= self.at_once:
                return False
            self._busy[key] = busy + 1
            return True

    def leave(self, key: str) -> None:
        with self._lock:
            left = self._busy.get(key, 0) - 1
            if left > 0:
                self._busy[key] = left
            else:
                self._busy.pop(key, None)

    async def enter(self, key: str) -> Place:
        """Prende un posto, aspettando nell'event loop: chi aspetta non occupa un thread."""
        deadline = time.monotonic() + self.wait_seconds
        while not self.try_enter(key):
            if time.monotonic() >= deadline:
                logger.warning("troppe operazioni insieme: %s", Plain(self.name))
                raise HTTPException(status_code=429, detail=self.message, headers={"Retry-After": "10"})
            await asyncio.sleep(_SLOT_POLL_SECONDS)
        return Place(self, key)


# --- i limiti ----------------------------------------------------------------
# Larghi per chi lavora, stretti per chi automatizza. Una pagina apre 20-30
# richieste e un run in corso ne fa una ogni due secondi.

#: Tutte le richieste di un account, comprese quelle che non costano niente.
ACCOUNT = RateLimit("account", limit=600, per_seconds=60)
#: Tutte le richieste all'API da un indirizzo, prima di sapere chi e': uno studio
#: intero esce spesso da un indirizzo solo.
ADDRESS = RateLimit("indirizzo", limit=1_800, per_seconds=60)
#: Il link del cliente, che non chiede credenziali.
SHARED_LINK = RateLimit("link condiviso", limit=60, per_seconds=60)

CHAT = RateLimit("chat", limit=20, per_seconds=60)
AI_ACTION = RateLimit("azione con il modello", limit=20, per_seconds=60)
#: Ogni registrazione dal vivo finisce con una trascrizione del file: due conti separati,
#: e il secondo piu' largo, o si perderebbe un'intervista gia' registrata.
LIVE_RECORDING = RateLimit("registrazione dal vivo", limit=20, per_seconds=600)
TRANSCRIPTION = RateLimit("trascrizione", limit=40, per_seconds=600)
UPLOAD = RateLimit("caricamento", limit=120, per_seconds=600)
SIMULATION = RateLimit("simulazione", limit=60, per_seconds=600)

#: Un turno occupa un thread dell'app fino a `agent_run_deadline_seconds`.
CHAT_SLOTS = Slots(
    "chat",
    at_once=4,
    wait_seconds=0,
    message="Hai già quattro risposte in corso. Aspetta che una finisca, poi reinvia.",
)
AI_ACTION_SLOTS = Slots(
    "azione con il modello",
    at_once=3,
    wait_seconds=0,
    message="Hai già tre elaborazioni in corso. Aspetta che una finisca, poi riprova.",
)
#: Un file intero sta in memoria mentre lo si controlla: gli altri aspettano il turno.
FILE_SLOTS = Slots(
    "file",
    at_once=3,
    wait_seconds=60,
    message="Stai caricando troppi file insieme. Aspetta che finiscano, poi riprova.",
)

#: La trascrizione di un'intervista dura minuti: non deve tenere occupati i posti dei file.
TRANSCRIPTION_SLOTS = Slots(
    "trascrizione",
    at_once=2,
    wait_seconds=60,
    message="Hai già due trascrizioni in corso. Aspetta che una finisca, poi riprova.",
)

ALL_LIMITS = (ACCOUNT, ADDRESS, SHARED_LINK, CHAT, AI_ACTION, LIVE_RECORDING, TRANSCRIPTION, UPLOAD, SIMULATION)


# --- chi chiama, visto dalla rete --------------------------------------------


def client_address(scope: Scope) -> str:
    """L'indirizzo da contare, che chi chiama non puo' scegliere.

    Dietro un proxy vale l'intestazione che il proxy scrive
    (`DELIR_CLIENT_IP_HEADER`: `CF-Connecting-IP` con Cloudflare). Se porta un
    elenco conta l'ultimo elemento, quello aggiunto dal proxy: i precedenti li
    manda il client. Un IPv6 si conta per /64, che e' di una persona sola.
    """
    header = settings.delir_client_ip_header.strip().lower().encode("latin-1")
    raw = ""
    if header:
        values = [value for name, value in scope.get("headers", ()) if name == header]
        raw = values[-1].decode("latin-1").rsplit(",", 1)[-1].strip() if values else ""
    if not raw:
        raw = (scope.get("client") or ("sconosciuto",))[0]
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return "sconosciuto"
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network((address, 64), strict=False).network_address)
    return str(address)
