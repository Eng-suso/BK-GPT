"""Il workspace minimo su cui gira l'e2e full-stack.

Le spec di `e2e/` sostituiscono il backend con `page.route`: verificano che
l'interfaccia sappia disegnare una risposta, non che il prodotto la produca. Per
attraversarlo davvero serve un workspace vero, e serve che sia sempre lo stesso,
altrimenti un test che passa non dice se ha funzionato il prodotto o la fortuna.

Questo script scrive quel workspace e stampa i suoi id, cosi' le spec possono
aprire un indirizzo profondo senza indovinarlo.

Uso:

    uv run python -m scripts.seed_e2e                  # scrive e stampa il manifesto
    uv run python -m scripts.seed_e2e --out seed.json  # e lo salva

E' idempotente: `create_client` unisce per nome, e progetti e processi vengono
riusati quando esistono gia' con lo stesso nome nello stesso posto. Rilanciarlo
non moltiplica le righe.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook
from sqlalchemy import select

from backend.local_store import across_tenants, ensure_schema
from backend.security import set_current_tenant_id
from backend.workspace_database import (
    complete_source_acquisition,
    complete_source_claims,
    complete_source_reconcile,
    complete_source_tidy,
    create_client,
    create_ingested_source,
    create_process,
    create_project,
    get_bpmn_review,
    list_project_processes,
    list_project_sources,
    list_projects,
    list_source_claims,
    new_id,
    prepare_bpmn_review,
    request_source_tidy,
)
from backend.workspace_services.evidence.claims import AnchoredClaim, ClaimsResult
from backend.workspace_services.evidence.reconcile import ClaimRelation, ReconcileResult
from backend.workspace_services.evidence.tidy import TidyColumn, TidyResult, TidyRow
from backend.workspace_services.source_ingestion import parse_source_file, store_original
from backend.workspace_storage import (
    WorkspaceClient,
    WorkspaceProcess,
    WorkspaceProject,
    workspace_connection,
)

#: Lo spazio di lavoro che il frontend manda quando nessuno configura niente
#: (`frontend/src/lib/security.ts`). Il seed deve stare li', altrimenti l'e2e
#: apre un workspace vuoto e non lo capisce.
TENANT_ID = "local"

CLIENT_NAME = "Esaote S.p.A."
PROJECT_NAME = "Riorganizzazione ciclo passivo"
PROCESS_NAME = "Ciclo passivo"
#: Un processo il cui piano, approvato, darebbe un disegno in deadlock: una
#: scelta esclusiva che finisce in un gateway parallelo. Serve a provare che il
#: gate L3 al salvataggio arriva al consulente come frase leggibile.
#: Un progetto con i file gia' letti dal modello: qui il modello non c'e'.
ONBOARDING_PROJECT_NAME = "Ordini e produzione"
DEADLOCK_PROCESS_NAME = "Approvazione fatture"


def _existing_project(client_id: str, name: str) -> dict | None:
    for project in list_projects():
        if project["name"] == name and project.get("client_id") == client_id:
            return project
    return None


def _existing_process(project_id: str, name: str) -> dict | None:
    for process in list_project_processes(project_id):
        if process["name"] == name:
            return process
    return None


def _fixed_id(readable: str) -> str:
    """L'id senza coda casuale: le spec aprono indirizzi scritti a mano.

    Se e' gia' preso (un database usato, un record archiviato) si torna alla coda.
    """
    with workspace_connection() as session, across_tenants(session):
        for model in (WorkspaceClient, WorkspaceProject, WorkspaceProcess):
            if session.scalar(select(model.id).where(model.id == readable)) is not None:
                return new_id(readable)
    return readable


@patch("backend.workspace_database.registry.new_id", _fixed_id)
def seed() -> dict[str, str]:
    """Scrive il workspace di prova e restituisce i suoi id.

    Returns:
        dict[str, str]: `client_id`, `project_id`, `process_id`, `bpmn_model_id`
            e i nomi, che le spec usano per cercare le righe a schermo.
    """
    # Il database di un job CI nasce vuoto e il seed gira prima che l'app parta:
    # portare lo schema a head qui e' cio' che rende lo script bastante a se'
    # stesso, invece di dipendere dall'ordine dei passi del workflow.
    ensure_schema()
    set_current_tenant_id(TENANT_ID)

    client = create_client(
        name=CLIENT_NAME,
        sector="Medicale",
        status="Attivo",
        owner="Studio DeliR",
        contact="operations@esaote.example",
    )

    project = _existing_project(client["id"], PROJECT_NAME) or create_project(
        client_id=client["id"],
        name=PROJECT_NAME,
        objective="Ricostruire l'AS-IS del ciclo passivo e simularlo.",
        phase="Discovery",
        status="In corso",
    )

    process = _existing_process(project["id"], PROCESS_NAME) or create_process(
        project_id=project["id"],
        name=PROCESS_NAME,
        stage="AS-IS",
        owner="Amministrazione",
    )

    deadlock_process = _existing_process(project["id"], DEADLOCK_PROCESS_NAME) or create_process(
        project_id=project["id"],
        name=DEADLOCK_PROCESS_NAME,
        stage="AS-IS",
        owner="Amministrazione",
    )
    _seed_deadlocking_review(deadlock_process["bpmn_model_id"])

    onboarding = _existing_project(client["id"], ONBOARDING_PROJECT_NAME) or create_project(
        client_id=client["id"], name=ONBOARDING_PROJECT_NAME, objective="Capire dove si perdono ore.", phase="Discovery", status="In corso",
    )
    if not list_project_sources(onboarding["id"]):
        _seed_diary(onboarding["id"])
        _seed_divergence(onboarding["id"])

    return {
        "tenant_id": TENANT_ID,
        "client_id": client["id"],
        "client_name": CLIENT_NAME,
        "project_id": project["id"],
        "project_name": PROJECT_NAME,
        "process_id": process["id"],
        "process_name": PROCESS_NAME,
        "bpmn_model_id": process["bpmn_model_id"],
        "deadlock_process_id": deadlock_process["id"],
        "deadlock_process_name": DEADLOCK_PROCESS_NAME,
        "deadlock_bpmn_model_id": deadlock_process["bpmn_model_id"],
    }


def _read_file(project_id: str, name: str, payload: bytes) -> str:
    """Un file caricato e letto, senza passare dalla coda."""
    parsed = parse_source_file(name, payload, None)
    source, _ = create_ingested_source(
        project_id=project_id, name=name, roles=["process_evidence"], retention="persistent",
        scopes=[{"type": "project", "id": project_id}], content_hash=parsed.content_hash, byte_size=len(payload),
        mime_type=parsed.mime_type, storage_key=store_original(parsed, payload),
    )
    complete_source_acquisition(source["id"], parsed)
    return source["id"]


def _seed_diary(project_id: str) -> None:
    """Un foglio usato come diario, gia' riordinato: due righe, un numero da verificare."""
    book = Workbook()
    sheet = book.active
    sheet.title = "settembre 2026"
    for row in (["Diario produzione"], ["lun 7", "Rossi: ordine 4501, manca il disegno, perse 2 ore"], ["mer 9", "ordine 4503 tornato indietro"]):
        sheet.append(row)
    payload = io.BytesIO()
    book.save(payload)
    diary = _read_file(project_id, "diario-officina.xlsx", payload.getvalue())
    complete_source_claims(diary, ClaimsResult([], "seed", 0, 0), content_hash="seed")
    complete_source_reconcile(diary, ReconcileResult([], "seed", 0, 0))
    request_source_tidy(diary, [])
    where = "'settembre 2026'!{}".format
    complete_source_tidy(diary, TidyResult(
        columns=[TidyColumn("c1", "Data", "date"), TidyColumn("c2", "Problema", "text"), TidyColumn("c3", "Ore perse", "number")],
        rows=[
            TidyRow({"c1": "2026-09-07", "c2": "manca il disegno", "c3": "3"},
                    {"c1": [where("A2")], "c2": [where("B2")], "c3": [where("B2")]}, {"c3": "number_missing"}),
            TidyRow({"c1": "2026-09-09", "c2": "tornato indietro"}, {"c1": [where("A3")], "c2": [where("B3")]}, {}),
        ],
        unplaced=[where("A1")], left_out=0, prompt_version="seed",
    ))


