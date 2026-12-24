"""Come il consulente ha diviso un processo grande, e i processi che ne sono nati (ADR-002, §4).

Il processo di partenza resta com'e', con il suo piano e il suo disegno: accanto ne nascono
altri, uno per parte, dentro un macroprocesso con il suo nome. Tutto in una transazione: o
nascono tutti con piano e fonti, o nessuno.

Ripetere la stessa scelta non crea niente. Cambiarla riusa i processi delle parti rimaste
uguali e archivia gli altri, con il motivo: nessuno viene eliminato, e si puo' tornare indietro.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal, TypedDict

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.agents.chat_mode import assert_write_allowed
from backend.workspace_database._common import new_id, now_iso, slugify, tenant_id, tenant_row
from backend.workspace_database.macro_processes import lock_companies, place_parts_in_macro_process
from backend.workspace_database.process_handoffs import SplitHandoff, save_split_handoffs
from backend.workspace_database.registry import add_process
from backend.workspace_database.reviews import _record_review_version, new_review, show_plan_in_detail
from backend.workspace_services.bpmn_review import BpmnReviewDraft
from backend.workspace_storage import (
    WorkspaceBpmnReview,
    WorkspaceProcess,
    WorkspaceSource,
    workspace_connection,
)

Choice = Literal["separate", "single"]
Detail = Literal["phases", "steps"]


class SplitConflict(ValueError):
    """Il piano e' cambiato mentre il consulente sceglieva: la proposta va riletta."""


class SplitPart(TypedDict):
    process_id: str
    phase_ids: list[str]
    #: Di quali passaggi e' fatta la parte: uguale finche' il lavoro e' lo stesso.
    fingerprint: str


class SplitRecord(TypedDict):
    choice: Choice
    detail: Detail
    macro_process_id: str | None
    parts: list[SplitPart]
    #: Le parti di prima, archiviate: se tornano, torna anche il loro processo.
    retired: list[SplitPart]
    decided_at: str


@dataclass(frozen=True)
class NewPart:
    """Una parte da salvare: chi e', che lavoro comprende, e il piano gia' pronto."""

    name: str
    unit: str
    phase_ids: list[str]
    fingerprint: str
    draft: BpmnReviewDraft
    #: Id della fonte di partenza, le sue parole che riguardano questa parte, la loro impronta.
    extracts: list[tuple[str, str, str]] = field(default_factory=list)
    #: A quali parti passa il lavoro (il loro posto nell'elenco), e la fine che lo dice.
    hands_to: list[tuple[int, str]] = field(default_factory=list)


def get_process_split(process_id: str) -> SplitRecord | None:
    with workspace_connection() as session:
        process = tenant_row(session, WorkspaceProcess, process_id)
        return _record(process) if process else None


def save_process_split(
    process_id: str, *, choice: Choice, detail: Detail, plan_version: int, parts: list[NewPart]
) -> SplitRecord:
    """Registra la scelta e porta i processi a quello che dice.

    Raises:
        SplitConflict: il piano non e' piu' alla versione ``plan_version``.
        ValueError: il processo non c'e', o e' archiviato.
    """
    assert_write_allowed("dividere un processo")
    with workspace_connection() as session:
        origin = tenant_row(session, WorkspaceProcess, process_id)
        if origin is None:
            raise ValueError(f"Processo non trovato: {process_id}")
        # Due scelte insieme creerebbero due volte gli stessi processi: una aspetta l'altra.
        lock_companies(session, origin.project.client_id)
        session.refresh(origin)
        if origin.archived_at is not None:
            raise ValueError("Il processo è archiviato: ripristinalo prima di dividerlo.")
        review = tenant_row(session, WorkspaceBpmnReview, origin.bpmn_model_id)
        if review is None or review.version != plan_version:
            raise SplitConflict("Il processo è cambiato nel frattempo. Rileggi la proposta aggiornata.")

        before = _record(origin)
        known = [*before["parts"], *before["retired"]] if before else []
        saved = [_part(session, origin, part, known, detail) for part in parts]
        kept = {part["process_id"] for part in saved}
        retired = [part for part in known if part["process_id"] not in kept]
        _archive(session, origin, retired)
        macro_id = before["macro_process_id"] if before else None
        if saved:
            macro = place_parts_in_macro_process(session, origin, macro_id, [part["process_id"] for part in saved])
            macro_id = macro.id
        save_split_handoffs(session, [part["process_id"] for part in [*saved, *retired]], [
            SplitHandoff(saved[index]["process_id"], saved[target]["process_id"], event, goes_back=target < index)
            for index, part in enumerate(parts) for target, event in part.hands_to
        ])
        if choice == "single" and show_plan_in_detail(session, origin.bpmn_model, detail):
            origin.bpmn_model.xml = None
        record = SplitRecord(
            choice=choice, detail=detail, macro_process_id=macro_id, parts=saved, retired=retired, decided_at=now_iso()
        )
        origin.split_json = json.dumps(record, ensure_ascii=False)
        session.flush()
        origin.project.process_count = session.scalar(
            select(func.count()).select_from(WorkspaceProcess).where(
                WorkspaceProcess.project_id == origin.project_id,
                WorkspaceProcess.tenant_id == tenant_id(),
                WorkspaceProcess.archived_at.is_(None),
            )
        ) or 0
        return record


