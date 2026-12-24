"""Dalla richiesta di oggi (``CreateSimulationRunRequest``) al Simulation IR.

E' il ponte: la UI manda medie, le sei distribuzioni di Prosimos 2.1 con i loro
parametri facoltativi, una risorsa per attivita' e i calendari delle risorse;
qui diventano un modello esplicito: cio' che il consulente ha cambiato e'
marcato ``manual``, le assunzioni del builder storico restano visibili e senza
provenienza. Senza parametri e calendari nuovi il risultato
compilato e' identico allo scenario che il builder produceva (test di
equivalenza).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

from pydantic import ValidationError

from backend.simulation.ir.model import (
    Activity,
    Arrival,
    ArrivalBand,
    Assignment,
    AttributeUpdate,
    Branch,
    Calendar,
    CalendarPeriod,
    DiscreteOption,
    Distribution,
    DurationByAttribute,
    DurationVariant,
    BatchSchedule,
    DurationWindow,
    Exponential,
    Fixed,
    Gamma,
    Gateway,
    LogNormal,
    MonthFactor,
    Normal,
    Provenance,
    Resource,
    ResourcePool,
    ResourceShift,
    Rework,
    SimulationModel,
    Skip,
    SourceRef,
    Uniform,
    Wait,
)
from backend.simulation.models import BpmnGateway, BpmnTask

if TYPE_CHECKING:
    # Solo per i tipi: lo schema HTTP importa il modello dell'IR (richiesta v2),
    # e un import a runtime qui chiuderebbe il cerchio.
    from backend.schemas.simulation import (
        CreateSimulationRunRequest,
        SimCalendarConfig,
        SimTaskConfig,
    )

_FlowRule = TypeVar("_FlowRule", Skip, Rework)

STANDARD_CALENDAR_ID = "delir-calendar-standard"
# SIM-09b: il calendario dei sistemi che non ne hanno uno, 24 ore su 24 tutti i giorni.
ALWAYS_CALENDAR_ID = "delir-calendar-always"
DEFAULT_RESOURCE_ID = "delir-resource-operator"
DEFAULT_POOL_ID = "delir-profile-operator"

# Quello che il consulente ha inserito nel pannello: provenienza `manual`.
_MANUAL = Provenance(origin="manual")


def standard_calendar() -> Calendar:
    return Calendar(
        id=STANDARD_CALENDAR_ID,
        name="Standard office calendar",
        periods=(CalendarPeriod(from_day="MONDAY", to_day="FRIDAY", begin="09:00:00.000", end="17:00:00.000"),),
    )


def always_calendar() -> Calendar:
    return Calendar(
        id=ALWAYS_CALENDAR_ID,
        name="Sempre",
        periods=(CalendarPeriod(from_day="MONDAY", to_day="SUNDAY", begin="00:00:00.000", end="23:59:59.999"),),
    )


def model_from_request(
    request: CreateSimulationRunRequest,
    tasks: list[BpmnTask],
    gateways: list[BpmnGateway],
) -> SimulationModel:
    """Il modello che la richiesta descrive, con i default storici dichiarati."""
    if not tasks:
        raise ValueError("Il BPMN non contiene task simulabili.")
    task_overrides = {cfg.element_id: cfg for cfg in (request.tasks or [])}
    calendars = _calendars(request.calendars or [])
    if any(cfg.kind in ("system", "agent") and not cfg.calendar_id for cfg in request.resources or []):
        calendars = (*calendars, always_calendar())
    pool = _pool(request, tasks, task_overrides, {calendar.id for calendar in calendars})
    resource_ids = [resource.id for resource in pool.resources]
    default_resource_id = resource_ids[0]
    gateway_overrides = {cfg.element_id: cfg for cfg in (request.gateways or [])}

    return SimulationModel(
        arrival=_arrival(request, {calendar.id for calendar in calendars}),
        calendars=calendars,
        pools=(pool,),
        activities=tuple(
            _activity(task, task_overrides.get(task.id), request, default_resource_id, set(resource_ids))
            for task in tasks
        ),
        gateways=tuple(_gateway(gateway, gateway_overrides.get(gateway.id)) for gateway in gateways),
    )


def _arrival(request: CreateSimulationRunRequest, calendar_ids: set[str]) -> Arrival:
    """Gli arrivi del consulente, o l'esponenziale storica sull'intervallo medio."""
    config = request.arrival
    if config is None:
        mean = max(1.0, float(request.arrival_interval_seconds))
        return Arrival(
            interarrival=Exponential(mean=mean, minimum=0.0, maximum=mean * 10.0),
            calendar_id=STANDARD_CALENDAR_ID,
            provenance=_MANUAL,
        )
    calendar_id = config.calendar_id or STANDARD_CALENDAR_ID
    if calendar_id not in calendar_ids:
        raise ValueError("Il calendario degli arrivi non esiste più. Sceglilo di nuovo.")
    try:
        interarrival = duration(
            config.distribution,
            float(config.mean_seconds),
            std=config.std_seconds,
            minimum=config.min_seconds,
            maximum=config.max_seconds,
        )
    except ValueError as exc:
        raise ValueError(f"Arrivi: {exc}") from exc
    try:
        bands = tuple(
            ArrivalBand(from_day=band.from_day, to_day=band.to_day, begin=_clock(band.begin), end=_clock(band.end),
                        mean_seconds=float(band.mean_seconds))
            for band in config.bands
        )
        months = tuple(MonthFactor(month=m.month, factor=m.factor) for m in config.months)
        return Arrival(interarrival=interarrival, calendar_id=calendar_id, provenance=_MANUAL, bands=bands, months=months)
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise ValueError(f"{'Ritmo per mese' if 'mese' in reason else 'Fasce degli arrivi'}: {reason}.") from exc


def duration_from_mean(distribution: str, mean: float):
    """Le assunzioni storiche: dev. std al 10% della media, limiti a +-3 sigma,
    esponenziale troncata a 10 volte la media."""
    return duration(distribution, mean)


def duration(
    distribution: str,
    mean: float,
    *,
    std: float | None = None,
    minimum: float | None = None,
    maximum: float | None = None,
) -> Distribution:
    """La durata con i parametri del consulente; quelli che mancano seguono le
    assunzioni storiche (``duration_from_mean``).

    Raises:
        ValueError: parametri incoerenti (limiti invertiti, media fuori dai limiti,
            uniforme senza minimo e massimo), con un messaggio per il consulente.
    """
    if distribution == "fixed":
        # Zero e' un passo istantaneo: alzarlo a un secondo cambiava gli scenari
        # importati (AcademicCredentials ne ha centinaia) senza dirlo.
        return Fixed(value=max(0.0, mean))
    mean = max(1.0, mean)
    try:
        if distribution == "expon":
            return Exponential(
                mean=mean,
                minimum=0.0 if minimum is None else minimum,
                maximum=mean * 10.0 if maximum is None else maximum,
            )
        if distribution == "uniform":
            if minimum is None or maximum is None:
                raise ValueError("Per la distribuzione uniforme indica minimo e massimo.")
            return Uniform(minimum=minimum, maximum=maximum)
        sigma = std if std is not None else max(1.0, mean * 0.1)
        low = max(0.0, mean - 3.0 * sigma) if minimum is None else minimum
        high = mean + 3.0 * sigma if maximum is None else maximum
        if distribution == "norm":
            return Normal(mean=mean, std=sigma, minimum=low, maximum=high)
        if distribution == "lognorm":
            return LogNormal(mean=mean, variance=sigma**2, minimum=low, maximum=high)
        if distribution == "gamma":
            return Gamma(mean=mean, variance=sigma**2, minimum=low, maximum=high)
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise ValueError(f"Durata non valida ({distribution}): {reason}.") from exc
    raise ValueError(f"Distribuzione non supportata: {distribution}.")


def _task_duration(override: SimTaskConfig) -> Distribution:
    return duration(
        override.distribution,
        float(override.mean_seconds),
        std=override.std_seconds,
        minimum=override.min_seconds,
        maximum=override.max_seconds,
    )


def _calendars(configs: list[SimCalendarConfig]) -> tuple[Calendar, ...]:
    """Il calendario standard (arrivi e risorse senza calendario) piu' quelli del consulente."""
    ids = [config.id for config in configs]
    if STANDARD_CALENDAR_ID in ids or ALWAYS_CALENDAR_ID in ids or len(set(ids)) != len(ids):
        raise ValueError("I calendari devono avere identificativi distinti.")
    calendars = [standard_calendar()]
    for config in configs:
        try:
            calendars.append(Calendar(
                id=config.id,
                name=config.name,
                periods=tuple(
                    CalendarPeriod(
                        from_day=period.from_day,
                        to_day=period.to_day,
                        begin=_clock(period.begin),
                        end=_clock(period.end),
                    )
                    for period in config.periods
                ),
            ))
        except ValidationError as exc:
            reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
            raise ValueError(f"Calendario «{config.name}» non valido: {reason}.") from exc
    return tuple(calendars)


