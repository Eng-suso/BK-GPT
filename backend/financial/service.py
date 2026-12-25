"""L'impatto economico di un processo: si salva, si ricalcola, si propone da log, fonti e simulazioni."""

from __future__ import annotations

import hashlib
from dataclasses import asdict

from sqlalchemy.exc import IntegrityError

from backend.eventlog import storage as eventlog_storage
from backend.eventlog import workbench
from backend.eventlog.bpmn_match import normalize
from backend.eventlog.service import latest_mapped, mapped_log
from backend.financial import from_log, from_sources
from backend.financial.impact import Amount, Inefficiency, assess
from backend.schemas.financial_impact import (
    BandResponse,
    FinancialImpactResponse,
    FinancialInputs,
    ItemImpactResponse,
    LogEvidenceResponse,
    LogInefficienciesResponse,
    SaveFinancialImpactRequest,
    ScenarioEffectResponse,
    ScenarioEffectsResponse,
    SourcesInefficienciesResponse,
    TotalsResponse,
)
from backend.simulation.experiment_runner import ExperimentNotReady, scenario_verdict
from backend.simulation.parameter_proposals import week_windows
from backend.simulation.scenarios import get_scenario_workspace, scenario_run_name
from backend.simulation.service import process_claims
from backend.workspace_database import get_process, now_iso, tenant_id, tenant_row
from backend.workspace_storage import WorkspaceFinancialImpact, WorkspaceProcess, workspace_connection


class ProcessNotFound(LookupError):
    pass


class ImpactChanged(ValueError):
    """Qualcun altro ha salvato nel frattempo."""

    def __init__(self) -> None:
        super().__init__("I valori sono stati cambiati da un'altra finestra o da un collega: ricarica prima di salvare.")


# --- Salvataggio e calcolo ------------------------------------------------------


def impact_of(process_id: str) -> FinancialImpactResponse:
    """Raises: ``ProcessNotFound`` se il processo non e' nel tenant."""
    with workspace_connection() as session:
        if tenant_row(session, WorkspaceProcess, process_id) is None:
            raise ProcessNotFound(process_id)
        row = tenant_row(session, WorkspaceFinancialImpact, process_id)
        if row is None:
            return _computed(FinancialInputs(), 0, None)
        return _computed(FinancialInputs.model_validate_json(row.impact_json), row.revision, row.updated_at)


def save(process_id: str, request: SaveFinancialImpactRequest) -> FinancialImpactResponse:
    """Sostituisce le voci del processo.

    Raises:
        ProcessNotFound: il processo non esiste nel tenant.
        ImpactChanged: ``revision`` non e' piu' quella salvata.
    """
    inputs = FinancialInputs(items=request.items, yearly_cases=request.yearly_cases, hours_per_person=request.hours_per_person)
    at = now_iso()
    try:
        with workspace_connection() as session:
            if tenant_row(session, WorkspaceProcess, process_id) is None:
                raise ProcessNotFound(process_id)
            # Bloccata fino al commit: due salvataggi insieme leggerebbero la stessa versione.
            row = session.get(WorkspaceFinancialImpact, process_id, with_for_update=True)
            if request.revision != (row.revision if row else 0):
                raise ImpactChanged
            if row is None:
                row = WorkspaceFinancialImpact(process_id=process_id, tenant_id=tenant_id())
                session.add(row)
            row.impact_json = inputs.model_dump_json(exclude_defaults=True)
            row.revision = request.revision + 1
            row.updated_at = at
    except IntegrityError as exc:
        # Due primi salvataggi insieme: ha vinto l'altro.
        raise ImpactChanged from exc
    return _computed(inputs, request.revision + 1, at)


def _computed(inputs: FinancialInputs, revision: int, updated_at: str | None) -> FinancialImpactResponse:
    impact = assess(inputs.items, hours_per_person=inputs.hours_per_person)
    return FinancialImpactResponse(
        items=inputs.items,
        yearly_cases=inputs.yearly_cases,
        hours_per_person=inputs.hours_per_person,
        revision=revision,
        updated_at=updated_at,
        results=[ItemImpactResponse.model_validate(asdict(item)) for item in impact.items],
        totals=TotalsResponse.model_validate(asdict(impact.totals)),
    )


# --- Dall'event log ---------------------------------------------------------------


def from_event_log(process_id: str) -> LogInefficienciesResponse:
    """Le voci che l'ultimo log analizzato mostra, con i valori che si possono misurare.

    Raises:
        ProcessNotFound: il processo non esiste nel tenant.
        ValueError: il log non si legge, o copre un periodo troppo breve.
    """
    logs = eventlog_storage.list_event_logs(process_id)
    if logs is None:
        raise ProcessNotFound(process_id)
    latest = latest_mapped(logs)
    if latest is None:
        return LogInefficienciesResponse()
    log, file, mapping = mapped_log(latest.id)
    found = workbench.run(file, mapping, from_log.find, windows=week_windows(None))
    rates = _confirmed_rates(process_id)

    def measured(value: float | None) -> Amount | None:
        return None if value is None else Amount(value=round(value, 4), origin="measured", source=log.titled())

    items = [(_id(candidate), candidate) for candidate in found.candidates]
    return LogInefficienciesResponse(
        event_log_id=log.id,
        event_log_name=log.titled(),
        cases=found.cases,
        since=found.since,
        until=found.until,
        short_period=found.short_period,
        yearly_cases=measured(found.yearly_cases),
        items=[
            Inefficiency(
                id=key,
                name=candidate.activity[:200],
                activity=candidate.activity[:500],
                kind=candidate.kind,
                source="event_log",
                occurrences=measured(candidate.yearly),
                work_minutes=measured(candidate.work_minutes),
                hourly_cost=rates.get(normalize(candidate.activity)),
            )
            for key, candidate in items
        ],
        evidence=[
            LogEvidenceResponse(
                id=key, cases=candidate.cases, share=candidate.share, observed=candidate.observed,
                timed=candidate.timed, extra_seconds=candidate.extra_seconds,
            )
            for key, candidate in items
        ],
    )


