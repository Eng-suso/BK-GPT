from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response

from backend.api.route_limits import limited
from backend.rate_limits import AI_ACTION, AI_ACTION_SLOTS, SIMULATION
from backend.schemas.simulation import (
    SimulationParametersResponse,
    CreateSensitivityRequest,
    CreateSimulationRunRequest,
    ScenarioProvenanceRequest,
    ScenarioProvenanceResponse,
    ScenarioTemplateRequest,
    ScenarioTemplateResponse,
    SimulationClaimsRequest,
    SimulationClaimsResponse,
    SimulationReplayResponse,
    SimulationRunResponse,
)
from backend.schemas.simulation_model import (
    ProsimosImportNote,
    ProsimosImportRequest,
    ProsimosImportResponse,
    CreateSimulationModelRunRequest,
    SimulationModelRequest,
    SimulationModelResponse,
    SimulationRunModelResponse,
)
from backend.schemas.workspace import BpmnModelResponse
from backend.llm.budget import require_usage_available
from backend.security import require_principal
from backend.simulation.advisor import ExperimentReport, suggest_experiments
from backend.simulation.ir.from_prosimos import ProsimosImportError, import_prosimos
from backend.simulation.service import (
    compatibility_report_for_model,
    claim_proposals_for_model,
    parameter_proposals_for_model,
    SimulationCapacityError,
    SimulationLogUnavailable,
    drain_simulation_queue,
    export_simulation_event_log,
    prepare_simulation_model_run,
    prepare_sensitivity_runs,
    prepare_simulation_runs,
    scenario_provenance_for_model,
    scenario_template_for_model,
    simulation_model_for_bpmn,
)
from backend.simulation.storage import (
    get_simulation_replay,
    get_simulation_run,
    get_simulation_run_model,
    list_simulation_runs,
)
from backend.workspace_database import get_bpmn_model
from backend.schemas.simulation import (
    BpmnCompatibilityRequest,
    BpmnCompatibilityResponse,
)
from backend.simulation.narrative import (
    NarrativeRejected,
    NarrativeUnavailable,
    SimulationNarrativeRequest,
    SimulationNarrativeResponse,
    write,
)
from backend.workers.simulation_worker import wake_simulation_worker
from backend.simulation.whatif import (
    SimulationWhatIfRequest,
    SimulationWhatIfResponse,
    WhatIfFailed,
    WhatIfUnavailable,
    translate,
)


router = APIRouter(
    prefix="/v1/workspace",
    tags=["simulation"],
    dependencies=[Depends(require_principal)],
)


@router.post("/bpmn-models/{bpmn_model_id}/simulation-runs", dependencies=[Depends(limited(SIMULATION))])
async def create_workspace_simulation_run(
    bpmn_model_id: str,
    request: CreateSimulationRunRequest,
    background_tasks: BackgroundTasks,
) -> SimulationRunResponse:
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    try:
        # Una ripetizione o un gruppo (SIM-04): la risposta e' la prima, il gruppo sta nella richiesta.
        run, _, _ = prepare_simulation_runs(
            bpmn_model=BpmnModelResponse(**model),
            request=request,
        )[0]
    except SimulationCapacityError as exc:
        # 429 e non 400: la richiesta e' giusta, e' il momento a essere
        # sbagliato (coda piena). La stessa, fra qualche minuto, funziona.
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Il run e' in coda (o ce n'era gia' uno identico in volo): chi ha posto lo
    # prende. Il drenaggio e' esclusivo, quindi lanciarlo anche a vuoto e' sicuro.
    background_tasks.add_task(drain_simulation_queue)
    # B6: il giro della coda riempie subito gli altri posti liberi del motore.
    wake_simulation_worker()

    return SimulationRunResponse(**run)


@router.post("/bpmn-models/{bpmn_model_id}/simulation-model-runs", dependencies=[Depends(limited(SIMULATION))])
async def create_workspace_simulation_model_run(
    bpmn_model_id: str,
    request: CreateSimulationModelRunRequest,
    background_tasks: BackgroundTasks,
) -> SimulationRunResponse:
    """Run descritto dall'IR (SIM-37): modello intero, patch sulla baseline, o baseline."""
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    try:
        run, _, _ = prepare_simulation_model_run(
            bpmn_model=BpmnModelResponse(**model),
            request=request,
        )
    except SimulationCapacityError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        # Comprende la ValidationError di una patch che rompe un riferimento.
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Il run e' in coda (o ce n'era gia' uno identico in volo): chi ha posto lo
    # prende. Il drenaggio e' esclusivo, quindi lanciarlo anche a vuoto e' sicuro.
    background_tasks.add_task(drain_simulation_queue)
    # B6: il giro della coda riempie subito gli altri posti liberi del motore.
    wake_simulation_worker()

    return SimulationRunResponse(**run)


