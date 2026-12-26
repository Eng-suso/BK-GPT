"""Il modello a oggetti di un progetto: si legge dalle fonti, si corregge, si confronta con gli event log."""

from __future__ import annotations

import uuid

from backend import workspace_database as wd
from backend.concepts import comparison, model, reading
from backend.concepts.facts import Fact
from backend.eventlog import service as eventlog_service
from backend.eventlog import workbench
from backend.eventlog.mapping import ColumnMapping, MappingError
from backend.eventlog.readers import EventLogFileError
from backend.eventlog.recent import Recent
from backend.eventlog.seen_objects import SeenObjects, seen_objects
from backend.eventlog.storage import logs_in_use
from backend.memory import scope
from backend.memory.knowledge_graph import concepts as store
from backend.schemas.concepts import (
    ConceptItemResponse,
    ConceptObjectResponse,
    DataTypeResponse,
    DecideConceptRequest,
    JoinedNameResponse,
    LinkSideResponse,
    LogComparisonResponse,
    ObjectComparisonResponse,
    ObjectMatchResponse,
    ObjectModelResponse,
    QuantityCheckResponse,
    ReadSourcesResponse,
    RemovedFactResponse,
    StatedQuantityResponse,
    StatementResponse,
)
from backend.settings import settings

#: I conteggi dei log confrontati per ultimi: una correzione al modello non rilegge i file.
_counted: Recent[SeenObjects] = Recent(256)


class ProjectNotFound(LookupError):
    """Il progetto non c'e', o e' di un altro spazio di lavoro."""


class KnowledgeOff(RuntimeError):
    """Questa installazione non ha il database della conoscenza: le affermazioni non hanno dove stare."""


def project_scope(project_id: str) -> scope.ScopeIds:
    """Raises: ProjectNotFound, KnowledgeOff."""
    if wd.get_project(project_id) is None:
        raise ProjectNotFound(project_id)
    if not settings.canonical_database_url:
        raise KnowledgeOff("Modello a oggetti non disponibile: database della conoscenza non configurato.")
    return scope.resolve(project_id)


def object_model(project_id: str) -> ObjectModelResponse:
    """Raises: ProjectNotFound."""
    known = store.load(project_scope(project_id))
    built = model.build(known.statements, known.decisions)
    cited = {one.id for item in built.objects for one in item.statements}
    return ObjectModelResponse(
        objects=[_object(one) for one in built.objects],
        links=[(_side(link.sides[0]), _side(link.sides[1])) for link in built.links],
        statements=[
            StatementResponse(
                id=one.id, text=one.text, quote=one.quote, quote_verified=one.quote_verified, source=one.source, said_by=one.said_by,
            )
            for one in known.statements if one.id in cited
        ],
        removed=[RemovedFactResponse(decision_id=one.id, fact=one.fact) for one in built.removed],
        unread=known.unread,
    )


def read_sources(project_id: str) -> ReadSourcesResponse:
    """Legge il prossimo gruppo di affermazioni: la pagina richiede finche' ne restano.

    Raises:
        ProjectNotFound; ConceptsUnavailable, ConceptsFailed: vedi ``reading.read``.
    """
    ids = project_scope(project_id)
    waiting = store.unread(ids, reading.BATCH)
    if waiting:
        store.save_reading(ids, reading.read(project_id, waiting))
    return ReadSourcesResponse(read=len(waiting), unread=store.load(ids).unread)


def decide(project_id: str, request: DecideConceptRequest) -> None:
    """Raises: ProjectNotFound; store.DecisionChanged; store.AlreadyThere."""
    fact: Fact = request.fact
    store.decide(project_scope(project_id), fact, fact.sentence(), accepted=request.accepted, replaces=request.replaces, adds=request.adds)


def forget(project_id: str, decision_id: str) -> bool:
    """Raises: ProjectNotFound."""
    ids = project_scope(project_id)
    try:
        uuid.UUID(decision_id)
    except ValueError:
        return False
    return store.forget(ids, decision_id)


def compare_with_data(project_id: str) -> ObjectComparisonResponse:
    """Le dichiarazioni davanti all'event log in uso di ogni processo del progetto.

    Raises:
        ProjectNotFound.
    """
    known = store.load(project_scope(project_id))
    built = model.build(known.statements, known.decisions)
    names = {one["id"]: one["name"] for one in wd.list_project_processes(project_id)}
    logs = []
    for process_id, (log, _) in logs_in_use(list(names)).items():
        if log.mapping is None:
            continue
        found = LogComparisonResponse(
            event_log_id=log.id, name=log.name, process_id=process_id, process_name=names[process_id],
            unreadable=None, types=[], matches=[], checks=[], undeclared=[],
        )
        try:
            _, file, mapping = eventlog_service.mapped_log(log.id)
            seen = seen_in(file, mapping)
        except eventlog_service.EventLogNotFound:
            continue  # tolto da un collega mentre si leggeva
        except (EventLogFileError, MappingError, workbench.WorkbenchLost) as exc:
            # Un file rovinato o troppo grande non toglie il confronto con gli altri.
            logs.append(found.model_copy(update={"unreadable": str(exc)}))
            continue
        result = comparison.compare(built, seen)
        logs.append(found.model_copy(update={
            "types": [DataTypeResponse(type=one.name, objects=one.objects) for one in seen.types],
            "matches": [ObjectMatchResponse(key=one.key, type=one.type, objects=one.objects, chosen=one.chosen) for one in result.matches],
            "checks": [
                QuantityCheckResponse(
                    object=one.object, other=one.other, finding=one.finding, objects=one.seen.objects, without=one.seen.without,
                    several=one.seen.several, most=one.seen.most, broken=one.broken, examples=list(one.examples),
                )
                for one in result.sides
            ],
            "undeclared": [DataTypeResponse(type=one.name, objects=one.objects) for one in result.undeclared],
        }))
    return ObjectComparisonResponse(logs=logs)


def seen_in(file: workbench.LogFile, mapping: ColumnMapping) -> SeenObjects:
    """Lo stesso file letto allo stesso modo ha gli stessi conteggi."""
    key = file.name, file.content_hash, file.delimiter, file.sheet, mapping.model_dump_json()
    return _counted.get(key, lambda: workbench.run(file, mapping, seen_objects))


def _object(one: model.ConceptObject) -> ConceptObjectResponse:
    return ConceptObjectResponse(
        key=one.key, name=one.name, other_names=one.other_names, statement_ids=[said.id for said in one.statements],
        decision_id=one.decision.id if one.decision else None,
        items=[
            ConceptItemResponse(
                kind=item.kind, name=item.fact.name, detail=", ".join(item.details) or None, statement_ids=[said.id for said in item.statements],
                decision_id=item.decision.id if item.decision else None,
            )
            for item in one.items
        ],
        data_type=one.in_data.fact.name if one.in_data else None,
        data_type_decision_id=one.in_data.id if one.in_data else None,
        name_decision_id=one.named.id if one.named else None,
        joined=[JoinedNameResponse(decision_id=choice.id, name=choice.fact.object) for choice in one.joined],
    )


def _side(side: model.Side) -> LinkSideResponse:
    return LinkSideResponse(
        object=side.object, other=side.other, quantity=side.quantity, disputed=side.disputed,
        stated=[StatedQuantityResponse(quantity=one.quantity, statement_id=one.statement.id) for one in side.stated],
        decision_id=side.decision.id if side.decision else None,
    )
