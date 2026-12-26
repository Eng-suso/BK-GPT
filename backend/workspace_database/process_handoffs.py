"""Quale processo passa il lavoro a quale altro, e che cosa ne ha detto il consulente (ADR-002, F2).

Qui stanno solo i collegamenti che non si possono ricalcolare: quelli nati dalla suddivisione di
un processo e quelli che il consulente ha confermato o rifiutato. Una freccia suggerita dai nomi
degli eventi o trovata negli event log non ha una riga finche' nessuno decide.

Una conferma poggia sugli eventi che collegavano i due disegni quel giorno. Se non ce n'e' piu'
nessuno il collegamento torna da verificare: si vede leggendo i disegni, non salvandoli, cosi'
vale per ogni strada che li cambia, e rimettere l'evento riporta la conferma.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from backend.agents.chat_mode import assert_write_allowed
from backend.bpmn.boundaries import Boundaries, event_key, read_boundaries
from backend.workspace_database._common import now_iso, tenant_id
from backend.workspace_database.macro_processes import lock_companies
from backend.workspace_storage import (
    WorkspaceClient,
    WorkspaceHandoffContent,
    WorkspaceProcess,
    WorkspaceProcessHandoff,
    WorkspaceProject,
    workspace_connection,
)

Decision = Literal["confirmed", "rejected"]


class HandoffNotFound(ValueError):
    """Uno dei due processi non e' fra quelli attivi di questa azienda."""


@dataclass(frozen=True, slots=True)
class SplitHandoff:
    """Il lavoro che passa fra due processi nati dalla stessa suddivisione, e la fine che lo dice."""

    from_process_id: str
    to_process_id: str
    event: str
    #: Torna a un processo che viene prima.
    goes_back: bool


def list_process_handoffs(client_id: str) -> list[dict[str, Any]]:
    """I collegamenti salvati fra i processi attivi dell'azienda, con lo stato che hanno adesso.

    ``missing_events`` sono gli eventi su cui poggiava una conferma e che i disegni non hanno piu':
    in quel caso lo stato e' ``suggested``.
    """
    with workspace_connection() as session:
        active = _active(client_id)
        rows = session.scalars(
            select(WorkspaceProcessHandoff).where(
                WorkspaceProcessHandoff.tenant_id == tenant_id(),
                WorkspaceProcessHandoff.from_process_id.in_(active),
                WorkspaceProcessHandoff.to_process_id.in_(active),
            ).order_by(WorkspaceProcessHandoff.from_process_id, WorkspaceProcessHandoff.to_process_id)
        ).all()
        # Un disegno si legge solo per una conferma che poggia su un evento, e una volta sola.
        resting = {end for row in rows if row.state == "confirmed" and row.events_json != "[]"
                   for end in (row.from_process_id, row.to_process_id)}
        drawings = _drawings(session, resting)
        return [_now(row, drawings) for row in rows]


def rejected_handoffs(client_id: str) -> set[tuple[str, str]]:
    return {
        (item["from_process_id"], item["to_process_id"])
        for item in list_process_handoffs(client_id) if item["state"] == "rejected"
    }


def decide_process_handoff(client_id: str, from_id: str, to_id: str, decision: Decision) -> None:
    """Conferma o rifiuta che ``from_id`` passi il lavoro a ``to_id``. Vale il verso, non la coppia.

    Raises:
        HandoffNotFound: un processo non c'e', o sono lo stesso.
    """
    assert_write_allowed("confermare un collegamento fra processi")
    with workspace_connection() as session:
        _lock_pair(session, client_id, from_id, to_id)
        record_decision(session, from_id, to_id, decision)


def record_decision(session: Session, from_id: str, to_id: str, decision: Decision) -> None:
    """La decisione, dentro la transazione di chi chiama, che ha gia' preso il blocco sull'azienda."""
    row = session.get(WorkspaceProcessHandoff, (from_id, to_id))
    drawings = _drawings(session, (from_id, to_id))
    shared = _shared(drawings[from_id], drawings[to_id])
    if row is None:
        row = WorkspaceProcessHandoff(
            from_process_id=from_id, to_process_id=to_id, tenant_id=tenant_id(),
            origin="name" if shared else "consultant",
            goes_back=_comes_before(session, to_id, from_id), events_json="[]",
        )
        session.add(row)
    # La decisione poggia su quello che i disegni dicono oggi.
    kept = [name for name in json.loads(row.events_json) if _still_drawn(name, row, drawings)]
    row.events_json = _written([*kept, *shared])
    row.state, row.updated_at = decision, now_iso()


