"""Il cruscotto del responsabile del processo, e il link privato per leggerlo.

DeliR lo usano solo i consulenti. Il responsabile del processo presso il
cliente riceve un link: lo apre senza account e vede, in sola lettura, il
processo spiegato passo per passo, cosa cambia, i risultati attesi e cosa sta
succedendo. La stessa costruzione serve l'anteprima del consulente e il link,
cosi' l'anteprima e' davvero cio' che il cliente vede.

Sicurezza del link:
- il codice ha 256 bit casuali ed esiste in chiaro solo nella risposta che lo
  crea; nel database c'e' la sua impronta sha256;
- un processo ha al piu' un link attivo: crearne uno nuovo revoca il vecchio;
- il link scade, si revoca, e smette di funzionare se il processo, il progetto
  o il cliente vengono archiviati;
- il cruscotto non contiene citazioni dalle fonti, note interne del disegno, il
  dettaglio delle domande aperte ne' i testi con cui DeliR descrive ogni salvataggio.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from xml.etree.ElementTree import Element, ParseError, tostring

from defusedxml.common import DefusedXmlException

from defusedxml.ElementTree import fromstring
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from backend.local_store import across_tenants
from backend.schemas.consulting_plan import ClientReply, ConsultingPlan, ConsultingRecord, Feedback
from backend.schemas.owner_dashboard import (
    DashboardChange, DashboardOpenPoint, DashboardProcess, DashboardResults, DashboardVersion,
    OwnerDashboard, OwnerLinkCreated, OwnerLinkStatus,
)
from backend.security import acting_as, get_current_tenant_id
from backend.workspace_storage import (
    WorkspaceBpmnModel, WorkspaceBpmnVersion, WorkspaceImpactReviewAction, WorkspaceOwnerDashboardLink,
    WorkspaceProcess, WorkspaceProject, WorkspaceSimulationRun, WorkspaceSimulationRunArtifact,
    workspace_connection,
)

# Chi ha il link legge il cruscotto: vale il tempo di una revisione, poi il consulente lo rinnova.
LINK_LIFETIME = timedelta(days=30)
MAX_VERSIONS = 20
# Client replies kept per process: beyond this the oldest go, the client never gets an error.
MAX_REPLIES = 100
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
_BPMN = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
# Le sole parti del disegno che la pagina del cliente legge (`plainProcess.ts`). E' un
# elenco di cio' che passa, non di cio' che si toglie: una parte che qui manca (uno
# script, un assegnatario, un'estensione nuova) resta dentro DeliR.
_PUBLIC_STEPS = {
    "task", "userTask", "manualTask", "serviceTask", "businessRuleTask", "scriptTask", "sendTask", "receiveTask",
    "subProcess", "adHocSubProcess", "callActivity", "transaction",
    "exclusiveGateway", "inclusiveGateway", "eventBasedGateway", "complexGateway", "parallelGateway",
    "startEvent", "endEvent", "intermediateCatchEvent", "intermediateThrowEvent", "sequenceFlow",
}
_PUBLIC_CONTAINERS = {"definitions", "process", "laneSet", "childLaneSet", "lane"}
_PUBLIC_ATTRIBUTES = {"id", "name", "sourceRef", "targetRef"}


class DashboardNotFound(LookupError):
    """Processo inesistente, di un altro spazio di lavoro, archiviato, o link non valido."""


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.isoformat()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _active_process(session: Session, process_id: str, tenant: str, *, lock: bool = False) -> WorkspaceProcess:
    query = select(WorkspaceProcess).where(
        WorkspaceProcess.id == process_id, WorkspaceProcess.tenant_id == tenant,
    )
    process = session.scalar(query.with_for_update() if lock else query)
    if process is None or process.archived_at:
        raise DashboardNotFound("Processo non trovato.")
    project = session.get(WorkspaceProject, process.project_id)
    if project is None or project.tenant_id != tenant or project.archived_at or project.client.archived_at:
        raise DashboardNotFound("Processo non trovato.")
    return process


def public_process_xml(xml: str | None) -> str | None:
    """I passi, chi li fa e come si susseguono: del disegno, il cliente legge solo questo."""
    if not xml:
        return None
    try:
        root = fromstring(xml)
    except (ParseError, DefusedXmlException, ValueError):
        return None
    _strip(root)
    return tostring(root, encoding="unicode")


def _strip(element: Element) -> None:
    for name in list(element.attrib):
        if name not in _PUBLIC_ATTRIBUTES:
            del element.attrib[name]
    kind = _kind(element)
    # Il riferimento di una corsia al suo passo e' l'unico testo che serve.
    if kind != "flowNodeRef":
        element.text = None
    for child in list(element):
        child.tail = None
        # Un passo non ha parti pubbliche, neanche un sotto-processo: il cliente lo legge come uno solo.
        if kind in _PUBLIC_CONTAINERS and _kind(child) in _PUBLIC_CONTAINERS | _PUBLIC_STEPS | {"flowNodeRef"}:
            _strip(child)
        else:
            element.remove(child)


def _kind(element: Element) -> str | None:
    """Il tipo BPMN, o None per cio' che non e' BPMN."""
    return element.tag.removeprefix(_BPMN) if element.tag.startswith(_BPMN) else None


def _results(session: Session, process: WorkspaceProcess, tenant: str) -> DashboardResults | None:
    query = (
        select(WorkspaceSimulationRun)
        .where(WorkspaceSimulationRun.process_id == process.id)
        .where(WorkspaceSimulationRun.tenant_id == tenant)
        .where(WorkspaceSimulationRun.bpmn_model_id == process.bpmn_model_id)
        .where(WorkspaceSimulationRun.status == "completed")
        .order_by(WorkspaceSimulationRun.completed_at.desc().nulls_last(), WorkspaceSimulationRun.id.desc())
    )
    if process.delivery_run_id is not None:
        query = query.where(WorkspaceSimulationRun.id == process.delivery_run_id)
    for run in session.scalars(query):
        artifact = session.get(WorkspaceSimulationRunArtifact, run.id)
        if not artifact or artifact.tenant_id != tenant:
            continue
        try:
            summary = json.loads(artifact.summary_json or "{}")
            return DashboardResults(
                scenario_name=run.scenario_name,
                completed_at=run.completed_at,
                cycle_avg_seconds=float(summary["cycle"]["avg"]),
                waiting_avg_seconds=float(summary["waiting"]["avg"]),
                cost_per_case=float(summary["cost"]["perCase"]),
            )
        except (KeyError, TypeError, ValueError):
            continue
    return None


def _build(session: Session, process: WorkspaceProcess, tenant: str) -> OwnerDashboard:
    project = session.get(WorkspaceProject, process.project_id)
    model = session.scalar(select(WorkspaceBpmnModel).where(
        WorkspaceBpmnModel.id == process.bpmn_model_id, WorkspaceBpmnModel.tenant_id == tenant,
    ))
    actions = session.scalars(select(WorkspaceImpactReviewAction).where(
        WorkspaceImpactReviewAction.process_id == process.id,
        WorkspaceImpactReviewAction.tenant_id == tenant,
    ).order_by(WorkspaceImpactReviewAction.created_at.desc(), WorkspaceImpactReviewAction.id)).all()
    # Il disegno si salva a ogni ritocco: per chi legge da fuori conta l'ultima versione di ogni giorno.
    day = func.substr(WorkspaceBpmnVersion.created_at, 1, 10)
    versions = session.execute(
        select(WorkspaceBpmnVersion.id, WorkspaceBpmnVersion.created_at)
        .where(WorkspaceBpmnVersion.bpmn_model_id == process.bpmn_model_id, WorkspaceBpmnVersion.tenant_id == tenant)
        .distinct(day)
        .order_by(day.desc(), WorkspaceBpmnVersion.id.desc())
        .limit(MAX_VERSIONS)
    ).all()
    return OwnerDashboard(
        process=DashboardProcess(name=process.name, owner=process.owner, status=process.status, stage=process.stage),
        project_name=project.name if project else "",
        client_name=project.client.name if project else "",
        consultant_name=(project.lead or "").strip() if project else "",
        xml=public_process_xml(model.xml if model else None),
        changes=[
            DashboardChange(id=row.id, node_id=row.node_id, node_name=row.node_name, title=row.title, detail=row.detail, created_at=row.created_at)
            for row in actions if row.kind == "candidate"
        ],
        open_points=[
            DashboardOpenPoint(id=row.id, node_id=row.node_id, node_name=row.node_name, title=row.title, kind=row.kind, created_at=row.created_at)
            for row in actions if row.kind in ("clarification", "deferred")
        ],
        versions=[DashboardVersion(id=row.id, created_at=row.created_at) for row in versions],
        results=_results(session, process, tenant),
        generated_at=_iso(_now()),
        feedback_enabled=bool(process.consulting_plan_json and json.loads(process.consulting_plan_json).get("feedback_enabled")),
    )


def select_delivery_run(process_id: str, run_id: int) -> None:
    """Only publish a completed result belonging to this process and tenant."""
    tenant = get_current_tenant_id()
    with workspace_connection() as session:
        process = _active_process(session, process_id, tenant)
        process.delivery_run_id = run_id
        if _results(session, process, tenant) is None:
            raise DashboardNotFound("Risultati non disponibili per questo processo.")


def clear_delivery_run(process_id: str) -> None:
    """Back to the latest completed result, as before any choice."""
    tenant = get_current_tenant_id()
    with workspace_connection() as session:
        _active_process(session, process_id, tenant).delivery_run_id = None


def build_owner_dashboard(process_id: str) -> OwnerDashboard:
    """L'anteprima del consulente: lo stesso cruscotto che riceve il cliente."""
    tenant = get_current_tenant_id()
    with workspace_connection() as session:
        return _build(session, _active_process(session, process_id, tenant), tenant)


