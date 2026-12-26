"""La tabella ordinata di un foglio: la coda che la prepara e le correzioni del consulente (ONB-8)."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import ColumnElement, Integer, String, cast, delete, func, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from backend.agents.chat_mode import assert_write_allowed
from backend.llm.spend_cap import accounts_over_share
from backend.local_store import across_tenants
from backend.security import get_current_user_id
from backend.workspace_database._common import now_iso, tenant_id, tenant_row
from backend.workspace_services.evidence.tidy_checks import canonical_date, canonical_number
from backend.workspace_storage import (
    WorkspaceEvidenceSegment,
    WorkspaceSource,
    WorkspaceSourceTidy,
    WorkspaceSourceTidyRow,
    workspace_connection,
)

if TYPE_CHECKING:
    from backend.workspace_services.evidence.tidy import TidyResult

TIDY_MAX_ATTEMPTS = 3
TIDY_BACKOFF_SECONDS = 60
# Sessanta letture, quattro alla volta, con il tempo di un modello lento.
TIDY_LEASE_SECONDS = 2_700
#: Quante righe tiene una tabella, contando quelle aggiunte a mano.
MAX_ROWS = 20_000

_SHEETS = (".xlsx", ".csv")
_NO_DOUBTS = "{}"


class TidyNotFound(LookupError):
    """La fonte, la tabella o la riga non ci sono in questo tenant."""


class TidyRefused(ValueError):
    """La richiesta non si puo' fare adesso: il messaggio lo legge il consulente."""


def request_source_tidy(source_id: str, titles: list[str]) -> None:
    """Mette il foglio in coda. La tabella di prima resta finche' la nuova non e' pronta."""
    assert_write_allowed("riordinare un foglio")
    with workspace_connection() as session:
        source = _source(session, source_id)
        if not _available(source):
            raise TidyRefused("Si riordinano solo i file Excel e CSV già letti.")
        tidy = session.get(WorkspaceSourceTidy, source_id, with_for_update=True)
        if tidy is not None and tidy.status == "pending":
            raise TidyRefused("Il riordino di questo file è già in corso.")
        if tidy is None:
            tidy = WorkspaceSourceTidy(source_id=source_id, tenant_id=tenant_id())
            session.add(tidy)
        tidy.status, tidy.attempts, tidy.error = "pending", 0, None
        tidy.titles_json, tidy.requested_by = json.dumps(titles, ensure_ascii=False), get_current_user_id()
        tidy.next_attempt_at = tidy.updated_at = now_iso()


def source_tidy(source_id: str) -> dict[str, Any]:
    """Lo stato della tabella e i suoi conti."""
    with workspace_connection() as session:
        source = _source(session, source_id)
        tidy = session.get(WorkspaceSourceTidy, source_id)
        if tidy is None:
            return {"available": _available(source), "status": "none"}
        counts = {
            (removed, edited): count
            for removed, edited, count in session.execute(
                select(WorkspaceSourceTidyRow.removed, WorkspaceSourceTidyRow.edited, func.count())
                .where(*_of(source_id)).group_by(WorkspaceSourceTidyRow.removed, WorkspaceSourceTidyRow.edited)
            ).tuples()
        }
        doubtful = session.scalars(select(WorkspaceSourceTidyRow.doubts_json).where(*_of(source_id), *_DOUBTFUL)).all()
        return {
            "available": _available(source),
            "status": tidy.status,
            "paused": tidy.status == "pending" and tidy.tenant_id in accounts_over_share(),
            "error": tidy.error,
            "titles": json.loads(tidy.titles_json),
            "columns": json.loads(tidy.columns_json),
            "rows": sum(count for (removed, _), count in counts.items() if not removed),
            "removed": sum(count for (removed, _), count in counts.items() if removed),
            "edited": sum(count for (_, edited), count in counts.items() if edited),
            "to_check": len(doubtful),
            "doubts": dict(Counter(reason for row in doubtful for reason in json.loads(row).values())),
            "unplaced": len(json.loads(tidy.unplaced_json)),
            "left_out": tidy.left_out,
            "updated_at": tidy.updated_at,
        }


