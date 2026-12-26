"""Supervisore in-process delle code (INV-7).

In sviluppo l'app FastAPI drena anche le code del canonical (`kg_ingest_queue`,
`graph_outbox`, `mem0_projection_log`): la pipeline canonical -> Neo4j / Mem0 gira
senza processi separati.

In produzione no: quei tre giri vogliono la password di `delir_worker`, che legge le
code di tutti i consulenti, e l'app non deve averla (SEC-11). Li fa un processo a
parte, `python -m backend.workers.canonical_worker`; l'app, senza quella DSN, tiene
solo piano, confronto e fonti.
`FOR UPDATE SKIP LOCKED` rende sicuro anche farli girare in parallelo
all'app.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

from backend.llm import spend_cap
from backend.private_logs import Plain
from backend.settings import settings

logger = logging.getLogger(__name__)

_STATS_EVERY_SECONDS = 120.0
_CAP_PAUSE_SECONDS = spend_cap.PAUSE_SECONDS
_PRUNE_EVERY_SECONDS = 3600.0

# Executor dedicato: le passate di drain fanno I/O bloccante (Postgres, Neo4j,
# e per il piano anche chiamate al modello) e non devono competere con il
# threadpool di default che serve le route sync di FastAPI. Un posto per loop:
# con meno posti che loop, una passata lenta - la sintesi di un piano dura
# quanto dura un LLM - terrebbe fermi gli altri worker senza che nessuno lo
# veda, e il sintomo sarebbe una coda che non avanza.
# plan, conformance, i tre giri delle fonti, ingest, graph, mem0.
_LOOPS = 8
_EXECUTOR = ThreadPoolExecutor(max_workers=_LOOPS, thread_name_prefix="queue-worker")

_T = TypeVar("_T")

# Quando ogni giro ha finito l'ultima passata (`time.monotonic`).
_last_pass: dict[str, float] = {}


def oldest_pass_age() -> float:
    """Da quanti secondi il giro piu' lento non finisce una passata."""
    return time.monotonic() - min(_last_pass.values(), default=time.monotonic())


async def _run(fn: Callable[[], _T]) -> _T:
    return await asyncio.get_running_loop().run_in_executor(_EXECUTOR, fn)


async def _drain_loop(
    name: str,
    drain_once: Callable[[], int],
    stats: Callable[[], Mapping[str, float]],
    idle_sleep: float,
    prune: Callable[[], int] | None = None,
) -> None:
    loop = asyncio.get_running_loop()
    next_report = loop.time()
    next_prune = loop.time() + _PRUNE_EVERY_SECONDS
    paused = False
    while True:
        _last_pass[name] = time.monotonic()
        # Il freno d'emergenza: a tetto raggiunto la coda non prende lavori. Non
        # li fa fallire - fallendo andrebbero in dead-letter dopo i tentativi -
        # li lascia dove sono, e ripartono quando la finestra delle 24 ore scorre.
        if await _run(spend_cap.tripped):
            if not paused:
                spend_cap.log_pause(name, paused=True)
                paused = True
            await asyncio.sleep(_CAP_PAUSE_SECONDS)
            continue
        if paused:
            spend_cap.log_pause(name, paused=False)
            paused = False
        try:
            processed = await _run(drain_once)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — una passata storta non ferma il loop
            logger.exception("%s: passata fallita", Plain(name))
            processed = 0

        now = loop.time()
        if now >= next_report:
            next_report = now + _STATS_EVERY_SECONDS
            try:
                s = await _run(stats)
                if s["stuck"]:
                    logger.warning("%s: %d in coda, %d bloccati (dead-letter)", Plain(name), s["pending"], s["stuck"])
                elif s["pending"]:
                    logger.info("%s: %d in coda", Plain(name), s["pending"])
            except Exception:  # noqa: BLE001
                logger.debug("%s: queue_stats fallito", Plain(name), exc_info=True)

        if prune is not None and now >= next_prune:
            next_prune = now + _PRUNE_EVERY_SECONDS
            try:
                removed = await _run(prune)
                if removed:
                    logger.info("%s: potate %d righe processate", Plain(name), removed)
            except Exception:  # noqa: BLE001
                logger.debug("%s: prune fallito", Plain(name), exc_info=True)

        await asyncio.sleep(0.0 if processed else idle_sleep)