def _clock(value: str) -> str:
    """``HH:MM`` diventa ``HH:MM:00.000``; il resto lo valida il modello."""
    return f"{value}:00.000" if len(value) == 5 else value


def _pool(
    request: CreateSimulationRunRequest,
    tasks: list[BpmnTask],
    task_overrides: dict,
    calendar_ids: set[str],
) -> ResourcePool:
    if request.resources is not None:
        if not request.resources:
            raise ValueError("Definisci almeno una risorsa per simulare il processo.")
        ids = [cfg.id for cfg in request.resources]
        if len(set(ids)) != len(ids):
            raise ValueError("Le risorse devono avere identificativi distinti.")
        if any(not cfg.name.strip() for cfg in request.resources):
            raise ValueError("Assegna un nome alle risorse.")
        for kind, label in (("system", "Un sistema"), ("agent", "Un agente AI")):
            names = [cfg.name for cfg in request.resources if cfg.kind == kind and cfg.shifts]
            if names:
                raise ValueError(f"{label} non ha turni di rinforzo: {', '.join(names)}.")
        if any(not task_overrides.get(t.id) or task_overrides[t.id].resource_id not in ids for t in tasks):
            raise ValueError("Assegna una risorsa valida a ogni attività prima di simulare.")
        used = {cfg.calendar_id for cfg in request.resources if cfg.calendar_id}
        used |= {shift.calendar_id for cfg in request.resources for shift in cfg.shifts}
        unknown = sorted(used - calendar_ids)
        if unknown:
            raise ValueError(f"Calendari inesistenti assegnati alle risorse: {', '.join(unknown)}.")
        return ResourcePool(
            id=DEFAULT_POOL_ID,
            name="Risorse",
            resources=tuple(
                Resource(
                    id=cfg.id,
                    name=cfg.name,
                    cost_per_hour=float(cfg.cost_per_hour),
                    amount=int(cfg.amount),
                    calendar_id=cfg.calendar_id or (ALWAYS_CALENDAR_ID if cfg.kind in ("system", "agent") else STANDARD_CALENDAR_ID),
                    provenance=_MANUAL,
                    kind=cfg.kind,
                    shifts=tuple(
                        ResourceShift(amount=int(shift.amount), calendar_id=shift.calendar_id, provenance=_MANUAL)
                        for shift in cfg.shifts
                    ),
                )
                for cfg in request.resources
            ),
        )
    name = request.resource_name.strip() or "Operatore"
    return ResourcePool(
        id=DEFAULT_POOL_ID,
        name=name,
        resources=(
            Resource(
                id=DEFAULT_RESOURCE_ID,
                name=name,
                cost_per_hour=float(request.default_cost_per_hour),
                amount=int(request.resource_amount),
                calendar_id=STANDARD_CALENDAR_ID,
                provenance=_MANUAL,
            ),
        ),
    )