@router.post("/bpmn-models/{bpmn_model_id}/simulation-sensitivity", dependencies=[Depends(limited(SIMULATION))])
async def create_workspace_simulation_sensitivity(
    bpmn_model_id: str,
    request: CreateSensitivityRequest,
    background_tasks: BackgroundTasks,
) -> list[SimulationRunResponse]:
    """SIM-25: il run centrale e due varianti per ipotesi incerta, in coda come un gruppo."""
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    try:
        planned = prepare_sensitivity_runs(
            bpmn_model=BpmnModelResponse(**model), request=request
        )
    except SimulationCapacityError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    background_tasks.add_task(drain_simulation_queue)
    # B6: il giro della coda riempie subito gli altri posti liberi del motore.
    wake_simulation_worker()
    return [SimulationRunResponse(**run) for run, _, _ in planned]


@router.post("/bpmn-models/{bpmn_model_id}/simulation-claims", dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS))])
def get_workspace_simulation_claims(
    bpmn_model_id: str,
    request: SimulationClaimsRequest,
) -> SimulationClaimsResponse:
    """Le affermazioni dei file del cliente proposte come fonte di ogni attivita' (SIM-07)."""
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")
    try:
        return claim_proposals_for_model(
            bpmn_model=BpmnModelResponse(**model),
            current_bpmn_xml=request.current_bpmn_xml,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/bpmn-models/{bpmn_model_id}/simulation-parameters", dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS))])
def get_workspace_simulation_parameters(
    bpmn_model_id: str,
    request: SimulationClaimsRequest,
) -> SimulationParametersResponse:
    """I valori della simulazione letti in interviste e documenti, ognuno con la sua citazione."""
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")
    try:
        return parameter_proposals_for_model(
            bpmn_model=BpmnModelResponse(**model),
            current_bpmn_xml=request.current_bpmn_xml,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/bpmn-models/{bpmn_model_id}/simulation-what-if", dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS)), Depends(require_usage_available)])
def translate_workspace_simulation_what_if(
    bpmn_model_id: str,
    request: SimulationWhatIfRequest,
) -> SimulationWhatIfResponse:
    """Una frase del consulente come modifiche dello scenario (SIM-23): solo l'anteprima, nessun run."""
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")
    try:
        return translate(BpmnModelResponse(**model).process_id, request)
    except WhatIfUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except WhatIfFailed as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/bpmn-models/{bpmn_model_id}/simulation-narrative", dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS)), Depends(require_usage_available)])
def write_workspace_simulation_narrative(
    bpmn_model_id: str,
    request: SimulationNarrativeRequest,
) -> SimulationNarrativeResponse:
    """La lettura calcolata di un'alternativa, redatta per il cliente (SIM-24b): i numeri vengono dai run."""
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")
    try:
        return write(BpmnModelResponse(**model).process_id, request)
    except NarrativeUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except NarrativeRejected as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/bpmn-models/{bpmn_model_id}/simulation-model")
def get_workspace_simulation_model(
    bpmn_model_id: str,
    request: SimulationModelRequest,
) -> SimulationModelResponse:
    """La baseline IR del processo: il punto di partenza che la UI mostra e una patch modifica."""
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    try:
        baseline = simulation_model_for_bpmn(
            bpmn_model=BpmnModelResponse(**model),
            current_bpmn_xml=request.current_bpmn_xml,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SimulationModelResponse(bpmn_model_id=bpmn_model_id, model=baseline)


@router.post("/bpmn-models/{bpmn_model_id}/prosimos-import")
def import_workspace_prosimos_scenario(
    bpmn_model_id: str,
    request: ProsimosImportRequest,
) -> ProsimosImportResponse:
    """B1b: lo scenario Prosimos o SIMOD nell'IR, con le note per il consulente.

    Non salva nulla: il modello torna alla UI, che lo mostra e lo fa simulare con
    ``simulation-model-runs``. Uno scenario che non si importa senza perdere
    qualcosa e' un 400 con il motivo.
    """
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")
    bpmn_xml = (
        request.current_bpmn_xml or BpmnModelResponse(**model).xml or ""
    ).strip()
    if not bpmn_xml:
        raise HTTPException(
            status_code=400, detail="Il processo non ha ancora un BPMN da simulare."
        )
    try:
        result = import_prosimos(request.scenario, bpmn_xml)
    except ProsimosImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ProsimosImportResponse(
        bpmn_model_id=bpmn_model_id,
        model=result.model,
        notes=[ProsimosImportNote(**asdict(note)) for note in result.notes],
        simod=result.simod,
    )


@router.post("/bpmn-models/{bpmn_model_id}/simulation-template")
def get_workspace_scenario_template(
    bpmn_model_id: str,
    request: ScenarioTemplateRequest,
) -> ScenarioTemplateResponse:
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    try:
        return scenario_template_for_model(
            bpmn_model=BpmnModelResponse(**model),
            current_bpmn_xml=request.current_bpmn_xml,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/bpmn-models/{bpmn_model_id}/simulation-provenance")
def get_workspace_scenario_provenance(
    bpmn_model_id: str,
    request: ScenarioProvenanceRequest,
) -> ScenarioProvenanceResponse:
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    try:
        return scenario_provenance_for_model(
            bpmn_model=BpmnModelResponse(**model),
            current_bpmn_xml=request.current_bpmn_xml,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/bpmn-models/{bpmn_model_id}/simulation-runs")
def get_workspace_simulation_runs(bpmn_model_id: str) -> list[SimulationRunResponse]:
    if get_bpmn_model(bpmn_model_id) is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    return [SimulationRunResponse(**run) for run in list_simulation_runs(bpmn_model_id)]


@router.get("/simulation-runs/{run_id}")
def get_workspace_simulation_run(run_id: int) -> SimulationRunResponse:
    run = get_simulation_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Simulazione non trovata.")

    return SimulationRunResponse(**run)


@router.get("/simulation-runs/{run_id}/experiments")
def get_workspace_simulation_experiments(run_id: int) -> ExperimentReport:
    run = get_simulation_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Simulazione non trovata.")
    return suggest_experiments(
        run.get("summary"), run.get("scenario"), run.get("request")
    )


@router.get("/simulation-runs/{run_id}/model")
def get_workspace_simulation_run_model(run_id: int) -> SimulationRunModelResponse:
    found, model = get_simulation_run_model(run_id)
    if not found:
        raise HTTPException(status_code=404, detail="Simulazione non trovata.")
    return SimulationRunModelResponse(run_id=run_id, model=model)


@router.get("/simulation-runs/{run_id}/replay")
def get_workspace_simulation_replay(run_id: int) -> SimulationReplayResponse:
    artifact = get_simulation_replay(run_id)
    if artifact is None:
        raise HTTPException(
            status_code=404,
            detail="Nessun replay per questa simulazione.",
        )
    return SimulationReplayResponse(
        run_id=run_id,
        schema_version=artifact["schema_version"],
        replay=artifact["replay"],
    )


@router.get("/simulation-runs/{run_id}/event-log")
def export_workspace_simulation_event_log(
    run_id: int,
    format: Literal["csv", "xes"] = Query(default="csv"),
) -> Response:
    try:
        export = export_simulation_event_log(run_id, format)
    except SimulationLogUnavailable as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        # Un CSV del motore che non si legge: il run c'e', il suo log no.
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    headers = {
        "Content-Disposition": f'attachment; filename="{export.filename}"',
        "X-Content-SHA256": export.file.sha256,
    }
    if export.scenario:
        headers["X-Simulation-Scenario-Id"] = str(export.scenario["id"])
        headers["X-Simulation-Scenario-Revision"] = str(export.scenario["revision"])
        headers["X-Simulation-Baseline-Revision"] = str(
            export.scenario["baseline_revision"]
        )
    if export.seed is not None:
        headers["X-Simulation-Seed"] = str(export.seed)
    if export.engine_version:
        headers["X-Simulation-Engine-Version"] = str(export.engine_version)
    return Response(
        content=export.file.content, media_type=export.file.media_type, headers=headers
    )


@router.post("/bpmn-models/{bpmn_model_id}/simulation-compatibility")
def get_workspace_simulation_compatibility(
    bpmn_model_id: str,
    request: BpmnCompatibilityRequest,
) -> BpmnCompatibilityResponse:
    """Che cosa il motore simula davvero di ogni elemento del BPMN (SIM-05)."""
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    try:
        return compatibility_report_for_model(
            bpmn_model=BpmnModelResponse(**model),
            current_bpmn_xml=request.current_bpmn_xml,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