def forget_handoff_decision(client_id: str, from_id: str, to_id: str) -> None:
    """Toglie la decisione: il collegamento torna suggerito, da dove lo era. Raises: ``HandoffNotFound``."""
    assert_write_allowed("annullare la decisione su un collegamento fra processi")
    with workspace_connection() as session:
        _lock_pair(session, client_id, from_id, to_id)
        row = session.get(WorkspaceProcessHandoff, (from_id, to_id))
        if row is None:
            return
        if row.origin == "split":
            row.state, row.updated_at = "suggested", now_iso()
        else:
            session.delete(row)


def list_handoff_contents(client_id: str) -> list[dict[str, Any]]:
    """Che cosa passa fra i processi attivi dell'azienda, dove il consulente l'ha scritto."""
    with workspace_connection() as session:
        active = _active(client_id)
        rows = session.scalars(
            select(WorkspaceHandoffContent).where(
                WorkspaceHandoffContent.tenant_id == tenant_id(),
                WorkspaceHandoffContent.from_process_id.in_(active),
                WorkspaceHandoffContent.to_process_id.in_(active),
            ).order_by(WorkspaceHandoffContent.from_process_id, WorkspaceHandoffContent.to_process_id)
        )
        return [_content(row) for row in rows]


def describe_handoff(
    client_id: str, from_id: str, to_id: str, *,
    what: str, channel: str, wait_minutes: int | None, incomplete_percent: int | None, note: str,
) -> dict[str, Any]:
    """Scrive che cosa passa da ``from_id`` a ``to_id``, al posto di quello che c'era.

    Raises:
        HandoffNotFound: un processo non c'e', o sono lo stesso.
    """
    assert_write_allowed("descrivere un collegamento fra processi")
    with workspace_connection() as session:
        _lock_pair(session, client_id, from_id, to_id)
        return record_content(
            session, from_id, to_id,
            what=what, channel=channel, wait_minutes=wait_minutes, incomplete_percent=incomplete_percent, note=note,
        )


def record_content(session: Session, from_id: str, to_id: str, **fields: Any) -> dict[str, Any]:
    """Scrive i campi dichiarati e lascia gli altri com'erano, dentro la transazione di chi chiama.

    Raises:
        ValueError: non c'era ancora una descrizione e ``what`` manca.
    """
    row = session.get(WorkspaceHandoffContent, (from_id, to_id))
    if row is None:
        if not fields.get("what"):
            raise ValueError("Manca che cosa passa fra i due processi.")
        row = WorkspaceHandoffContent(
            from_process_id=from_id, to_process_id=to_id, tenant_id=tenant_id(), channel="", note=""
        )
        session.add(row)
    for name, value in fields.items():
        setattr(row, name, value)
    row.updated_at = now_iso()
    session.flush()
    return _content(row)


def clear_handoff_content(client_id: str, from_id: str, to_id: str) -> None:
    """Toglie la descrizione: il collegamento resta. Raises: ``HandoffNotFound``."""
    assert_write_allowed("togliere la descrizione di un collegamento fra processi")
    with workspace_connection() as session:
        _lock_pair(session, client_id, from_id, to_id)
        row = session.get(WorkspaceHandoffContent, (from_id, to_id))
        if row is not None:
            session.delete(row)


def save_split_handoffs(session: Session, family: Iterable[str], handoffs: Iterable[SplitHandoff]) -> None:
    """Porta i collegamenti suggeriti di una suddivisione a quelli di adesso. Le decisioni del consulente restano.

    Args:
        family: Tutti i processi nati da questa suddivisione, anche quelli archiviati.
    """
    ids = list(family)
    known = {
        (row.from_process_id, row.to_process_id): row
        for row in session.scalars(select(WorkspaceProcessHandoff).where(
            WorkspaceProcessHandoff.tenant_id == tenant_id(),
            WorkspaceProcessHandoff.from_process_id.in_(ids), WorkspaceProcessHandoff.to_process_id.in_(ids),
        ))
    }
    wanted = {(one.from_process_id, one.to_process_id): one for one in handoffs}
    for pair, row in known.items():
        if row.origin != "split" or pair in wanted:
            continue
        if row.state == "suggested":
            session.delete(row)
        else:
            # Ora lo dice solo il consulente: se ci ripensa non resta niente da suggerire.
            row.origin = "consultant"
    for pair, one in wanted.items():
        row = known.get(pair)
        if row is None:
            session.add(WorkspaceProcessHandoff(
                from_process_id=one.from_process_id, to_process_id=one.to_process_id, tenant_id=tenant_id(),
                state="suggested", origin="split", goes_back=one.goes_back,
                events_json=_written([one.event]), updated_at=now_iso(),
            ))
            continue
        row.origin, row.goes_back = "split", one.goes_back
        # Il nome di prima resta: il disegno gia' fatto puo' dire ancora quello.
        row.events_json = _written([*json.loads(row.events_json), one.event])


