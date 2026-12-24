"""Le voci del progetto si leggono in un colpo d'occhio, o tornano all'agente."""

from __future__ import annotations

import json
import uuid

import pytest

from backend.settings import settings
from backend.workspace_services.brief_writing import MAX_OPEN_ISSUES, MAX_STEPS, STEP_CHARS, brief_problems

needs_db = pytest.mark.skipif(not settings.workspace_database_url, reason="serve WORKSPACE_DATABASE_URL")

WALL = (
    "Validare con lo sponsor evento iniziale e finale; selezionare 10-15 casi per variante; raccogliere le "
    "interviste di produzione, qualita' e spedizioni; confermare il perimetro con il responsabile."
)


@pytest.fixture()
def project():
    from backend import workspace_database as wd
    from backend.security import reset_current_tenant_id, set_current_tenant_id

    token = set_current_tenant_id(f"t-{uuid.uuid4().hex[:8]}")
    try:
        client = wd.create_client("Acme")
        yield wd.create_project(client["id"], "Ciclo ordini", deliverables=["Mappa del processo attuale"])
    finally:
        reset_current_tenant_id(token)


def test_short_entries_pass():
    assert brief_problems(
        next_step="Chiedi allo sponsor quando inizia il processo\nCarica l'intervista al magazzino",
        open_issues=["Chi approva gli ordini sopra soglia?"],
        deliverables=["Mappa del processo attuale"],
    ) == []


def test_a_wall_of_text_and_a_long_list_come_back_with_what_to_cut():
    problems = brief_problems(
        next_step=WALL + "\n" + "\n".join(["Azione"] * MAX_STEPS),
        open_issues=["Domanda?"] * (MAX_OPEN_ISSUES + 1),
    )
    assert any(f"il massimo e' {MAX_STEPS}" in problem for problem in problems)
    assert any(f"oltre {STEP_CHARS} caratteri" in problem for problem in problems)
    assert any(problem.startswith("open_issues") for problem in problems)


@needs_db
def test_the_agent_cannot_save_a_wall_of_text(project):
    from backend import workspace_database as wd
    from backend.toolsets.workspace import update_workspace_project

    result = update_workspace_project.invoke({"project_id": project["id"], "next_step": WALL, "status": "In corso"})

    assert json.loads(result.split("\n", 1)[1])["status"] == "error"
    assert wd.get_project(project["id"])["status"] == project["status"]


@needs_db
def test_recent_documents_are_files_and_not_promises(project):
    """La scheda del cliente elencava i deliverable come se fossero documenti."""
    from backend import workspace_database as wd

    assert wd.list_clients()[0]["documents"] == []
    wd.create_project_source(project_id=project["id"], name="Intervista magazzino.docx", type="Intervista", meta="")

    assert wd.list_clients()[0]["documents"] == ["Intervista magazzino.docx"]


@needs_db
def test_recent_documents_leave_with_the_archived_project(project):
    from backend import workspace_database as wd

    wd.create_project_source(project_id=project["id"], name="Intervista.docx", type="Intervista", meta="")
    wd.archive_project(project["id"])

    assert wd.list_clients()[0]["documents"] == []
