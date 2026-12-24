"""Dal Simulation IR allo scenario JSON di Prosimos.

Il contratto di riferimento e' Prosimos 2.1.0 (spike G1). Le sezioni che la
1.2.6 non esegue - ``branch_rules``, ``event_attributes`` - compaiono solo se il
modello le usa: un modello senza regole produce lo stesso JSON che DeliR
mandava prima dell'IR, e gira su entrambi i motori.

Formati del motore che qui si rispettano (pix-framework):
- ``fix``: [valore]; ``expon``: [media, minimo, massimo];
- ``uniform``: [minimo, massimo]; ``norm``: [media, dev. std, minimo, massimo];
- ``lognorm`` e ``gamma``: [media, varianza, minimo, massimo];
- costo orario e probabilita' come stringhe, come le scriveva il builder.
"""

from __future__ import annotations

from backend.simulation.ir.model import (
    AttributeUpdate,
    Calendar,
    CalendarPeriod,
    Condition,
    Exponential,
    Fixed,
    Gamma,
    MIDNIGHT,
    LogNormal,
    Normal,
    Resource,
    SimulationModel,
    Uniform,
    WeekPeriod,
    is_end_of_day,
)

# Un'attesa non impostata: il caso prosegue subito, come prima di SIM-11d.
_NO_WAIT = {"distribution_name": "fix", "distribution_params": [{"value": 0}]}


def compile_for_prosimos(model: SimulationModel) -> dict:
    """Lo scenario Prosimos che esegue ``model``."""
    model = expand_shifts(model)
    fuzzy = model.availability == "probabilistic"
    calendars = {calendar.id: calendar for calendar in model.calendars}
    assigned: dict[str, list[str]] = {}
    for activity in model.activities:
        for assignment in activity.assignments:
            assigned.setdefault(assignment.resource_id, []).append(activity.element_id)

    payload: dict = {
        "resource_profiles": [
            {
                "id": pool.id,
                "name": pool.name,
                "resource_list": [
                    {
                        "id": resource.id,
                        "name": resource.name,
                        "cost_per_hour": str(float(resource.cost_per_hour)),
                        "amount": int(resource.amount),
                        "calendar": resource.calendar_id,
                        "assignedTasks": assigned.get(resource.id, []),
                    }
                    for resource in pool.resources
                ],
            }
            for pool in model.pools
        ],
        "arrival_time_distribution": distribution_params(model.arrival.interarrival),
        "arrival_time_calendar": [_period(p) for p in calendars[model.arrival.calendar_id].periods],
        "gateway_branching_probabilities": [
            {
                "gateway_id": gateway.element_id,
                "probabilities": [
                    {
                        "path_id": branch.flow_id,
                        "value": str(branch.probability),
                        **({"condition_id": _rule_id(gateway.element_id, branch.flow_id)} if branch.condition else {}),
                    }
                    for branch in gateway.branches
                ],
            }
            for gateway in model.gateways
        ],
        "task_resource_distribution": [
            {
                "task_id": activity.element_id,
                "resources": [
                    {"resource_id": assignment.resource_id, **distribution_params(assignment.duration)}
                    for assignment in activity.assignments
                ],
            }
            for activity in model.activities
        ],
        "resource_calendars": [
            _calendar(calendar, fuzzy=fuzzy)
            for calendar in _used_resource_calendars(model, calendars)
        ],
        "batch_processing": [],
        "case_attributes": [_case_attribute(attribute) for attribute in model.case_attributes],
    }

    if fuzzy:
        # CAL-01: il motore fuzzy di Prosimos legge le probabilita' per fascia e
        # divide la giornata in 1440 // granulo fasce: vuole minuti interi.
        payload["model_type"] = "FUZZY"
        payload["granule_size"] = {"value": model.granule_minutes, "time_unit": "MINUTES"}

    bands = model.arrival_bands()
    if bands:
        # Sezione DeliR, ignorata da Prosimos: il runner genera gli arrivi per fascia.
        payload["delir_arrival_bands"] = [
            {**_period(band), "meanSeconds": float(band.mean_seconds)} for band in bands
        ]
        payload["arrival_time_calendar"] = [_period(band) for band in bands]
        if model.arrival.band_attribute:
            payload["delir_arrival_band_attribute"] = model.arrival.band_attribute
        if model.arrival.months:
            # SIM-08b: il runner moltiplica il ritmo di ogni fascia per il fattore del mese.
            payload["delir_arrival_months"] = {str(m.month): m.factor for m in model.arrival.months}

    if model.waits:
        # SIM-11c: un evento intermedio rimasto nel BPMN aspetta questa durata.
        payload["event_distribution"] = [
            {"event_id": wait.element_id, **(distribution_params(wait.duration) if wait.duration else _NO_WAIT)}
            for wait in model.waits
        ]

    windows = {
        activity.element_id: [{**_period(window), "factor": window.factor} for window in activity.duration_windows]
        for activity in model.activities
        if activity.duration_windows
    }
    if windows:
        # Sezione DeliR, ignorata da Prosimos: il runner applica le fasce (SIM-33b).
        payload["delir_duration_windows"] = windows

    batches = {
        activity.element_id: {"days": list(activity.batch.days), "time": activity.batch.time}
        for activity in model.activities
        if activity.batch
    }
    if batches:
        # Sezione DeliR, ignorata da Prosimos: il runner tiene i casi fino al lotto (CORE-M7).
        payload["delir_batch_schedules"] = batches

    branch_rules = [
        {"id": _rule_id(gateway.element_id, branch.flow_id), "rules": _rules(branch.condition)}
        for gateway in model.gateways
        for branch in gateway.branches
        if branch.condition is not None
    ]
    if branch_rules:
        payload["branch_rules"] = branch_rules

    if model.attribute_updates:
        by_element: dict[str, list[dict]] = {}
        for update in model.attribute_updates:
            by_element.setdefault(update.element_id, []).append(_event_attribute(update))
        payload["event_attributes"] = [
            {"event_id": element_id, "attributes": attributes}
            for element_id, attributes in by_element.items()
        ]

    if model.priority_rules:
        payload["prioritisation_rules"] = [
            {"priority_level": rule.level, "rules": _rules(rule.condition)}
            for rule in sorted(model.priority_rules, key=lambda r: r.level)
        ]
    return payload


