"""Lo stato delle code di proiezione, visto da chi le legge.

Lo chiedono in due. Il worker le drena tutte e legge le tabelle come `delir_worker`.
L'app deve solo sapere se le code del consulente corrente sono sane: legge come
`delir_app` le viste della migrazione 0021, che mostrano le sue righe e mai il payload.
Le query sono le stesse, cambia da dove si legge: cosi' i due non danno numeri diversi,
e l'app non ha bisogno della password del worker (SEC-11).
"""

from __future__ import annotations

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from backend.db import canonical_session
from backend.memory.knowledge_graph import projection_state

#: Dopo quanti tentativi una riga e' bloccata e aspetta una persona.
MAX_ATTEMPTS = 5


def graph_stats(
    conn: Connection | Session,
    client_id: str | None = None,
    *,
    outbox: str = "graph_outbox",
    dead_letter: str = "graph_outbox_dead_letter",
) -> dict[str, int | float]:
    """`pending` = da processare, `stuck` = falliti troppe volte, `dead_letter`
    = messi da parte perche' non applicabili (payload che nessun tentativo
    digerisce). Le due ultime non sono la stessa cosa: la prima e' un guasto che
    puo' passare, la seconda e' un dato da guardare.

    `oldest_pending_age_s`: da quanto aspetta la riga piu' vecchia non ancora
    proiettata (0 se non ce ne sono). Il conteggio dice quanto lavoro c'e', l'eta'
    dice se il grafo che si sta leggendo e' indietro.
    """
    where, params = ("", {}) if client_id is None else (
        " WHERE client_id = CAST(:cl AS uuid)", {"cl": str(client_id)}
    )
    row = conn.execute(
        text(
            "SELECT "
            "  count(*) FILTER (WHERE processed_at IS NULL AND attempts < :m) AS pending, "
            "  count(*) FILTER (WHERE processed_at IS NULL AND attempts >= :m) AS stuck, "
            "  COALESCE(extract(epoch FROM now() - min(created_at) "
            "    FILTER (WHERE processed_at IS NULL)), 0) AS oldest_age "
            f"FROM {outbox}{where}"
        ),
        {"m": MAX_ATTEMPTS, **params},
    ).one()
    dead = conn.execute(text(f"SELECT count(*) FROM {dead_letter}{where}"), params).scalar_one()
    return {
        "pending": int(row.pending),
        "stuck": int(row.stuck),
        "dead_letter": int(dead),
        "oldest_pending_age_s": round(float(row.oldest_age), 1),
    }


def mem0_stats(conn: Connection | Session, *, log: str = "mem0_projection_log") -> dict[str, int]:
    """`pending` = da applicare, `stuck` = falliti troppe volte (dead-letter)."""
    row = conn.execute(
        text(
            "SELECT "
            "  count(*) FILTER (WHERE applied_at IS NULL AND attempts < :m) AS pending, "
            "  count(*) FILTER (WHERE applied_at IS NULL AND attempts >= :m) AS stuck "
            f"FROM {log}"
        ),
        {"m": MAX_ATTEMPTS},
    ).one()
    return {"pending": int(row.pending), "stuck": int(row.stuck)}


def ingest_stats(conn: Connection | Session) -> dict[str, int]:
    """`pending` = da processare, `stuck` = falliti troppe volte (dead-letter)."""
    row = conn.execute(
        text(
            "SELECT "
            "  count(*) FILTER (WHERE status IN ('pending','processing') AND attempts < :m) AS pending, "
            "  count(*) FILTER (WHERE status = 'failed') AS stuck "
            "FROM kg_ingest_queue"
        ),
        {"m": MAX_ATTEMPTS},
    ).one()
    return {"pending": int(row.pending), "stuck": int(row.stuck)}


# --- l'app: solo il consulente indicato ---------------------------------------
# Il consulente e' un argomento, non il contesto della richiesta: la vista di un altro
# e' vuota, e una coda vuota si legge come "tutto a posto".


def my_graph_stats(consultant_id: str, client_id: str | None = None) -> dict[str, int | float]:
    with canonical_session(consultant_id, client_id) as session:
        return graph_stats(
            session, client_id, outbox="v_app_graph_outbox", dead_letter="v_app_graph_dead_letter"
        )


def my_graph_state(
    consultant_id: str, client_id: str
) -> projection_state.ProjectionState | None:
    with canonical_session(consultant_id, client_id) as session:
        return projection_state.read(session, client_id, source="v_app_graph_state")


def my_mem0_stats(consultant_id: str) -> dict[str, int]:
    with canonical_session(consultant_id) as session:
        return mem0_stats(session, log="v_app_mem0_log")


def my_ingest_stats(consultant_id: str) -> dict[str, int]:
    with canonical_session(consultant_id) as session:
        return ingest_stats(session)


def my_mem0_ids(consultant_id: str, memory_ids: list[str]) -> dict[str, list[str]]:
    """memory_id canonical -> gli id Mem0 gia' applicati."""
    if not memory_ids:
        return {}
    with canonical_session(consultant_id) as session:
        rows = session.execute(
            text(
                "SELECT memory_id, mem0_memory_id FROM v_app_mem0_log "
                "WHERE memory_id = ANY(CAST(:ids AS uuid[])) AND mem0_memory_id IS NOT NULL"
            ),
            {"ids": memory_ids},
        ).all()
    out: dict[str, list[str]] = {}
    for row in rows:
        out.setdefault(str(row.memory_id), []).append(str(row.mem0_memory_id))
    return out


def sources_in_progress(consultant_id: str, client_id: str, process_id: str) -> list[str]:
    """I titoli delle fonti di un processo le cui affermazioni aspettano in coda."""
    with canonical_session(consultant_id, client_id) as session:
        rows = session.execute(
            text(
                "SELECT payload->>'source_title' AS title FROM kg_ingest_queue "
                "WHERE process_id = CAST(:p AS uuid) AND status IN ('pending', 'processing') "
                "  AND jsonb_array_length(payload->'claims') > 0 ORDER BY id"
            ),
            {"p": process_id},
        ).scalars()
        return list(dict.fromkeys(str(title) for title in rows if title))