def tidy_rows(source_id: str, *, offset: int, limit: int, only: str = "kept") -> dict[str, Any]:
    """Una pagina della tabella. ``only``: ``kept``, ``to_check`` o ``removed``."""
    with workspace_connection() as session:
        _tidy(session, source_id)
        wanted: dict[str, tuple[ColumnElement[bool], ...]] = {
            "kept": (WorkspaceSourceTidyRow.removed.is_(False),),
            "to_check": _DOUBTFUL,
            "removed": (WorkspaceSourceTidyRow.removed.is_(True),),
        }
        # Il numero di una riga e' quello nella tabella intera: con un filtro non cambia.
        kept = func.sum(cast(WorkspaceSourceTidyRow.removed.is_(False), Integer))
        numbered = select(
            WorkspaceSourceTidyRow.id,
            kept.over(order_by=(WorkspaceSourceTidyRow.position, WorkspaceSourceTidyRow.id)).label("number"),
        ).where(*_of(source_id)).subquery()
        total = session.scalar(
            select(func.count()).select_from(WorkspaceSourceTidyRow).where(*_of(source_id), *wanted[only])
        )
        found = session.execute(
            select(WorkspaceSourceTidyRow, numbered.c.number)
            .join(numbered, numbered.c.id == WorkspaceSourceTidyRow.id)
            .where(*wanted[only])
            .order_by(WorkspaceSourceTidyRow.position, WorkspaceSourceTidyRow.id).offset(offset).limit(limit)
        ).tuples().all()
        cells = {row.id: json.loads(row.cells_json) for row, _ in found}
        texts = _texts(session, source_id, {ref for one in cells.values() for refs in one.values() for ref in refs})
        return {"total": total or 0, "rows": [
            {
                "id": row.id, "number": number, "values": json.loads(row.values_json),
                "origins": {
                    key: [{"ref": ref, "text": texts.get(ref, "")} for ref in refs] for key, refs in cells[row.id].items()
                },
                "doubts": json.loads(row.doubts_json), "removed": row.removed, "edited": row.edited,
            }
            for row, number in found
        ]}


def tidy_unplaced(source_id: str, *, offset: int, limit: int) -> dict[str, Any]:
    """Le celle con un testo che nessuna riga riporta."""
    with workspace_connection() as session:
        refs = json.loads(_tidy(session, source_id).unplaced_json)
        page = refs[offset : offset + limit]
        texts = _texts(session, source_id, set(page))
        return {"total": len(refs), "cells": [{"ref": ref, "text": texts.get(ref, "")} for ref in page]}


def rename_tidy_columns(source_id: str, titles: dict[str, str]) -> None:
    with _changing(source_id, "rinominare le colonne") as (_, tidy):
        columns = json.loads(tidy.columns_json)
        if titles.keys() != {column["key"] for column in columns}:
            raise TidyRefused("Le colonne sono cambiate nel frattempo. Ricarica la tabella.")
        tidy.columns_json = json.dumps([{**one, "title": titles[one["key"]]} for one in columns], ensure_ascii=False)


def change_tidy_row(source_id: str, row_id: int, values: dict[str, str]) -> None:
    """Corregge i valori di una riga: quello che il consulente scrive non e' piu' da verificare."""
    with _changing(source_id, "correggere una riga") as (session, tidy):
        row = _row(session, source_id, row_id)
        written = _written(tidy, values)
        before = json.loads(row.values_json)
        after = {key: value for key, value in (before | written).items() if value}
        if not after:
            raise TidyRefused("La riga non ha valori: per toglierla dalla tabella usa «Rimuovi».")
        doubts = json.loads(row.doubts_json)
        # Chi salva la riga ha letto anche i valori che ha lasciato com'erano.
        row.doubts_json = json.dumps({key: reason for key, reason in doubts.items() if key not in written})
        row.edited = row.edited or after != before
        row.values_json = json.dumps(after, ensure_ascii=False)


def add_tidy_row(source_id: str, values: dict[str, str]) -> None:
    """Una riga scritta dal consulente, in fondo: non ha celle di origine."""
    with _changing(source_id, "aggiungere una riga") as (session, tidy):
        written = {key: value for key, value in _written(tidy, values).items() if value}
        if not written:
            raise TidyRefused("Compilare almeno una colonna.")
        count, last = session.execute(
            select(func.count(), func.max(WorkspaceSourceTidyRow.position)).where(*_of(source_id))
        ).tuples().one()
        if count >= MAX_ROWS:
            raise TidyRefused(f"La tabella ha già {MAX_ROWS} righe.")
        session.add(WorkspaceSourceTidyRow(
            tenant_id=tenant_id(), source_id=source_id, position=(-1 if last is None else last) + 1, edited=True,
            values_json=json.dumps(written, ensure_ascii=False),
        ))