def _source_tasks() -> list[asyncio.Task[None]]:
    """I tre giri delle fonti: leggere un file, capire cosa dice, rimetterlo in tabella.

    Separati perche' un diario lungo un anno occupa il modello per minuti, e il file
    appena caricato da un altro consulente non deve aspettarlo.
    """
    from backend.workers import source_worker

    return [
        asyncio.create_task(_drain_loop(name, drain, source_worker.queue_stats, 1.0), name=name)
        for name, drain in (
            ("source_worker", source_worker.drain_reads_once),
            ("source_analysis_worker", source_worker.drain_analysis_once),
            ("source_tidy_worker", source_worker.drain_tidy_once),
        )
    ]


async def run_queue_workers() -> None:
    """Avvia i loop di drain e resta finche' non viene cancellato (lifespan)."""
    if "pytest" in sys.modules:  # i test drenano le code a mano
        return
    if not settings.workers_in_process:
        if not settings.source_worker_in_process:
            logger.info("worker in-process disattivati (workers_in_process=False)")
            return
        # Solo il lettore delle fonti: non spende token, e senza di lui i file
        # caricati non vengono mai letti.
        logger.info("worker in-process disattivati tranne source_worker")
        await _until_cancelled(_source_tasks())
        return

    from backend.workers import conformance_worker, plan_worker

    # Il piano vive nel workspace operativo, non nel canonical: la sua coda deve
    # girare anche dove il knowledge graph non e' configurato. Metterla insieme
    # agli altri worker significherebbe che senza Neo4j il piano smette di essere
    # materializzato e «Genera BPMN» torna a sintetizzarlo davanti all'utente.
    plan_task = asyncio.create_task(
        _drain_loop(
            "plan_worker", plan_worker.drain_and_sweep, plan_worker.queue_stats, 5.0,
        ),
        name="plan_worker",
    )

    # Il confronto con le fonti sta fuori dal percorso di chi aspetta: il disegno
    # esce subito, la verifica gira qui e il pannello la mostra quando arriva.
    conformance_task = asyncio.create_task(
        _drain_loop(
            "conformance_worker",
            conformance_worker.drain_and_sweep,
            conformance_worker.queue_stats,
            5.0,
        ),
        name="conformance_worker",
    )

    # La lettura delle fonti caricate vive nel workspace operativo, come il
    # piano: deve girare anche senza knowledge graph. Spenta solo se lo dice il
    # suo interruttore.
    source_tasks = _source_tasks() if settings.source_worker_in_process else []

    if not settings.canonical_worker_url:
        # In produzione e' normale: quei giri li fa il servizio `worker`.
        logger.info("nessuna DSN del worker: avviati plan_worker, conformance_worker e source_worker")
        await _until_cancelled([plan_task, conformance_task, *source_tasks])
        return

    logger.info("worker in-process avviati (plan + conformance + source + ingest + graph + mem0)")
    await _until_cancelled([plan_task, conformance_task, *source_tasks, *_canonical_tasks()])


def _canonical_tasks() -> list[asyncio.Task[None]]:
    """I tre giri del canonical: gli unici che usano la password di `delir_worker`."""
    from backend.workers import graph_worker, ingest_worker, mem0_worker

    return [
        asyncio.create_task(
            _drain_loop(name, worker.drain_once, worker.queue_stats, idle_sleep, worker.prune),
            name=name,
        )
        for name, worker, idle_sleep in (
            ("ingest_worker", ingest_worker, 1.0),
            ("graph_worker", graph_worker, 2.0),
            ("mem0_worker", mem0_worker, 3.0),
        )
    ]


async def run_canonical_workers() -> None:
    """Solo i giri del canonical, per il processo dedicato (`canonical_worker`)."""
    await _until_cancelled(_canonical_tasks())


async def _until_cancelled(tasks: list[asyncio.Task[None]]) -> None:
    try:
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
