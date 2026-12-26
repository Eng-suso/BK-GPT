"""ONB-2: la chat di progetto prepara aree, macroprocessi e passaggi, non solo i processi."""

from __future__ import annotations

import json
import uuid

import pytest
from pydantic import ValidationError

from backend.agents.chat_mode import bind_active_mode
from backend.agents.run_context import bind_active_thread
from backend.agents.scope_guard import ScopeViolation, bind_active_scope
from backend.schemas.chat import ProjectChatScope
from backend.security import reset_current_tenant_id, set_current_tenant_id
from backend.settings import settings
from backend.toolsets.process_structure import set_up_process_structure
from backend.toolsets.workspace import confirm_workspace_write

pytestmark = pytest.mark.skipif(not settings.workspace_database_url, reason="serve WORKSPACE_DATABASE_URL")

PROCESSES = [
    {"name": "Raccolta ordine", "area": "Commerciale", "owner": "Responsabile vendite"},
    {"name": "Controllo credito", "area": "Amministrazione"},
    {"name": "Spedizione", "area": "Magazzino"},
]
MACRO = [{"name": "Gestione ordini cliente", "owner": "Direzione operativa",
          "processes": ["Raccolta ordine", "Controllo credito", "Spedizione"]}]
LINKS = [
    {"from_process": "Raccolta ordine", "to_process": "Controllo credito", "what": "Modulo d'ordine firmato",
     "channel": "Email", "wait_minutes": 240, "incomplete_percent": 30},
    {"from_process": "Controllo credito", "to_process": "Spedizione"},
    {"from_process": "Controllo credito", "to_process": "Raccolta ordine", "what": "Ordine da correggere"},
]


@pytest.fixture()
def project():
    from backend import workspace_database as wd

    token = set_current_tenant_id(f"structure-{uuid.uuid4().hex[:10]}")
    try:
        client = wd.create_client(name=f"Meccanica {uuid.uuid4().hex[:6]}")
        yield wd.create_project(client_id=client["id"], name="Ordini")
    finally:
        reset_current_tenant_id(token)


def _result(raw: str) -> dict:
    return json.loads(raw[raw.index("{"):])


def _set_up(project, **fields) -> dict:
    return _result(set_up_process_structure.invoke({"project_id": project["id"], **fields}))


def _whole(project) -> dict:
    return _set_up(project, processes=PROCESSES, macro_processes=MACRO, links=LINKS)


def _read(project) -> tuple[dict, list, list, list]:
    from backend import workspace_database as wd

    processes = {one["name"]: one for one in wd.list_project_processes(project["id"])}
    client_id = project["client_id"]
    return (
        processes, wd.list_macro_processes(client_id), wd.list_process_handoffs(client_id),
        wd.list_handoff_contents(client_id),
    )


def _nothing_written(project) -> bool:
    return _read(project) == ({}, [], [], [])


def test_one_call_writes_areas_macro_process_and_handoffs(project):
    result = _whole(project)

    processes, macros, handoffs, contents = _read(project)
    ids = {name: one["id"] for name, one in processes.items()}
    assert result["status"] == "saved"
    assert {name: one["process_area"] for name, one in processes.items()} == {
        "Raccolta ordine": "Commerciale", "Controllo credito": "Amministrazione", "Spedizione": "Magazzino",
    }
    assert processes["Raccolta ordine"]["owner"] == "Responsabile vendite"
    assert [(macro["name"], macro["owner"], macro["process_ids"]) for macro in macros] == [
        ("Gestione ordini cliente", "Direzione operativa", [ids[one["name"]] for one in PROCESSES])
    ]
    assert {(one["from_process_id"], one["to_process_id"]): (one["state"], one["goes_back"]) for one in handoffs} == {
        (ids["Raccolta ordine"], ids["Controllo credito"]): ("confirmed", False),
        (ids["Controllo credito"], ids["Spedizione"]): ("confirmed", False),
        (ids["Controllo credito"], ids["Raccolta ordine"]): ("confirmed", True),
    }
    first = next(one for one in contents if one["to_process_id"] == ids["Controllo credito"])
    assert (first["what"], first["channel"], first["wait_minutes"], first["incomplete_percent"]) == (
        "Modulo d'ordine firmato", "Email", 240, 30,
    )
    # Quello che nessuno ha detto non si scrive: si dichiara.
    assert len(contents) == 2
    assert any("Controllo credito → Spedizione" in warning for warning in result["warnings"])


def test_repeating_it_duplicates_nothing_and_keeps_what_is_not_mentioned(project):
    _whole(project)
    before = _read(project)

    again = _set_up(
        project,
        processes=[{"name": " raccolta  ORDINE "}],
        macro_processes=[{"name": "gestione ordini CLIENTE", "processes": []}],
        links=[{"from_process": "Raccolta ordine", "to_process": "Controllo credito", "wait_minutes": 480, "channel": "", "note": ""}],
    )

    processes, macros, handoffs, contents = _read(project)
    assert again["payload"]["created"] == [] and again["payload"]["macro_created"] == []
    assert processes == before[0] and macros == before[1] and len(handoffs) == len(before[2])
    changed = next(one for one in contents if one["what"] == "Modulo d'ordine firmato")
    assert (changed["wait_minutes"], changed["channel"], changed["incomplete_percent"]) == (480, "Email", 30)


def test_a_process_added_later_goes_after_the_ones_already_in_the_macro_process(project):
    _whole(project)
    _set_up(project, processes=[{"name": "Incasso", "area": "Amministrazione"}],
            macro_processes=[{"name": "Gestione ordini cliente", "processes": ["Incasso"]}])

    processes, macros, *_ = _read(project)
    names = {one["id"]: name for name, one in processes.items()}
    assert [names[one] for one in macros[0]["process_ids"]] == [
        "Raccolta ordine", "Controllo credito", "Spedizione", "Incasso",
    ]


