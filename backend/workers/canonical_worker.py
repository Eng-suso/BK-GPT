"""Le code del canonical in un processo loro: ingestion, Neo4j, Mem0.

    python -m backend.workers.canonical_worker

E' il servizio `worker` di produzione, l'unico con la password di `delir_worker`
(SEC-11). Non serve richieste e non migra: parte dopo le migrazioni.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal

from sqlalchemy import create_engine

from backend.llm.egress import assert_egress_is_defensible
from backend.private_logs import keep_customer_text_out
from backend.settings import environment_is_open, settings
from backend.workers import heartbeat, supervisor

logger = logging.getLogger(__name__)


async def _beat_forever() -> None:
    engine = create_engine(str(settings.canonical_worker_url), future=True, pool_pre_ping=True)
    try:
        while True:
            stalled = supervisor.oldest_pass_age() > heartbeat.STALLED_AFTER_SECONDS
            try:
                await asyncio.to_thread(heartbeat.beat, engine, stalled=stalled)
            except Exception:  # noqa: BLE001 — il file non si aggiorna: lo vede Docker
                logger.exception("segnale di vita non scritto")
            await asyncio.sleep(heartbeat.EVERY_SECONDS)
    finally:
        engine.dispose()


async def main() -> None:
    if not settings.canonical_worker_url:
        # Senza, girerebbe a vuoto e le code crescerebbero in silenzio.
        raise RuntimeError("CANONICAL_WORKER_URL non configurata: il worker non puo' leggere le code.")
    assert_egress_is_defensible()
    task = asyncio.create_task(supervisor.run_canonical_workers(), name="canonical_workers")
    # Nel container e' il processo 1: senza un gestore, SIGTERM verrebbe ignorato.
    for received in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(received, task.cancel)
    beats = asyncio.create_task(_beat_forever(), name="heartbeat")
    logger.info("worker del canonical avviato (ingest + graph + mem0)")
    try:
        await task
    except asyncio.CancelledError:
        logger.info("worker del canonical fermato")
    finally:
        beats.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await beats


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if not environment_is_open():
        keep_customer_text_out()
    asyncio.run(main())
