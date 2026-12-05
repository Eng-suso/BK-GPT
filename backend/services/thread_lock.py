"""Un turno alla volta per conversazione, anche fra processi e repliche.

Il lock era un `threading.Lock` in un dizionario del processo: con due worker
uvicorn o due repliche dell'API, due turni sullo stesso thread scrivevano lo
stesso checkpoint insieme; e il dizionario non si svuotava mai, uno per ogni
conversazione mai aperta (docs/agents/ANALISI_HARNESS_AGENTI.md, V3).

Qui il lock ha due livelli:

- **nel processo**, un `threading.Lock`: il caso comune (stesso worker) non
  tocca il database;
- **fra processi**, un advisory lock di sessione di Postgres, sulla stessa base
  del checkpointer, tenuto su una connessione dedicata per tutto il turno. Se
  il processo muore la connessione cade e Postgres rilascia il lock da solo:
  e' la scadenza, senza timer da indovinare.

I lock vivono finche' qualcuno li usa (`WeakValueDictionary`): una
conversazione chiusa non lascia niente in memoria.

Se Postgres non risponde il turno non si blocca per questo: resta il lock del
processo, e il degrado si conta e si scrive nel log. Il checkpointer, che sta
sulla stessa base, fallira' comunque in modo visibile.
"""

from __future__ import annotations

import logging
import threading
import time
import weakref

from sqlalchemy import text

from backend.services import degradation_counters

logger = logging.getLogger(__name__)

# Lo spazio dei nomi della chiave: un advisory lock e' un intero di tutto il
# database, e altri moduli potrebbero usarne.
_KEY_PREFIX = "delir-agent-thread:"
_POLL_SECONDS = 0.2

_LOCKS: weakref.WeakValueDictionary[str, ThreadLock] = weakref.WeakValueDictionary()
_LOCKS_GUARD = threading.Lock()


def _engine():
    from backend.workspace_storage import workspace_engine

    return workspace_engine


class ThreadLock:
    """Il lock di una conversazione: prima il processo, poi Postgres."""

    def __init__(self, thread_id: str) -> None:
        self.thread_id = thread_id
        self._local = threading.Lock()
        self._connection = None

    def _try_database(self, connection) -> bool:
        return bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"),
                {"key": _KEY_PREFIX + self.thread_id},
            ).scalar()
        )

    def acquire(self, timeout: float) -> bool:
        """Prende il lock entro `timeout` secondi.

        Returns:
            `True` se il turno puo' partire, `False` se un altro turno della
            stessa conversazione lavora ancora (in questo processo o in un altro).
        """
        deadline = time.monotonic() + max(0.0, timeout)
        if not self._local.acquire(timeout=max(0.0, timeout)):
            return False
        try:
            connection = _engine().connect()
        except Exception as exc:  # noqa: BLE001 - il turno non si blocca per il lock distribuito
            logger.warning("lock del thread solo nel processo: Postgres non risponde", exc_info=True)
            degradation_counters.bump("thread_lock", "database_unavailable", detail=type(exc).__name__)
            return True
        try:
            while True:
                if self._try_database(connection):
                    # Il lock di sessione vive con la connessione: senza commit
                    # aperti, cosi' non tiene una transazione per tutto il turno.
                    connection.commit()
                    self._connection = connection
                    return True
                connection.commit()
                if time.monotonic() >= deadline:
                    break
                time.sleep(_POLL_SECONDS)
        except Exception as exc:  # noqa: BLE001 - come sopra
            logger.warning("lock del thread solo nel processo: advisory lock fallito", exc_info=True)
            degradation_counters.bump("thread_lock", "advisory_failed", detail=type(exc).__name__)
            connection.close()
            return True
        connection.close()
        self._local.release()
        return False

    def release(self) -> None:
        """Rilascia entrambi i livelli; il lock di Postgres per primo."""
        connection, self._connection = self._connection, None
        if connection is not None:
            try:
                connection.execute(
                    text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"),
                    {"key": _KEY_PREFIX + self.thread_id},
                )
                connection.commit()
            except Exception:  # noqa: BLE001 - chiudere la connessione rilascia comunque il lock
                logger.warning("advisory unlock fallito: la chiusura della connessione lo rilascia", exc_info=True)
            finally:
                connection.close()
        self._local.release()


def get_thread_lock(thread_id: str) -> ThreadLock:
    """Il lock della conversazione, lo stesso per tutti i turni che lo usano ora."""
    with _LOCKS_GUARD:
        lock = _LOCKS.get(thread_id)
        if lock is None:
            lock = ThreadLock(thread_id)
            _LOCKS[thread_id] = lock
        return lock
