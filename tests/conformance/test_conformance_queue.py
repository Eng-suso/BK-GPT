"""La coda dei confronti: una presa in carico scade, e non esce dal suo tenant.

Due difetti veri, non ipotesi:

1. il 2026-09-17 la coda marcava `running` e basta. Un confronto dura minuti - e'
   una lettura per fonte - e se il processo che lo stava facendo muore (riavvio,
   deploy) la riga resta presa in carico per sempre: nessuno la rilavora e il
   pannello mostra "Confronto in corso" all'infinito. E' il difetto che la coda
   dei piani aveva gia' chiuso con una scadenza;
2. le passate prendevano le righe piu' vecchie di **tutti** i tenant: nello stesso
   database di sviluppo dove vivono i dati veri, una passata di test ha preso in
   carico due processi reali.

Serve la DSN workspace.
"""

from __future__ import annotations

import json
import uuid

import pytest

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from datetime import UTC, datetime, timedelta  # noqa: E402

from sqlalchemy import text  # noqa: E402

from backend import workspace_database as wd  # noqa: E402
from backend.local_store import across_tenants  # noqa: E402
from backend.process_understanding import ProcessUnderstanding  # noqa: E402
from backend.security import (  # noqa: E402
    get_current_tenant_id,
    reset_current_tenant_id,
    set_current_tenant_id,
)


def _process_with_plan(label: str) -> dict:
    client = wd.create_client(name=f"Contoso {label} {uuid.uuid4().hex[:5]}")
    project = wd.create_project(client_id=client["id"], name=f"Progetto {uuid.uuid4().hex[:5]}")
    process = wd.create_process(project_id=project["id"], name="Ciclo passivo")
    wd.prepare_bpmn_review(
        bpmn_model_id=process["bpmn_model_id"],
        process_description="Piano di prova.",
        process_understanding=ProcessUnderstanding(title="Ciclo passivo").model_dump(mode="json"),
    )
    return process


@pytest.fixture()
def tenant():
    token = set_current_tenant_id(f"t-conformance-queue-{uuid.uuid4().hex[:8]}")
    try:
        yield get_current_tenant_id()
    finally:
        reset_current_tenant_id(token)


def _leased_at(bpmn_model_id: str, value: str | None) -> None:
    with wd.workspace_connection() as session:
        session.execute(
            text(
                "UPDATE workspace_bpmn_reviews SET conformance_leased_at = :at "
                "WHERE bpmn_model_id = :model"
            ),
            {"at": value, "model": bpmn_model_id},
        )


def test_a_check_taken_by_a_worker_that_died_comes_back_on_its_own(tenant):
    process = _process_with_plan("lease")
    wd.request_conformance_check(process["bpmn_model_id"])

    taken = wd.due_conformance_checks(5, only_tenant_id=tenant)
    assert [row["bpmn_model_id"] for row in taken] == [process["bpmn_model_id"]]

    # Presa in carico fresca: un altro worker non la tocca.
    assert wd.due_conformance_checks(5, only_tenant_id=tenant) == []

    # Il worker muore: la riga resta `running` e nessuno la rilascia.
    _leased_at(
        process["bpmn_model_id"],
        (datetime.now(UTC) - timedelta(seconds=wd.CONFORMANCE_LEASE_SECONDS + 60)).isoformat(
            timespec="seconds"
        ),
    )

    again = wd.due_conformance_checks(5, only_tenant_id=tenant)
    assert [row["bpmn_model_id"] for row in again] == [process["bpmn_model_id"]], (
        "una presa in carico scaduta deve tornare eleggibile da sola"
    )


def test_a_finished_check_releases_what_it_had_taken(tenant):
    process = _process_with_plan("release")
    wd.request_conformance_check(process["bpmn_model_id"])
    wd.due_conformance_checks(5, only_tenant_id=tenant)

    wd.record_conformance_report(process["bpmn_model_id"], {"verdict": "conformant"})

    state = wd.get_bpmn_review(process["bpmn_model_id"], include_approved=True)["conformance"]
    assert state["status"] == "done"
    assert wd.due_conformance_checks(5, only_tenant_id=tenant) == []


