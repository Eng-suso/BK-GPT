"""Quale versione vale quando due file si contraddicono: lo dice il consulente (ONB-7).

Una nuova estrazione riscrive affermazioni e confronti: la decisione non puo' stare li'. Si
riconosce dalle parole dei due file: fonte, posizione, citazione e affermazione. La citazione da
sola non basta, perche' da una cella possono uscire due affermazioni. Se dopo una rilettura uno dei
due lati non c'e' piu', la decisione non ha effetto e la divergenza torna da decidere.

Il file che perde non cambia: le sue parole restano nella fonte. L'affermazione superata esce dal
grafo che leggono gli agenti e dai parametri della simulazione; quella che vale ci sta confermata.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from backend.agents.chat_mode import assert_write_allowed
from backend.workspace_database._common import now_iso, tenant_id, tenant_row
from backend.workspace_storage import (
    WorkspaceClaimDecision,
    WorkspaceClaimRelation,
    WorkspaceSource,
    WorkspaceSourceClaim,
    workspace_connection,
)

Side = tuple[str, str]


class RelationNotFound(ValueError):
    """Non c'e' una divergenza con questo numero su questa fonte."""


def decide_relation(source_id: str, relation_id: int, *, holds: str, note: str) -> None:
    """Dice quale versione vale, vista dalla fonte ``source_id``; una decisione di prima si cambia.

    Raises:
        RelationNotFound: la divergenza non c'e', non tocca questa fonte o e' una conferma.
    """
    assert_write_allowed("decidere quale versione vale")
    with workspace_connection() as session:
        mine, theirs = _divergence(session, source_id, relation_id)
        first, second = sorted((side(mine), side(theirs)))
        row = _find(session, first, second)
        if row is None:
            row = WorkspaceClaimDecision(
                tenant_id=tenant_id(), first_source_id=first[0], first_key=first[1],
                second_source_id=second[0], second_key=second[1],
            )
            session.add(row)
        winner = {"claim": side(mine), "other": side(theirs)}.get(holds)
        row.holds = "both" if winner is None else "first" if winner == first else "second"
        row.note, row.decided_at = note, now_iso()
        _reread_by_the_graph(session, mine, theirs)


def forget_relation_decision(source_id: str, relation_id: int) -> None:
    """La divergenza torna da decidere. Raises: ``RelationNotFound``."""
    assert_write_allowed("annullare la scelta della versione che vale")
    with workspace_connection() as session:
        mine, theirs = _divergence(session, source_id, relation_id)
        row = _find(session, *sorted((side(mine), side(theirs))))
        if row is not None:
            session.delete(row)
            _reread_by_the_graph(session, mine, theirs)


def side(claim: WorkspaceSourceClaim) -> Side:
    """Un lato della divergenza: la fonte, e l'impronta di dove, con che parole e che cosa dice."""
    said = f"{claim.anchor_ref}\0{claim.quote}\0{claim.statement}"
    return claim.source_id, hashlib.sha256(said.encode()).hexdigest()


