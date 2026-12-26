"""Che cosa cambia intorno a un disegno To-Be: le regole del processo e i processi a valle.

Tempi e costi li dicono gia' i run. Qui si aggiunge quello che un run da solo non dice:

- **le regole** di compliance del consulente (``eventlog.rules``), ricontrollate sui casi
  simulati di oggi e della proposta. Dove una simulazione non puo' saperlo (chi fa il lavoro,
  quanto vale una pratica) lo si dice, invece di dare un verde che non c'e';
- **i processi a valle**, seguendo i passaggi che i dati mostrano (``eventlog.process_links``).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from backend.eventlog import compliance, process_links, storage
from backend.eventlog.bpmn_match import normalize
from backend.eventlog.fidelity import simulated_log
from backend.eventlog.model import EventLog
from backend.eventlog.rules import Outcome, Rule, count_outcomes
from backend.schemas.drawing_effects import (
    DownstreamProcessResponse,
    DownstreamResponse,
    RuleEffectResponse,
    RuleEffectsResponse,
    RuleStatus,
)
from backend.schemas.eventlog import ProcessLinkResponse
from backend.schemas.simulation import ScenarioTemplateResponse
from backend.simulation.drawings import template_of
from backend.simulation.scenarios import ScenarioNotFound, bpmn_fingerprint, get_scenario_workspace
from backend.simulation.storage import get_simulation_run
from backend.workspace_database import get_process, get_project, list_client_processes, rejected_handoffs

#: Le peggiori prima: e' l'ordine in cui il consulente le legge.
STATUSES: tuple[RuleStatus, ...] = ("broken", "idle", "condition", "people", "objects", "not_drawn", "as_today", "kept")
#: Sotto questo scarto la differenza fra due quote di casi puo' essere solo il caso (95%).
_CHANCE = 1.96


@dataclass(frozen=True, slots=True)
class Share:
    """I casi simulati a cui la regola si applica, e quanti la violano."""

    violated: int
    cases: int


@dataclass(frozen=True, slots=True)
class RuleEffect:
    status: RuleStatus
    today: Share | None = None
    proposed: Share | None = None


type StepNames = Callable[[str], str | None]


def rule_effect(rule: Rule, today: EventLog, proposed: EventLog, *, in_today: StepNames, in_proposed: StepNames) -> RuleEffect:
    """L'esito di una regola oggi e nella proposta.

    ``in_today`` e ``in_proposed`` dicono come si chiama un passo della regola in ciascun
    disegno, ``None`` se non c'e'. Un passo tolto dalla proposta non e' un errore: e' l'effetto.
    """
    if rule.about_objects or rule.kind == "not_while":
        return RuleEffect("objects")
    now, then = _renamed(rule, in_today), _renamed(rule, in_proposed)
    if any(name is None for name in (in_today(step) for step in _steps(rule))):
        return RuleEffect("not_drawn")
    before, after = _share(count_outcomes(today, now)), _share(count_outcomes(proposed, then))
    return RuleEffect(_status(rule, before, after), before, after)


def _status(rule: Rule, before: Share, after: Share) -> RuleStatus:
    if not after.cases:
        return "idle" if before.cases else "kept"
    if not after.violated:
        return "kept"
    if rule.kind == "different_people":
        return "people"
    if not _more(before, after):
        return "as_today"
    return "condition" if rule.when else "broken"


def _more(before: Share, after: Share) -> bool:
    """Se la proposta viola piu' di oggi, oltre quello che puo' fare il caso."""
    if not before.violated:
        return True
    one, other = before.violated / before.cases, after.violated / after.cases
    pooled = (before.violated + after.violated) / (before.cases + after.cases)
    spread = math.sqrt(pooled * (1 - pooled) * (1 / before.cases + 1 / after.cases))
    return other - one > _CHANCE * spread


def _share(counts: Mapping[Outcome, int]) -> Share:
    return Share(violated=counts.get("violated", 0), cases=sum(counts.values()) - counts.get("not_applicable", 0))


def _steps(rule: Rule) -> list[str]:
    return [step for step in (rule.step, rule.other) if step is not None]


def _renamed(rule: Rule, names: StepNames) -> Rule:
    # Un nome che nessun passo puo' avere: il passo tolto non si confonde con un altro.
    def named(step: str) -> str:
        return names(step) or f"\0{step}"

    return rule.model_copy(update={"step": named(rule.step) if rule.step else None, "other": named(rule.other) if rule.other else None})


@dataclass(frozen=True, slots=True)
class Reached:
    """Un processo a valle e il passaggio da cui ci si arriva; ``steps`` = quanti passaggi piu' in la'."""

    link: ProcessLinkResponse
    steps: int


def downstream(process_id: str, links: Iterable[ProcessLinkResponse]) -> list[Reached]:
    """I processi che vengono dopo, seguendo solo i passaggi diretti e con un verso chiaro."""
    following: dict[str, list[ProcessLinkResponse]] = {}
    for link in links:
        if link.order == "clear" and link.through is None:
            following.setdefault(link.from_process_id, []).append(link)
    seen, frontier, found = {process_id}, [process_id], []
    distance = 0
    while frontier:
        distance += 1
        reached = [link for one in frontier for link in following.get(one, []) if link.to_process_id not in seen]
        frontier = []
        for link in reached:
            if link.to_process_id not in seen:
                seen.add(link.to_process_id)
                frontier.append(link.to_process_id)
                found.append(Reached(link, distance))
    return found


# --------------------------------------------------------------------------- #
# Per uno scenario salvato
# --------------------------------------------------------------------------- #


def scenario_rules(model: dict[str, Any], scenario_id: int, *, today_run_id: int, run_id: int) -> RuleEffectsResponse:
    """Le regole del processo sui casi simulati di oggi e dello scenario.

    Raises:
        ScenarioNotFound: lo scenario non c'e'.
        ValueError: un run non e' di questi scenari, non e' finito o ha simulato un altro disegno.
    """
    workspace = get_scenario_workspace(model["id"])
    scenario = next((item for item in workspace.alternatives if item.id == scenario_id), None)
    if scenario is None or workspace.baseline is None:
        raise ScenarioNotFound("Scenario non trovato.")
    saved = compliance.rules_of(model["process_id"])
    if not saved.rules:
        return RuleEffectsResponse(rules=[])
    today_xml = model.get("xml") or ""
    proposed_xml = scenario.drawing.bpmn_xml if scenario.drawing else today_xml
    today = _log_of(model, workspace.baseline.id, today_run_id, today_xml)
    proposed = _log_of(model, scenario.id, run_id, proposed_xml)
    today_steps, proposed_steps = template_of(today_xml), template_of(proposed_xml)
    matched = _matched_ids(model["process_id"])
    drawn = _step_ids(matched, today_steps)
    kept = _kept_ids(today_steps, proposed_steps)
    apart = {element for element in matched.values() if element}
    counted_today = _counted_ids(today_steps, apart)
    counted_proposed = _counted_ids(proposed_steps, {kept[element] for element in apart if element in kept})
    today, proposed = _relabelled(today, counted_today), _relabelled(proposed, counted_proposed)

    def in_today(step: str) -> str | None:
        element = drawn(step)
        return counted_today[element] if element else None

    def in_proposed(step: str) -> str | None:
        element = kept.get(drawn(step) or "")
        return counted_proposed[element] if element else None

    effects = [(rule, rule_effect(rule.rule, today, proposed, in_today=in_today, in_proposed=in_proposed)) for rule in saved.rules]
    effects.sort(key=lambda item: STATUSES.index(item[1].status))
    return RuleEffectsResponse(rules=[
        RuleEffectResponse(
            **rule.model_dump(), status=effect.status,
            today_violated=effect.today.violated if effect.today else None, today_cases=effect.today.cases if effect.today else None,
            proposed_violated=effect.proposed.violated if effect.proposed else None,
            proposed_cases=effect.proposed.cases if effect.proposed else None,
        )
        for rule, effect in effects
    ])


def _log_of(model: dict[str, Any], scenario_id: int, run_id: int, xml: str) -> EventLog:
    run = get_simulation_run(run_id)
    request = (run or {}).get("request") or {}
    if run is None or run["bpmn_model_id"] != model["id"] or (request.get("workspace_scenario") or {}).get("id") != scenario_id:
        raise ValueError("La simulazione non è di questo scenario.")
    if run["status"] != "completed":
        raise ValueError("La simulazione non è ancora finita.")
    if request.get("bpmn_fingerprint") != bpmn_fingerprint(xml):
        raise ValueError("La simulazione è di un altro disegno: rilanciala.")
    return simulated_log(run, run_id, {}, whole=True)


def _matched_ids(process_id: str) -> dict[str, str | None]:
    """Le attivita' del log reale in uso e i loro id nel disegno, come le ha abbinate il consulente."""
    used = storage.logs_in_use([process_id]).get(process_id)
    analysis = storage.get_analysis(used[0].id) if used else None
    return {match.activity: match.element_id for match in analysis.activities.matches} if analysis else {}


