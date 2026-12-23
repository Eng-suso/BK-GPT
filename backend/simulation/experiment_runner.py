"""S2: l'Experiment Runner sugli scenari del workspace (SIM-14).

Un esperimento e' un'alternativa del workspace contro l'AS-IS, con le stesse
ripetizioni e lo stesso seed comune: la ripetizione i di tutti e due parte dal
seed comune + i (`service.prepare_simulation_runs`), quindi si confrontano a
coppie (`experiment.py`).

- `start_experiment` mette in coda le due parti: la bozza salvata di ognuna
  tradotta come la manda il pannello (`draft_request`), con il seed comune e le
  revisioni di oggi. Un gruppo gia' fatto o in coda con le stesse ripetizioni si
  riusa, quindi rilanciato uguale non simula due volte; se tutto e' gia' fatto
  restituisce anche il verdetto. Nessun run parte da testo letto: si lanciano
  solo scenari salvati dal consulente.
- `scenario_verdict` legge le ultime ripetizioni di tutti e due, sulla
  revisione di oggi dello scenario, dell'AS-IS e del BPMN, e ne fa il
  `ComparisonVerdict`. Se non ci sono, o sono ancora in corso, lo dice.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from pydantic import BaseModel

from backend.schemas.simulation import CreateSimulationRunRequest
from backend.schemas.simulation_scenarios import SimulationScenarioResponse, SimulationScenarioWorkspaceResponse
from backend.schemas.workspace import BpmnModelResponse
from backend.simulation.experiment import (
    MAX_REPLICATIONS,
    ComparisonVerdict,
    ExperimentKpi,
    compare_groups,
)
from backend.simulation.scenarios import bpmn_fingerprint, get_scenario_workspace, scenario_run_name

logger = logging.getLogger(__name__)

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
    # Il verdetto, se le due parti erano gia' fatte (nessuna simulazione in coda).
    verdict: ComparisonVerdict | None = None


@dataclass(frozen=True)
class _Experiment:
    """Cio' che un esperimento legge una volta: modello, workspace, le due parti, le simulazioni."""

    model: BpmnModelResponse
    workspace: SimulationScenarioWorkspaceResponse
    baseline: SimulationScenarioResponse
    alternative: SimulationScenarioResponse
    fingerprint: str | None
    runs: list[dict]

    def group(self, scenario: SimulationScenarioResponse) -> list[dict]:
        """Le ripetizioni dell'ultimo gruppo dello scenario sulle revisioni di oggi."""
        from backend.simulation.storage import latest_group

        return latest_group(self.runs, lambda run: _is_current(run, scenario, self.baseline.revision, self.fingerprint_of(scenario)))

    def fingerprint_of(self, scenario: SimulationScenarioResponse) -> str | None:
        """Il disegno che lo scenario simula: quello della sua proposta To-Be, o quello di oggi."""
        return scenario.drawing.fingerprint if scenario.drawing else self.fingerprint


def _load(bpmn_model_id: str, scenario_id: int) -> _Experiment:
    from backend.simulation.storage import GROUP_RUNS_READ, list_simulation_runs
    from backend.workspace_database import get_bpmn_model

    row = get_bpmn_model(bpmn_model_id)
    if row is None:
        raise ExperimentNotReady("Modello BPMN non trovato.")
    model = BpmnModelResponse(**row)
    workspace = get_scenario_workspace(bpmn_model_id)
    baseline = workspace.baseline
    if baseline is None:
        raise ExperimentNotReady("Il processo non ha un AS-IS salvato nel workspace degli scenari: va salvato prima.")
    alternative = next((item for item in workspace.alternatives if item.id == scenario_id), None)
    if alternative is None:
        raise ExperimentNotReady(f"L'alternativa {scenario_id} non c'e' nel workspace degli scenari di questo processo.")
    if alternative.conflicts:
        raise ExperimentNotReady(
            f"Alcune modifiche di «{scenario_run_name(alternative)}» non si applicano piu' all'AS-IS di oggi: "
            "vanno riviste nel workspace prima di confrontarla."
        )
    fingerprint = bpmn_fingerprint(model.xml)
    if alternative.drawing and alternative.drawing.base_fingerprint != fingerprint:
        raise ExperimentNotReady(
            f"Il processo di oggi e' cambiato dopo la proposta di «{scenario_run_name(alternative)}»: "
            "va aggiornata la proposta e misurata di nuovo."
        )
    return _Experiment(
        model=model,
        workspace=workspace,
        baseline=baseline,
        alternative=alternative,
        fingerprint=fingerprint,
        runs=list_simulation_runs(bpmn_model_id, limit=GROUP_RUNS_READ),
    )


def _is_current(run: dict, scenario: SimulationScenarioResponse, baseline_revision: int, fingerprint: str | None) -> bool:
    request = run.get("request") or {}
    ref = request.get("workspace_scenario")
    if request.get("sensitivity") or not isinstance(ref, dict):
        return False
    return (
        (ref.get("id"), ref.get("revision"), ref.get("baseline_revision")) == (scenario.id, scenario.revision, baseline_revision)
        and request.get("bpmn_fingerprint") == fingerprint
    )


def _completed_count(runs: list[dict]) -> int:
    return sum(1 for run in runs if run.get("status") == "completed")


