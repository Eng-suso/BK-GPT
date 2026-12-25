"""I fatti del modello a oggetti dentro le affermazioni del grafo, e le scelte del consulente (OC-M4).

Una lettura riguarda le affermazioni del progetto e quelle date per tutto il cliente. Una scelta e'
un'affermazione del consulente: sostituisce la sua precedente sullo stesso fatto, che resta nella storia.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.concepts.facts import Fact
from backend.concepts.model import Decision, Statement, standing
from backend.db import canonical_session
from backend.memory.knowledge_graph import canonical
from backend.memory.provenance import SUPPORTING_STATUSES
from backend.memory.scope import ScopeIds

#: Nell'ordine in cui le frasi stanno nella fonte: quella dopo spesso si capisce da quella prima.
_IN_ORDER = "ORDER BY c.created_at, e.ordinal, c.id"

logger = logging.getLogger(__name__)

#: Le affermazioni delle fonti: non le deduzioni dell'analisi, non i «non lo so», non le scelte del consulente.
_SAID = (
    "FROM kg_claim c LEFT JOIN kg_evidence e ON e.id = c.evidence_id WHERE c.consultant_id = :c AND c.client_id = :cl AND (c.project_id = :p OR c.project_id IS NULL) "
    "AND c.status = 'active' AND c.created_by = 'agent' AND c.epistemic_status = ANY(:said) "
)


class DecisionChanged(RuntimeError):
    """Un collega ha gia' deciso su questo punto dopo che la pagina e' stata aperta."""


class AlreadyThere(RuntimeError):
    """Si aggiunge a mano una cosa che il consulente ha gia' messo nel modello."""


@dataclass(frozen=True, slots=True)
class Knowledge:
    statements: list[Statement]
    decisions: list[Decision]
    #: Affermazioni che nessuno ha ancora riletto.
    unread: int


def _scope(ids: ScopeIds) -> dict[str, object]:
    return {"c": ids.consultant_id, "cl": ids.client_id, "p": ids.project_id, "said": sorted(SUPPORTING_STATUSES)}


def load(ids: ScopeIds) -> Knowledge:
    with canonical_session(ids.consultant_id, ids.client_id) as session:
        said = session.execute(
            text(f"SELECT c.id, c.statement, c.quote, c.quote_verified, c.source_name, c.attributed_to, c.concepts {_SAID}"
                 f"AND c.concepts <> '[]' {_IN_ORDER}"), _scope(ids),
        ).all()
        unread = session.execute(text(f"SELECT count(*) {_SAID} AND c.concepts IS NULL"), _scope(ids)).scalar_one()
        decisions = _decisions(session, ids)
    return Knowledge([_statement(row, _facts(row.concepts)) for row in said], decisions, unread)


def unread(ids: ScopeIds, limit: int) -> list[Statement]:
    with canonical_session(ids.consultant_id, ids.client_id) as session:
        rows = session.execute(
            text(f"SELECT c.id, c.statement, c.quote, c.quote_verified, c.source_name, c.attributed_to {_SAID} "
                 f"AND c.concepts IS NULL {_IN_ORDER} LIMIT :n"), {**_scope(ids), "n": limit},
        ).all()
    return [_statement(row, ()) for row in rows]


def save_reading(ids: ScopeIds, found: Mapping[str, Sequence[Fact]]) -> None:
    """Scrive i fatti letti. Se un collega le ha lette nel frattempo resta la sua lettura."""
    with canonical_session(ids.consultant_id, ids.client_id) as session:
        for claim_id, facts in found.items():
            session.execute(
                text("UPDATE kg_claim SET concepts = CAST(:facts AS jsonb) WHERE id = CAST(:id AS uuid) AND concepts IS NULL"),
                {"id": claim_id, "facts": json.dumps([_written(fact) for fact in facts], ensure_ascii=False)},
            )


def decide(ids: ScopeIds, fact: Fact, sentence: str, *, accepted: bool, replaces: str | None, adds: bool) -> None:
    """Salva la scelta del consulente su ``fact``, al posto di quella che la pagina mostrava (``replaces``).

    Raises:
        DecisionChanged: la scelta che vale adesso non e' quella che il consulente aveva davanti.
        AlreadyThere: con ``adds``, se la scelta c'e' gia'.
    """
    with canonical_session(ids.consultant_id, ids.client_id) as session:
        _lock(session, ids)
        now = standing(_decisions(session, ids), fact, adds=adds)
        if (now.shown.id if now.shown else None) != replaces:
            raise AlreadyThere if adds else DecisionChanged
        for one in now.replaced:
            canonical.retire_claim(ids.consultant_id, ids.client_id, one.id, tx=session)
        claim_id = canonical.write_claim(
            ids.consultant_id, ids.client_id, sentence, "data", project_id=ids.project_id,
            claim_status="confirmed" if accepted else "unsupported", confidence=1.0,
            attributed_to="Consulente", source_name="Modello a oggetti", created_by="consultant",
            concepts=[_written(fact)], supersedes_id=now.replaced[-1].id if now.replaced else None, tx=session,
        )
        if not accepted:
            # Una cosa tolta non e' un'affermazione da citare: si tiene solo per non riproporla.
            canonical.retire_claim(ids.consultant_id, ids.client_id, claim_id, tx=session)
            session.execute(text("UPDATE kg_claim SET status = 'rejected' WHERE id = CAST(:id AS uuid)"), {"id": claim_id})


def forget(ids: ScopeIds, decision_id: str) -> bool:
    """Toglie una scelta: torna a valere cio' che dicono le fonti. ``False`` se non c'e' piu'."""
    with canonical_session(ids.consultant_id, ids.client_id) as session:
        _lock(session, ids)
        if all(one.id != decision_id for one in _decisions(session, ids)):
            return False
        canonical.retire_claim(ids.consultant_id, ids.client_id, decision_id, tx=session)
        return True


def _lock(session: Session, ids: ScopeIds) -> None:
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"concepts:{ids.project_id}"})


def _decisions(session: Session, ids: ScopeIds) -> list[Decision]:
    rows = session.execute(
        text("SELECT id, concepts, status, created_at FROM kg_claim WHERE consultant_id = :c AND client_id = :cl AND project_id = :p "
             "AND created_by = 'consultant' AND concepts IS NOT NULL AND status IN ('active', 'rejected') ORDER BY created_at, id"),
        {"c": ids.consultant_id, "cl": ids.client_id, "p": ids.project_id},
    ).all()
    return [Decision(str(row.id), fact, row.status == "active", row.created_at) for row in rows for fact in _facts(row.concepts)]


def _statement(row, facts: tuple[Fact, ...]) -> Statement:
    return Statement(str(row.id), row.statement, row.quote, row.quote_verified, row.source_name, row.attributed_to, facts)


def _written(fact: Fact) -> dict[str, object]:
    return fact.model_dump(exclude_none=True)


def _facts(stored: list[dict]) -> tuple[Fact, ...]:
    found = []
    for one in stored:
        try:
            found.append(Fact.model_validate(one))
        except ValidationError:
            # Scritto da una versione con altre regole: si salta quel fatto, non la pagina.
            logger.warning("modello a oggetti: un fatto salvato non si legge piu'")
    return tuple(found)