def _step_ids(matched: Mapping[str, str | None], today: ScenarioTemplateResponse) -> StepNames:
    """Il passo del log e l'attivita' del disegno: come li ha abbinati il consulente, altrimenti per nome uguale."""
    elements = {task.element_id for task in today.tasks}
    named: dict[str, str] = {}
    for task in today.tasks:
        named.setdefault(normalize(task.name), task.element_id)

    def element_of(step: str) -> str | None:
        element = matched.get(step)
        return element if element in elements else named.get(normalize(step))

    return element_of


def _kept_ids(today: ScenarioTemplateResponse, proposed: ScenarioTemplateResponse) -> dict[str, str]:
    """Le attivita' di oggi nella proposta: con lo stesso id, o ridisegnate con lo stesso nome."""
    ids = {task.element_id for task in proposed.tasks}
    named: dict[str, str] = {}
    for task in proposed.tasks:
        named.setdefault(normalize(task.name), task.element_id)
    return {
        task.element_id: found for task in today.tasks
        if (found := task.element_id if task.element_id in ids else named.get(normalize(task.name)))
    }


def _counted_ids(template: ScenarioTemplateResponse, apart: set[str]) -> dict[str, str]:
    """L'id con cui una regola conta ogni attivita'.

    Una regola chiama un passo per nome: le omonime contano insieme, con l'id della prima.
    Restano separate se il log reale le distingue (``apart``: gli id che ha abbinato).
    """
    twins: dict[str, list[str]] = {}
    for task in template.tasks:
        twins.setdefault(normalize(task.name), []).append(task.element_id)
    return {
        element: element if len(apart.intersection(ids)) > 1 else ids[0]
        for ids in twins.values() for element in ids
    }


def _relabelled(log: EventLog, ids: Mapping[str, str]) -> EventLog:
    return replace(log, events=tuple(replace(event, activity=ids.get(event.activity, event.activity)) for event in log.events))


def process_downstream(process_id: str) -> DownstreamResponse:
    """I processi dell'azienda che ricevono i casi di questo, con quanto si aspetta fra l'uno e l'altro."""
    process = get_process(process_id)
    project = get_project(process["project_id"]) if process else None
    if project is None:
        return DownstreamResponse(processes=[])
    client_id = project["client_id"]
    names = {item["id"]: item["name"] for item in list_client_processes(client_id)}
    # Un passaggio che il consulente ha rifiutato non porta l'effetto di una proposta piu' avanti.
    rejected = rejected_handoffs(client_id)
    return DownstreamResponse(processes=[
        DownstreamProcessResponse(
            process_id=item.link.to_process_id, name=names[item.link.to_process_id],
            from_name=names[item.link.from_process_id], steps=item.steps,
            linked=item.link.received.linked, after=item.link.after, wait=item.link.wait,
        )
        for item in downstream(process_id, (
            link for link in process_links.company_links(client_id).links
            if (link.from_process_id, link.to_process_id) not in rejected
        ))
    ])
