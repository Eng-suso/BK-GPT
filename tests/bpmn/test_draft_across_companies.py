"""Dalla bozza chiesta dal consulente al disegno: un piano che passa da un'azienda all'altra esce."""

from __future__ import annotations

import pytest

from backend.settings import settings

if not all((settings.workspace_database_url, settings.canonical_database_url)):
    pytest.skip("servono WORKSPACE_DATABASE_URL e le DSN canonical", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.bpmn.graph_mode import plan_is_a_graph  # noqa: E402
from backend.process_understanding import ProcessUnderstanding  # noqa: E402
from backend.workspace_services.bpmn_draft import generate_bpmn_draft  # noqa: E402
from tests.agents.test_process_canvas_handoff_e2e import (  # noqa: E402
    _bind_process_chat,
    _prepare_plan,
    _save_interviews,
    empty_process,  # noqa: F401 - fixture
)

WORK = [
    ("apri_richiesta", "Apri richiesta di acquisto", "ufficio_tecnico"),
    ("verifica_autorizzazione", "Verifica autorizzazione del responsabile", "acquisti"),
    ("crea_ordine", "Crea e invia ordine al fornitore", "acquisti"),
    ("chiama_fornitore", "Chiama direttamente il fornitore e fa consegnare", "ufficio_tecnico"),
]


def _plan_across_two_pools() -> ProcessUnderstanding:
    path = ["inizio", *(step for step, _, _ in WORK), "fine"]
    return ProcessUnderstanding.model_validate({
        "title": "Gestione acquisto materiali indiretti e servizi",
        "actors": [
            {"id": "ufficio_tecnico", "label": "Ufficio Tecnico", "kind": "team"},
            {"id": "acquisti", "label": "Ufficio Acquisti", "kind": "team"},
        ],
        "steps": [{"id": step, "label": label, "actor_ids": [actor]} for step, label, actor in WORK],
        "events": [
            {"id": "inizio", "label": "Materiale mancante", "type": "start"},
            {"id": "fine", "label": "Materiale consegnato", "type": "end"},
        ],
        "flow_edges": [
            {"id": f"e{index}", "source_id": source, "target_id": target, "label": ""}
            for index, (source, target) in enumerate(zip(path, path[1:], strict=False))
        ],
        "bpmn_topology": {"pools": [
            {"id": "stabilimento", "label": "Stabilimento", "actor_ids": ["ufficio_tecnico"], "rendering_intent": "expanded"},
            {"id": "centrale", "label": "Centrale acquisti", "actor_ids": ["acquisti"], "rendering_intent": "expanded"},
        ]},
    })


def test_a_plan_that_passes_from_company_to_company_is_drafted(empty_process, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "openai_api_key", None)
    plan = _plan_across_two_pools()
    assert plan_is_a_graph(plan)
    _save_interviews(empty_process)
    _prepare_plan(empty_process, plan)

    with _bind_process_chat(empty_process["project_id"], empty_process["process_id"]):
        result = generate_bpmn_draft(empty_process["process_id"])

    assert result.status == "drafted", (result.reason, result.issues)
    saved = wd.get_bpmn_model(empty_process["bpmn_model_id"])["xml"]
    assert all(f'name="{label}"' in saved for _, label, _ in WORK)
    assert 'name="Stabilimento"' in saved and 'name="Centrale acquisti"' in saved
