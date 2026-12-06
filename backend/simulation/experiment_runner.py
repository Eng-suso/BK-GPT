"""S2: l'Experiment Runner sugli scenari del workspace (SIM-14).

Un esperimento e' un'alternativa del workspace contro l'AS-IS, con le stesse
ripetizioni e lo stesso seed comune: la ripetizione i di tutti e due parte dal
seed comune + i (`service.prepare_simulation_runs`), quindi si confrontano a
coppie (`experiment.py`).

- `start_experiment` mette in coda le due parti: la bozza salvata di ognuna
  tradotta come la manda il pannello (`draft_request`), con il seed comune e le
  revisioni di oggi. Rilanciato uguale ritrova i gruppi gia' in coda o fatti
  (idempotenza del servizio), quindi non simula due volte. Nessun run parte da
  testo letto: si lanciano solo scenari salvati dal consulente.
- `scenario_verdict` legge le ultime ripetizioni di tutti e due, sulla
  revisione di oggi dello scenario, dell'AS-IS e del BPMN, e ne fa il
  `ComparisonVerdict`. Se non ci sono, o sono ancora in corso, lo dice.
"""

from __future__ import annotations

import logging

from pydantic import BaseModel

from backend.schemas.simulation import CreateSimulationRunRequest
from backend.schemas.simulation_scenarios import SimulationScenarioResponse, SimulationScenarioWorkspaceResponse
from backend.simulation.experiment import (
    MAX_REPLICATIONS,
    ComparisonVerdict,
    ExperimentKpi,
    compare_groups,
)
from backend.simulation.scenarios import bpmn_fingerprint, get_scenario_workspace

logger = logging.getLogger(__name__)

# Le simulazioni lette per trovare i gruppi: AS-IS e alternative, fino a 20
# ripetizioni ciascuna, piu' varianti di sensitivita'.
RUNS_READ = 400
DEFAULT_REPLICATIONS = 5


class ExperimentNotReady(ValueError):
    """Il verdetto non si puo' ancora dare: il perche' e' nel messaggio, per il consulente."""


class ExperimentStart(BaseModel):
    scenario_id: int
    baseline_scenario: str
    alternative_scenario: str
    replications: int
    seed: int
    baseline_run_ids: list[int]
    alternative_run_ids: list[int]
    pending: int


def scenario_name(scenario: SimulationScenarioResponse) -> str:
    """Il nome dei run dello scenario, come lo scrive il pannello."""
    return scenario.name if scenario.kind == "baseline" else f"{scenario.label} · {scenario.name}"


def _sides(
    workspace: SimulationScenarioWorkspaceResponse, scenario_id: int
) -> tuple[SimulationScenarioResponse, SimulationScenarioResponse]:
    baseline = workspace.baseline
    if baseline is None:
        raise ExperimentNotReady("Il processo non ha un AS-IS salvato nel workspace degli scenari: va salvato prima.")
    alternative = next((item for item in workspace.alternatives if item.id == scenario_id), None)
    if alternative is None:
        raise ExperimentNotReady(f"L'alternativa {scenario_id} non c'e' nel workspace degli scenari di questo processo.")
    if alternative.conflicts:
        raise ExperimentNotReady(
            f"Alcune modifiche di «{scenario_name(alternative)}» non si applicano piu' all'AS-IS di oggi: "
            "vanno riviste nel workspace prima di confrontarla."
        )
    return baseline, alternative


def _is_current(run: dict, scenario: SimulationScenarioResponse, baseline_revision: int, fingerprint: str | None) -> bool:
    request = run.get("request") or {}
    ref = request.get("workspace_scenario")
    if request.get("sensitivity") or not isinstance(ref, dict):
        return False
    return (
        (ref.get("id"), ref.get("revision"), ref.get("baseline_revision")) == (scenario.id, scenario.revision, baseline_revision)
        and request.get("bpmn_fingerprint") == fingerprint
    )


def current_group(
    runs: list[dict], scenario: SimulationScenarioResponse, baseline_revision: int, fingerprint: str | None
) -> list[dict]:
    """Le ripetizioni dell'ultimo gruppo dello scenario sulle revisioni di oggi (`runs`: le piu' recenti prima)."""
    current = [run for run in runs if _is_current(run, scenario, baseline_revision, fingerprint)]
    if not current:
        return []
    group = (current[0].get("request") or {}).get("replication_group")
    if not group:
        return [current[0]]
    return sorted(
        (run for run in current if (run.get("request") or {}).get("replication_group") == group),
        key=lambda run: (run.get("request") or {}).get("replication_index") or 0,
    )


def _completed(runs: list[dict]) -> int:
    return sum(1 for run in runs if run.get("status") == "completed")


