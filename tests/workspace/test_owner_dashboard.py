"""Il cruscotto del responsabile del processo e il suo link privato, sul database vero.

Il cliente non usa DeliR: apre un link. Questi test fissano cosa quel link
mostra (solo il cruscotto, senza note interne ne' citazioni), quando smette di
funzionare (revocato, sostituito, scaduto, processo archiviato) e che il codice
non resta mai in chiaro nel database.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from backend.security import reset_current_tenant_id, set_current_tenant_id
from backend.settings import settings
from backend.workspace_services.owner_dashboard import (
    DashboardNotFound, build_owner_dashboard, create_owner_link, open_shared_dashboard, owner_link_status,
    public_process_xml, revoke_owner_link,
)
from backend.workspace_storage import (
    WorkspaceBpmnModel, WorkspaceBpmnVersion, WorkspaceClient, WorkspaceImpactReviewAction, WorkspaceOwnerDashboardLink,
    WorkspaceProcess, WorkspaceProject, WorkspaceSimulationRun, WorkspaceSimulationRunArtifact, workspace_connection,
)

pytestmark = pytest.mark.skipif(not settings.workspace_database_url, reason="requires an isolated workspace Postgres")

XML = """<b:definitions xmlns:b="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:delir="https://delir.example/ext" delir:internal="segreto">
<b:process id="P" isExecutable="false">
<b:startEvent id="start" name="Serve un acquisto"/>
<b:userTask id="approve" name="Approvare richiesta" delir:note="nota interna">
<b:documentation>DeliR traceability: {"source_refs":["steps:approve"]} Nota del consulente: il cliente e' in ritardo</b:documentation>
<b:extensionElements><delir:cost value="riservato"/></b:extensionElements>
</b:userTask>
<b:exclusiveGateway id="amount" name="Importo sopra 5.000 €?"/>
<b:endEvent id="end" name="Ordine inviato"/>
<b:sequenceFlow id="f1" sourceRef="start" targetRef="approve"/>
<b:sequenceFlow id="f2" sourceRef="approve" targetRef="amount"/>
<b:sequenceFlow id="f3" sourceRef="amount" targetRef="end" name="Sì"><b:conditionExpression>${amount &gt; 5000}</b:conditionExpression></b:sequenceFlow>
<b:textAnnotation id="note"><b:text>Da non mostrare al cliente</b:text></b:textAnnotation>
<b:association id="a1" sourceRef="approve" targetRef="note"/>
</b:process>
<bpmndi:BPMNDiagram id="D"><bpmndi:BPMNPlane id="Plane" bpmnElement="P"/></bpmndi:BPMNDiagram>
</b:definitions>"""


@pytest.fixture()
def process():
    identity = uuid.uuid4().hex
    tenant = f"owner-dashboard-{identity}"
    context = set_current_tenant_id(tenant)
    run_ids: list[int] = []
    try:
        with workspace_connection() as session:
            client = WorkspaceClient(id=f"c-{identity}", tenant_id=tenant, name="Azienda demo", sector="Test", status="Attivo", owner="Test", contact="")
            project = WorkspaceProject(id=f"p-{identity}", tenant_id=tenant, client=client, name="Acquisti", lead="Giulia Bianchi", phase="TO-BE", status="In corso", progress=0, process_count=1, next_step="", milestones_json="[]", open_issues_json="[]", deliverables_json="[]")
            process = WorkspaceProcess(id=identity, tenant_id=tenant, project=project, bpmn_model_id=f"b-{identity}", name="Acquisti indiretti", stage="TO-BE", status="Da validare", owner="Amministrazione", readiness=80)
            process.bpmn_model = WorkspaceBpmnModel(id=process.bpmn_model_id, tenant_id=tenant, name="Acquisti indiretti", xml=XML)
            session.add(client)
            session.flush()
            for kind, title, detail in (
                ("candidate", "Togliere la seconda firma sotto 5.000 €", "Due firme anche per importi bassi."),
                ("clarification", "Chi firma sopra 50.000 €?", "Dettaglio interno della domanda"),
                ("deferred", "Fornitori esteri", "Motivo interno del rinvio"),
                ("as_is_proposal", "Correzione del disegno attuale", "Interna"),
            ):
                session.add(WorkspaceImpactReviewAction(
                    id=str(uuid.uuid4()), tenant_id=tenant, process_id=identity, node_id="approve", node_name="Approvare richiesta",
                    base_revision="r", kind=kind, title=title, detail=detail, created_at="2026-10-05T10:00:00+00:00", created_by="consulente",
                ))
            session.add(WorkspaceBpmnVersion(tenant_id=tenant, bpmn_model_id=process.bpmn_model_id, process_id=identity, xml=XML, change_summary="Nuova approvazione", source="canvas", created_at="2026-10-06T09:00:00+00:00"))
            for completed_at, perCase in (("2026-10-01T10:00:00+00:00", 90.0), ("2026-10-06T10:00:00+00:00", 45.0)):
                run = WorkspaceSimulationRun(
                    tenant_id=tenant, bpmn_model_id=process.bpmn_model_id, process_id=identity, scenario_name=f"Scenario {perCase:.0f}",
                    engine="prosimos", status="completed", request_json="{}", scenario_json="{}", result_json="{}", outputs_json="[]",
                    created_at=completed_at, completed_at=completed_at,
                )
                session.add(run)
                session.flush()
                run_ids.append(run.id)
                session.add(WorkspaceSimulationRunArtifact(run_id=run.id, tenant_id=tenant, created_at=completed_at, summary_json=json.dumps({
                    "cycle": {"avg": 216000}, "waiting": {"avg": 129600}, "cost": {"perCase": perCase},
                })))
        yield identity
    finally:
        with workspace_connection() as session:
            session.execute(delete(WorkspaceSimulationRunArtifact).where(WorkspaceSimulationRunArtifact.run_id.in_(run_ids)))
            session.execute(delete(WorkspaceSimulationRun).where(WorkspaceSimulationRun.id.in_(run_ids)))
            session.execute(delete(WorkspaceBpmnVersion).where(WorkspaceBpmnVersion.process_id == identity))
            session.execute(delete(WorkspaceOwnerDashboardLink).where(WorkspaceOwnerDashboardLink.process_id == identity))
            client = session.get(WorkspaceClient, f"c-{identity}")
            if client:
                session.delete(client)
        reset_current_tenant_id(context)


def test_feedback_is_opt_in_private_and_does_not_approve_the_process(process):
    from backend.schemas.consulting_plan import ConsultingPlan, Feedback
    from backend.workspace_services.owner_dashboard import PlanConflict, consulting_record, record_feedback

    link = create_owner_link(process, "test")
    reply = Feedback(topic="cost")
    with pytest.raises(DashboardNotFound):
        record_feedback(link.token, reply)
    draft = ConsultingPlan.model_validate({"discovery": [{"title": "Domanda interna"}], "feedback_enabled": True})
    saved = consulting_record(process, draft)
    assert saved.plan.revision == 1
    with pytest.raises(PlanConflict):
        consulting_record(process, draft)
    record_feedback(link.token, reply)
    record_feedback(link.token, reply)
    assert [r.topic for r in consulting_record(process).replies] == ["cost"]
    public = open_shared_dashboard(link.token)
    assert public.feedback_enabled and public.process.status == "Da validare"
    assert "Domanda interna" not in public.model_dump_json()
    revoke_owner_link(process)
    with pytest.raises(DashboardNotFound):
        record_feedback(link.token, reply)


def test_a_repeated_signal_replaces_the_earlier_one_and_every_reply_has_its_own_id(process):
    from backend.schemas.consulting_plan import ConsultingPlan, Feedback
    from backend.workspace_services.owner_dashboard import consulting_record, record_feedback

    link = create_owner_link(process, "test")
    consulting_record(process, ConsultingPlan(feedback_enabled=True))
    for topic in ("aligned", "cost", "aligned", "cost", "aligned"):
        record_feedback(link.token, Feedback(topic=topic))
    replies = consulting_record(process).replies
    assert [r.topic for r in replies] == ["cost", "aligned"]
    assert len({r.id for r in replies}) == 2


def test_replies_saved_without_an_id_get_a_stable_one(process):
    from backend.workspace_services.owner_dashboard import consulting_record

    legacy = [{"topic": "cost", "received": "2026-12-01T10:00:00+00:00", "scenario": None, "version": None}] * 2
    with workspace_connection() as session:
        session.get(WorkspaceProcess, process).client_replies_json = json.dumps(legacy)
    assert [r.id for r in consulting_record(process).replies] == ["r0", "r1"]
    assert [r.id for r in consulting_record(process).replies] == ["r0", "r1"]


def test_past_the_limit_the_oldest_replies_go_and_the_client_gets_no_error():
    from backend.schemas.consulting_plan import ClientReply
    from backend.workspace_services.owner_dashboard import MAX_REPLIES, _keep

    def reply(n: int) -> ClientReply:
        return ClientReply(id=str(n), topic="cost", received="t", scenario=None, version=n)

    replies = [reply(n) for n in range(MAX_REPLIES)]
    kept = _keep(replies, reply(MAX_REPLIES))
    assert len(kept) == MAX_REPLIES
    assert kept[0].id == "1" and kept[-1].id == str(MAX_REPLIES)


def test_delivery_selection_is_shared_and_invalid_choices_do_not_replace_it(process):
    from backend.workspace_services.owner_dashboard import select_delivery_run

    with workspace_connection() as session:
        first = session.scalar(select(WorkspaceSimulationRun.id).where(
            WorkspaceSimulationRun.process_id == process,
            WorkspaceSimulationRun.scenario_name == "Scenario 90",
        ))
    select_delivery_run(process, first)
    assert owner_link_status(process).delivery_run_id == first
    with pytest.raises(DashboardNotFound):
        select_delivery_run(process, -1)
    assert build_owner_dashboard(process).results.cost_per_case == 90
    link = create_owner_link(process, "test")
    assert open_shared_dashboard(link.token).results.cost_per_case == 90


def test_clearing_the_delivery_choice_shows_the_latest_result_again(process):
    from backend.workspace_services.owner_dashboard import clear_delivery_run, select_delivery_run

    latest = build_owner_dashboard(process).results.cost_per_case
    with workspace_connection() as session:
        first = session.scalar(select(WorkspaceSimulationRun.id).where(
            WorkspaceSimulationRun.process_id == process,
            WorkspaceSimulationRun.scenario_name == "Scenario 90",
        ))
    select_delivery_run(process, first)
    assert build_owner_dashboard(process).results.cost_per_case == 90 != latest
    clear_delivery_run(process)
    assert owner_link_status(process).delivery_run_id is None
    assert build_owner_dashboard(process).results.cost_per_case == latest


def test_the_dashboard_carries_only_what_the_owner_should_read(process):
    dashboard = build_owner_dashboard(process)

    assert (dashboard.process.name, dashboard.process.owner, dashboard.process.status) == ("Acquisti indiretti", "Amministrazione", "Da validare")
    assert (dashboard.project_name, dashboard.client_name, dashboard.consultant_name) == ("Acquisti", "Azienda demo", "Giulia Bianchi")
    assert [change.title for change in dashboard.changes] == ["Togliere la seconda firma sotto 5.000 €"]
    assert dashboard.changes[0].detail == "Due firme anche per importi bassi."
    assert sorted(point.kind for point in dashboard.open_points) == ["clarification", "deferred"]
    # Delle versioni arriva solo quando: il testo di ogni salvataggio lo scrive l'agente e nessuno lo rilegge.
    assert [version.created_at for version in dashboard.versions] == ["2026-10-06T09:00:00+00:00"]
    # L'ultima simulazione conclusa, non la prima.
    assert dashboard.results is not None
    assert (dashboard.results.scenario_name, dashboard.results.cost_per_case) == ("Scenario 45", 45.0)

    serialized = dashboard.model_dump_json()
    for private in ("Dettaglio interno", "Motivo interno", "Correzione del disegno", "Nota del consulente", "traceability",
                    "riservato", "nota interna", "segreto", "Nuova approvazione", "Da non mostrare", "amount &gt;", "BPMNDiagram", "consulente"):
        assert private not in serialized, private


def test_the_public_diagram_keeps_the_process_and_drops_internal_notes():
    public = public_process_xml(XML)
    assert public is not None
    for kept in ('name="Approvare richiesta"', 'name="Importo sopra 5.000 €?"', 'name="Sì"', 'sourceRef="approve"', 'name="Ordine inviato"'):
        assert kept in public, kept
    for dropped in ("documentation", "extensionElements", "textAnnotation", "association", "conditionExpression", "BPMNDiagram", "delir:", "segreto"):
        assert dropped not in public, dropped
    assert public_process_xml("<b:definitions xmlns:b='urn:altro'><b:nota>x</b:nota></b:definitions>") is not None
    assert public_process_xml(None) is None
    assert public_process_xml("<broken") is None


def test_the_public_diagram_lets_through_only_what_the_page_reads():
    """Cio' che nessuno ha previsto resta dentro DeliR: passa solo l'elenco delle parti lette dal cliente."""
    public = public_process_xml("""<b:definitions xmlns:b="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:d="urn:d" exporter="interno">
