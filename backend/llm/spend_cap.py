"""Il freno d'emergenza: un tetto di spesa per tutta l'installazione, sulle 24 ore.

Il contatore d'uso (`budget.py`) ferma il consulente alla richiesta successiva,
e lascia arrivare in fondo il lavoro gia' accettato: lettura dei file, grafo,
memoria, ricostruzione del piano. E' giusto per il consulente, ma lascia aperta
la porta da cui il credito e' finito il 18/09: un difetto che fa partire cento
chiamate in background non lo ferma nessun limite per persona.

Questo tetto non guarda chi spende: guarda quanto ha speso l'installazione nelle
ultime 24 ore, dal registro dei consumi, e quando lo supera:

- il gateway, il client della chat e Mem0 rifiutano le chiamate nuove, e la riga
  del registro lo dice (`refused`, `SpendCapReached`);
- le code smettono di prendere lavori: restano in coda, non si perdono, e
  ripartono da sole quando la finestra delle 24 ore scorre (`supervisor`);
- la chat, le azioni dirette e le registrazioni rispondono 429 con un messaggio
  per il consulente.

`SpendCapReached` e' una `MissingProviderKey`: ogni punto che oggi sa andare
avanti senza chiave (il rerank lessicale, la risoluzione delle entita' per
regole) fa lo stesso a tetto raggiunto, invece di rompersi.

Non sostituisce il limite di spesa sulla console del fornitore, che resta la
rete di sicurezza per cio' che il registro non vede. Lo rende raro.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from backend.llm_config import MissingProviderKey
from backend.settings import settings

_WINDOW = timedelta(hours=24)
#: Quanto vale una lettura del registro. Il tetto si controlla a ogni chiamata
#: al modello: senza cache sarebbe una query per chiamata.
_CACHE_SECONDS = 30.0
#: Ogni quanto una coda in pausa ricontrolla il tetto: piu' spesso della cache
#: non servirebbe. Lo usano il supervisore e i worker in processi a se'.
PAUSE_SECONDS = 30.0

MESSAGE = (
    "Il servizio ha raggiunto il tetto giornaliero dell'installazione (spesa o token). "
    "Riprende da solo entro 24 ore; l'amministratore puo' alzarlo."
)

# L'ultima lettura di ogni misura (`usd`, `tokens`): (istante, valore). Due
# misure, due letture, un lucchetto.
_readings: dict[str, tuple[float, object]] = {}
# Una sola rilettura alla volta: alla scadenza della cache i thread dell'API e
# dei worker la vedono scaduta insieme, e rileggerebbero il registro tutti.
_refresh = threading.Lock()
logger = logging.getLogger(__name__)


class SpendCapReached(MissingProviderKey):
    """Il tetto di spesa dell'installazione e' raggiunto: la chiamata non parte."""


def _limit() -> Decimal | None:
    value = Decimal(str(settings.usage_hard_cap_daily_usd or 0))
    return value if value > 0 else None


def _token_limit() -> int | None:
    value = int(settings.usage_hard_cap_daily_tokens or 0)
    return value if value > 0 else None


def spent_last_24h(now: datetime | None = None) -> Decimal:
    """La spesa delle ultime 24 ore, modelli e audio, di tutti i tenant.

    Le righe dei modelli senza prezzo si contano al prezzo di ripiego,
    pessimista, come nel contatore d'uso: un costo sconosciuto fa scattare il
    freno prima, mai dopo. L'audio senza prezzo al minuto non ha un ripiego
    sensato a token e resta fuori: il suo tetto e' in ore, nel contatore.
    """
    from backend.llm import ledger
    from backend.llm.budget import usd_of

    end = now or datetime.now(UTC)
    start = (end - _WINDOW).isoformat()
    models, audio = ledger.per_finestre({"day": start}, fine=end.isoformat())
    return usd_of(models["day"]) + audio["day"].costo_noto


def tokens_last_24h(now: datetime | None = None) -> int:
    """I token dei modelli (letti e prodotti) delle ultime 24 ore, di tutti i tenant.

    Serve quando il budget dell'installazione e' in token e non in dollari: un
    piano gratuito del fornitore concede un numero di token al giorno, e li
    conta tutti, quelli serviti dalla cache compresi. L'audio, che si paga a
    minuto, resta fuori.
    """
    from backend.llm import ledger

    end = now or datetime.now(UTC)
    start = (end - _WINDOW).isoformat()
    models, _audio = ledger.per_finestre({"day": start}, fine=end.isoformat())
    return int(models["day"].input) + int(models["day"].output)


def _fresh(name: str, read, empty):
    """L'ultima lettura della misura `name`, rinnovata se scaduta.

    La lettura nuova si scrive sotto il lucchetto: chi trova la rilettura gia'
    in corso usa l'ultima lettura senza aspettare e senza riscriverla, cosi' una
    lettura vecchia non copre mai quella appena fatta. Un registro che non
    risponde lascia l'ultima lettura invece di sollevare dentro i loop dei worker.
    """
    cache = _readings.get(name)
    now = time.monotonic()
    if (cache is None or now - cache[0] > _CACHE_SECONDS) and _refresh.acquire(blocking=cache is None):
        try:
            # Riletta sotto il lucchetto: chi aspettava la prima lettura la
            # trova gia' fatta e non rilegge il registro.
            cache = _readings.get(name)
            if cache is None or now - cache[0] > _CACHE_SECONDS:
                try:
                    cache = (now, read())
                except Exception:  # noqa: BLE001 - il freno non deve fermare le code se il registro non risponde
                    logger.warning("tetto di spesa: lettura del registro fallita", exc_info=True)
                    cache = (now, cache[1] if cache is not None else empty)
                _readings[name] = cache
        finally:
            _refresh.release()
    return cache


def tripped() -> bool:
    """Se un tetto e' raggiunto: dollari o token delle 24 ore. Spenti (0): mai."""
    limit = _limit()
    if limit is not None:
        cache = _fresh("usd", lambda: spent_last_24h(), Decimal(0))
        if cache is not None and Decimal(str(cache[1])) >= limit:
            return True
    token_limit = _token_limit()
    if token_limit is not None:
        cache = _fresh("tokens", lambda: tokens_last_24h(), 0)
        if cache is not None and int(cache[1]) >= token_limit:
            return True
    return False


def check() -> None:
    """Il permesso di spendere, chiesto da ogni punto che sta per chiamare un modello.

    Raises:
        SpendCapReached: Se il tetto delle 24 ore e' raggiunto.
    """
    if tripped():
        raise SpendCapReached(MESSAGE)


def reset_cache() -> None:
    """Dimentica l'ultima lettura. Per i test: il tetto si rilegge dai settings a
    ogni chiamata, quindi alzarlo vale subito anche senza questa funzione."""
    _readings.clear()


def log_pause(name: str, *, paused: bool) -> None:
    """Il passaggio fra pausa e ripresa di una coda, detto una volta sola."""
    if paused:
        logger.warning("%s: in pausa, tetto di spesa dell'installazione raggiunto", name)
    else:
        logger.info("%s: riprende, la spesa e' tornata sotto il tetto", name)


def pause_while_tripped(name: str, *, poll_seconds: float = PAUSE_SECONDS) -> None:
    """Per i worker in processi a se' (`python -m backend.workers.*`): aspetta.

    Stessa regola del supervisore in-process: a tetto raggiunto non si prendono
    lavori, e quelli in coda aspettano invece di fallire.
    """
    if not tripped():
        return
    log_pause(name, paused=True)
    while tripped():
        time.sleep(poll_seconds)
    log_pause(name, paused=False)