def _seed_divergence(project_id: str) -> None:
    """Due file che dicono cose diverse sullo stesso fatto, gia' confrontati."""
    said = {"procedura-ordini.md": "Gli ordini si confermano entro 2 giorni.", "intervista-vendite.md": "La conferma arriva dopo una settimana."}
    ids = [_read_file(project_id, name, text.encode()) for name, text in said.items()]
    for source_id, text in zip(ids, said.values(), strict=True):
        complete_source_claims(source_id, ClaimsResult([AnchoredClaim(text, 0, "riga 1", text, True)], "seed", 0, 0), content_hash="seed")
    ours, theirs = (list_source_claims(source_id)[0]["id"] for source_id in ids)
    complete_source_reconcile(ids[0], ReconcileResult([ClaimRelation(
        claim_id=ours, other_claim_id=theirs, kind="divergence", declared_type="incompatible", divergence_type="incompatible", reasons=(),
        explanation="Due giorni secondo la procedura, una settimana secondo le vendite.",
    )], "seed", 0, 0))
    complete_source_reconcile(ids[1], ReconcileResult([], "seed", 0, 0))


def _seed_deadlocking_review(bpmn_model_id: str) -> None:
    """Un piano pendente che supera la prontezza ma non il gate L3.

    Il piano passa da `prepare_bpmn_review` come ogni piano vero; poi il seed
    ne riscrive il flusso e il giudizio di qualita'. Nessun estrattore gira in
    e2e (`DELIR_FAKE_LLM`), e un piano estratto non conterrebbe questo errore:
    qui serve proprio un flusso che l'analisi del piano (`soundness.py`) lascia
    passare e quella a token del disegno rifiuta. Rilanciare il seed lo riporta
    pendente e identico.
    """
    from backend.bpmn import BPMNSemanticModel
    from backend.process_understanding import ProcessActor, ProcessStep, ProcessUnderstanding
    from backend.workspace_storage import WorkspaceBpmnReview, workspace_connection

    if get_bpmn_review(bpmn_model_id) is None:
        understanding = ProcessUnderstanding(
            title=DEADLOCK_PROCESS_NAME,
            actors=[ProcessActor(id="Amministrazione", label="Amministrazione", kind="team")],
            steps=[ProcessStep(id="Task_Registra", label="Registra fattura", actor_ids=["Amministrazione"])],
            sequence=["Task_Registra"],
        )
        prepare_bpmn_review(
            bpmn_model_id=bpmn_model_id,
            process_description="L'amministrazione riceve la fattura, la verifica e la registra.",
            process_understanding=understanding.model_dump(mode="json"),
        )
    flow = BPMNSemanticModel(
        id="Process_approvazione_fatture",
        name=DEADLOCK_PROCESS_NAME,
        flowNodes=[
            {"id": "Start", "type": "startEvent", "name": "Fattura ricevuta"},
            {"id": "Soglia", "type": "exclusiveGateway", "name": "Importo sopra soglia?"},
            {"id": "Direttore", "type": "userTask", "name": "Approvazione del direttore"},
            {"id": "Diretta", "type": "userTask", "name": "Registrazione diretta"},
            {"id": "Sync", "type": "parallelGateway", "name": "Entrambe le verifiche concluse"},
            {"id": "End", "type": "endEvent", "name": "Fattura registrata"},
        ],
        sequenceFlows=[
            {"id": f"Flow_{index}", "sourceRef": source, "targetRef": target}
            for index, (source, target) in enumerate([
                ("Start", "Soglia"), ("Soglia", "Direttore"), ("Soglia", "Diretta"),
                ("Direttore", "Sync"), ("Diretta", "Sync"), ("Sync", "End"),
            ])
        ],
    ).model_dump(mode="json")
    with workspace_connection() as session:
        review = session.get(WorkspaceBpmnReview, bpmn_model_id)
        stored = json.loads(review.bpmn_semantic_model_json)
        stored.update(flowNodes=flow["flowNodes"], sequenceFlows=flow["sequenceFlows"], lanes=[])
        stored["sourceProcessUnderstanding"]["quality_report"] = {
            "schema_version": "process_understanding_quality.v1",
            "overall_score": 9,
            "dimension_scores": [],
            "blocking_issues": [],
            "warnings": [],
            "improvement_actions": [],
            "approval_recommendation": "ready_to_generate",
        }
        review.bpmn_semantic_model_json = json.dumps(stored, ensure_ascii=False)
        review.status = "pending"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Dove salvare il manifesto. Senza, viene solo stampato.",
    )
    args = parser.parse_args()

    manifest = seed()
    payload = json.dumps(manifest, ensure_ascii=False, indent=2)

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")

    print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