def _active_link(session: Session, process_id: str, tenant: str) -> WorkspaceOwnerDashboardLink | None:
    now = _iso(_now())
    return session.scalar(
        select(WorkspaceOwnerDashboardLink)
        .where(WorkspaceOwnerDashboardLink.process_id == process_id)
        .where(WorkspaceOwnerDashboardLink.tenant_id == tenant)
        .where(WorkspaceOwnerDashboardLink.revoked_at.is_(None))
        .where(WorkspaceOwnerDashboardLink.expires_at > now)
        .order_by(WorkspaceOwnerDashboardLink.created_at.desc())
    )


def _expired_at(session: Session, process_id: str, tenant: str) -> str | None:
    """Quando e' scaduto l'ultimo link, se nessuno l'ha disattivato o sostituito."""
    return session.scalar(
        select(func.max(WorkspaceOwnerDashboardLink.expires_at))
        .where(WorkspaceOwnerDashboardLink.process_id == process_id)
        .where(WorkspaceOwnerDashboardLink.tenant_id == tenant)
        .where(WorkspaceOwnerDashboardLink.revoked_at.is_(None))
    )


def owner_link_status(process_id: str) -> OwnerLinkStatus:
    tenant = get_current_tenant_id()
    with workspace_connection() as session:
        process = _active_process(session, process_id, tenant)
        link = _active_link(session, process_id, tenant)
        if link is None:
            return OwnerLinkStatus(
                active=False, delivery_run_id=process.delivery_run_id,
                expired_at=_expired_at(session, process_id, tenant),
            )
        return OwnerLinkStatus(
            delivery_run_id=process.delivery_run_id,
            active=True, created_at=link.created_at, expires_at=link.expires_at,
            last_viewed_at=link.last_viewed_at, view_count=link.view_count,
        )