def _id(candidate: from_log.Candidate) -> str:
    return f"log-{hashlib.sha256(f'{candidate.kind}\n{candidate.activity}'.encode()).hexdigest()[:20]}"


def _confirmed_rates(process_id: str) -> dict[str, Amount]:
    """Il costo orario di chi svolge ogni attivita', dai ruoli che il consulente ha confermato nello scenario di oggi.

    Un predefinito mai confermato non e' un dato: resta da chiedere.
    """
    process = get_process(process_id)
    baseline = get_scenario_workspace(process["bpmn_model_id"]).baseline if process else None
    if process is None or baseline is None:
        return {}
    rates: dict[str, Amount] = {}
    for role in baseline.draft.get("resources") or []:
        cost = role.get("costPerHour")
        if role.get("parametersConfirmed") is False or isinstance(cost, bool) or not isinstance(cost, int | float) or not 0 < cost < 1e6:
            continue
        rates[role.get("id")] = Amount(value=cost, origin="scenario", source=str(role.get("name") or "")[:300])
    tasks = baseline.draft.get("tasks") or {}
    names = _activity_names(process["bpmn_model_id"])
    return {
        normalize(name): rates[role] for element, name in names.items()
        if (role := (tasks.get(element) or {}).get("resourceId")) in rates
    }


def _activity_names(bpmn_model_id: str) -> dict[str, str]:
    from backend.simulation.engine import get_engine
    from backend.simulation.scenario_builder import describe_scenario_template
    from backend.workspace_database import get_bpmn_model

    xml = (get_bpmn_model(bpmn_model_id) or {}).get("xml") or ""
    if not xml.strip():
        return {}
    template = describe_scenario_template(get_engine().prepare_bpmn(xml), source_bpmn_xml=xml)
    return {task.element_id: task.name for task in template.tasks}


# --- Da interviste e documenti ------------------------------------------------------


def from_project_sources(process_id: str) -> SourcesInefficienciesResponse:
    """Le inefficienze raccontate nelle fonti del progetto. Non salva nulla.

    Raises:
        ProcessNotFound: il processo non esiste nel tenant.
        SourcesUnavailable, SourcesFailed: come ``from_sources.read``.
    """
    process = get_process(process_id)
    if process is None:
        raise ProcessNotFound(process_id)
    names, claims = process_claims(process_id)
    if not claims:
        return SourcesInefficienciesResponse(sources=len(names), yearly_cases=None, shares_without_cases=0, items=[])
    activities = list(dict.fromkeys(name for name in _activity_names(process["bpmn_model_id"]).values() if name))
    chosen = from_sources.chosen(claims)
    found = from_sources.build(
        from_sources.read(process_id, activities, chosen), activities, chosen, names,
        known_cases=impact_of(process_id).yearly_cases,
    )
    return SourcesInefficienciesResponse(
        sources=len(names), yearly_cases=found.yearly_cases, shares_without_cases=found.shares_without_cases, items=found.items
    )


# --- Dalle simulazioni --------------------------------------------------------------


def scenario_effects(process_id: str) -> ScenarioEffectsResponse:
    """Il costo annuo di ogni alternativa contro l'AS-IS, dalle simulazioni di oggi e dai casi in un anno.

    Raises: ``ProcessNotFound``.
    """
    process = get_process(process_id)
    if process is None:
        raise ProcessNotFound(process_id)
    workspace = get_scenario_workspace(process["bpmn_model_id"])
    if not workspace.alternatives:
        return ScenarioEffectsResponse(status="no_scenarios")
    cases = impact_of(process_id).yearly_cases
    return ScenarioEffectsResponse(
        status="ready",
        effects=[_effect(process["bpmn_model_id"], item.id, scenario_run_name(item), cases) for item in workspace.alternatives],
    )


def _effect(bpmn_model_id: str, scenario_id: int, name: str, cases: Amount | None) -> ScenarioEffectResponse:
    try:
        cost = scenario_verdict(bpmn_model_id, scenario_id, "costPerCase").primary
    except ExperimentNotReady as exc:
        return ScenarioEffectResponse(scenario_id=scenario_id, name=name, unavailable=str(exc))
    yearly = None
    if cases is not None:
        volumes = [cases.value if edge is None else edge for edge in (cases.low, cases.high)]
        # Il risparmio e' il contrario della differenza di costo; ai bordi conta anche il segno.
        corners = [saving * volume for saving in (-cost.high, -cost.low) for volume in volumes]
        yearly = BandResponse(low=min(corners), value=-cost.delta * cases.value, high=max(corners))
    return ScenarioEffectResponse(
        scenario_id=scenario_id, name=name, baseline_cost=cost.baseline, alternative_cost=cost.alternative,
        yearly=yearly, outcome=cost.outcome,
    )
