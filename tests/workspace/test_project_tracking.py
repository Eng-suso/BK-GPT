"""DeliR aggiorna la scheda dell'incarico dopo un turno, e non tocca cio' che il consulente ha fissato."""

from __future__ import annotations

import uuid

import pytest

from backend.schemas.chat import ConsultantChatScope, ProcessChatScope, ProjectChatScope
from backend.settings import settings
from backend.workspace_services import project_tracking
from backend.workspace_services.project_tracking import ProjectAssessment, apply_assessment, track_turn

pytestmark = pytest.mark.skipif(not settings.workspace_database_url, reason="serve WORKSPACE_DATABASE_URL")

QUESTION = "Ho finito le interviste con magazzino e produzione, il cliente ha dato il via alla mappatura."
ANSWER = "Bene: le interviste coprono i due reparti principali. " * 4


@pytest.fixture()
def project():
    from backend import workspace_database as wd
    from backend.security import reset_current_tenant_id, set_current_tenant_id

    token = set_current_tenant_id(f"t-{uuid.uuid4().hex[:8]}")
    try:
        client = wd.create_client("Acme")
        yield wd.create_project(
            client["id"],
            "Ciclo ordini",
            open_issues=["Chi approva gli ordini sopra soglia?", "Quando inizia il processo?"],
        )
    finally:
        reset_current_tenant_id(token)


@pytest.fixture()
def model(monkeypatch):
    """Il modello, sostituito: risponde cio' che il test mette in `answers`."""
    answers: list = []
    calls: list = []

    def run(**kwargs):
        calls.append(kwargs)
        reply = answers.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr("backend.llm.run", run)
    monkeypatch.setattr(settings, "openai_api_key", "test")
    monkeypatch.setattr(settings, "delir_fake_llm", False)
    return answers, calls


def _assessment(**fields) -> ProjectAssessment:
    return ProjectAssessment.model_validate(fields)


def test_a_turn_moves_phase_and_status_and_says_why(project, model):
    from backend import workspace_database as wd

    answers, _ = model
    answers.append(
        _assessment(
            phase={"value": "AS-IS", "reason": "Le interviste sono concluse."},
            status={"value": "In corso", "reason": "Il cliente ha dato il via."},
        )
    )

    changed = track_turn(ProjectChatScope(type="project", project_id=project["id"]), QUESTION, ANSWER)

    saved = wd.get_project(project["id"])
    assert changed == {project["id"]: ["phase", "status"]}
    assert (saved["phase"], saved["status"]) == ("AS-IS", "In corso")
    assert saved["tracking"]["phase"]["by"] == "delir"
    assert saved["tracking"]["phase"]["reason"] == "Le interviste sono concluse."


def test_what_the_consultant_fixed_stays_until_given_back(project):
    from backend import workspace_database as wd

    wd.update_project(project["id"], status="In pausa", decided_by="consultant")
    decision = _assessment(status={"value": "In corso", "reason": "Si lavora."})

    assert apply_assessment(wd.get_project(project["id"]), decision) == []
    assert wd.get_project(project["id"])["status"] == "In pausa"

    wd.update_project(project["id"], release=["status"], decided_by="consultant")
    assert apply_assessment(wd.get_project(project["id"]), decision) == ["status"]


def test_a_fixed_field_changed_on_request_in_chat_stays_fixed(project):
    from backend import workspace_database as wd

    wd.update_project(project["id"], status="A rischio", decided_by="consultant")
    saved = wd.update_project(project["id"], status="In pausa", decided_by="delir")
    assert (saved["status"], saved["tracking"]["status"]["by"]) == ("In pausa", "consultant")


def test_the_consultant_can_empty_the_next_steps(project):
    from backend import workspace_database as wd

    assert wd.update_project(project["id"], next_step="", decided_by="consultant")["next_step"] == ""
    client = next(item for item in wd.list_clients() if item["id"] == project["client_id"])
    assert client["next_activity"] == "Nessuna attività aperta"


def test_a_project_with_a_common_name_needs_its_client(project):
    from backend import workspace_database as wd

    orders = wd.create_project(project["client_id"], "Ordini")
    named = project_tracking.projects_of_turn
    scope = ConsultantChatScope(type="consultant")
    assert named(scope, "gli ordini in ritardo di Beta") == []
    assert named(scope, "i riordini di Acmeplast") == []
    assert [item["id"] for item in named(scope, "gli ordini di Acme")] == [orders["id"]]


def test_a_form_that_resends_every_field_pins_only_what_changed(project):
    from backend import workspace_database as wd

    saved = wd.update_project(
        project["id"], phase=project["phase"], status="A rischio", progress=project["progress"], decided_by="consultant"
    )
    assert set(saved["tracking"]) == {"status"}


def test_answered_questions_leave_and_long_ones_do_not_enter(project):
    from backend import workspace_database as wd

    fields = apply_assessment(
        wd.get_project(project["id"]),
        _assessment(resolved_issues=[2, 99], new_issues=["Chi firma il collaudo?", "x" * 400, " chi firma il collaudo? "]),
    )
    assert fields == ["open_issues"]
    assert wd.get_project(project["id"])["open_issues"] == [
        "Chi approva gli ordini sopra soglia?",
        "Chi firma il collaudo?",
    ]


def test_a_next_step_that_is_a_wall_of_text_is_not_saved(project):
    from backend import workspace_database as wd

    assert apply_assessment(wd.get_project(project["id"]), _assessment(next_step={"value": "x" * 500, "reason": "?"})) == []


