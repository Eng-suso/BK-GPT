"""Il segnale di vita del processo delle code, per l'app e per Docker (SEC-11).

`beat()` scrive due cose. Una riga in `worker_status` con i contatori delle
degradazioni, che l'app somma ai suoi: senza, il pannello Stato direbbe "tutto bene"
mentre l'ingestion si guasta in un altro processo. E un file, che l'healthcheck del
container guarda: si aggiorna solo se il database risponde e nessun giro e' fermo.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import Engine, text

from backend.db import canonical_session
from backend.services import degradation_counters
from backend.settings import settings

logger = logging.getLogger(__name__)

NAME = "canonical_worker"
#: Lo stesso percorso sta nell'healthcheck di `ops/docker-compose.prod.yml`.
ALIVE_FILE = Path("/tmp/delir-worker-alive")
EVERY_SECONDS = 30.0
_SILENT_AFTER_SECONDS = 120
#: Una passata di ingestion sono venti documenti letti da un modello: puo' durare.
STALLED_AFTER_SECONDS = 1800.0


def beat(engine: Engine, *, stalled: bool, alive_file: Path = ALIVE_FILE) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO worker_status (name, beat_at, stalled, counters) "
                "VALUES (:n, now(), :s, CAST(:c AS jsonb)) "
                "ON CONFLICT (name) DO UPDATE SET beat_at = excluded.beat_at, "
                "  stalled = excluded.stalled, counters = excluded.counters"
            ),
            {"n": NAME, "s": stalled, "c": json.dumps(degradation_counters.snapshot())},
        )
    if not stalled:
        alive_file.touch()


def remote_counters(consultant_id: str) -> dict[str, int]:
    """I contatori del worker, visti dall'app. Vuoto se le code le drena l'app stessa.

    Un worker che tace o ha un giro fermo e' a sua volta una degradazione.
    """
    if (
        settings.canonical_worker_url
        or not settings.canonical_database_url
        or not settings.workers_in_process
    ):
        return {}
    try:
        with canonical_session(consultant_id) as session:
            row = session.execute(
                text(
                    "SELECT counters, stalled, "
                    "  beat_at < now() - make_interval(secs => :silent) AS silent "
                    "FROM worker_status WHERE name = :n"
                ),
                {"n": NAME, "silent": _SILENT_AFTER_SECONDS},
            ).one_or_none()
    except Exception:  # noqa: BLE001 — il pannello deve rispondere, e dire cosa non sa
        logger.exception("stato del worker non leggibile")
        return {f"{NAME}:unreadable": 1}
    if row is None or row.silent:
        return {**(row.counters if row else {}), f"{NAME}:stopped": 1}
    return {**row.counters, f"{NAME}:stalled": 1} if row.stalled else dict(row.counters)