def _activity(task: BpmnTask, override, request, default_resource_id: str, resource_ids: set[str]) -> Activity:
    duration_ = _task_duration(override) if override else duration_from_mean(
        "norm", float(request.default_task_duration_seconds)
    )
    resource_id = override.resource_id if override and override.resource_id in resource_ids else default_resource_id
    instances = _instances(task, override)
    primary = Assignment(
        resource_id=resource_id,
        duration=duration_,
        provenance=_declared(override) or (_MANUAL if _duration_set(override, request) else None),
    )
    try:
        return Activity(
            element_id=task.id,
            name=task.name,
            assignments=(primary, *_other_assignments(task, override, resource_id, resource_ids)),
            duration_by=_duration_by(task, override),
            duration_windows=_duration_windows(override),
            batch=_batch(override),
            instances=instances,
            sequential_instances=task.sequential_instances,
        )
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise ValueError(f"«{task.name or task.id}», fasce orarie della durata: {reason}.") from exc


def _instances(task: BpmnTask, override) -> int:
    """SIM-11f/h: il numero fisso del BPMN, o quello del consulente per una multi-istanza aperta."""
    asked = getattr(override, "instances", None) if override else None
    if asked is None:
        return task.instances
    if not task.open_instances:
        raise ValueError(
            f"«{task.name or task.id}»: le istanze per caso si impostano solo su un'attività multi-istanza "
            "senza un numero fisso nel BPMN."
        )
    return asked


def _duration_windows(override) -> tuple[DurationWindow, ...]:
    """SIM-33b: le fasce orarie in cui l'attivita' dura di piu' (o di meno)."""
    if not override:
        return ()
    return tuple(
        DurationWindow(from_day=window.from_day, to_day=window.to_day, begin=_clock(window.begin), end=_clock(window.end),
                       factor=float(window.factor), provenance=_MANUAL)
        for window in override.duration_windows
    )


