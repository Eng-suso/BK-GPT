"""Una proposta To-Be disegnata diventa uno scenario da simulare.

Il disegno e' quello della proposta. I passi rimasti tengono i valori di oggi; per i passi
e le scelte che oggi non ci sono nessun dato puo' dire quanto durano o quanto spesso
capitano: li dice il consulente, e senza le sue risposte lo scenario non nasce. Altrimenti
il risultato dipenderebbe da un tempo che nessuno ha scelto.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.schemas.simulation import ScenarioTemplateGateway, ScenarioTemplateResponse, ScenarioTemplateTask, ScenarioTemplateWait
from backend.schemas.simulation_scenarios import (
    CreateScenarioRequest,
    ScenarioPatchOp,
    SimulationScenarioWorkspaceResponse,
    UpdateScenarioRequest,
)
from backend.simulation.engine import get_engine
from backend.simulation.scenario_builder import describe_scenario_template
from backend.simulation.scenario_patch import apply_scenario_patch
from backend.simulation.scenarios import bpmn_fingerprint, create_scenario, get_scenario_workspace
from backend.workspace_services.impact_review import ReviewNotFound, proposal_drawing


@dataclass(frozen=True, slots=True)
class NewElements:
    """I passi, le scelte e le attese del disegno nuovo che quello di oggi non ha."""

    tasks: tuple[ScenarioTemplateTask, ...]
    gateways: tuple[ScenarioTemplateGateway, ...]
    waits: tuple[ScenarioTemplateWait, ...]


def new_elements(today: ScenarioTemplateResponse, proposed: ScenarioTemplateResponse) -> NewElements:
    """Una scelta con un'uscita nuova e' nuova: le sue percentuali di oggi non bastano piu'."""
    tasks, waits = {task.element_id for task in today.tasks}, {wait.element_id for wait in today.waits}
    branches = {gateway.element_id: {branch.flow_id for branch in gateway.branches} for gateway in today.gateways}
    return NewElements(
        tasks=tuple(task for task in proposed.tasks if task.element_id not in tasks),
        gateways=tuple(
            gateway for gateway in proposed.gateways
            # Una scadenza decide da sola: la quota viene dalla durata dell'attivita'.
            if gateway.escalation is None
            and not {branch.flow_id for branch in gateway.branches} <= branches.get(gateway.element_id, set())
        ),
        # Un timer porta la sua durata nel disegno: e' gia' una risposta.
        waits=tuple(wait for wait in proposed.waits if wait.element_id not in waits and wait.seconds is None),
    )


def unanswered(new: NewElements, draft: dict[str, Any]) -> list[str]:
    """I nomi degli elementi nuovi di cui la bozza non dice ancora il valore."""
    tasks, gateways, rules = (draft.get(key) or {} for key in ("tasks", "gateways", "gatewayRules"))
    missing = [task.name or task.element_id for task in new.tasks if not isinstance(tasks.get(task.element_id), dict)]
    for gateway in new.gateways:
        flows = {branch.flow_id for branch in gateway.branches}
        if not any(flows <= set(values.get(gateway.element_id) or {}) for values in (gateways, rules)):
            missing.append(gateway.name or gateway.element_id)
    waits = draft.get("waits") or {}
    return missing + [wait.name for wait in new.waits if not isinstance(waits.get(wait.element_id), dict)]


def create_from_proposal(model: dict[str, Any], request: CreateScenarioRequest) -> SimulationScenarioWorkspaceResponse:
    """Lo scenario che simula il disegno della proposta.

    Raises:
        ValueError: la proposta non c'e', parte da un disegno che non e' piu' quello di oggi,
            o manca la risposta su un elemento nuovo.
    """
    assert request.proposal_id is not None
    try:
        proposed_xml, today_xml, fresh = proposal_drawing(model["process_id"], request.proposal_id)
    except ReviewNotFound as exc:
        raise ValueError(str(exc)) from exc
    base = bpmn_fingerprint(today_xml)
    if not fresh or not today_xml or base is None:
        raise ValueError("Il processo di oggi è cambiato dopo questa proposta: aggiorna la proposta prima di simularla.")
    baseline = get_scenario_workspace(model["id"]).baseline
    if baseline is None:
        raise ValueError("Prima serve l'AS-IS: salva lo scenario attuale.")
    _check_answers(baseline.draft, request.patch, today_xml, proposed_xml)
    return create_scenario(model["id"], request, bpmn_xml=proposed_xml, base_fingerprint=base)


def check_update(model: dict[str, Any], scenario_id: int, request: UpdateScenarioRequest) -> None:
    """Una modifica non puo' togliere le risposte sugli elementi nuovi. Raises: ``ValueError``."""
    workspace = get_scenario_workspace(model["id"])
    scenario = next((item for item in workspace.alternatives if item.id == scenario_id), None)
    if request.patch is None or workspace.baseline is None or scenario is None or scenario.drawing is None or not model.get("xml"):
        return
    _check_answers(workspace.baseline.draft, request.patch, model["xml"], scenario.drawing.bpmn_xml)


def _check_answers(baseline: dict[str, Any], patch: list[ScenarioPatchOp], today_xml: str, proposed_xml: str) -> None:
    draft, _ = apply_scenario_patch(baseline, [op.model_dump(mode="json", exclude_none=True) for op in patch])
    missing = unanswered(new_elements(template_of(today_xml), template_of(proposed_xml)), draft)
    if missing:
        raise ValueError("Manca il valore di ciò che oggi non esiste: " + ", ".join(f"«{name}»" for name in missing) + ".")


def template_of(xml: str) -> ScenarioTemplateResponse:
    """Attivita', scelte e risorse di un disegno, con gli id che il motore simula."""
    return describe_scenario_template(get_engine().prepare_bpmn(xml), source_bpmn_xml=xml)
