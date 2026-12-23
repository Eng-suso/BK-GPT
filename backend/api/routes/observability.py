import logging
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException

from backend.private_logs import Plain
from backend.services import degradation_counters
from backend.services.eval_runner import run_observability_smoke_eval
from backend.services.trace_recorder import read_trace
from backend.security import get_current_consultant_id, get_current_tenant_id, require_principal


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1", tags=["observability"], dependencies=[Depends(require_principal)])


@router.get("/observability/traces/{trace_id}")
def get_observability_trace(trace_id: str):
    """La traccia di un turno, se appartiene a chi la chiede.

    Il `trace_id` viene consegnato al client nell'evento `start` dello stream:
    senza questo controllo bastava conoscerne uno per rileggere il turno di un
    altro spazio di lavoro. Una traccia altrui risponde come una che non esiste.
    """
    events = read_trace(trace_id, tenant_id=get_current_tenant_id())
    if events is None:
        raise HTTPException(status_code=404, detail="Traccia non trovata.")

    return {"trace_id": trace_id, "events": [event.model_dump() for event in events]}


@router.post("/evals/observability-smoke")
def run_observability_eval():
    return run_observability_smoke_eval()


@router.get("/observability/degradation")
def get_degradation_counters():
    """Contatori delle degradazioni silenziose del cervello (retrieval gateway,
    mirror KG), di questo processo e di quello delle code. Chiavi
    `component:outcome`; > 0 = fallback attivi da ispezionare (dettaglio nei log a
    livello WARNING)."""
    from backend.workers import heartbeat

    counts = Counter(degradation_counters.snapshot())
    counts.update(heartbeat.remote_counters(get_current_consultant_id()))
    return {"status": "ok" if not counts else "degraded", "counters": counts}


@router.get("/observability/egress")
def get_data_egress():
    """Dove escono i dati del cliente con la configurazione di adesso.

    Una riga per destinazione - modello, embedding, trascrizione, tracing,
    ricerca web, servizi self-hosted - con l'host, cosa riceve, se e' attiva e
    se e' autorizzata. Niente chiavi ne' URL completi: l'host basta a chi deve
    rispondere a un questionario di sicurezza, e il resto non gli serve.
    """
    from backend.llm import egress, local_tracer

    out = egress.inventory()
    out["localTracePayload"] = local_tracer.writes_payloads()
    return out


@router.get("/observability/queues")
def get_queue_health():
    """Stato delle proprie code di proiezione (canonical -> Neo4j / Mem0). `stuck` > 0
    = payload falliti troppe volte, da ispezionare (`last_error` in tabella)."""
    from backend.settings import settings

    if not settings.canonical_database_url:
        return {"status": "not_configured"}
    from backend.memory import projection_queues

    out: dict = {"status": "ok"}
    for name, stats in (
        ("kg_ingest_queue", projection_queues.my_ingest_stats),
        ("graph_outbox", projection_queues.my_graph_stats),
        ("mem0_projection_log", projection_queues.my_mem0_stats),
    ):
        try:
            out[name] = stats(get_current_consultant_id())
        except Exception:  # noqa: BLE001
            # Il testo dell'eccezione (DSN, host, SQL) resta nei log: ogni
            # consulente vede questo pannello, e gli basta sapere che non risponde.
            logger.exception("statistiche della coda %s non leggibili", Plain(name))
            out[name] = {"error": "Coda non raggiungibile."}
    return out