def _revoke_all(session: Session, process_id: str, tenant: str, now: str) -> None:
    session.execute(
        update(WorkspaceOwnerDashboardLink)
        .where(WorkspaceOwnerDashboardLink.process_id == process_id)
        .where(WorkspaceOwnerDashboardLink.tenant_id == tenant)
        .where(WorkspaceOwnerDashboardLink.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def create_owner_link(process_id: str, created_by: str) -> OwnerLinkCreated:
    """Crea il link e revoca quello di prima: un processo ha un solo link attivo."""
    tenant = get_current_tenant_id()
    token = secrets.token_urlsafe(32)
    now = _now()
    with workspace_connection() as session:
        process = _active_process(session, process_id, tenant)
        # Due creazioni insieme non devono lasciare due link attivi.
        session.scalar(select(WorkspaceProcess).where(WorkspaceProcess.id == process.id).with_for_update())
        replaced = _active_link(session, process_id, tenant) is not None
        _revoke_all(session, process_id, tenant, _iso(now))
        link = WorkspaceOwnerDashboardLink(
            id=str(uuid.uuid4()), tenant_id=tenant, process_id=process_id, token_hash=_hash(token),
            created_at=_iso(now), created_by=created_by, expires_at=_iso(now + LINK_LIFETIME), view_count=0,
        )
        session.add(link)
        return OwnerLinkCreated(token=token, created_at=link.created_at, expires_at=link.expires_at, replaced=replaced)


def revoke_owner_link(process_id: str) -> None:
    tenant = get_current_tenant_id()
    with workspace_connection() as session:
        _active_process(session, process_id, tenant)
        _revoke_all(session, process_id, tenant, _iso(_now()))


class PlanConflict(ValueError):
    """The editor must reload the plan before saving again."""


def consulting_record(process_id: str, plan: ConsultingPlan | None = None) -> ConsultingRecord:
    tenant = get_current_tenant_id()
    with workspace_connection() as session:
        process = _active_process(session, process_id, tenant, lock=plan is not None)
        current = ConsultingPlan.model_validate_json(process.consulting_plan_json or "{}")
        if plan is not None:
            if current.revision != plan.revision:
                raise PlanConflict("Il piano è stato aggiornato. Riaprilo prima di salvare.")
            ids = [value for value in (plan.baseline, plan.alternative) if value is not None]
            if ids:
                valid = session.scalars(select(WorkspaceSimulationRun.id).where(
                    WorkspaceSimulationRun.tenant_id == tenant,
                    WorkspaceSimulationRun.process_id == process_id,
                    WorkspaceSimulationRun.bpmn_model_id == process.bpmn_model_id,
                    WorkspaceSimulationRun.status == "completed",
                    WorkspaceSimulationRun.id.in_(ids),
                )).all()
                if len(valid) != len(ids):
                    raise PlanConflict("Scegli simulazioni distinte e concluse di questo processo.")
            current = plan.model_copy(update={"revision": current.revision + 1})
            process.consulting_plan_json = current.model_dump_json()
        return ConsultingRecord(plan=current, replies=_replies(process))


def _replies(process: WorkspaceProcess) -> list[ClientReply]:
    """Replies saved before they carried an id get a stable one from their position."""
    rows = json.loads(process.client_replies_json or "[]")
    return [ClientReply.model_validate({"id": f"r{index}", **row}) for index, row in enumerate(rows)]


def _same_signal(a: ClientReply, b: ClientReply) -> bool:
    return (a.topic, a.version, a.scenario) == (b.topic, b.version, b.scenario)


def _keep(replies: list[ClientReply], reply: ClientReply) -> list[ClientReply]:
    """A signal repeated on the same version and result replaces the earlier one, so
    the list holds the client's latest stance and cannot be filled by repeating it."""
    return [*(row for row in replies if not _same_signal(row, reply)), reply][-MAX_REPLIES:]


def _tenant_of_link(token: str) -> str:
    """Di chi e' il link. Chi lo apre non ha un account: e' l'unica cosa che cerca fra tutti."""
    if not _TOKEN_PATTERN.fullmatch(token or ""):
        raise DashboardNotFound("Link non valido.")
    with workspace_connection() as session, across_tenants(session):
        tenant = session.scalar(
            select(WorkspaceOwnerDashboardLink.tenant_id).where(
                WorkspaceOwnerDashboardLink.token_hash == _hash(token)
            )
        )
    if tenant is None:
        raise DashboardNotFound("Link non valido.")
    return tenant


def _link(session: Session, token: str) -> WorkspaceOwnerDashboardLink:
    link = session.scalar(
        select(WorkspaceOwnerDashboardLink).where(WorkspaceOwnerDashboardLink.token_hash == _hash(token))
    )
    if link is None:
        raise DashboardNotFound("Link non valido.")
    return link


def record_feedback(token: str, feedback: Feedback) -> None:
    """The link can only register a signal. It cannot change a plan or approve a process."""
    with acting_as(_tenant_of_link(token)), workspace_connection() as session:
        link = _link(session, token)
        process = _active_process(session, link.process_id, link.tenant_id, lock=True)
        session.refresh(link, with_for_update=True)
        plan = ConsultingPlan.model_validate_json(process.consulting_plan_json or "{}")
        if link.revoked_at or link.expires_at <= _iso(_now()) or not plan.feedback_enabled:
            raise DashboardNotFound("Link non valido.")
        dashboard = _build(session, process, link.tenant_id)
        reply = ClientReply(
            id=uuid.uuid4().hex, topic=feedback.topic, received=_iso(_now()),
            version=dashboard.versions[0].id if dashboard.versions else None,
            scenario=dashboard.results.scenario_name if dashboard.results else None,
        )
        replies = _replies(process)
        if replies and _same_signal(replies[-1], reply):
            return
        process.client_replies_json = json.dumps([row.model_dump() for row in _keep(replies, reply)])


def open_shared_dashboard(token: str) -> OwnerDashboard:
    """Il cruscotto dal link. Ogni errore e' lo stesso 'non trovato'."""
    now = _iso(_now())
    with acting_as(_tenant_of_link(token)), workspace_connection() as session:
        link = _link(session, token)
        if link.revoked_at or link.expires_at <= now:
            raise DashboardNotFound("Link non valido.")
        process = _active_process(session, link.process_id, link.tenant_id)
        dashboard = _build(session, process, link.tenant_id)
        session.execute(
            update(WorkspaceOwnerDashboardLink)
            .where(WorkspaceOwnerDashboardLink.id == link.id)
            .values(last_viewed_at=now, view_count=WorkspaceOwnerDashboardLink.view_count + 1)
        )
        return dashboard