def remove_tidy_row(source_id: str, row_id: int, *, removed: bool) -> None:
    """Toglie una riga dalla tabella, o ce la rimette."""
    with _changing(source_id, "togliere o rimettere una riga") as (session, _):
        _row(session, source_id, row_id).removed = removed


def confirm_tidy_doubts(source_id: str, doubt: str) -> None:
    """Tutti i valori da verificare per questo motivo vanno bene cosi' come sono."""
    with _changing(source_id, "confermare i valori da verificare") as (session, _):
        for row in session.scalars(select(WorkspaceSourceTidyRow).where(*_of(source_id), *_DOUBTFUL)):
            left = {key: reason for key, reason in json.loads(row.doubts_json).items() if reason != doubt}
            row.doubts_json = json.dumps(left)


# --------------------------------------------------------------------------- #
# La coda


def due_source_tidies(limit: int = 1, *, only_tenant_id: str | None = None) -> list[dict[str, Any]]:
    """Prende in carico i fogli da riordinare; il tentativo si conta alla presa in carico."""
    now = now_iso()
    with workspace_connection() as session, across_tenants(session):
        statement = (
            select(WorkspaceSourceTidy, WorkspaceSource)
            .join(WorkspaceSource, WorkspaceSource.id == WorkspaceSourceTidy.source_id)
            .where(WorkspaceSourceTidy.status == "pending")
            .where(WorkspaceSourceTidy.next_attempt_at <= now)
            .where(WorkspaceSourceTidy.tenant_id.not_in(accounts_over_share()))
            .order_by(WorkspaceSourceTidy.next_attempt_at)
            .limit(max(1, int(limit)))
            .with_for_update(skip_locked=True, of=WorkspaceSourceTidy)
        )
        if only_tenant_id:
            statement = statement.where(WorkspaceSourceTidy.tenant_id == only_tenant_id)
        claimed = []
        for tidy, source in session.execute(statement).tuples().all():
            if tidy.attempts >= TIDY_MAX_ATTEMPTS:
                tidy.status, tidy.next_attempt_at = "failed", None
                tidy.error = tidy.error or "Il riordino si è interrotto troppe volte. Riprova."
                continue
            tidy.attempts += 1
            tidy.next_attempt_at = _in(TIDY_LEASE_SECONDS)
            claimed.append({
                "id": source.id, "tenant_id": tidy.tenant_id, "name": source.name, "project_id": source.project_id,
                "process_id": source.process_id, "requested_by": tidy.requested_by,
                "titles": json.loads(tidy.titles_json),
            })
        return claimed


def complete_source_tidy(source_id: str, result: TidyResult) -> None:
    """La tabella nuova al posto di quella di prima."""
    with workspace_connection() as session:
        tidy = session.get(WorkspaceSourceTidy, source_id, with_for_update=True)
        if tidy is None or tidy.tenant_id != tenant_id():
            return
        session.execute(delete(WorkspaceSourceTidyRow).where(*_of(source_id)))
        session.add_all(
            WorkspaceSourceTidyRow(
                tenant_id=tidy.tenant_id, source_id=source_id, position=position,
                values_json=json.dumps(row.values, ensure_ascii=False),
                cells_json=json.dumps(row.cells, ensure_ascii=False), doubts_json=json.dumps(row.doubts),
            )
            for position, row in enumerate(result.rows[:MAX_ROWS])
        )
        tidy.columns_json = json.dumps(
            [{"key": one.key, "title": one.title, "kind": one.kind} for one in result.columns], ensure_ascii=False
        )
        tidy.unplaced_json, tidy.left_out = json.dumps(result.unplaced, ensure_ascii=False), result.left_out
        tidy.status, tidy.error, tidy.next_attempt_at = "done", None, None
        tidy.prompt_version, tidy.updated_at = result.prompt_version, now_iso()