def _event_attribute(update: AttributeUpdate) -> dict:
    if update.options is not None:
        # SIM-31b: l'esito dell'attivita', una categoria scelta a ogni completamento.
        values = [{"key": option.value, "value": option.probability} for option in update.options]
        return {"name": update.name, "type": "discrete", "values": values}
    return {"name": update.name, "type": "expression", "values": update.expression}


def shift_id(resource_id: str, index: int) -> str:
    return f"{resource_id}__shift_{index + 1}"


def shift_name(name: str, index: int) -> str:
    # Il nome distingue il turno nel log e nei risultati: "Operatore · turno 2".
    return f"{name} · turno {index + 2}"


def expand_shifts(model: SimulationModel) -> SimulationModel:
    """SIM-30: ogni turno diventa una risorsa in piu' del pool, con le stesse attivita' e durate.

    Senza turni restituisce lo stesso modello.
    """
    if not any(resource.shifts for resource in model.resources().values()):
        return model
    pools = []
    extra: dict[str, list[str]] = {}
    for pool in model.pools:
        resources = []
        for resource in pool.resources:
            resources.append(resource.model_copy(update={"shifts": ()}))
            for index, shift in enumerate(resource.shifts):
                resources.append(Resource(
                    id=shift_id(resource.id, index), name=shift_name(resource.name, index),
                    cost_per_hour=resource.cost_per_hour, amount=shift.amount, calendar_id=shift.calendar_id,
                    provenance=shift.provenance or resource.provenance,
                ))
                extra.setdefault(resource.id, []).append(shift_id(resource.id, index))
        pools.append(pool.model_copy(update={"resources": tuple(resources)}))
    activities = tuple(
        activity.model_copy(update={"assignments": tuple(
            copy
            for assignment in activity.assignments
            for copy in (assignment, *(
                assignment.model_copy(update={"resource_id": shift}) for shift in extra.get(assignment.resource_id, [])
            ))
        )})
        for activity in model.activities
    )
    expanded = model.model_copy(update={"pools": tuple(pools), "activities": activities})
    # Rivalidato: un id di turno che collide con una risorsa esistente deve fallire qui.
    return SimulationModel.model_validate(expanded.model_dump())