def _batch(override) -> BatchSchedule | None:
    if not override or override.batch is None:
        return None
    return BatchSchedule(days=tuple(override.batch.days), time=_clock(override.batch.time), provenance=_MANUAL)


def with_request_waits(model: SimulationModel, request: CreateSimulationRunRequest) -> SimulationModel:
    """SIM-11d: le attese che il consulente ha impostato agli eventi intermedi.

    Che l'evento esista nel BPMN lo verifica ``ir/waits.py``, che completa le altre.
    """
    if not request.waits:
        return model
    waits = []
    for cfg in request.waits:
        try:
            value = duration(cfg.distribution, float(cfg.mean_seconds), std=cfg.std_seconds,
                             minimum=cfg.min_seconds, maximum=cfg.max_seconds)
        except ValueError as exc:
            raise ValueError(f"Attesa di {cfg.element_id}: {exc}") from exc
        waits.append(Wait(element_id=cfg.element_id, duration=value, provenance=_MANUAL))
    try:
        return SimulationModel.model_validate(model.model_copy(update={"waits": tuple(waits)}).model_dump())
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise ValueError(f"Attese: {reason}.") from exc


def with_band_attribute(model: SimulationModel, request: CreateSimulationRunRequest) -> SimulationModel:
    """SIM-33: la fascia di arrivo nell'attributo del caso scelto dal consulente.

    Dopo la ``model_patch``, che porta l'attributo: prima non esiste ancora.
    """
    name = request.arrival.band_attribute if request.arrival else None
    if not name:
        return model
    arrival = model.arrival.model_copy(update={"band_attribute": name})
    try:
        return SimulationModel.model_validate(model.model_copy(update={"arrival": arrival}).model_dump())
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise ValueError(f"Fascia di arrivo: {reason}.") from exc


def with_flow_rules(model: SimulationModel, request: CreateSimulationRunRequest) -> SimulationModel:
    """Il modello con i salti e le rilavorazioni del pannello (SIM-35).

    Vanno messi dopo la ``model_patch``: le loro regole possono usare gli
    attributi del caso che arrivano con la patch.
    """
    rules = {cfg.element_id: cfg for cfg in (request.tasks or []) if cfg.skip or cfg.rework}
    if not rules:
        return model
    activities = tuple(
        activity.model_copy(update={
            "skip": _manual(rules[activity.element_id].skip),
            "rework": _manual(rules[activity.element_id].rework),
        }) if activity.element_id in rules else activity
        for activity in model.activities
    )
    try:
        return SimulationModel.model_validate(model.model_copy(update={"activities": activities}).model_dump())
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise ValueError(f"Salti e rilavorazioni: {reason}.") from exc


def with_outcomes(model: SimulationModel, request: CreateSimulationRunRequest) -> SimulationModel:
    """L'esito delle attivita' del pannello (SIM-31b): a ogni completamento un
    attributo dell'attivita' prende una categoria, con la sua probabilita'.

    Prosimos non lascia un evento cambiare un attributo del caso: l'esito ha un
    nome suo, che le regole a valle leggono come un attributo. Va applicato
    prima della ``model_patch``, le cui regole possono leggerlo; il modello
    rifiuta poi un esito con il nome di un attributo del caso.
    """
    configs = [(cfg.element_id, cfg.outcome) for cfg in request.tasks or [] if cfg.outcome]
    if not configs:
        return model
    activity_ids = {activity.element_id for activity in model.activities}
    updates = list(model.attribute_updates)
    for element_id, outcome in configs:
        where = f"Esito di {element_id}"
        if element_id not in activity_ids:
            raise ValueError(f"{where}: non e' un'attivita' del processo.")
        if outcome.attribute.startswith("delir_"):
            raise ValueError(f"{where}: i nomi che iniziano con delir_ sono riservati.")
        options = tuple(DiscreteOption(value=o.value, probability=o.probability) for o in outcome.options)
        try:
            updates.append(AttributeUpdate(element_id=element_id, name=outcome.attribute, options=options, provenance=_MANUAL))
        except ValidationError as exc:
            reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
            raise ValueError(f"{where}: {reason}.") from exc
    try:
        return SimulationModel.model_validate(model.model_copy(update={"attribute_updates": tuple(updates)}).model_dump())
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise ValueError(f"Esiti delle attivita': {reason}.") from exc


def _manual(rule: _FlowRule | None) -> _FlowRule | None:
    """Salto e rilavorazione dal pannello: li ha decisi il consulente, se non dicono altro."""
    if rule is None or rule.provenance is not None:
        return rule
    return rule.model_copy(update={"provenance": _MANUAL})