def _status(bpmn_model_id: str) -> str | None:
    with wd.workspace_connection() as session:
        return session.execute(
            text(
                "SELECT conformance_status FROM workspace_bpmn_reviews WHERE bpmn_model_id = :model"
            ),
            {"model": bpmn_model_id},
        ).scalar()


def _unreadable_plan(bpmn_model_id: str) -> None:
    """Il piano salvato che nessuna rilettura sistema.

    E' lo stato reale di certe review in sviluppo: il semantic model e'
    canonicale, ma il `ProcessUnderstanding` da cui nasce e' il placeholder
    scritto quando l'estrazione fallisce. Per quelle review il quality report non
    esiste, quindi la review non si serializza - e finche' nessuno rigenera il
    piano, non si serializzera' mai.
    """
    with wd.workspace_connection() as session:
        raw = session.execute(
            text(
                "SELECT bpmn_semantic_model_json FROM workspace_bpmn_reviews "
                "WHERE bpmn_model_id = :model"
            ),
            {"model": bpmn_model_id},
        ).scalar()
        semantic_model = json.loads(raw or "{}")
        semantic_model["sourceProcessUnderstanding"] = ProcessUnderstanding(
            title="Ciclo passivo",
            scope="ProcessUnderstanding non generato: estrazione fallita.",
        ).model_dump(mode="json")
        session.execute(
            text(
                "UPDATE workspace_bpmn_reviews SET bpmn_semantic_model_json = :payload "
                "WHERE bpmn_model_id = :model"
            ),
            {"payload": json.dumps(semantic_model, ensure_ascii=False), "model": bpmn_model_id},
        )


def test_a_plan_that_cannot_be_read_leaves_the_queue_instead_of_looping(tenant):
    """Il difetto del 2026-09-20: la coda ha riprovato lo stesso piano rotto all'infinito.

    Ogni passata rimetteva la riga a `pending`, quindi la passata dopo la
    riprendeva subito: stesso traceback, nessuna attesa, log pieno. Un piano che
    non si legge non si legge mai: esce dalla coda e lo dice.
    """
    from backend.workers import conformance_worker

    process = _process_with_plan("unreadable")
    _unreadable_plan(process["bpmn_model_id"])
    wd.request_conformance_check(process["bpmn_model_id"])

    conformance_worker.drain_once(limit=5, only_tenant_id=tenant)

    assert _status(process["bpmn_model_id"]) == wd.CONFORMANCE_UNAVAILABLE
    assert wd.due_conformance_checks(5, only_tenant_id=tenant) == [], (
        "una review illeggibile non deve tornare in coda da sola"
    )

    # Ma non e' una condanna: chi tocca il piano rimette il confronto in coda.
    wd.request_conformance_check(process["bpmn_model_id"])
    assert [row["bpmn_model_id"] for row in wd.due_conformance_checks(5, only_tenant_id=tenant)] == [
        process["bpmn_model_id"]
    ]


