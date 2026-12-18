"""GT-01: il To-Be di un intervento, cioe' l'azienda modificata che DeliR non vede mai.

``apply(company, intervention)`` restituisce una ``Company`` nuova; simulata con gli stessi semi
dell'As-Is (``simpy_generator``: common random numbers) da' l'effetto vero dell'intervento.
"""

from __future__ import annotations

from dataclasses import replace

from tests.simulation.benchmark.ground_truth.company import (
    And,
    Calendar,
    Company,
    Intervention,
    Loop,
    Node,
    Resource,
    Sequence,
    Xor,
)


def apply(company: Company, intervention: Intervention) -> Company:
    match intervention.kind:
        case "staffing":
            return _staffing(company, intervention.pool, intervention.added_resources)
        case "automation":
            activities = tuple(
                replace(a, service=replace(a.service, mean=a.service.mean * intervention.service_factor))
                if a.id == intervention.activity else a
                for a in company.activities
            )
            if activities == company.activities:
                raise ValueError(f"{company.id}: attivita' {intervention.activity} sconosciuta")
            return replace(company, activities=activities)
        case "capacity":
            if intervention.added_capacity:
                resources = tuple(
                    replace(r, capacity=r.capacity + intervention.added_capacity) if r.pool == intervention.pool else r
                    for r in company.resources
                )
                return replace(company, resources=resources)
            return _longer_hours(company, intervention.pool, intervention.added_hours)
        case "routing":
            process = _reroute(company.process, intervention)
            if process == company.process:
                raise ValueError(f"{company.id}: nodo {intervention.node} sconosciuto o invariato")
            return replace(company, process=process)


def _staffing(company: Company, pool: str, added: int) -> Company:
    model = next((r for r in company.resources if r.pool == pool), None)
    if model is None or added < 1:
        raise ValueError(f"{company.id}: nessuna risorsa da affiancare in {pool}")
    prefix = model.id.rsplit("_", 1)[0]
    new = tuple(Resource(f"{prefix}_nuovo_{k + 1}", pool, model.calendar, model.capacity) for k in range(added))
    return replace(company, resources=company.resources + new)


def _longer_hours(company: Company, pool: str, hours: float) -> Company:
    """Ogni giornata di lavoro del gruppo finisce ``hours`` ore piu' tardi (al massimo a mezzanotte)."""
    used = {r.calendar for r in company.resources if r.pool == pool}
    extended: dict[str, Calendar] = {}
    for calendar in company.calendars:
        if calendar.id not in used:
            continue
        last = {day: max(end for d, _, end in calendar.shifts if d == day) for day, _, _ in calendar.shifts}
        shifts = tuple(
            (day, begin, min(end + hours, 24.0) if end == last[day] else end) for day, begin, end in calendar.shifts
        )
        extended[calendar.id] = Calendar(f"{calendar.id}_esteso", shifts)
    if not extended:
        raise ValueError(f"{company.id}: il gruppo {pool} non ha risorse")
    resources = tuple(
        replace(r, calendar=extended[r.calendar].id) if r.pool == pool else r for r in company.resources
    )
    return replace(company, resources=resources, calendars=company.calendars + tuple(extended.values()))


def _reroute(node: Node, intervention: Intervention) -> Node:
    match node:
        case Loop(node_id, body, repeat, redo):
            if node_id == intervention.node:
                return Loop(node_id, body, intervention.repeat, redo)
            return Loop(node_id, _reroute(body, intervention), repeat, None if redo is None else _reroute(redo, intervention))
        case Xor(node_id, branches):
            if node_id == intervention.node:
                if len(intervention.branches) != len(branches):
                    raise ValueError(f"{node_id}: servono {len(branches)} probabilita'")
                return Xor(node_id, tuple((p, b) for p, (_, b) in zip(intervention.branches, branches, strict=True)))
            return Xor(node_id, tuple((p, _reroute(b, intervention)) for p, b in branches))
        case Sequence(children):
            return Sequence(tuple(_reroute(c, intervention) for c in children))
        case And(children):
            return And(tuple(_reroute(c, intervention) for c in children))
        case _:
            return node