def _duration_by(task: BpmnTask, override) -> DurationByAttribute | None:
    """SIM-32: le durate per categoria, tradotte con le regole delle altre durate."""
    if not override or override.duration_by is None:
        return None
    label = task.name or task.id
    variants = []
    try:
        for cfg in override.duration_by.variants:
            which = f"categoria «{cfg.value}»" if cfg.value is not None else f"fino a {cfg.up_to:g}"
            try:
                value = duration(cfg.distribution, float(cfg.mean_seconds), std=cfg.std_seconds,
                                 minimum=cfg.min_seconds, maximum=cfg.max_seconds)
            except ValueError as exc:
                raise ValueError(f"«{label}», {which}: {exc}") from exc
            variants.append(DurationVariant(value=cfg.value, up_to=cfg.up_to, duration=value, provenance=_MANUAL))
        return DurationByAttribute(attribute=override.duration_by.attribute, variants=tuple(variants))
    except ValidationError as exc:
        reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise ValueError(f"«{label}»: {reason}.") from exc


def _declared(override: SimTaskConfig | None) -> Provenance | None:
    """La durata sostenuta da affermazioni dei file confermate dal consulente (SIM-07)."""
    if override is None or not override.claims:
        return None
    return Provenance(
        origin="declared",
        confidence="medium",
        sources=tuple(SourceRef(kind="claim", id=str(ref.claim_id), label=ref.label or None) for ref in override.claims),
    )


def _other_assignments(task: BpmnTask, override, primary_id: str, resource_ids: set[str]) -> list[Assignment]:
    """Le altre risorse che il consulente ha messo sull'attivita', ognuna con la sua durata."""
    if not override or not override.other_assignments:
        return []
    label = task.name or task.id
    seen = {primary_id}
    assignments = []
    for cfg in override.other_assignments:
        if cfg.resource_id not in resource_ids:
            raise ValueError(f"«{label}»: una delle risorse aggiunte non esiste più. Sceglila di nuovo.")
        if cfg.resource_id in seen:
            raise ValueError(f"«{label}»: la stessa risorsa compare due volte. Tienila una volta sola.")
        seen.add(cfg.resource_id)
        try:
            duration_ = duration(
                cfg.distribution,
                float(cfg.mean_seconds),
                std=cfg.std_seconds,
                minimum=cfg.min_seconds,
                maximum=cfg.max_seconds,
            )
        except ValueError as exc:
            raise ValueError(f"«{label}»: {exc}") from exc
        assignments.append(Assignment(resource_id=cfg.resource_id, duration=duration_, provenance=_MANUAL))
    return assignments


def _duration_set(override: SimTaskConfig | None, request: CreateSimulationRunRequest) -> bool:
    """Il consulente ha scelto questa durata, o e' il default che il pannello rimanda?

    Il pannello manda ogni task, anche quelli lasciati alla durata di default:
    la sola presenza non dice niente. Conta cio' che si allontana dal default
    (media, distribuzione, parametri espliciti); il resto resta un'assunzione.
    """
    if override is None:
        return False
    return (
        float(override.mean_seconds) != float(request.default_task_duration_seconds)
        or override.distribution != "norm"
        or any(value is not None for value in (override.std_seconds, override.min_seconds, override.max_seconds))
    )


def _even(values: list[float]) -> bool:
    # Stessa tolleranza del pannello (simulationProvenance.ts, isEvenSplit):
    # le percentuali arrotondate di tre rami non sommano esattamente.
    return all(abs(value - 1 / len(values)) <= 0.0075 for value in values)


def _gateway(gateway: BpmnGateway, override) -> Gateway:
    flow_ids = [flow.id for flow in gateway.outgoing_flows]
    if override and override.branches:
        by_flow = {b.flow_id: float(b.probability) for b in override.branches}
        raw = [max(0.0, by_flow.get(flow_id, 0.0)) for flow_id in flow_ids]
        total = sum(raw)
        values = [value / total for value in raw] if total > 0 else [1 / len(flow_ids)] * len(flow_ids)
    else:
        values = [1 / len(flow_ids)] * len(flow_ids)
    # Senza indicazioni i rami sono equiprobabili: un'assunzione, non un dato.
    # Come per le durate: il pannello rimanda anche le divisioni in parti
    # uguali che nessuno ha toccato, e quelle non sono una scelta.
    provenance = _MANUAL if override and override.branches and not _even(values) else None
    return Gateway(
        element_id=gateway.id,
        branches=tuple(
            Branch(flow_id=flow_id, probability=value, provenance=provenance)
            for flow_id, value in zip(flow_ids, values, strict=True)
        ),
        escalation=gateway.escalation,
    )
