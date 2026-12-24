from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import secrets
import socket
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy.exc import SQLAlchemyError

from backend.eventlog.export import Exported, to_csv, to_xes
from backend.eventlog.synthetic import from_log_events, from_prosimos_csv
from backend.private_logs import Plain
from backend.schemas.workspace import BpmnModelResponse
from backend.schemas.simulation import SEED_MAX, CreateSensitivityRequest, CreateSimulationRunRequest, SensitivityMark
from backend.schemas.simulation_model import CreateSimulationModelRunRequest
from backend.security import set_current_tenant_id
from backend.schemas.simulation import (
    ParameterAlternativeResponse,
    ParameterProposalResponse,
    SimulationParametersResponse,
    ActivityClaimsResponse,
    BpmnCompatibilityResponse,
    ClaimProposalResponse,
    ScenarioProvenanceResponse,
    ScenarioTemplateResponse,
    SimulationClaimsResponse,
)
from backend.simulation.provenance import build_scenario_provenance
from backend.simulation.engine import EngineError, EngineRunRequest, EngineRunResult, get_engine
from backend.simulation.models import ProsimosScenario
from backend.simulation.queue import ClaimedRun, SimulationQueueFull, beat, claim_next_run
from backend.simulation.result_parser import with_output_files
from backend.simulation.costs import add_fixed_costs
from backend.simulation.draft_request import expected_request_body
from backend.simulation.scenarios import bpmn_fingerprint, get_scenario_workspace, scenario_revisions, scenario_run_name
from backend.simulation.sensitivity import perturb
from backend.simulation.sla import sla_outcome
from backend.simulation.horizon import horizon_cases, horizon_end, horizon_start, within_horizon
from backend.simulation.ir.model import SimulationModel
from backend.simulation.ir.patch import apply_patch
from backend.simulation.scenario_builder import (
    baseline_for_bpmn,
    build_prosimos_scenario,
    build_prosimos_scenario_from_model,
    describe_scenario_template,
)
from backend.settings import settings
from backend.simulation.storage import (
    complete_simulation_run,
    create_simulation_run,
    create_simulation_run_group,
    fail_simulation_run,
    find_active_run_by_key,
    get_simulation_log_csv,
    get_simulation_run,
)


type RunRequest = CreateSimulationRunRequest | CreateSimulationModelRunRequest
# Le due direzioni di uno studio di sensibilita', con il segno che le nomina.
_DIRECTIONS: tuple[tuple[Literal["low", "high"], str], ...] = (("low", "-"), ("high", "+"))

logger = logging.getLogger(__name__)


async def run_prosimos_simulation(request: EngineRunRequest) -> EngineRunResult:
    """Esegue un run sul motore, tramite la Simulation Engine Interface (ENG-01).

    Il nome e' quello storico: e' il punto in cui i test sostituiscono il motore.
    """
    return await get_engine().run(request)


class SimulationCapacityError(RuntimeError):
    """La coda delle simulazioni e' piena adesso, non e' un errore della richiesta.

    Serve un tipo suo perche' la rotta deve rispondere 429 e non 400: la stessa
    richiesta, fra qualche minuto, funziona.
    """


