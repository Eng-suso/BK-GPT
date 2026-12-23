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
from backend.private_logs import Plain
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

# L'ultima lettura del registro: (istante, spesa, token). Una lettura per
# entrambi i tetti.
_reading: tuple[float, Decimal, int] | None = None
# L'ultima lettura per account: (istante, account oltre la loro quota).
_over_share: tuple[float, frozenset[str]] | None = None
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


def usage_last_24h(now: datetime | None = None) -> tuple[Decimal, int]:
    """Spesa e token delle ultime 24 ore, di tutti i tenant, con una sola lettura.

    La spesa: modelli e audio. Le righe dei modelli senza prezzo si contano al
    prezzo di ripiego, pessimista, come nel contatore d'uso: un costo
    sconosciuto fa scattare il freno prima, mai dopo. L'audio senza prezzo al
    minuto non ha un ripiego sensato a token e resta fuori: il suo tetto e' in
    ore, nel contatore.

    I token: letti e prodotti dai modelli, quelli serviti dalla cache compresi,
    perche' un piano gratuito del fornitore li conta tutti. L'audio, che si
    paga a minuto, resta fuori.
    """
    from backend.llm import ledger
    from backend.llm.budget import usd_of

    end = now or datetime.now(UTC)
    start = (end - _WINDOW).isoformat()
    models, audio = ledger.per_finestre({"day": start}, fine=end.isoformat())
    day = models["day"]
    return usd_of(day) + audio["day"].costo_noto, int(day.input) + int(day.output)


def spent_last_24h(now: datetime | None = None) -> Decimal:
    """La spesa delle ultime 24 ore (vedi `usage_last_24h`)."""
    return usage_last_24h(now)[0]


def tokens_last_24h(now: datetime | None = None) -> int:
    """I token delle ultime 24 ore (vedi `usage_last_24h`)."""
    return usage_last_24h(now)[1]


def _usage() -> tuple[Decimal, int]:
    """L'ultima lettura di spesa e token, rinnovata se scaduta.

    La lettura nuova si scrive sotto il lucchetto: chi trova la rilettura gia'
    in corso usa l'ultima lettura senza aspettare e senza riscriverla, cosi' una
    lettura vecchia non copre mai quella appena fatta. Un registro che non
    risponde lascia l'ultima lettura invece di sollevare dentro i loop dei worker.
    """
    global _reading
    reading = _reading
    now = time.monotonic()
    if (reading is None or now - reading[0] > _CACHE_SECONDS) and _refresh.acquire(blocking=reading is None):
        try:
            # Riletta sotto il lucchetto: chi aspettava la prima lettura la
            # trova gia' fatta e non rilegge il registro.
            reading = _reading
            if reading is None or now - reading[0] > _CACHE_SECONDS:
                try:
                    reading = (now, *usage_last_24h())
                except Exception:  # noqa: BLE001 - il freno non deve fermare le code se il registro non risponde
                    logger.warning("tetto di spesa: lettura del registro fallita", exc_info=True)
                    reading = (now, *(reading[1:] if reading is not None else (Decimal(0), 0)))
                _reading = reading
        finally:
            _refresh.release()
    assert reading is not None
    return reading[1], reading[2]


def tripped() -> bool:
    """Se un tetto e' raggiunto: dollari o token delle 24 ore. Spenti (0): mai."""
    limit, token_limit = _limit(), _token_limit()
    if limit is None and token_limit is None:
        return False
    spent, tokens = _usage()
    return (limit is not None and spent >= limit) or (token_limit is not None and tokens >= token_limit)


def check() -> None:
    """Il permesso di spendere, chiesto da ogni punto che sta per chiamare un modello.

    Raises:
        SpendCapReached: Se il tetto delle 24 ore e' raggiunto.
    """
    if tripped():
        raise SpendCapReached(MESSAGE)


def accounts_over_share(now: datetime | None = None) -> frozenset[str]:
    """Gli account il cui lavoro in background aspetta: hanno usato la loro quota.

    Le code dei worker li saltano (`workspace_database`) e servono gli altri. Il
    loro lavoro non si perde: riparte quando la finestra delle 24 ore scorre.
    Senza, un solo account che carica cento file consumava il tetto di tutti, e
    la chat si fermava per chiunque.
    """
    global _over_share
    share = Decimal(str(settings.usage_hard_cap_account_share))
    limit, token_limit = _limit(), _token_limit()
    if share >= 1 or (limit is None and token_limit is None):
        return frozenset()
    clock = time.monotonic()
    if _over_share is not None and clock - _over_share[0] <= _CACHE_SECONDS:
        return _over_share[1]
    from backend.llm import ledger
    from backend.llm.budget import usd_of

    end = now or datetime.now(UTC)
    try:
        totals = ledger.per_tenant((end - _WINDOW).isoformat(), end.isoformat())
    except Exception:  # noqa: BLE001 - come `_usage`: un registro muto non ferma le code
        logger.warning("quota per account: lettura del registro fallita", exc_info=True)
        return _over_share[1] if _over_share is not None else frozenset()
    over = frozenset(
        tenant
        for tenant, (models, audio) in totals.items()
        if (limit is not None and usd_of(models) + audio.costo_noto >= limit * share)
        or (token_limit is not None and int(models.input) + int(models.output) >= token_limit * share)
    )
    if len(totals) < 2:
        # Nessun altro sta usando DeliR: non c'e' nessuno a cui lasciare la meta'.
        over = frozenset()
    if over:
        logger.info("quota per account raggiunta: il lavoro in background di %d account aspetta", len(over))
    _over_share = (clock, over)
    return over


def reset_cache() -> None:
    """Dimentica l'ultima lettura. Per i test: il tetto si rilegge dai settings a
    ogni chiamata, quindi alzarlo vale subito anche senza questa funzione."""
    global _reading, _over_share
    _reading = None
    _over_share = None


def log_pause(name: str, *, paused: bool) -> None:
    """Il passaggio fra pausa e ripresa di una coda, detto una volta sola."""
    if paused:
        logger.warning("%s: in pausa, tetto di spesa dell'installazione raggiunto", Plain(name))
    else:
        logger.info("%s: riprende, la spesa e' tornata sotto il tetto", Plain(name))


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