def scenario_verdict(bpmn_model_id: str, scenario_id: int, primary_kpi: ExperimentKpi = "cycle") -> ComparisonVerdict:
    """Il verdetto dell'alternativa `scenario_id` contro l'AS-IS, dalle simulazioni di oggi.

    Raises:
        ExperimentNotReady: niente AS-IS o alternativa, modifiche che non si
            applicano, simulazioni mancanti, in corso o troppo poche.
    """
    from backend.simulation.storage import list_simulation_runs
    from backend.workspace_database import get_bpmn_model

    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise ExperimentNotReady("Modello BPMN non trovato.")
    workspace = get_scenario_workspace(bpmn_model_id)
    baseline, alternative = _sides(workspace, scenario_id)
    fingerprint = bpmn_fingerprint(model["xml"])
    runs = list_simulation_runs(bpmn_model_id, limit=RUNS_READ)
    baseline_runs = current_group(runs, baseline, baseline.revision, fingerprint)
    alternative_runs = current_group(runs, alternative, baseline.revision, fingerprint)

    for scenario, group in ((baseline, baseline_runs), (alternative, alternative_runs)):
        if not group:
            raise ExperimentNotReady(
                f"«{scenario_name(scenario)}» non ha simulazioni sulla versione di oggi: va lanciato l'esperimento."
            )
        if any(run.get("status") == "pending" for run in group):
            raise ExperimentNotReady(
                f"«{scenario_name(scenario)}»: {_completed(group)} ripetizioni su {len(group)} completate, "
                "le altre sono in corso. Il verdetto arriva quando sono finite."
            )

    # Bonferroni sulle alternative che oggi hanno ripetizioni completate, come il pannello.
    comparisons = sum(
        1 for item in workspace.alternatives if _completed(current_group(runs, item, baseline.revision, fingerprint))
    )
    try:
        return compare_groups(
            baseline_runs,
            alternative_runs,
            comparisons=max(1, comparisons),
            primary_kpi=primary_kpi,
            baseline_scenario=scenario_name(baseline),
            alternative_scenario=scenario_name(alternative),
            scenario_id=alternative.id,
        )
    except ValueError as exc:
        raise ExperimentNotReady(str(exc)) from exc


def _request(
    bpmn_model, workspace: SimulationScenarioWorkspaceResponse, scenario: SimulationScenarioResponse, replications: int
) -> CreateSimulationRunRequest:
    from backend.simulation.draft_request import DraftTranslationError, expected_request_body
    from backend.simulation.service import scenario_template_for_model

    assert workspace.baseline is not None  # `_sides` lo ha gia' controllato
    template = scenario_template_for_model(bpmn_model=bpmn_model, current_bpmn_xml=None)
    try:
        body = expected_request_body(scenario.draft, scenario_name(scenario), template)
    except DraftTranslationError as exc:
        raise ExperimentNotReady(f"«{scenario_name(scenario)}» non si puo' simulare cosi' com'e' salvato: {exc}") from exc
    return CreateSimulationRunRequest.model_validate({
        **body,
        "seed": workspace.seed,
        "replications": replications,
        "workspace_scenario": {
            "id": scenario.id,
            "revision": scenario.revision,
            "baseline_revision": workspace.baseline.revision,
        },
    })


def start_experiment(bpmn_model_id: str, scenario_id: int, replications: int = DEFAULT_REPLICATIONS) -> ExperimentStart:
    """Mette in coda l'AS-IS e l'alternativa con lo stesso seed comune e le stesse ripetizioni.

    Un gruppo gia' fatto con le stesse ripetizioni si riusa; con un numero
    diverso si rifa' intero (i seed partono sempre dal seed comune), quindi chi
    chiede piu' ripetizioni le chiede una volta sola, al massimo 20 per parte.

    Raises:
        ExperimentNotReady: niente AS-IS, alternativa o seed comune, modifiche
            che non si applicano, bozza che non si traduce.
        ValueError: ripetizioni fuori dal budget, o il servizio rifiuta il run.
    """
    from backend.schemas.workspace import BpmnModelResponse
    from backend.simulation.service import prepare_simulation_runs
    from backend.workers.simulation_worker import wake_simulation_worker
    from backend.workspace_database import get_bpmn_model

    if not 2 <= replications <= MAX_REPLICATIONS:
        raise ValueError(f"Un esperimento ha da 2 a {MAX_REPLICATIONS} ripetizioni per parte.")
    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise ExperimentNotReady("Modello BPMN non trovato.")
    bpmn_model = BpmnModelResponse(**model)
    workspace = get_scenario_workspace(bpmn_model_id)
    baseline, alternative = _sides(workspace, scenario_id)
    if workspace.seed is None:
        raise ExperimentNotReady("Il workspace degli scenari non ha un seed comune: va salvato di nuovo l'AS-IS.")

    from backend.simulation.storage import list_simulation_runs

    # Il servizio ritrova solo i gruppi ancora in coda: un gruppo gia' fatto,
    # sulle revisioni di oggi e con gli stessi seed, si riusa invece di rifarlo.
    runs = list_simulation_runs(bpmn_model_id, limit=RUNS_READ)
    fingerprint = bpmn_fingerprint(bpmn_model.xml)
    seeds = list(range(workspace.seed, workspace.seed + replications))
    sides = []
    for scenario in (baseline, alternative):
        group = current_group(runs, scenario, baseline.revision, fingerprint)
        if [(run.get("request") or {}).get("seed") for run in group] == seeds and all(
            run.get("status") in {"completed", "pending"} for run in group
        ):
            sides.append(group)
            continue
        try:
            prepared = prepare_simulation_runs(
                bpmn_model=bpmn_model, request=_request(bpmn_model, workspace, scenario, replications)
            )
        finally:
            # Se la seconda parte non entra (coda piena), la prima e' gia' in coda:
            # gira comunque, e un rilancio uguale la ritrova.
            wake_simulation_worker()
        sides.append([run for run, _, _ in prepared])
    baseline_runs, alternative_runs = sides
    pending = sum(1 for run in [*baseline_runs, *alternative_runs] if run.get("status") == "pending")
    logger.info("esperimento %s/%s: %d ripetizioni, %d in coda", bpmn_model_id, scenario_id, replications, pending)
    return ExperimentStart(
        scenario_id=alternative.id,
        baseline_scenario=scenario_name(baseline),
        alternative_scenario=scenario_name(alternative),
        replications=replications,
        seed=workspace.seed,
        baseline_run_ids=[run["id"] for run in baseline_runs],
        alternative_run_ids=[run["id"] for run in alternative_runs],
        pending=pending,
    )