def _derive_idempotency_key(
    *,
    bpmn_model_id: str,
    bpmn_xml: str,
    scenario: ProsimosScenario,
    request: CreateSimulationRunRequest,
) -> str:
    material = json.dumps(
        {
            "bpmn_model_id": bpmn_model_id,
            "bpmn_xml": bpmn_xml,
            "scenario": scenario.payload,
            "total_cases": request.total_cases,
            "start_date": request.start_date,
            "arrival_interval_seconds": request.arrival_interval_seconds,
            "default_task_duration_seconds": request.default_task_duration_seconds,
            "default_cost_per_hour": request.default_cost_per_hour,
            "resource_amount": request.resource_amount,
            "resource_name": request.resource_name,
            # Stesso scenario, seed diverso: un altro campione, un altro run.
            "seed": request.seed,
            # Un obiettivo di servizio diverso cambia cio' che il run misura.
            "sla": request.sla.model_dump() if request.sla else None,
            "case_fixed_cost": request.case_fixed_cost,
            "warmup_cases": request.warmup_cases,
            "horizon_days": request.horizon_days,
            "fixed_costs": {t.element_id: t.fixed_cost for t in request.tasks or [] if t.fixed_cost},
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def scenario_template_for_model(
    *,
    bpmn_model: BpmnModelResponse,
    current_bpmn_xml: str | None,
) -> ScenarioTemplateResponse:
    """Tasks + branching gateways the frontend can build a per-element form from.

    The BPMN is normalised first so the element ids match those the run will
    actually simulate."""
    bpmn_xml = (current_bpmn_xml or bpmn_model.xml or "").strip()
    if not bpmn_xml:
        raise ValueError("Salva o genera un BPMN prima di configurare la simulazione.")
    return describe_scenario_template(get_engine().prepare_bpmn(bpmn_xml), source_bpmn_xml=bpmn_xml)


def compatibility_report_for_model(
    *, bpmn_model: BpmnModelResponse, current_bpmn_xml: str | None
) -> BpmnCompatibilityResponse:
    """Che cosa diventa ogni elemento del BPMN che il run userebbe: quello in modifica, o il salvato."""
    bpmn_xml = (current_bpmn_xml or bpmn_model.xml or "").strip()
    if not bpmn_xml:
        raise ValueError("Salva o genera un BPMN prima di configurare la simulazione.")
    return get_engine().compatibility_report(bpmn_xml)


def claim_proposals_for_model(
    *,
    bpmn_model: BpmnModelResponse,
    current_bpmn_xml: str | None,
) -> SimulationClaimsResponse:
    """Per ogni attivita', le affermazioni dei file del progetto (e del cliente) che la nominano.

    Le attivita' che il confronto sui nomi lascia senza proposte passano dal
    ripiego con l'LLM (C3), se c'e' una chiave: anche quelle sono solo proposte.
    """
    from backend.simulation.claim_matching import Activity, match_with_llm, proposals_from_llm
    from backend.simulation.claims import propose

    template = scenario_template_for_model(bpmn_model=bpmn_model, current_bpmn_xml=current_bpmn_xml)
    names, claims = _process_claims(bpmn_model.process_id)
    lexical = {task.element_id: propose(task.name, claims, names) for task in template.tasks}
    unmatched = [Activity(task.element_id, task.name) for task in template.tasks if not lexical[task.element_id]]
    from_llm = match_with_llm(bpmn_model.process_id, unmatched, claims)
    return SimulationClaimsResponse(
        sources=len(names),
        activities=[
            ActivityClaimsResponse(
                element_id=task.element_id,
                name=task.name,
                proposals=[ClaimProposalResponse.model_validate(p, from_attributes=True)
                           for p in lexical[task.element_id] or proposals_from_llm(from_llm.get(task.element_id, []), claims, names)],
            )
            for task in template.tasks
        ],
    )


def parameter_proposals_for_model(*, bpmn_model: BpmnModelResponse, current_bpmn_xml: str | None) -> SimulationParametersResponse:
    """I valori per la simulazione che interviste e documenti del progetto contengono gia'."""
    from backend.simulation.parameter_proposals import propose_parameters

    template = scenario_template_for_model(bpmn_model=bpmn_model, current_bpmn_xml=current_bpmn_xml)
    names, claims = _process_claims(bpmn_model.process_id)
    found = propose_parameters(bpmn_model.process_id, template, claims, names)
    return SimulationParametersResponse(
        sources=len(names),
        method=found.method,
        proposals=[
            ParameterProposalResponse(
                kind=item.kind, target_id=item.target_id, parent_id=item.parent_id, suggested=item.suggested,
                alternatives=[
                    ParameterAlternativeResponse(
                        value=a.value, claim_id=a.claim.id, statement=a.claim.statement, quote=a.claim.quote,
                        quote_verified=a.claim.quote_verified, source_id=a.claim.source_id,
                        source_name=names.get(a.claim.source_id, a.claim.source_id), reasons=list(a.reasons),
                    )
                    for a in item.alternatives
                ],
            )
            for item in found.items
        ],
    )


def _process_claims(process_id: str) -> tuple[dict[str, str], list]:
    """I file del progetto del processo (e del suo cliente) e le loro affermazioni."""
    from backend.simulation.claims import SourceClaim
    from backend.workspace_database import get_process, list_claims_for_sources, list_project_sources

    process = get_process(process_id)
    if process is None:
        raise ValueError("Il processo di questo modello non esiste più.")
    sources = list_project_sources(process["project_id"], include_client=True)
    names = {source["id"]: source["name"] for source in sources}
    return names, [SourceClaim(**row) for row in list_claims_for_sources(list(names))]


def _check_workspace_scenario(request: CreateSimulationRunRequest, bpmn_model_id: str) -> None:
    """SIM-14: lo scenario citato dal run deve essere del workspace di questo processo."""
    ref = request.workspace_scenario
    if ref is None:
        return
    current = scenario_revisions(bpmn_model_id, ref.id)
    if current is None:
        raise ValueError("Lo scenario del workspace non esiste piu' su questo processo: ricarica il workspace.")
    # Solo la revisione di oggi: un run su una versione passata dello scenario o
    # dell'AS-IS direbbe di simulare cio' che non e' piu' salvato.
    if (ref.revision, ref.baseline_revision) != current:
        raise ValueError("Lo scenario e' cambiato nel frattempo: ricarica il workspace e avvia di nuovo.")


# Cio' che la richiesta porta oltre alla bozza: il BPMN, la chiave e lo scenario
# li aggiunge il pannello, gruppi e impronta li scrive il servizio. Le
# ripetizioni sono il budget dell'esperimento, non lo scenario: l'Experiment
# Runner (S2) ne chiede di piu' finche' l'intervallo non e' abbastanza stretto.
_NOT_FROM_DRAFT = {
    "current_bpmn_xml", "idempotency_key", "seed", "workspace_scenario", "start_date", "replications",
    "replication_group", "replication_index", "sensitivity_study", "sensitivity", "bpmn_fingerprint",
}


def _check_workspace_draft(request: CreateSimulationRunRequest, bpmn_model: BpmnModelResponse) -> None:
    """Il run di uno scenario del workspace simula la bozza salvata, col seed comune.

    Il server rifa' la traduzione del pannello (``draft_request.py``) dalla
    bozza salvata alle revisioni citate: una scheda con modifiche non salvate,
    o una richiesta scritta a mano, non passa per lo scenario.
    """
    ref = request.workspace_scenario
    if ref is None:
        return
    workspace = get_scenario_workspace(bpmn_model.id)
    baseline = workspace.baseline
    scenario = next((s for s in ([baseline] if baseline else []) + workspace.alternatives if s.id == ref.id), None)
    if scenario is None or baseline is None:
        raise ValueError("Lo scenario del workspace non esiste piu' su questo processo: ricarica il workspace.")
    if (ref.revision, ref.baseline_revision) != (scenario.revision, baseline.revision):
        raise ValueError("Lo scenario e' cambiato nel frattempo: ricarica il workspace e avvia di nuovo.")
    if request.seed != workspace.seed:
        raise ValueError("Il run di uno scenario del workspace usa il seed comune: ricarica il workspace e avvia di nuovo.")
    if scenario.drawing and bpmn_fingerprint(request.current_bpmn_xml) != scenario.drawing.fingerprint:
        raise ValueError("Lo scenario simula il disegno della sua proposta, non un altro: ricarica il workspace e avvia di nuovo.")
    name = scenario_run_name(scenario)
    template = scenario_template_for_model(bpmn_model=bpmn_model, current_bpmn_xml=request.current_bpmn_xml)
    expected = CreateSimulationRunRequest.model_validate({
        **expected_request_body(scenario.draft, name, template),
        **request.model_dump(include=_NOT_FROM_DRAFT),
    })
    sent, saved = request.model_dump(exclude=_NOT_FROM_DRAFT), expected.model_dump(exclude=_NOT_FROM_DRAFT)
    differing = sorted(key for key in sent if sent[key] != saved[key])
    if differing:
        logger.info("Run rifiutato: la richiesta non e' la bozza salvata dello scenario %s (%s)", ref.id, Plain(", ".join(differing)))
        raise ValueError(
            "La richiesta non corrisponde allo scenario salvato nel workspace "
            f"({', '.join(differing)}): ricarica il workspace e avvia di nuovo."
        )


def _check_claims(request: CreateSimulationRunRequest, process_id: str) -> None:
    """Una fonte collegata deve essere un'affermazione dei file di questo progetto, ancora presente."""
    linked = {ref.claim_id for task in request.tasks or [] for ref in task.claims}
    if not linked:
        return
    _, claims = _process_claims(process_id)
    if linked - {claim.id for claim in claims}:
        raise ValueError("Una fonte collegata a un'attività non esiste più: scollegala dal pannello e rilancia.")


def scenario_provenance_for_model(
    *,
    bpmn_model: BpmnModelResponse,
    current_bpmn_xml: str | None,
) -> ScenarioProvenanceResponse:
    """Per-element structural provenance for the scenario builder — sourced from
    the approved BPMN review's process-understanding artifact."""
    return build_scenario_provenance(
        bpmn_model_id=bpmn_model.id,
        current_bpmn_xml=current_bpmn_xml,
        stored_bpmn_xml=bpmn_model.xml,
    )


def simulation_model_for_bpmn(
    *,
    bpmn_model: BpmnModelResponse,
    current_bpmn_xml: str | None,
) -> SimulationModel:
    """La baseline IR del processo, sugli id del BPMN che il run simulera'."""
    bpmn_xml = (current_bpmn_xml or bpmn_model.xml or "").strip()
    if not bpmn_xml:
        raise ValueError("Salva o genera un BPMN prima di configurare la simulazione.")
    return baseline_for_bpmn(get_engine().prepare_bpmn(bpmn_xml), source_bpmn_xml=bpmn_xml)


def prepare_simulation_model_run(
    *,
    bpmn_model: BpmnModelResponse,
    request: CreateSimulationModelRunRequest,
) -> tuple[dict, ProsimosScenario | None, str]:
    """Come ``prepare_simulation_run``, per un run descritto dall'IR (SIM-37).

    Il modello e' quello della richiesta, oppure la baseline del BPMN con la
    patch applicata, oppure la baseline cosi' com'e'.
    """
    source_xml = (request.current_bpmn_xml or bpmn_model.xml or "").strip()
    if not source_xml:
        raise ValueError("Salva o genera un BPMN prima di avviare Prosimos.")
    bpmn_xml = get_engine().prepare_bpmn(source_xml)

    if request.model is not None:
        model = request.model
    else:
        model = baseline_for_bpmn(bpmn_xml, source_bpmn_xml=source_xml)
        if request.patch is not None:
            model = apply_patch(model, request.patch)

    scenario = build_prosimos_scenario_from_model(bpmn_xml=bpmn_xml, model=model)
    if request.horizon_days is not None:
        # SIM-03: come per il pannello, inizio fissato e casi stimati dagli arrivi del modello.
        start = horizon_start(request.start_date)
        request = request.model_copy(update={
            "start_date": start, "total_cases": horizon_cases(model, start, request.horizon_days),
        })
    else:
        request = request.model_copy(update={"start_date": horizon_start(request.start_date)})
    idempotency_key = request.idempotency_key or _derive_model_idempotency_key(
        bpmn_model_id=bpmn_model.id,
        bpmn_xml=bpmn_xml,
        scenario=scenario,
        request=request,
    )
    return _register_run(
        bpmn_model=bpmn_model,
        bpmn_xml=bpmn_xml,
        scenario=scenario,
        request=request,
        idempotency_key=idempotency_key,
    )


def _derive_model_idempotency_key(
    *,
    bpmn_model_id: str,
    bpmn_xml: str,
    scenario: ProsimosScenario,
    request: CreateSimulationModelRunRequest,
) -> str:
    # Lo scenario compilato contiene gia' tutto il modello: due richieste che
    # arrivano allo stesso JSON (modello intero o patch) sono lo stesso run.
    material = json.dumps(
        {
            "contract": "ir",
            "bpmn_model_id": bpmn_model_id,
            "bpmn_xml": bpmn_xml,
            "scenario": scenario.payload,
            "total_cases": request.total_cases,
            "start_date": request.start_date,
            "seed": request.seed,
            "horizon_days": request.horizon_days,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def prepare_simulation_runs(
    *,
    bpmn_model: BpmnModelResponse,
    request: CreateSimulationRunRequest,
) -> list[tuple[dict, ProsimosScenario | None, str]]:
    """Il run dello scenario, o un gruppo di ripetizioni con seed consecutivi (SIM-04).

    Ogni ripetizione e' un run normale, con il suo seed. Il gruppo sta nella
    richiesta di ciascuna, cosi' il pannello le ritrova e ne calcola gli
    intervalli. Il gruppo entra in coda intero o non entra; lo stesso invio
    ritentato ritrova il gruppo gia' in volo invece di crearne un altro.
    """
    # Gruppo, posizione e impronta del BPMN li scrive il servizio: quelli mandati dal client non contano.
    request = request.model_copy(update={
        "replication_group": None,
        "replication_index": None,
        "sensitivity_study": None,
        "sensitivity": None,
        "bpmn_fingerprint": bpmn_fingerprint(request.current_bpmn_xml or bpmn_model.xml),
    })
    _check_workspace_draft(request, bpmn_model)
    request = _with_horizon(bpmn_model, request)
    if request.replications == 1:
        return [prepare_simulation_run(bpmn_model=bpmn_model, request=request)]
    if request.seed is not None and request.seed + request.replications - 1 > SEED_MAX:
        raise ValueError(f"Con {request.replications} ripetizioni il seed iniziale puo' arrivare al massimo a {SEED_MAX - request.replications + 1}.")

    # La chiave del gruppo non dipende dal seed estratto: un invio ritentato senza
    # seed ritrova le stesse chiavi, quindi il gruppo gia' in coda.
    _, _, base_key = _plan_run(bpmn_model=bpmn_model, request=request)
    group_key = request.idempotency_key or hashlib.sha256(f"{base_key}:{request.replications}".encode()).hexdigest()
    group = uuid.uuid4().hex
    base_seed = request.seed if request.seed is not None else secrets.randbelow(2**31)
    name = request.scenario_name.strip() or "Baseline AS-IS"
    members = []
    for index in range(request.replications):
        member = request.model_copy(update={
            "seed": base_seed + index,
            "replications": 1,
            "replication_group": group,
            "replication_index": index + 1,
            "scenario_name": f"{name} · {index + 1}/{request.replications}",
        })
        member = member.model_copy(update={"idempotency_key": f"{group_key}-{index + 1}"})
        bpmn_xml, scenario, key = _plan_run(bpmn_model=bpmn_model, request=member)
        members.append((member, scenario, key, scenario.bpmn_xml or bpmn_xml))
    try:
        runs = create_simulation_run_group(
            bpmn_model_id=bpmn_model.id,
            process_id=bpmn_model.process_id,
            members=members,
        )
    except SimulationQueueFull as exc:
        raise SimulationCapacityError(str(exc)) from exc
    return [(run, scenario, bpmn_xml) for run, (_, scenario, _, bpmn_xml) in zip(runs, members, strict=True)]


def prepare_sensitivity_runs(
    *,
    bpmn_model: BpmnModelResponse,
    request: CreateSensitivityRequest,
) -> list[tuple[dict, ProsimosScenario | None, str]]:
    """SIM-25: il run centrale e, per ogni ipotesi incerta, una variante a -delta e una a +delta.

    Tutti con lo stesso seed (numeri casuali comuni): la differenza fra due
    varianti viene dall'ipotesi, non dal caso. Una simulazione per variante,
    le ripetizioni dello scenario non contano qui. Lo studio entra in coda
    intero o non entra, come un gruppo di ripetizioni; lo stesso invio
    ritentato ritrova lo studio gia' in volo.
    """
    base = request.base.model_copy(update={
        "replications": 1,
        "replication_group": None,
        "replication_index": None,
        "sensitivity_study": None,
        "sensitivity": None,
        "bpmn_fingerprint": bpmn_fingerprint(request.base.current_bpmn_xml or bpmn_model.xml),
    })
    # La bozza e' quella del run centrale: le varianti nascono dopo, dal servizio.
    _check_workspace_draft(request.base, bpmn_model)
    base = _with_horizon(bpmn_model, base)
    _, _, base_key = _plan_run(bpmn_model=bpmn_model, request=base.model_copy(update={"idempotency_key": None}))
    factors = json.dumps([f.model_dump() for f in request.factors], sort_keys=True)
    study_key = base.idempotency_key or hashlib.sha256(f"{base_key}:sensitivity:{request.delta}:{factors}".encode()).hexdigest()
    study = uuid.uuid4().hex
    seed = base.seed if base.seed is not None else secrets.randbelow(2**31)
    name = base.scenario_name.strip() or "Baseline AS-IS"
    pct = round(request.delta * 100)

    variants: list[tuple[CreateSimulationRunRequest, str]] = [(base.model_copy(update={"sensitivity_study": study}), name)]
    for factor in request.factors:
        for direction, sign in _DIRECTIONS:
            variant = perturb(base, factor, direction, request.delta)
            variant = _with_horizon(bpmn_model, variant).model_copy(update={
                "sensitivity_study": study,
                "sensitivity": SensitivityMark(**factor.model_dump(), direction=direction, delta=request.delta),
            })
            variants.append((variant, f"{name} · {factor.label or factor.element_id or 'arrivi'} {sign}{pct}%"))

    members = []
    for index, (variant, label) in enumerate(variants):
        member = variant.model_copy(update={
            "seed": seed,
            "scenario_name": label,
            "idempotency_key": f"{study_key}-s{index}",
        })
        bpmn_xml, scenario, key = _plan_run(bpmn_model=bpmn_model, request=member)
        members.append((member, scenario, key, scenario.bpmn_xml or bpmn_xml))
    try:
        runs = create_simulation_run_group(
            bpmn_model_id=bpmn_model.id,
            process_id=bpmn_model.process_id,
            members=members,
        )
    except SimulationQueueFull as exc:
        raise SimulationCapacityError(str(exc)) from exc
    return [(run, scenario, bpmn_xml) for run, (_, scenario, _, bpmn_xml) in zip(runs, members, strict=True)]


def _with_horizon(bpmn_model: BpmnModelResponse, request: CreateSimulationRunRequest) -> CreateSimulationRunRequest:
    """Fissa l'inizio anche per i run a numero di casi.

    Il motore altrimenti parte all'ora del worker: due repliche lanciate in ore
    diverse possono attraversare chiusure di calendario diverse. Tutte le
    ripetizioni condividono inizio e numero di casi; cambia solo il seed.
    """
    start = horizon_start(request.start_date)
    if request.horizon_days is None:
        return request.model_copy(update={"start_date": start})
    bpmn_xml = (request.current_bpmn_xml or bpmn_model.xml or "").strip()
    if not bpmn_xml:
        return request  # _plan_run lo rifiuta con il suo messaggio
    scenario = build_prosimos_scenario(bpmn_xml=get_engine().prepare_bpmn(bpmn_xml), request=request)
    cases = horizon_cases(SimulationModel.model_validate(scenario.model), start, request.horizon_days)
    return request.model_copy(update={"start_date": start, "total_cases": cases})


def _plan_run(
    *,
    bpmn_model: BpmnModelResponse,
    request: CreateSimulationRunRequest,
) -> tuple[str, ProsimosScenario, str]:
    """Valida la richiesta e la compila: (BPMN normalizzato, scenario, chiave di idempotenza)."""
    bpmn_xml = (request.current_bpmn_xml or bpmn_model.xml or "").strip()
    if not bpmn_xml:
        raise ValueError("Salva o genera un BPMN prima di avviare Prosimos.")

    # Adapt the model to the engine's constraints (e.g. single end event) before it
    # feeds both the scenario and the engine request.
    bpmn_xml = get_engine().prepare_bpmn(bpmn_xml)
    _check_claims(request, bpmn_model.process_id)
    _check_workspace_scenario(request, bpmn_model.id)
    if request.warmup_cases >= request.total_cases:
        raise ValueError("Il riscaldamento deve lasciare almeno un caso da misurare: abbassalo o aumenta i casi.")

    scenario = build_prosimos_scenario(bpmn_xml=bpmn_xml, request=request)

    idempotency_key = request.idempotency_key or _derive_idempotency_key(
        bpmn_model_id=bpmn_model.id,
        bpmn_xml=bpmn_xml,
        scenario=scenario,
        request=request,
    )
    return bpmn_xml, scenario, idempotency_key


def prepare_simulation_run(
    *,
    bpmn_model: BpmnModelResponse,
    request: CreateSimulationRunRequest,
) -> tuple[dict, ProsimosScenario | None, str]:
    """Create (or reuse) a pending run record.

    Returns (run, scenario, bpmn_xml). When the run is being reused because an
    identical simulation is still in flight, scenario is None and the caller
    must not launch execution.
    """
    request = _with_horizon(bpmn_model, request).model_copy(update={
        "bpmn_fingerprint": bpmn_fingerprint(request.current_bpmn_xml or bpmn_model.xml),
    })
    bpmn_xml, scenario, idempotency_key = _plan_run(bpmn_model=bpmn_model, request=request)
    return _register_run(
        bpmn_model=bpmn_model,
        bpmn_xml=bpmn_xml,
        scenario=scenario,
        request=request,
        idempotency_key=idempotency_key,
    )


def _register_run(
    *,
    bpmn_model: BpmnModelResponse,
    bpmn_xml: str,
    scenario: ProsimosScenario,
    request: RunRequest,
    idempotency_key: str,
) -> tuple[dict, ProsimosScenario | None, str]:
    # Il motore esegue il BPMN riscritto, se lo scenario lo ha riscritto (SIM-32).
    bpmn_xml = scenario.bpmn_xml or bpmn_xml
    existing = find_active_run_by_key(
        bpmn_model_id=bpmn_model.id,
        idempotency_key=idempotency_key,
    )
    if existing is not None:
        return existing, None, bpmn_xml

    # Il run entra nella coda su Postgres (P0.3) e aspetta il suo turno: il
    # consulente vede la sua posizione invece di un rifiuto. Solo una coda
    # piena rifiuta, perche' oltre quella l'attesa non sarebbe un servizio.
    try:
        run = create_simulation_run(
            bpmn_model_id=bpmn_model.id,
            process_id=bpmn_model.process_id,
            scenario_name=request.scenario_name.strip() or "Baseline AS-IS",
            request=request,
            scenario=scenario,
            idempotency_key=idempotency_key,
            bpmn_xml=bpmn_xml,
        )
    except SimulationQueueFull as exc:
        raise SimulationCapacityError(str(exc)) from exc
    return run, scenario, bpmn_xml


def new_worker_id() -> str:
    """Chi esegue: host, processo e un suffisso, per riconoscerlo nei log e nel DB."""
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"


async def drain_simulation_queue(worker_id: str | None = None) -> int:
    """Prende ed esegue run dalla coda finche' ce ne sono e il motore ha posto.

    Gira dopo ogni richiesta di run (BackgroundTask) e nel worker periodico: due
    drenaggi insieme sono sicuri, perche' la presa e' esclusiva. Restituisce
    quanti run ha eseguito.
    """
    worker_id = worker_id or new_worker_id()
    done = 0
    while (claimed := await asyncio.to_thread(claim_next_run, worker_id)) is not None:
        try:
            await execute_claimed_run(claimed)
        except Exception:  # noqa: BLE001 - un run rotto non ferma la coda
            # Anche la scrittura del fallimento e' fallita (es. database): il run
            # resta senza battito e lo spazzino lo rimette in coda o lo chiude.
            logger.exception("simulazione %s: esito non registrato", claimed.run_id)
        done += 1
    return done


async def execute_claimed_run(claimed: ClaimedRun) -> dict:
    """Esegue un run preso dalla coda, battendo finche' gira; poi scrive quanto e' durata ogni fase."""
    timer = _PhaseTimer(claimed.run_id, claimed.queued_at)
    try:
        return await _execute_claimed_run(claimed, timer)
    finally:
        timer.report()


async def _execute_claimed_run(claimed: ClaimedRun, timer: _PhaseTimer) -> dict:
    set_current_tenant_id(claimed.tenant_id)
    request = EngineRunRequest(
        bpmn_xml=claimed.bpmn_xml,
        scenario=claimed.scenario,
        total_cases=claimed.total_cases,
        start_date=claimed.start_date,
        seed=claimed.seed,
    )
    heart = asyncio.create_task(_keep_beating(claimed))
    try:
        result = with_output_files(await run_prosimos_simulation(request))
    except EngineError as exc:
        return await asyncio.to_thread(fail_simulation_run, run_id=claimed.run_id, error=str(exc), worker_id=claimed.worker_id)
    except Exception as exc:  # noqa: BLE001 - never leave a run stuck in "pending"
        logger.exception("simulazione %s: errore inatteso", claimed.run_id)
        return await asyncio.to_thread(
            fail_simulation_run, run_id=claimed.run_id, error=f"Errore inatteso: {exc}", worker_id=claimed.worker_id
        )
    finally:
        heart.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heart
        timer.lap(PHASES[1])

    try:
        return await _finish_run(claimed, result, timer)
    except Exception as exc:  # noqa: BLE001 - un errore dopo il motore non lascia il run "pending"
        logger.exception("simulazione %s: analisi del risultato fallita", claimed.run_id)
        return await asyncio.to_thread(
            fail_simulation_run, run_id=claimed.run_id,
            error=f"La simulazione e' finita ma il risultato non si e' potuto elaborare: {str(exc)[:300]}",
            worker_id=claimed.worker_id,
        )


async def _finish_run(claimed: ClaimedRun, result, timer: _PhaseTimer) -> dict:
    """KPI, replay, SLA e costi dal log del motore, poi il run completato."""
    if not getattr(result, "event_log_csv", None):
        raise ValueError("il motore non ha restituito il log degli eventi")
    horizon = (
        (horizon_end(claimed.start_date, claimed.horizon_days), claimed.horizon_days)
        if claimed.horizon_days and claimed.start_date else None
    )
    # Lettura del log e scrittura in DB sono sincrone: fuori dall'event loop.
    summary, replay = await asyncio.to_thread(
        _process_event_log, result, bpmn_xml=claimed.bpmn_xml, scenario=claimed.scenario,
        warmup_cases=claimed.warmup_cases, horizon=horizon,
    )
    log_csv = getattr(result, "event_log_csv", None)
    if summary is not None and claimed.sla and log_csv:
        # SIM-13: l'esito dell'obiettivo di servizio, sulla stessa definizione di cycle dei KPI.
        outcome = await asyncio.to_thread(
            sla_outcome, log_csv, target_seconds=claimed.sla.target_seconds, share=claimed.sla.share,
            warmup_cases=claimed.warmup_cases, segments=claimed.sla.segments, horizon=horizon,
        )
        if outcome is not None:
            summary["sla"] = asdict(outcome)
    if summary is not None and claimed.fixed_costs:
        summary = add_fixed_costs(summary, claimed.fixed_costs)
    timer.lap(PHASES[2])
    completed = await asyncio.to_thread(
        complete_simulation_run,
        run_id=claimed.run_id,
        result=result,
        summary=summary,
        replay=replay,
        log_csv=getattr(result, "event_log_csv", None),
        worker_id=claimed.worker_id,
    )
    timer.lap(PHASES[3])
    return completed


#: B6: le fasi di un run, nell'ordine, come le scrive ``_PhaseTimer`` e le legge lo script di carico.
PHASES = ("in coda", "motore", "analisi", "salvataggio")


class _PhaseTimer:
    """B6: quanto tempo prende ogni fase di un run, in una riga di log per run.

    ``in coda`` va dall'ingresso in coda alla presa; poi motore (andata e
    ritorno dal runner), analisi del log e salvataggio nel database. Un run
    fallito scrive le fasi a cui e' arrivato.
    """

    def __init__(self, run_id: int, queued: datetime | None) -> None:
        self.run_id = run_id
        self.phases: list[tuple[str, float]] = []
        if queued is not None:
            # L'orario d'ingresso lo scrive chi ha accettato la richiesta: con
            # orologi un po' diversi l'attesa non scende sotto zero.
            self.phases.append((PHASES[0], max(0.0, (datetime.now(UTC) - queued).total_seconds())))
        self._last = time.perf_counter()

    def lap(self, phase: str) -> None:
        now = time.perf_counter()
        self.phases.append((phase, now - self._last))
        self._last = now

    def report(self) -> None:
        logger.info("simulazione %s: %s", self.run_id, Plain(", ".join(f"{name} {seconds:.3f} s" for name, seconds in self.phases)))



async def _keep_beating(claimed: ClaimedRun) -> None:
    while True:
        await asyncio.sleep(settings.simulation_heartbeat_seconds)
        try:
            alive = await asyncio.to_thread(beat, claimed.run_id, claimed.worker_id)
        except SQLAlchemyError:  # un battito perso non ferma la simulazione
            logger.warning("simulazione %s: battito non scritto", claimed.run_id, exc_info=True)
            continue
        if not alive:
            # Il run non e' piu' nostro: l'esito, quando arriva, verra' scartato.
            # Non si annulla (``cancel``): il runner finirebbe comunque il calcolo
            # e il posto liberato qui lo caricherebbe oltre il limite dei run.
            return


def _process_event_log(
    result,
    *,
    bpmn_xml: str,
    scenario: ProsimosScenario,
    warmup_cases: int = 0,
    horizon: tuple[float, int] | None = None,
) -> tuple[dict | None, dict | None]:
    """Il log del motore come summary dei KPI e artifact di replay.

    Un errore qui e' un difetto da vedere: risale, e il chiamante fa fallire il
    run invece di chiuderlo "completato" senza KPI.
    """
    return get_engine().summarize_run(
        result, bpmn_xml=bpmn_xml, scenario=scenario, warmup_cases=warmup_cases, horizon=horizon,
    )


class SimulationLogUnavailable(LookupError):
    """Il run non esiste, o non ha un log da esportare (fallito, o anteriore a SIM-06)."""


@dataclass(frozen=True, slots=True)
class SimulationLogExport:
    run_id: int
    seed: int | None
    engine_version: str | None
    file: Exported
    # SIM-06b: lo scenario del workspace e le revisioni da cui viene il run, se ne viene da uno.
    scenario: dict[str, int] | None = None

    @property
    def filename(self) -> str:
        """``simulation-run-42-scenario-3-rev-5.csv``: lo scenario e la sua revisione nel nome."""
        scenario = f"-scenario-{self.scenario['id']}-rev-{self.scenario['revision']}" if self.scenario else ""
        return f"simulation-run-{self.run_id}{scenario}.{self.file.extension}"


def export_simulation_event_log(run_id: int, fmt: Literal["csv", "xes"]) -> SimulationLogExport:
    """Il log sintetico di un run come event log canonico, in CSV o XES."""
    run = get_simulation_run(run_id)
    csv_text = get_simulation_log_csv(run_id) if run is not None else None
    if run is None or not csv_text:
        raise SimulationLogUnavailable("Nessun log di eventi per questa simulazione.")

    result = run.get("result") or {}
    seed = result.get("Seed")
    engine_version = result.get("EngineVersion")
    request = run.get("request") or {}
    if request.get("horizon_days") and request.get("start_date"):
        # SIM-03: il log osservato nel periodo, come lo avrebbe un sistema reale a fine periodo.
        end = horizon_end(request["start_date"], int(request["horizon_days"]))
        _, arrived, _ = within_horizon(get_engine().read_log(csv_text), end, int(request["horizon_days"]))
        log = from_log_events([ev for ev in arrived if ev.end <= end], source_name=f"simulation-run-{run_id}")
    else:
        log = from_prosimos_csv(csv_text, source_name=f"simulation-run-{run_id}")
    ref = request.get("workspace_scenario")
    scenario = (
        {"id": int(ref["id"]), "revision": int(ref["revision"]), "baseline_revision": int(ref["baseline_revision"])}
        if isinstance(ref, dict) else None
    )
    if fmt == "xes":
        metadata: dict[str, str | int] = {"deliR:runId": run_id}
        if seed is not None:
            metadata["deliR:seed"] = seed
        if engine_version:
            metadata["deliR:engineVersion"] = str(engine_version)
        if run.get("scenario_name"):
            metadata["deliR:scenarioName"] = str(run["scenario_name"])
        if scenario:
            # SIM-06b: da quale revisione dello scenario e dell'AS-IS viene il log.
            metadata["deliR:scenarioId"] = scenario["id"]
            metadata["deliR:scenarioRevision"] = scenario["revision"]
            metadata["deliR:baselineRevision"] = scenario["baseline_revision"]
        exported = to_xes(log, metadata=metadata)
    else:
        exported = to_csv(log)
    return SimulationLogExport(run_id=run_id, seed=seed, engine_version=engine_version, file=exported, scenario=scenario)