# --------------------------------------------------------------------------- #


def _active(client_id: str) -> Select[tuple[str]]:
    """Gli id dei processi attivi dell'azienda, se lei e i loro progetti non sono archiviati."""
    return select(WorkspaceProcess.id).join(WorkspaceProject).join(
        WorkspaceClient, WorkspaceProject.client_id == WorkspaceClient.id
    ).where(
        WorkspaceClient.id == client_id, WorkspaceClient.archived_at.is_(None),
        WorkspaceProject.archived_at.is_(None), WorkspaceProcess.archived_at.is_(None),
        WorkspaceProcess.tenant_id == tenant_id(),
    )


def _content(row: WorkspaceHandoffContent) -> dict[str, Any]:
    return {
        "from_process_id": row.from_process_id, "to_process_id": row.to_process_id,
        "what": row.what, "channel": row.channel, "wait_minutes": row.wait_minutes,
        "incomplete_percent": row.incomplete_percent, "note": row.note, "updated_at": row.updated_at,
    }


def _lock_pair(session: Session, client_id: str, from_id: str, to_id: str) -> None:
    # Prima il blocco: intanto un progetto potrebbe passare a un'altra azienda.
    lock_companies(session, client_id)
    found = set(session.scalars(
        select(WorkspaceProcess.id).join(WorkspaceProject).where(
            WorkspaceProcess.id.in_((from_id, to_id)), WorkspaceProcess.tenant_id == tenant_id(),
            WorkspaceProject.client_id == client_id,
            WorkspaceProcess.archived_at.is_(None), WorkspaceProject.archived_at.is_(None),
        )
    ))
    if len(found) < 2:
        raise HandoffNotFound("Processo non trovato in questa azienda.")


def _comes_before(session: Session, first: str, last: str) -> bool:
    """Se dal primo processo il lavoro arriva gia' all'ultimo: un collegamento al contrario e' un ritorno."""
    onward: dict[str, list[str]] = {}
    for source, target in session.execute(
        select(WorkspaceProcessHandoff.from_process_id, WorkspaceProcessHandoff.to_process_id).where(
            WorkspaceProcessHandoff.tenant_id == tenant_id(), WorkspaceProcessHandoff.state != "rejected",
            WorkspaceProcessHandoff.goes_back.is_(False),
        )
    ):
        onward.setdefault(source, []).append(target)
    seen, waiting = {first}, [first]
    while waiting:
        for target in onward.get(waiting.pop(), []):
            if target not in seen:
                seen.add(target)
                waiting.append(target)
    return last in seen


def _drawings(session: Session, process_ids: Iterable[str]) -> dict[str, Boundaries | None]:
    rows = session.scalars(
        select(WorkspaceProcess).where(
            WorkspaceProcess.id.in_(set(process_ids)), WorkspaceProcess.tenant_id == tenant_id()
        )
    )
    return {row.id: read_boundaries(row.bpmn_model.xml if row.bpmn_model else None) for row in rows}


def _shared(source: Boundaries | None, target: Boundaries | None) -> list[str]:
    """Le fini dell'uno con lo stesso nome di un inizio dell'altro."""
    if source is None or target is None:
        return []
    return [name for key, name in source.ends.items() if key in target.starts]


def _still_drawn(name: str, row: WorkspaceProcessHandoff, drawings: dict[str, Boundaries | None]) -> bool:
    """Se l'evento collega ancora i due processi. Un disegno che non c'e' ancora non smentisce niente."""
    key = event_key(name)
    source, target = drawings[row.from_process_id], drawings[row.to_process_id]
    if row.origin == "split":
        # La fine «Prosegue in ...» dice gia' da sola dove va il lavoro.
        return source is None or key in source.ends_inside
    return (source is None or key in source.ends) and (target is None or key in target.starts)


def _now(row: WorkspaceProcessHandoff, drawings: dict[str, Boundaries | None]) -> dict[str, Any]:
    events = json.loads(row.events_json)
    outdated = row.state == "confirmed" and bool(events) and not any(
        _still_drawn(name, row, drawings) for name in events
    )
    return {
        "from_process_id": row.from_process_id, "to_process_id": row.to_process_id, "origin": row.origin,
        "goes_back": row.goes_back, "state": "suggested" if outdated else row.state,
        "missing_events": events if outdated else [],
    }


def _written(names: Iterable[str]) -> str:
    return json.dumps(list({event_key(name): name for name in names}.values()), ensure_ascii=False)