def test_a_macro_process_can_sit_inside_another_one_said_in_the_same_breath(project):
    _set_up(project, macro_processes=[{"name": "Vendite", "inside": "Ciclo attivo"}, {"name": "Ciclo attivo"}])

    _, macros, *_ = _read(project)
    assert [(macro["name"], macro["level"]) for macro in macros] == [("Ciclo attivo", 0), ("Vendite", 1)]


@pytest.mark.parametrize(("fields", "said"), [
    ({}, "niente da registrare"),
    ({"processes": [{"name": "Ordini"}, {"name": "ORDINI "}]}, "due volte"),
    ({"processes": PROCESSES, "links": [{"from_process": "Spedizione", "to_process": "Fatturazione"}]}, "Fatturazione"),
    ({"processes": PROCESSES, "links": [{"from_process": "Spedizione", "to_process": "spedizione"}]}, "se stesso"),
    ({"processes": PROCESSES, "links": [LINKS[0], LINKS[0]]}, "due volte"),
    ({"processes": PROCESSES, "links": [{"from_process": "Raccolta ordine", "to_process": "Spedizione",
                                         "channel": "Email"}]}, "manca che cosa passa"),
    ({"processes": PROCESSES, "macro_processes": [{"name": "Vendite", "processes": ["Marketing"]}]}, "Marketing"),
    ({"processes": PROCESSES, "macro_processes": [{"name": "Vendite", "inside": "Mai detto"}]}, "Mai detto"),
    ({"macro_processes": [{"name": "A", "inside": "B"}, {"name": "B", "inside": "A"}]}, "non può contenerlo"),
])
def test_a_structure_that_does_not_hold_is_explained_and_writes_nothing(project, fields, said):
    result = _set_up(project, **fields)

    assert result["status"] == "blocked"
    assert said in result["summary"]
    assert _nothing_written(project)


@pytest.mark.parametrize("fields", [
    {"processes": [{"name": "   "}]},
    {"processes": [{"name": "x" * 121}]},
    {"processes": [{"name": "Ordini\x00"}]},
    {"processes": [{"name": "Ordini", "tenant_id": "altro"}]},
    {"processes": [{"name": f"P{n}"} for n in range(61)]},
    {"links": [{**LINKS[0], "wait_minutes": -1}]},
    {"links": [{**LINKS[0], "incomplete_percent": 101}]},
])
def test_input_outside_the_rules_is_refused(project, fields):
    with pytest.raises(ValidationError):
        _set_up(project, **fields)
    assert _nothing_written(project)


def test_two_processes_with_the_same_name_are_not_guessed(project):
    from backend import workspace_database as wd

    for _ in range(2):
        wd.create_process(project_id=project["id"], name="Ordini")
    result = _set_up(project, processes=[{"name": "Ordini", "area": "Vendite"}])

    assert result["status"] == "blocked" and "più processi" in result["summary"]


def test_when_approval_is_needed_nothing_is_written_until_the_yes(project):
    with bind_active_mode("plan"), bind_active_thread(f"thread-{uuid.uuid4().hex[:8]}"):
        proposed = _whole(project)
        assert proposed["status"] == "awaiting_confirmation"
        assert "Raccolta ordine → Controllo credito" in proposed["summary"]
        assert _nothing_written(project)

        confirm_workspace_write.invoke({"operation": "confirm"})
    processes, macros, handoffs, contents = _read(project)
    assert (len(processes), len(macros), len(handoffs), len(contents)) == (3, 1, 3, 2)


def test_a_structure_that_does_not_hold_is_never_proposed(project):
    with bind_active_mode("plan"), bind_active_thread(f"thread-{uuid.uuid4().hex[:8]}"):
        assert _set_up(project, links=LINKS)["status"] == "blocked"
        assert _result(confirm_workspace_write.invoke({"operation": "confirm"}))["status"] == "not_found"


def test_manual_mode_and_a_no_write_nothing(project):
    with bind_active_mode("conversation"):
        assert _whole(project)["status"] == "blocked"
    with bind_active_mode("plan"), bind_active_thread(f"thread-{uuid.uuid4().hex[:8]}"):
        _whole(project)
        confirm_workspace_write.invoke({"operation": "cancel"})
    assert _nothing_written(project)


def test_it_writes_only_in_the_project_of_the_chat_and_of_the_account(project):
    with bind_active_scope(ProjectChatScope(type="project", project_id="un-altro")), pytest.raises(ScopeViolation):
        _whole(project)

    token = set_current_tenant_id(f"intruso-{uuid.uuid4().hex[:8]}")
    try:
        with pytest.raises(ValueError, match="Progetto non trovato"):
            _whole(project)
    finally:
        reset_current_tenant_id(token)
    assert _nothing_written(project)


def test_a_process_of_another_project_is_not_reachable_by_name(project):
    from backend import workspace_database as wd

    other = wd.create_project(client_id=project["client_id"], name="Altro progetto")
    wd.create_process(project_id=other["id"], name="Fatturazione")
    result = _set_up(project, processes=[{"name": "Ordini"}],
                     links=[{"from_process": "Ordini", "to_process": "Fatturazione"}])

    assert result["status"] == "blocked" and "Fatturazione" in result["summary"]


def test_the_brief_shows_the_structure_the_agent_wrote(project):
    from backend.graphs.project.tools import get_project_workspace_brief

    _whole(project)
    payload = _result(get_project_workspace_brief.invoke({"project_id": project["id"]}))["payload"]

    assert [macro["name"] for macro in payload["macro_processes"]] == ["Gestione ordini cliente"]
    assert len(payload["handoffs"]) == 3 and len(payload["handoff_contents"]) == 2