def fail_source_tidy(source_id: str, *, error: str, permanent: bool) -> None:
    """Non riuscito: si riprova con attese crescenti, ma non per sempre."""
    with workspace_connection() as session:
        tidy = session.get(WorkspaceSourceTidy, source_id, with_for_update=True)
        if tidy is None or tidy.tenant_id != tenant_id():
            return
        tidy.error, tidy.updated_at = error[:2000], now_iso()
        if permanent or tidy.attempts >= TIDY_MAX_ATTEMPTS:
            tidy.status, tidy.next_attempt_at = "failed", None
        else:
            tidy.next_attempt_at = _in(TIDY_BACKOFF_SECONDS * 2 ** max(0, tidy.attempts - 1))


# --------------------------------------------------------------------------- #

_DOUBTFUL = (WorkspaceSourceTidyRow.removed.is_(False), WorkspaceSourceTidyRow.doubts_json != _NO_DOUBTS)


def _of(source_id: str) -> tuple[ColumnElement[bool], ...]:
    return WorkspaceSourceTidyRow.source_id == source_id, WorkspaceSourceTidyRow.tenant_id == tenant_id()


def _source(session: Session, source_id: str) -> WorkspaceSource:
    source = tenant_row(session, WorkspaceSource, source_id)
    if source is None:
        raise TidyNotFound("Fonte non trovata.")
    return source


def _available(source: WorkspaceSource) -> bool:
    return source.name.lower().endswith(_SHEETS) and source.acquisition_status in {"done", "partial"}


def _tidy(session: Session, source_id: str, *, lock: bool = False) -> WorkspaceSourceTidy:
    _source(session, source_id)
    tidy = session.get(WorkspaceSourceTidy, source_id, with_for_update=lock)
    if tidy is None:
        raise TidyNotFound("Il file non è ancora stato riordinato.")
    return tidy


@contextmanager
def _changing(source_id: str, what: str) -> Iterator[tuple[Session, WorkspaceSourceTidy]]:
    """Una correzione alla volta sulla stessa tabella, e nessuna mentre se ne prepara un'altra."""
    assert_write_allowed(what)
    with workspace_connection() as session:
        tidy = _tidy(session, source_id, lock=True)
        if tidy.status == "pending":
            raise TidyRefused("Il riordino di questo file è in corso: le correzioni si fanno a tabella pronta.")
        tidy.updated_at = now_iso()
        yield session, tidy


def _row(session: Session, source_id: str, row_id: int) -> WorkspaceSourceTidyRow:
    row = session.scalar(select(WorkspaceSourceTidyRow).where(*_of(source_id), WorkspaceSourceTidyRow.id == row_id))
    if row is None:
        raise TidyNotFound("Riga non trovata: la tabella è stata rifatta. Ricaricala.")
    return row


def _written(tidy: WorkspaceSourceTidy, values: dict[str, str]) -> dict[str, str]:
    """I valori scritti dal consulente, nella forma unica della loro colonna."""
    columns = {column["key"]: column for column in json.loads(tidy.columns_json)}
    out = {}
    for key, value in values.items():
        if key not in columns:
            raise TidyRefused("Le colonne sono cambiate nel frattempo. Ricarica la tabella.")
        title, kind = columns[key]["title"], columns[key]["kind"]
        if value and kind == "number":
            number = canonical_number(value)
            if number is None:
                raise TidyRefused(f"{title}: indicare un numero.")
            value = number
        elif value and kind == "date" and canonical_date(value) is None:
            raise TidyRefused(f"{title}: indicare una data valida.")
        out[key] = value
    return out


def _texts(session: Session, source_id: str, refs: set[str]) -> dict[str, str]:
    if not refs:
        return {}
    return dict(session.execute(
        select(WorkspaceEvidenceSegment.anchor_ref, WorkspaceEvidenceSegment.text)
        .where(WorkspaceEvidenceSegment.source_id == source_id, WorkspaceEvidenceSegment.tenant_id == tenant_id())
        # Un parametro solo: con un parametro per cella un foglio grande supera il limite di PostgreSQL.
        .where(WorkspaceEvidenceSegment.anchor_ref == func.any(cast(list(refs), ARRAY(String))))
    ).tuples().all())


def _in(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat(timespec="seconds")