class Decisions:
    """Le decisioni che toccano queste fonti, lette una volta sola."""

    def __init__(self, session: Session, source_ids: Iterable[str]) -> None:
        ids = set(source_ids)
        rows = list(session.scalars(select(WorkspaceClaimDecision).where(
            WorkspaceClaimDecision.tenant_id == tenant_id(),
            or_(WorkspaceClaimDecision.first_source_id.in_(ids), WorkspaceClaimDecision.second_source_id.in_(ids)),
        ))) if ids else []
        # Vale solo se i due lati ci sono ancora: senza chi ha vinto, chi ha perso torna in gioco.
        present = {side(claim) for claim in session.scalars(select(WorkspaceSourceClaim).where(
            WorkspaceSourceClaim.tenant_id == tenant_id(),
            WorkspaceSourceClaim.source_id.in_({one for row in rows for one in (row.first_source_id, row.second_source_id)}),
        ))} if rows else set()
        self._rows = {
            (first, second): row for row in rows
            if (first := (row.first_source_id, row.first_key)) in present
            and (second := (row.second_source_id, row.second_key)) in present
        }
        self._standing: set[Side] = set()
        self._superseded: set[Side] = set()
        for (first, second), row in self._rows.items():
            if row.holds != "both":
                self._standing.add(first if row.holds == "first" else second)
                self._superseded.add(second if row.holds == "first" else first)

    def between(self, mine: WorkspaceSourceClaim, theirs: WorkspaceSourceClaim) -> dict[str, Any] | None:
        """La decisione su queste due affermazioni, vista dalla prima."""
        first, second = sorted((side(mine), side(theirs)))
        row = self._rows.get((first, second))
        if row is None:
            return None
        winner = {"first": first, "second": second}.get(row.holds)
        holds = "both" if winner is None else "claim" if winner == side(mine) else "other"
        return {"holds": holds, "note": row.note, "decided_at": row.decided_at}

    def superseded(self, claim: WorkspaceSourceClaim) -> bool:
        """Un'altra versione vale al suo posto. Perdere una volta basta."""
        return side(claim) in self._superseded

    def confirmed(self, claim: WorkspaceSourceClaim) -> bool:
        return side(claim) in self._standing and not self.superseded(claim)


# --------------------------------------------------------------------------- #


def _divergence(session: Session, source_id: str, relation_id: int) -> tuple[WorkspaceSourceClaim, WorkspaceSourceClaim]:
    """I due lati della divergenza: prima quello di ``source_id``."""
    row = session.scalar(select(WorkspaceClaimRelation).where(
        WorkspaceClaimRelation.id == relation_id, WorkspaceClaimRelation.tenant_id == tenant_id(),
        WorkspaceClaimRelation.kind == "divergence",
    ))
    if row is None or tenant_row(session, WorkspaceSource, source_id) is None:
        raise RelationNotFound("Divergenza non trovata: il confronto è stato rifatto. Riapri la fonte.")
    sides = session.get_one(WorkspaceSourceClaim, row.claim_id), session.get_one(WorkspaceSourceClaim, row.other_claim_id)
    if source_id not in {one.source_id for one in sides}:
        raise RelationNotFound("Divergenza non trovata: il confronto è stato rifatto. Riapri la fonte.")
    return sides if sides[0].source_id == source_id else (sides[1], sides[0])


def _find(session: Session, first: Side, second: Side) -> WorkspaceClaimDecision | None:
    return session.scalar(select(WorkspaceClaimDecision).where(and_(
        WorkspaceClaimDecision.tenant_id == tenant_id(),
        WorkspaceClaimDecision.first_source_id == first[0], WorkspaceClaimDecision.first_key == first[1],
        WorkspaceClaimDecision.second_source_id == second[0], WorkspaceClaimDecision.second_key == second[1],
    )))


def requeue_opponents(session: Session, source_id: str) -> None:
    """Le affermazioni di questa fonte sono cambiate: chi aveva una decisione con lei si rilegge."""
    rows = session.scalars(select(WorkspaceClaimDecision).where(
        WorkspaceClaimDecision.tenant_id == tenant_id(),
        or_(WorkspaceClaimDecision.first_source_id == source_id, WorkspaceClaimDecision.second_source_id == source_id),
    )).all()
    _queue(session, {one for row in rows for one in (row.first_source_id, row.second_source_id)} - {source_id})


def _reread_by_the_graph(session: Session, *claims: WorkspaceSourceClaim) -> None:
    # Ripassano tutti e due i file: uno perde un'affermazione, l'altro una contraddizione.
    _queue(session, {claim.source_id for claim in claims})


def _queue(session: Session, source_ids: set[str]) -> None:
    from backend.workspace_database.evidence import queue_graph

    for source_id in sorted(source_ids):
        source = tenant_row(session, WorkspaceSource, source_id)
        # Un confronto in corso passera' comunque dal grafo, dopo.
        if source is not None and source.reconcile_status != "pending":
            queue_graph(source)