def test_the_panel_of_an_unreadable_plan_gets_a_verdict_not_a_server_error(tenant):
    """Un piano illeggibile e' uno stato del dato, non un guasto del server.

    Con il 500 il pannello mostrava "errore di caricamento, riprova", e riprovare
    non poteva funzionare: la review va rigenerata. Il 409 lo dice, e il
    frontend ha il messaggio da mostrare invece di un numero.
    """
    from fastapi.testclient import TestClient

    from backend.app import app

    process = _process_with_plan("panel")
    _unreadable_plan(process["bpmn_model_id"])

    # Senza `with`: il lifespan avvia i worker di coda, che sul database di
    # sviluppo si metterebbero a drenare le code degli altri test.
    response = TestClient(app).get(
        f"/v1/workspace/processes/{process['id']}/conformance",
        headers={"X-DeliR-Tenant-Id": tenant},
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "unreadable_plan"


def test_an_unreadable_plan_does_not_send_its_validation_error_to_the_client(tenant):
    """Rilievo CodeRabbit del 2026-09-24 (errors.py:126), famiglia di B9.

    Il `detail` era `str(exc)`, e l'eccezione porta dentro il testo della
    ValidationError di Pydantic: nomi di campo e valori del piano salvato.
    Al consulente serve il messaggio; il resto sta nel log del server.
    """
    from fastapi.testclient import TestClient

    from backend.app import app

    process = _process_with_plan("detail")
    _unreadable_plan(process["bpmn_model_id"])

    response = TestClient(app).get(
        f"/v1/workspace/processes/{process['id']}/conformance",
        headers={"X-DeliR-Tenant-Id": tenant},
    )

    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["message"] == "Il piano di questo processo non e' leggibile: va rigenerato."
    assert not error.get("detail")
    assert "validation error" not in response.text.lower()


def test_sources_that_cannot_be_read_are_never_a_conformant_drawing(tenant, monkeypatch):
    """Registro illeggibile e registro vuoto non sono lo stesso stato: solo il secondo non ha niente da verificare."""
    from backend.agents.conformance_audit import audit_process_conformance
    from backend.graphs.process import nodes

    process = _process_with_plan("fonti-illeggibili")

    def broken(*_args):
        raise RuntimeError("database non raggiungibile")

    monkeypatch.setattr(nodes, "authoritative_process_sources", broken)
    report = audit_process_conformance(process["id"], persist=False, force=True)

    assert (report.llm_audit, report.verdict) != ("done", "conformant")
    assert report.llm_audit == "failed"


def test_a_failed_reading_of_the_sources_waits_for_its_lease_before_retrying(tenant, monkeypatch):
    """Un errore di lettura delle fonti si riprova, ma non nella passata dopo.

    La presa in carico resta: e' la scadenza del lease a fare da attesa. Senza,
    il tentativo fallito tornava eleggibile immediatamente e la coda girava a
    vuoto contro il provider.
    """
    from backend.agents import conformance_audit
    from backend.workers import conformance_worker

    process = _process_with_plan("transient")
    wd.request_conformance_check(process["bpmn_model_id"])

    def _boom(*args, **kwargs):
        raise RuntimeError("provider non raggiungibile")

    monkeypatch.setattr(conformance_audit, "audit_process_conformance", _boom)
    conformance_worker.drain_once(limit=5, only_tenant_id=tenant)

    assert _status(process["bpmn_model_id"]) == "running"
    assert wd.due_conformance_checks(5, only_tenant_id=tenant) == []

    _leased_at(
        process["bpmn_model_id"],
        (datetime.now(UTC) - timedelta(seconds=wd.CONFORMANCE_LEASE_SECONDS + 60)).isoformat(
            timespec="seconds"
        ),
    )
    assert [row["bpmn_model_id"] for row in wd.due_conformance_checks(5, only_tenant_id=tenant)] == [
        process["bpmn_model_id"]
    ]


def test_a_queue_pass_stays_inside_its_own_workspace():
    """Il difetto del 2026-09-17: una passata di test prese due processi reali."""
    mine = set_current_tenant_id(f"t-queue-mine-{uuid.uuid4().hex[:6]}")
    try:
        my_process = _process_with_plan("mine")
        wd.request_conformance_check(my_process["bpmn_model_id"])
        my_tenant = get_current_tenant_id()
    finally:
        reset_current_tenant_id(mine)

    other = set_current_tenant_id(f"t-queue-other-{uuid.uuid4().hex[:6]}")
    try:
        other_process = _process_with_plan("other")
        wd.request_conformance_check(other_process["bpmn_model_id"])
    finally:
        reset_current_tenant_id(other)

    token = set_current_tenant_id(my_tenant)
    try:
        taken = wd.due_conformance_checks(10, only_tenant_id=my_tenant)
    finally:
        reset_current_tenant_id(token)

    assert [row["bpmn_model_id"] for row in taken] == [my_process["bpmn_model_id"]]

    # E la riga dell'altro workspace e' rimasta intatta, in attesa.
    with wd.workspace_connection() as session, across_tenants(session):
        status = session.execute(
            text(
                "SELECT conformance_status, conformance_leased_at FROM workspace_bpmn_reviews "
                "WHERE bpmn_model_id = :model"
            ),
            {"model": other_process["bpmn_model_id"]},
        ).first()
    assert status[0] == "pending" and status[1] is None


def test_the_worker_pass_of_a_test_cannot_reach_another_workspace():
    """La difesa non e' solo il parametro: nei test vale anche senza chiederlo.

    Il worker drena senza dire un tenant - e' cosi' che gira in produzione. Nei
    test quella stessa passata deve restare dentro il tenant del test, altrimenti
    il primo `drain_once()` scritto per comodita' rimette in gioco il difetto.
    """
    from backend.workers import conformance_worker

    other = set_current_tenant_id(f"t-queue-outsider-{uuid.uuid4().hex[:6]}")
    try:
        outsider = _process_with_plan("outsider")
        wd.request_conformance_check(outsider["bpmn_model_id"])
    finally:
        reset_current_tenant_id(other)

    token = set_current_tenant_id(f"t-queue-worker-{uuid.uuid4().hex[:6]}")
    try:
        conformance_worker.drain_once(limit=10)
    finally:
        reset_current_tenant_id(token)

    with wd.workspace_connection() as session, across_tenants(session):
        status = session.execute(
            text(
                "SELECT conformance_status FROM workspace_bpmn_reviews WHERE bpmn_model_id = :model"
            ),
            {"model": outsider["bpmn_model_id"]},
        ).scalar()
    assert status == "pending", "la coda di un altro workspace non si tocca"


def _expire_lease(bpmn_model_id: str) -> None:
    _leased_at(
        bpmn_model_id,
        (datetime.now(UTC) - timedelta(seconds=wd.CONFORMANCE_LEASE_SECONDS + 60)).isoformat(
            timespec="seconds"
        ),
    )


def _fail_every_reading(monkeypatch) -> None:
    from backend.agents import conformance_audit

    def _boom(*args, **kwargs):
        raise RuntimeError("provider non raggiungibile")

    monkeypatch.setattr(conformance_audit, "audit_process_conformance", _boom)


def test_a_check_that_always_fails_leaves_the_queue_after_its_attempts(tenant, monkeypatch):
    """Rilievo CodeRabbit del 2026-09-24 (conformance_worker.py:83).

    Una riga che fallisce sempre veniva ripresa per sempre, un tentativo ogni
    scadenza del lease: la coda non si svuotava mai e il log si riempiva. Dopo
    `CONFORMANCE_MAX_ATTEMPTS` prese in carico la riga esce, contata a parte.
    """
    from backend.workers import conformance_worker

    process = _process_with_plan("tetto")
    wd.request_conformance_check(process["bpmn_model_id"])
    _fail_every_reading(monkeypatch)

    for _ in range(wd.CONFORMANCE_MAX_ATTEMPTS):
        assert conformance_worker.drain_once(limit=5, only_tenant_id=tenant) == 1
        _expire_lease(process["bpmn_model_id"])

    assert wd.due_conformance_checks(5, only_tenant_id=tenant) == []
    assert _status(process["bpmn_model_id"]) == wd.CONFORMANCE_FAILED


def test_a_check_that_gave_up_is_counted_not_hidden(tenant, monkeypatch):
    from backend.workers import conformance_worker

    process = _process_with_plan("conto")
    wd.request_conformance_check(process["bpmn_model_id"])
    _fail_every_reading(monkeypatch)
    for _ in range(wd.CONFORMANCE_MAX_ATTEMPTS):
        conformance_worker.drain_once(limit=5, only_tenant_id=tenant)
        _expire_lease(process["bpmn_model_id"])
    wd.due_conformance_checks(5, only_tenant_id=tenant)

    assert wd.conformance_queue_stats(only_tenant_id=tenant)["failed"] == 1


def test_a_new_drawing_gives_a_check_that_gave_up_a_fresh_start(tenant, monkeypatch):
    from backend.workers import conformance_worker

    process = _process_with_plan("ripartenza")
    wd.request_conformance_check(process["bpmn_model_id"])
    _fail_every_reading(monkeypatch)
    for _ in range(wd.CONFORMANCE_MAX_ATTEMPTS):
        conformance_worker.drain_once(limit=5, only_tenant_id=tenant)
        _expire_lease(process["bpmn_model_id"])
    wd.due_conformance_checks(5, only_tenant_id=tenant)

    wd.request_conformance_check(process["bpmn_model_id"])

    taken = wd.due_conformance_checks(5, only_tenant_id=tenant)
    assert [row["bpmn_model_id"] for row in taken] == [process["bpmn_model_id"]]