def distribution_params(distribution) -> dict:
    """Una distribuzione dell'IR nel formato ``distribution_name``/``distribution_params``."""
    if isinstance(distribution, Fixed):
        name, values = "fix", [distribution.value]
    elif isinstance(distribution, Exponential):
        name, values = "expon", [distribution.mean, distribution.minimum, distribution.maximum]
    elif isinstance(distribution, Uniform):
        name, values = "uniform", [distribution.minimum, distribution.maximum]
    elif isinstance(distribution, Normal):
        name, values = "norm", [distribution.mean, distribution.std, distribution.minimum, distribution.maximum]
    elif isinstance(distribution, LogNormal):
        name, values = "lognorm", [distribution.mean, distribution.variance, distribution.minimum, distribution.maximum]
    elif isinstance(distribution, Gamma):
        name, values = "gamma", [distribution.mean, distribution.variance, distribution.minimum, distribution.maximum]
    else:  # pragma: no cover - l'unione discriminata non ne ammette altre
        raise TypeError(f"distribuzione non compilabile: {distribution!r}")
    return {"distribution_name": name, "distribution_params": [{"value": float(v)} for v in values]}


def _used_resource_calendars(model: SimulationModel, calendars: dict[str, Calendar]) -> list[Calendar]:
    # Solo i calendari che una risorsa usa, nell'ordine in cui compaiono: quello
    # degli arrivi va nella sua sezione, non fra le risorse.
    used: list[str] = []
    for resource in model.resources().values():
        if resource.calendar_id not in used:
            used.append(resource.calendar_id)
    return [calendars[calendar_id] for calendar_id in used]


def _calendar(calendar: Calendar, *, fuzzy: bool = False) -> dict:
    payload = {
        "id": calendar.id,
        "name": calendar.name,
        "time_periods": [_slot(period) if fuzzy else _period(period) for period in calendar.periods],
    }
    if fuzzy:
        # Prosimos legge entrambe le sezioni di un calendario FUZZY.
        payload["workload_ratio"] = [_slot(period) for period in calendar.workload]
    return payload


def _period(period: WeekPeriod) -> dict:
    return {
        "from": period.from_day,
        "to": period.to_day,
        "beginTime": period.begin,
        "endTime": period.end,
    }


def _slot(period: CalendarPeriod) -> dict:
    """Una fascia di un calendario FUZZY, come la scrive SIMOD."""
    return {
        **_period(period),
        # Il motore fuzzy legge 23:59:59 come la fascia prima e perderebbe l'ultima.
        "endTime": MIDNIGHT if is_end_of_day(period.end) else period.end,
        "probability": period.probability,
    }


def _case_attribute(attribute) -> dict:
    if attribute.options is not None:
        return {
            "name": attribute.name,
            "type": "discrete",
            "values": [{"key": option.value, "value": option.probability} for option in attribute.options],
        }
    return {"name": attribute.name, "type": "continuous", "values": distribution_params(attribute.distribution)}


def _rules(condition: Condition) -> list[list[dict]]:
    return [
        [{"attribute": rule.attribute, "comparison": rule.operator, "value": _rule_value(rule.value)} for rule in group]
        for group in condition.any_of
    ]


def _rule_value(value: str | float) -> str:
    # Il motore confronta come numero quando puo'; "5000" si legge meglio di "5000.0".
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _rule_id(gateway_id: str, flow_id: str) -> str:
    return f"{gateway_id}::{flow_id}"
