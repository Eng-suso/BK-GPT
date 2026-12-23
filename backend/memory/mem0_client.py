"""Mem0 OSS self-hosted — Memory OS degli agenti (D1 / INV-8).

NON il Platform SDK hosted e NON il client MCP: `mem0.Memory` in-process.
- vector store: database `mem0` isolato nello stesso cluster Postgres
  (ruolo delir_mem0), cosi' un bug di Mem0 non tocca lo schema canonical
- LLM: OpenAI di default; `mem0_llm_base_url`/`mem0_llm_api_key` lo spostano su
  un endpoint compatibile OpenAI (Gemini, Ollama) per lavorare dati di test
  senza spendere la chiave vera
- embedder: sempre OpenAI, niente override — 1536 dimensioni fisse (INV-4)
- niente graph store: il grafo tipizzato di dominio e' Neo4j, non la
  Graph Memory schema-free di Mem0

Projection ricostruibile (INV-2): la verita' e' in Postgres canonical, qui
c'e' solo il recall. Rebuild = reset dello scope + replay di
mem0_projection_log.

Se `mem0_database_url` non e' configurata, Mem0 e' disattivato e i chiamanti
degradano con un messaggio, senza rompere nulla.
"""

from __future__ import annotations

import atexit
import os
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlparse

from backend.llm_config import supports_reasoning_controls
from backend.settings import settings

def mem0_user_id(consultant_id: str) -> str:
    """Lo spazio Mem0 di un consulente: Mem0 non ha tenant ACL, l'isolamento e' l'`user_id`.

    Ogni account ha il suo UUID come namespace. Il consulente di default resta
    su `settings.mem0_user_id`, dove sta lo storico salvato prima degli account.
    Scritture e letture passano tutte da qui: se divergessero, una memoria
    salvata non si ritroverebbe piu'.
    """
    normalized = str(consultant_id or "").strip()
    if not normalized or normalized == str(settings.default_consultant_id):
        return settings.mem0_user_id
    return normalized


# Self-hosted: niente telemetria verso l'esterno (coerente con la logica B+).
os.environ["MEM0_TELEMETRY"] = "False"

# Mem0 di default fa estrarre i fatti all'LLM e tende a tradurli in inglese.
# DeliR lavora in italiano: la lingua della fonte va preservata.
_CUSTOM_INSTRUCTIONS = (
    "Preserve the original language of the input verbatim. Never translate. "
    "Extract durable facts, preferences and rules about the consultant and the "
    "engagement; ignore small talk and transient details."
)


@dataclass(frozen=True)
class Mem0Disabled:
    reason: str


def _pg_config() -> dict:
    parsed = urlparse(settings.mem0_database_url or "")
    return {
        "user": parsed.username,
        "password": parsed.password,
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "dbname": (parsed.path or "/mem0").lstrip("/") or "mem0",
        "collection_name": settings.mem0_collection,
        "embedding_model_dims": 1536,
        "hnsw": True,
    }


def _config() -> dict:
    from backend.llm.egress import Destination, route

    return {
        "version": "v1.1",
        "custom_instructions": _CUSTOM_INSTRUCTIONS,
        "vector_store": {"provider": "pgvector", "config": _pg_config()},
        "llm": {
            "provider": "openai",
            "config": {
                "model": settings.mem0_llm_model,
                "api_key": settings.mem0_llm_api_key or settings.openai_api_key,
                # Gli host autorizzati: senza, Mem0 seguirebbe OPENAI_BASE_URL dell'ambiente.
                "openai_base_url": route(Destination.MEMORY_EXTRACTION).url,
                # Mem0 riconosce da se' solo i `gpt-5*`: agli altri modelli che ragionano
                # manderebbe `max_tokens` e una temperatura che OpenAI rifiuta con 400.
                **(
                    {"is_reasoning_model": True, "reasoning_effort": "none"}
                    if supports_reasoning_controls(settings.mem0_llm_model)
                    else {}
                ),
            },
        },
        "embedder": {
            "provider": "openai",
            "config": {
                "model": settings.mem0_embedder_model,
                "api_key": settings.openai_api_key,
                "embedding_dims": 1536,
                "openai_base_url": route(Destination.MEMORY_EMBEDDING).url,
            },
        },
        "history_db_path": settings.mem0_history_db_path,
    }


@lru_cache(maxsize=1)
def get_memory():
    """Ritorna un'istanza `mem0.Memory` oppure `Mem0Disabled(reason)`."""
    if not settings.openai_api_key:
        return Mem0Disabled("manca OPENAI_API_KEY")
    if not settings.mem0_database_url:
        return Mem0Disabled("manca MEM0_DATABASE_URL (database mem0 non configurato)")
    from backend.llm.egress import Destination, EgressBlocked, require

    try:
        require(Destination.MEMORY_EXTRACTION)
        require(Destination.MEMORY_EMBEDDING)
    except EgressBlocked as exc:
        return Mem0Disabled(str(exc))
    try:
        from mem0 import Memory

        from backend.llm.mem0_meter import meter

        # Mem0 ha i suoi client: senza `meter` le sue chiamate non lasciano
        # nessuna riga nel registro dei consumi.
        return meter(Memory.from_config(_config()))
    except Exception as exc:  # config errata, DB irraggiungibile, dip mancante
        return Mem0Disabled(f"init fallita: {exc}")


def is_enabled() -> bool:
    return not isinstance(get_memory(), Mem0Disabled)


@atexit.register
def _shutdown() -> None:
    # Il vector store pgvector di Mem0 tiene un ConnectionPool con thread che
    # non si chiude da solo: va chiuso prima della finalizzazione dell'interprete
    # (altrimenti Python 3.14 lancia PythonFinalizationError allo shutdown).
    if get_memory.cache_info().currsize == 0:
        return
    inst = get_memory()
    if isinstance(inst, Mem0Disabled):
        return
    try:
        inst.close()  # chiude la history in-memory di Mem0
    except Exception:
        pass
    # il pool pgvector non e' chiuso da Memory.close(): va fatto a mano
    pool = getattr(getattr(inst, "vector_store", None), "connection_pool", None)
    if pool is not None:
        try:
            pool.close()
        except Exception:
            pass
