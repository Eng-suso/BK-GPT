"""Un caso del golden set fatto passare dal prodotto, come lo vive un consulente.

Il golden set misura cio' che il consulente riceve, non un pezzo della catena:

    processo nuovo con un piano vuoto -> interviste salvate come evidenze ->
    «Genera BPMN» (`generate_verified_bpmn_draft`): sintesi per fonte,
    consolidamento, disegno, revisore, riparazione, riverifica ->
    il canvas salvato, riletto dal database

Prima il golden chiamava l'estrattore e il compilatore a mano: misurava un
percorso che nessun consulente percorre, senza il revisore e senza la
riparazione che il prodotto fa davvero. Un miglioramento del revisore non si
vedeva, e un difetto fra estrattore e canvas non si trovava.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProductRun:
    """Cio' che il prodotto ha consegnato su un caso."""

    result: Any  # BpmnDraftResult
    snapshot: Any  # ProcessKnowledgeSnapshot | None
    canvas_xml: str | None
    sources: list[dict]


def run_product(case) -> ProductRun:
    """Esegue «Genera BPMN» sulle fonti del caso in un tenant nuovo, e rilegge il canvas."""
    from backend import workspace_database as wd
    from backend.agents.process_snapshot import build_process_snapshot
    from backend.agents.scope_guard import bind_active_scope
    from backend.process_understanding import ProcessUnderstanding
    from backend.schemas.chat import ProcessChatScope
    from backend.security import reset_current_tenant_id, set_current_tenant_id
    from backend.toolsets.process_memory import manage_process_evidence
    from backend.workspace_services.bpmn_draft import generate_verified_bpmn_draft

    token = set_current_tenant_id(f"t-golden-{uuid.uuid4().hex[:8]}")
    try:
        client = wd.create_client(name=f"Golden {case.case_id}")
        project = wd.create_project(client_id=client["id"], name=f"Golden {uuid.uuid4().hex[:6]}")
        process = wd.create_process(project_id=project["id"], name=case.process_name)
        # Lo stato che ha rotto il caso Esaote: un piano vuoto nato prima delle
        # interviste. Il prodotto deve accorgersi che non le descrive.
        wd.prepare_bpmn_review(
            bpmn_model_id=process["bpmn_model_id"],
            process_description="Generare il BPMN dalle evidenze disponibili.",
            process_understanding=ProcessUnderstanding(title=case.process_name).model_dump(mode="json"),
        )
        sources = case.source_texts()
        scope = ProcessChatScope(type="process", project_id=project["id"], process_id=process["id"])
        with bind_active_scope(scope):
            for source in sources:
                manage_process_evidence.invoke(
                    {
                        "operation": "save_interview",
                        "project_id": project["id"],
                        "process_id": process["id"],
                        "title": source["name"],
                        "raw_content": source["content"],
                        "summary": source["name"],
                        "participants": [],
                        "entities": [],
                    }
                )
            result = generate_verified_bpmn_draft(process["id"])
        snapshot = build_process_snapshot(process["id"])
        # Il canvas come lo apre il consulente: quello salvato, non quello che il
        # comando dice di aver scritto.
        stored = wd.get_bpmn_model(process["bpmn_model_id"])
        return ProductRun(
            result=result,
            snapshot=snapshot,
            canvas_xml=(stored or {}).get("xml"),
            sources=sources,
        )
    finally:
        reset_current_tenant_id(token)