def _record(process: WorkspaceProcess) -> SplitRecord | None:
    return json.loads(process.split_json) if process.split_json else None


def _part(
    session: Session, origin: WorkspaceProcess, part: NewPart, known: list[SplitPart], detail: Detail
) -> SplitPart:
    """Il processo di questa parte: quello che c'e' gia' se il lavoro e' lo stesso, altrimenti uno nuovo."""
    same = next((old for old in known if old["fingerprint"] == part.fingerprint), None)
    process = tenant_row(session, WorkspaceProcess, same["process_id"]) if same else None
    if process is None:
        process = add_process(
            session, origin.project, part.name, owner=origin.owner, process_area=part.unit,
            stage=origin.stage, status=origin.status, readiness=part.draft.readiness_score,
        )
        _give_plan(session, process, part)
    else:
        process.name, process.process_area = part.name, part.unit or None
        process.archived_at = process.archive_reason = None
        if show_plan_in_detail(session, process.bpmn_model, detail):
            process.bpmn_model.xml = None
    return SplitPart(process_id=process.id, phase_ids=part.phase_ids, fingerprint=part.fingerprint)


def _give_plan(session: Session, process: WorkspaceProcess, part: NewPart) -> None:
    """Il piano della parte e le parole delle fonti che lo reggono, dichiarati costruiti insieme."""
    from backend.graphs.process.nodes import source_set_identity
    from backend.workspace_database.sources import source_to_dict

    originals = {
        source.id: source for source in session.scalars(
            select(WorkspaceSource).where(
                WorkspaceSource.id.in_([source_id for source_id, _, _ in part.extracts]),
                WorkspaceSource.tenant_id == tenant_id(),
            )
        )
    }
    for source_id, text, digest in part.extracts:
        source = originals.get(source_id)
        if source is None:
            continue
        session.add(WorkspaceSource(
            id=new_id(f"src-{slugify(source.name, 'source')}"), tenant_id=tenant_id(),
            project_id=process.project_id, client_id=source.client_id, process_id=process.id,
            name=source.name, type=source.type, meta=f"Estratto per «{process.name}»",
            roles_json=source.roles_json, retention=source.retention, status=source.status,
            scopes_json=json.dumps([{"type": "process", "id": process.id}]),
            content_hash=digest, extracted_text=text, extract_of=source.id, uploaded_by=source.uploaded_by,
        ))
    session.flush()
    evidence = session.scalars(
        select(WorkspaceSource).where(
            WorkspaceSource.project_id == process.project_id,
            WorkspaceSource.tenant_id == tenant_id(),
            or_(WorkspaceSource.process_id.is_(None), WorkspaceSource.process_id == process.id),
            WorkspaceSource.status.in_(("reference", "approved")),
        )
    )
    review = new_review(
        process.bpmn_model, part.draft,
        evidence_source_set_id=source_set_identity([source_to_dict(source) for source in evidence]),
    )
    session.add(review)
    session.flush()
    _record_review_version(session, review, change_summary="Piano ricavato dalla suddivisione del processo", source="split")


def _archive(session: Session, origin: WorkspaceProcess, parts: Iterable[SplitPart]) -> None:
    for part in parts:
        process = tenant_row(session, WorkspaceProcess, part["process_id"])
        if process is not None and process.archived_at is None:
            process.archived_at = now_iso()
            process.archive_reason = f"Nuova suddivisione di «{origin.name}»"