def _verdict(experiment: _Experiment, primary_kpi: ExperimentKpi) -> ComparisonVerdict:
    baseline_runs = experiment.group(experiment.baseline)
    alternative_runs = experiment.group(experiment.alternative)
    for scenario, group in ((experiment.baseline, baseline_runs), (experiment.alternative, alternative_runs)):
        if not group:
            raise ExperimentNotReady(
                f"«{scenario_run_name(scenario)}» non ha simulazioni sulla versione di oggi: va lanciato l'esperimento."
            )
        if any(run.get("status") == "pending" for run in group):
            raise ExperimentNotReady(
                f"«{scenario_run_name(scenario)}»: {_completed_count(group)} ripetizioni su {len(group)} completate, "
                "le altre sono in corso. Il verdetto arriva quando sono finite."
            )
    # Bonferroni sulle alternative che oggi hanno ripetizioni completate, come il pannello.
    comparisons = sum(1 for item in experiment.workspace.alternatives if _completed_count(experiment.group(item)))
    try:
        return compare_groups(
            baseline_runs,
            alternative_runs,
            comparisons=comparisons,
            primary_kpi=primary_kpi,
            baseline_scenario=scenario_run_name(experiment.baseline),
            alternative_scenario=scenario_run_name(experiment.alternative),
            scenario_id=experiment.alternative.id,
        )
    except ValueError as exc:
        raise ExperimentNotReady(str(exc)) from exc


def scenario_verdict(bpmn_model_id: str, scenario_id: int, primary_kpi: ExperimentKpi = "cycle") -> ComparisonVerdict:
    """Il verdetto dell'alternativa `scenario_id` contro l'AS-IS, dalle simulazioni di oggi.

    Raises:
        ExperimentNotReady: niente AS-IS o alternativa, modifiche che non si
            applicano, simulazioni mancanti, in corso o troppo poche.
    """
    return _verdict(_load(bpmn_model_id, scenario_id), primary_kpi)


def _request(
    experiment: _Experiment, scenario: SimulationScenarioResponse, template, replications: int
) -> CreateSimulationRunRequest:
    from backend.simulation.draft_request import DraftTranslationError, expected_request_body

    name = scenario_run_name(scenario)
    try:
        body = expected_request_body(scenario.draft, name, template)
    except DraftTranslationError as exc:
        raise ExperimentNotReady(f"«{name}» non si puo' simulare cosi' com'e' salvato: {exc}") from exc
    return CreateSimulationRunRequest.model_validate({
        **body,
        "current_bpmn_xml": scenario.drawing.bpmn_xml if scenario.drawing else None,
        "seed": experiment.workspace.seed,
        "replications": replications,
        "workspace_scenario": {
            "id": scenario.id,
            "revision": scenario.revision,
            "baseline_revision": experiment.baseline.revision,
        },
    })


def start_experiment(bpmn_model_id: str, scenario_id: int, replications: int = DEFAULT_REPLICATIONS) -> ExperimentStart:
    """Mette in coda l'AS-IS e l'alternativa con lo stesso seed comune e le stesse ripetizioni.

    Un gruppo gia' fatto o in coda con le stesse ripetizioni si riusa; con un
    numero diverso si rifa' intero (i seed partono sempre dal seed comune), quindi
    chi chiede piu' ripetizioni le chiede una volta sola, al massimo 20 per parte.

    Raises:
        ExperimentNotReady: niente AS-IS, alternativa o seed comune, modifiche
            che non si applicano, bozza che non si traduce.
        ValueError: ripetizioni fuori dal budget, o il servizio rifiuta il run.
        SimulationCapacityError: la coda e' piena (la parte gia' entrata gira comunque).
    """
    from backend.simulation.service import prepare_simulation_runs, scenario_template_for_model
    from backend.workers.simulation_worker import wake_simulation_worker

    if not 2 <= replications <= MAX_REPLICATIONS:
        raise ValueError(f"Un esperimento ha da 2 a {MAX_REPLICATIONS} ripetizioni per parte.")
    experiment = _load(bpmn_model_id, scenario_id)
    seed = experiment.workspace.seed
    if seed is None:
        raise ExperimentNotReady("Il workspace degli scenari non ha un seed comune: va salvato di nuovo l'AS-IS.")

    seeds = list(range(seed, seed + replications))
    sides: list[list[dict]] = []
    queued = False
    try:
        for scenario in (experiment.baseline, experiment.alternative):
            group = experiment.group(scenario)
            if [(run.get("request") or {}).get("seed") for run in group] == seeds and all(
                run.get("status") in {"completed", "pending"} for run in group
            ):
                sides.append(group)
                continue
            template = scenario_template_for_model(
                bpmn_model=experiment.model, current_bpmn_xml=scenario.drawing.bpmn_xml if scenario.drawing else None,
            )
            prepared = prepare_simulation_runs(
                bpmn_model=experiment.model, request=_request(experiment, scenario, template, replications)
            )
            queued = True
            sides.append([run for run, _, _ in prepared])
    finally:
        # Se la seconda parte non entra (coda piena), la prima e' gia' in coda:
        # gira comunque, e un rilancio uguale la ritrova.
        if queued:
            wake_simulation_worker()

    baseline_runs, alternative_runs = sides
    pending = sum(1 for run in [*baseline_runs, *alternative_runs] if run.get("status") == "pending")
    logger.info("esperimento %s/%s: %d ripetizioni, %d in coda", bpmn_model_id, scenario_id, replications, pending)
    return ExperimentStart(
        scenario_id=experiment.alternative.id,
        baseline_scenario=scenario_run_name(experiment.baseline),
        alternative_scenario=scenario_run_name(experiment.alternative),
        replications=replications,
        seed=seed,
        baseline_run_ids=[run["id"] for run in baseline_runs],
        alternative_run_ids=[run["id"] for run in alternative_runs],
        pending=pending,
        # Tutto gia' fatto: i gruppi riusati sono quelli che il verdetto legge.
        verdict=_verdict(experiment, "cycle") if pending == 0 and not queued else None,
    )
