"""Le code del canonical in un processo loro: ingestion, Neo4j, Mem0.

    python -m backend.workers.canonical_worker

E' il servizio `worker` di produzione, l'unico con la password di `delir_worker`
(SEC-11). Non serve richieste e non migra: parte dopo le migrazioni.
"""

from __future__ import annotations

import asyncio
import logging
import signal

from backend.llm.egress import assert_egress_is_defensible
from backend.settings import settings
from backend.workers.supervisor import run_canonical_workers

logger = logging.getLogger(__name__)


async def main() -> None:
    if not settings.canonical_worker_url:
        # Senza, girerebbe a vuoto e le code crescerebbero in silenzio.
        raise RuntimeError("CANONICAL_WORKER_URL non configurata: il worker non puo' leggere le code.")
    assert_egress_is_defensible()
    task = asyncio.create_task(run_canonical_workers(), name="canonical_workers")
    # Nel container e' il processo 1: senza un gestore, SIGTERM verrebbe ignorato.
    for received in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(received, task.cancel)
    logger.info("worker del canonical avviato (ingest + graph + mem0)")
    try:
        await task
    except asyncio.CancelledError:
        logger.info("worker del canonical fermato")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(main())
