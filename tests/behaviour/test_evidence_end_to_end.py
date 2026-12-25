"""Dalle interviste salvate alle prove, passando dal piano nel database e dal disegno."""

from __future__ import annotations

import pytest

from backend.settings import settings

if not all((settings.workspace_database_url, settings.canonical_database_url)):
    pytest.skip("servono WORKSPACE_DATABASE_URL e le DSN canonical", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.agents.process_snapshot import build_process_snapshot  # noqa: E402
from backend.behaviour.described import described  # noqa: E402
from backend.bpmn.omg_conformance import omg_xsd_issues  # noqa: E402
from backend.graphs.process.nodes import load_evidence_ledger  # noqa: E402
from backend.process_understanding import ProcessUnderstanding  # noqa: E402
from backend.workspace_services.bpmn_draft import generate_bpmn_draft  # noqa: E402
from tests.agents.test_process_canvas_handoff_e2e import (  # noqa: E402
    _bind_process_chat,
    _prepare_plan,
    _save_interviews,
    empty_process,  # noqa: F401 - fixture
)

#: Il testo di una fonte arriva fino al file del disegno: non deve poterlo aprire.
HOSTILE = '"]]></x><script>alert(1)</script> & <!--'
TOLD = "verifico che ci sia l'autorizzazione del responsabile, poi creo l'ordine e lo invio al fornitore"


def _plan() -> ProcessUnderstanding:
    return ProcessUnderstanding.model_validate({
        "title": "Acquisti",
        "actors": [{"id": "acquisti", "label": "Ufficio Acquisti", "kind": "team"}],
        "events": [{"id": "inizio", "label": "Materiale mancante", "type": "start"}, {"id": "fine", "label": "Ordine inviato", "type": "end"}],
        "steps": [
            {"id": "verifica", "label": "Verificare l'autorizzazione", "actor_ids": ["acquisti"],
             "source_evidence": ["verifico che ci sia l'autorizzazione del responsabile"]},
            {"id": "ordina", "label": "Creare e inviare l'ordine", "actor_ids": ["acquisti"], "presence": "mandatory",
             "source_evidence": ["creo l'ordine e lo invio al fornitore"]},
        ],
        "flow_edges": [
            {"id": "a", "source_id": "inizio", "target_id": "verifica", "label": ""},
            {"id": "b", "source_id": "verifica", "target_id": "ordina", "label": "poi", "source_evidence": [TOLD]},
            {"id": "c", "source_id": "ordina", "target_id": "fine", "label": ""},
        ],
        "main_success_path": ["inizio", "verifica", "ordina", "fine"],
        "relations": [
            {"id": "r", "source_id": "verifica", "target_id": "ordina", "kind": "response", "condition": HOSTILE,
             "frequency": {"basis": "declared", "wording": "sempre"}, "source_evidence": [TOLD]},
        ],
    })


def test_what_was_said_survives_the_database_and_the_drawing(empty_process, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "openai_api_key", None)
    _save_interviews(empty_process)
    _prepare_plan(empty_process, _plan())

    snapshot = build_process_snapshot(empty_process["process_id"])
    assert snapshot is not None and snapshot.provenance is not None
    sources = load_evidence_ledger(empty_process["project_id"], empty_process["process_id"])["sources"]
    found = described(ProcessUnderstanding.model_validate(snapshot.process_understanding), sources, snapshot.provenance)
    between = {one.kind: one for one in found.relations if (one.source, one.target) == ("verifica", "ordina")}
    assert {kind: one.standing for kind, one in between.items()} == {"response": "declared", "precedes": "declared"}
    assert (between["response"].condition, between["response"].frequency.wording) == (HOSTILE, "sempre")
    assert {one.ref: one.presence for one in found.activities} == {"verifica": None, "ordina": "mandatory"}
    assert found.traces[0].complete

    with _bind_process_chat(empty_process["project_id"], empty_process["process_id"]):
        assert generate_bpmn_draft(empty_process["process_id"]).status == "drafted"
    xml = wd.get_bpmn_model(empty_process["bpmn_model_id"])["xml"]
    assert omg_xsd_issues(xml) == []
    assert "<script>" not in xml