def test_a_failing_model_does_not_break_the_turn(project, model):
    answers, _ = model
    answers.append(RuntimeError("giu'"))
    assert track_turn(ProjectChatScope(type="project", project_id=project["id"]), QUESTION, ANSWER) == {}


def test_small_talk_costs_nothing(project, model):
    _, calls = model
    assert track_turn(ProjectChatScope(type="project", project_id=project["id"]), "ok grazie", "Prego!") == {}
    assert calls == []


def test_the_consultant_chat_touches_only_the_projects_it_names(project, model):
    from backend import workspace_database as wd

    answers, calls = model
    wd.create_project(project["client_id"], "Magazzino resi")
    scope = ConsultantChatScope(type="consultant")

    assert track_turn(scope, QUESTION, ANSWER) == {}
    assert calls == []

    answers.append(_assessment())
    track_turn(scope, "Sul ciclo ordini " + QUESTION, ANSWER)
    assert len(calls) == 1
    assert "Ciclo ordini" in calls[0]["messages"][1].content


def test_another_tenant_project_is_never_read(project, model):
    from backend.security import reset_current_tenant_id, set_current_tenant_id

    _, calls = model
    token = set_current_tenant_id(f"t-{uuid.uuid4().hex[:8]}")
    try:
        scope = ProcessChatScope(type="process", project_id=project["id"], process_id="p")
        assert track_turn(scope, QUESTION, ANSWER) == {}
    finally:
        reset_current_tenant_id(token)
    assert calls == []


def test_the_map_layout_is_kept_per_view_and_per_tenant(project):
    from backend import workspace_database as wd
    from backend.security import reset_current_tenant_id, set_current_tenant_id

    box = {"x": 10.0, "y": 20.0, "w": 300.0, "h": 200.0}
    wd.save_client_map_layout(project["client_id"], "area", {"Produzione": box})
    wd.save_client_map_layout(project["client_id"], "map", {"p1": box})
    assert wd.get_client_map_layout(project["client_id"]) == {"area": {"Produzione": box}, "map": {"p1": box}}

    wd.save_client_map_layout(project["client_id"], "area", {})
    assert wd.get_client_map_layout(project["client_id"]) == {"map": {"p1": box}}

    # Tutti i macroprocessi di un cliente tengono i loro riquadri nella stessa vista.
    inside = {"i:m1|p1": box, "i:m2|p1": box}
    wd.save_client_map_layout(project["client_id"], "inside", inside)
    assert wd.get_client_map_layout(project["client_id"]) == {"map": {"p1": box}, "inside": inside}

    token = set_current_tenant_id(f"t-{uuid.uuid4().hex[:8]}")
    try:
        with pytest.raises(ValueError):
            wd.get_client_map_layout(project["client_id"])
        with pytest.raises(ValueError):
            wd.save_client_map_layout(project["client_id"], "map", {"p1": box})
    finally:
        reset_current_tenant_id(token)


def test_the_module_reads_the_four_chats_with_one_prompt():
    for field in ("phase", "status", "progress", "next_step", "resolved_issues", "new_issues"):
        assert field in project_tracking.SYSTEM


def test_renaming_an_area_moves_every_process_and_its_box(project):
    from backend import workspace_database as wd

    client_id = project["client_id"]
    first = wd.create_process(project["id"], "Ordinare", process_area="Acquisti")
    wd.create_process(project["id"], "Pagare", process_area="acquisti ")
    loose = wd.create_process(project["id"], "Accessi")
    box = {"x": 0.0, "y": 0.0, "w": 300.0, "h": 200.0}
    wd.save_client_map_layout(client_id, "area", {"g:acquisti": box, f"i:acquisti|{first['id']}": box})

    assert wd.rename_process_group(client_id, "area", "Acquisti", "Ufficio acquisti") == 2
    assert wd.rename_process_group(client_id, "area", "", "Tecnologia") == 1

    areas = {item["name"]: item["process_area"] for item in wd.list_client_processes(client_id)}
    assert areas == {"Ordinare": "Ufficio acquisti", "Pagare": "Ufficio acquisti", "Accessi": "Tecnologia"}
    assert set(wd.get_client_map_layout(client_id)["area"]) == {
        "g:ufficio acquisti",
        f"i:ufficio acquisti|{first['id']}",
    }

    assert wd.rename_process_group(client_id, "macro", "", "Dalla richiesta al pagamento") == 3
    assert wd.rename_process_group(client_id, "macro", "Dalla richiesta al pagamento", "Ciclo passivo") == 3
    assert wd.get_process(loose["id"])["macro_processes"] == ["Ciclo passivo"]

    # Un macroprocesso e' un oggetto con un responsabile: il suo riquadro lo segue, e non si fonde con un altro.
    [macro] = wd.list_macro_processes(client_id)
    wd.save_client_map_layout(client_id, "macro", {"g:ciclo passivo": box, f"i:ciclo passivo|{first['id']}": box})
    wd.update_macro_process(macro["id"], name="Dal bisogno al pagamento")
    assert wd.get_client_map_layout(client_id)["macro"] == {
        "g:dal bisogno al pagamento": box, f"i:dal bisogno al pagamento|{first['id']}": box,
    }
    wd.create_macro_process(client_id, "Qualifica fornitori", owner="Anna Bianchi")
    with pytest.raises(wd.MacroProcessConflict):
        wd.rename_process_group(client_id, "macro", "Dal bisogno al pagamento", "qualifica  FORNITORI")
    with pytest.raises(wd.MacroProcessNotFound):
        wd.rename_process_group(client_id, "macro", "Non esiste", "Altro")
    assert {one["name"] for one in wd.list_macro_processes(client_id)} == {"Dal bisogno al pagamento", "Qualifica fornitori"}