<b:collaboration id="c"><b:participant id="pa" name="Pool interno" processRef="P"/></b:collaboration>
<b:process id="P"><b:laneSet id="ls"><b:lane id="l" name="Acquisti"><b:flowNodeRef>s</b:flowNodeRef></b:lane></b:laneSet>
<b:scriptTask id="s" name="Calcolare"><b:script>password=1</b:script></b:scriptTask>
<b:userTask id="t" name="Firmare"><b:potentialOwner><b:formalExpression>mario@cliente.example</b:formalExpression></b:potentialOwner><d:nota>da tacere</d:nota></b:userTask>
<b:subProcess id="sp" name="Verifica">testo libero<b:userTask id="z" name="dettaglio interno"/></b:subProcess>
<b:adHocSubProcess id="ah" name="Raccogliere documenti"><b:userTask id="y" name="dettaglio interno"/></b:adHocSubProcess>
<d:userTask id="x" name="non BPMN"/>
</b:process></b:definitions>""")
    assert public is not None
    for kept in ("Acquisti", ">s<", "Calcolare", "Firmare", "Verifica", "Raccogliere documenti"):
        assert kept in public, kept
    for private in ("password", "mario@", "da tacere", "dettaglio interno", "testo libero", "non BPMN", "Pool interno", "exporter"):
        assert private not in public, private


def test_the_owner_sees_the_last_version_of_each_day(process):
    with workspace_connection() as session:
        model_id = session.get(WorkspaceProcess, process).bpmn_model_id
        rows = [
            WorkspaceBpmnVersion(tenant_id=f"owner-dashboard-{process}", bpmn_model_id=model_id, process_id=process, xml=XML,
                                 change_summary="interno", source="canvas", created_at=at)
            for at in ("2026-10-07T09:00:00+00:00", "2026-10-07T17:00:00+00:00", "2026-10-08T08:00:00+00:00")
        ]
        session.add_all(rows)
        session.flush()
        last = rows[-1].id
    versions = build_owner_dashboard(process).versions
    assert [version.created_at[:16] for version in versions] == ["2026-10-08T08:00", "2026-10-07T17:00", "2026-10-06T09:00"]
    assert versions[0].id == last


def test_a_link_lasts_thirty_days(process):
    created = create_owner_link(process, "consulente")
    assert datetime.fromisoformat(created.expires_at) - datetime.fromisoformat(created.created_at) == timedelta(days=30)


def test_link_lifecycle_one_active_link_hash_only_and_view_tracking(process):
    assert owner_link_status(process).active is False
    first = create_owner_link(process, "consulente")
    second = create_owner_link(process, "consulente")
    assert (first.replaced, second.replaced) == (False, True)

    with workspace_connection() as session:
        rows = session.scalars(select(WorkspaceOwnerDashboardLink).where(WorkspaceOwnerDashboardLink.process_id == process)).all()
    assert len(rows) == 2 and sum(row.revoked_at is None for row in rows) == 1
    assert {row.token_hash for row in rows} == {hashlib.sha256(t.encode()).hexdigest() for t in (first.token, second.token)}
    assert all(first.token not in row.token_hash and second.token not in row.token_hash for row in rows)

    # Il link vecchio non funziona piu', il nuovo si'.
    with pytest.raises(DashboardNotFound):
        open_shared_dashboard(first.token)
    assert open_shared_dashboard(second.token).process.name == "Acquisti indiretti"
    open_shared_dashboard(second.token)
    status = owner_link_status(process)
    assert status.active and status.view_count == 2 and status.last_viewed_at

    revoke_owner_link(process)
    status = owner_link_status(process)
    assert status.active is False and status.expired_at is None
    with pytest.raises(DashboardNotFound):
        open_shared_dashboard(second.token)


def test_expired_archived_foreign_or_malformed_links_do_not_open(process):
    created = create_owner_link(process, "consulente")
    with workspace_connection() as session:
        session.execute(update(WorkspaceOwnerDashboardLink).where(WorkspaceOwnerDashboardLink.process_id == process)
                        .values(expires_at=(datetime.now(UTC) - timedelta(seconds=1)).isoformat()))
    with pytest.raises(DashboardNotFound):
        open_shared_dashboard(created.token)
    # Il consulente deve sapere che il cliente non puo' piu' aprirlo.
    status = owner_link_status(process)
    assert status.active is False and status.expired_at

    created = create_owner_link(process, "consulente")
    assert created.replaced is False and owner_link_status(process).expired_at is None
    with workspace_connection() as session:
        session.execute(update(WorkspaceProcess).where(WorkspaceProcess.id == process).values(archived_at="2026-10-10T00:00:00+00:00"))
    with pytest.raises(DashboardNotFound):
        open_shared_dashboard(created.token)
    with workspace_connection() as session:
        session.execute(update(WorkspaceProcess).where(WorkspaceProcess.id == process).values(archived_at=None))

    for token in ("", "short", "x" * 300, "../../etc/passwd" + "a" * 40, "a" * 43):
        with pytest.raises(DashboardNotFound):
            open_shared_dashboard(token)

    other = set_current_tenant_id("another-tenant")
    try:
        for call in (lambda: build_owner_dashboard(process), lambda: create_owner_link(process, "x"), lambda: owner_link_status(process), lambda: revoke_owner_link(process)):
            with pytest.raises(DashboardNotFound):
                call()
    finally:
        reset_current_tenant_id(other)


@pytest.fixture()
def api():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def test_http_link_is_created_by_the_studio_and_read_without_studio_credentials(process, api, monkeypatch):
    tenant = f"owner-dashboard-{process}"
    studio = {"X-DeliR-Tenant-ID": tenant}
    created = api.post(f"/v1/workspace/processes/{process}/owner-link", headers=studio)
    assert created.status_code == 201
    assert created.headers["cache-control"] == "no-store"
    token = created.json()["token"]
    assert api.get(f"/v1/workspace/processes/{process}/owner-link", headers=studio).json()["active"] is True
    preview = api.get(f"/v1/workspace/processes/{process}/owner-dashboard", headers=studio).json()

    plan_url = f"/v1/workspace/processes/{process}/consulting-plan"
    posted = api.put(plan_url, headers=studio, json={"feedback_enabled": True, "actions": [{"title": "Solo studio"}]})
    assert posted.status_code == 200
    assert api.get(plan_url, headers=studio).json()["plan"]["actions"][0]["title"] == "Solo studio"
    cleared = api.delete(f"/v1/workspace/processes/{process}/owner-dashboard/simulation", headers=studio)
    assert cleared.status_code == 204

    # Con l'autenticazione dello studio accesa, il link si legge senza le sue credenziali.
    monkeypatch.setattr(settings, "delir_auth_enabled", True)
    monkeypatch.setattr(settings, "delir_api_token", "studio-secret")
    monkeypatch.setattr(settings, "delir_allowed_tenant_ids", "only-the-studio")
    assert api.get(f"/v1/workspace/processes/{process}/owner-dashboard").status_code in (401, 403)

    shared = api.get("/v1/shared/process-dashboard", headers={"X-DeliR-Share-Token": token})
    assert shared.status_code == 200
    assert shared.headers["cache-control"] == "no-store"
    assert shared.headers["referrer-policy"] == "no-referrer"
    assert "noindex" in shared.headers["x-robots-tag"]
    assert api.get(plan_url).status_code in (401, 403)
    assert api.post("/v1/shared/process-dashboard/feedback", headers={"X-DeliR-Share-Token": token},
                    json={"topic": "meeting"}).status_code == 204
    assert "Solo studio" not in shared.text
    body = shared.json()
    assert body["process"] == preview["process"] and body["changes"] == preview["changes"] and body["xml"] == preview["xml"]

    for headers in ({}, {"X-DeliR-Share-Token": "a" * 43}, {"X-DeliR-Share-Token": token + "x"}):
        missing = api.get("/v1/shared/process-dashboard", headers=headers)
        assert missing.status_code == 404
        assert missing.json()["error"]["message"] == "Link non valido o scaduto."
        assert missing.headers["cache-control"] == "no-store"
    # Il codice non si legge dall'indirizzo: solo dall'intestazione.
    assert api.get(f"/v1/shared/process-dashboard?token={token}").status_code == 404
