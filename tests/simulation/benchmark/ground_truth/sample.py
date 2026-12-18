"""GT-01: aziende sintetiche estratte da un seme, stratificate sulle 8 dimensioni del radar.

``companies(split, count, seed)`` restituisce ``count`` aziende; per ogni dimensione le varianti
sono distribuite in parti uguali (al piu' una di differenza) dentro lo split, cosi' ogni variante
compare sia fra gli scenari di sviluppo sia fra quelli della validazione finale.

Il carico si calibra prima di simulare: dalle visite medie dell'albero, dai tempi di servizio e
dalle ore di turno si sceglie l'organico di ogni gruppo e poi il ritmo degli arrivi che porta il
gruppo piu' carico all'utilizzo voluto (``congestion``: 0,85-0,92; altrimenti 0,55-0,78).
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import replace

from tests.simulation.benchmark import protocol
from tests.simulation.benchmark.ground_truth.company import (
    DAY,
    DIMENSIONS,
    HOUR,
    WEEK,
    Activity,
    And,
    Arrivals,
    Batch,
    Calendar,
    Company,
    Distribution,
    DistributionKind,
    Drift,
    Empty,
    Intervention,
    Loop,
    Node,
    Observation,
    Resource,
    Sequence,
    Source,
    Task,
    Xor,
    expected_visits,
    tasks,
)
from tests.simulation.benchmark.ground_truth import declare_adapter
from tests.simulation.benchmark.ground_truth.simpy_generator import stream

HORIZON_WEEKS = 10
WARMUP_WEEKS = 1
WEEKLY_CASES = (140, 260)  # arrivi a settimana: ~1.400-2.600 casi per azienda

# Settori con i nomi delle attivita' e dei gruppi in lingua di business.
SECTORS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "procurement": (
        ("Ricevi richiesta d'acquisto", "Verifica budget", "Seleziona fornitore", "Richiedi preventivo",
         "Approva ordine", "Emetti ordine", "Ricevi merce", "Controlla fattura", "Registra fattura",
         "Paga fornitore", "Gestisci reclamo fornitore", "Aggiorna anagrafica fornitore"),
        ("Ufficio acquisti", "Contabilita' fornitori", "Responsabili di funzione", "Magazzino"),
    ),
    "assistenza": (
        ("Apri ticket", "Classifica richiesta", "Diagnosi di primo livello", "Escalation al secondo livello",
         "Intervento tecnico", "Richiedi informazioni al cliente", "Verifica soluzione", "Chiudi ticket",
         "Invia sondaggio", "Gestisci reclamo", "Pianifica uscita", "Aggiorna base di conoscenza"),
        ("Primo livello", "Secondo livello", "Tecnici sul campo", "Coordinamento"),
    ),
    "sanita": (
        ("Accetta paziente", "Triage", "Visita medica", "Esami di laboratorio", "Diagnostica per immagini",
         "Consulto specialistico", "Prescrivi terapia", "Somministra terapia", "Dimetti paziente",
         "Prenota controllo", "Fattura prestazione", "Gestisci esenzione"),
        ("Accettazione", "Medici", "Infermieri", "Laboratorio"),
    ),
    "pubblica_amministrazione": (
        ("Protocolla istanza", "Verifica completezza", "Richiedi integrazione", "Istruttoria tecnica",
         "Parere di altro ufficio", "Sopralluogo", "Redigi provvedimento", "Firma del dirigente",
         "Notifica al cittadino", "Riscuoti diritti", "Archivia pratica", "Gestisci ricorso"),
        ("Protocollo", "Istruttori", "Dirigenza", "Ufficio tecnico"),
    ),
    "banca": (
        ("Ricevi domanda di finanziamento", "Raccogli documenti", "Verifica identita'", "Valuta merito creditizio",
         "Perizia dell'immobile", "Delibera del comitato", "Prepara contratto", "Firma contratto",
         "Eroga finanziamento", "Verifica antiriciclaggio", "Gestisci rinuncia", "Archivia pratica"),
        ("Filiale", "Analisti crediti", "Comitato crediti", "Back office"),
    ),
    "logistica": (
        ("Ricevi ordine cliente", "Verifica disponibilita'", "Prepara picking", "Confeziona collo",
         "Controllo qualita'", "Prenota vettore", "Carica mezzo", "Consegna", "Gestisci giacenza",
         "Gestisci reso", "Fattura spedizione", "Aggiorna tracking"),
        ("Customer service", "Magazzinieri", "Spedizioni", "Amministrazione"),
    ),
}

OFFICE = Calendar("uffici", tuple((day, begin, end) for day in range(5) for begin, end in ((8.0, 12.5), (13.5, 17.5))))
PART_TIME = Calendar("part_time", tuple((day, 8.0, 14.0) for day in range(5)))
EARLY = Calendar("turno_mattina", tuple((day, 6.0, 14.0) for day in range(6)))
LATE = Calendar("turno_pomeriggio", tuple((day, 14.0, 22.0) for day in range(6)))
CALENDARS = (OFFICE, PART_TIME, EARLY, LATE)


# Le varianti che ogni generatore sa produrre: l'albero SimPy non e' dichiarativo; un processo
# Declare non ha scelte da reinstradare, quindi il suo intervento mancante e' sempre il routing.
SIMPY_DIMENSIONS = {**DIMENSIONS, "control_flow": tuple(v for v in DIMENSIONS["control_flow"] if v != "declarative")}
DECLARE_DIMENSIONS = {**DIMENSIONS, "control_flow": ("declarative",), "interventions": ("no_routing",)}


def stratify(count: int, rng: random.Random, dimensions: dict[str, tuple[str, ...]]) -> list[dict[str, str]]:
    """Una variante per dimensione per ogni azienda, in parti uguali dentro lo split."""
    columns: dict[str, list[str]] = {}
    for dimension, variants in dimensions.items():
        column = [variants[i % len(variants)] for i in range(count)]
        rng.shuffle(column)
        columns[dimension] = column
    return [{dimension: columns[dimension][i] for dimension in dimensions} for i in range(count)]


def _distribution(rng: random.Random, mean: float) -> Distribution:
    kind: DistributionKind = rng.choice(("exponential", "lognormal", "gamma", "uniform"))
    cv = {"exponential": 1.0, "lognormal": rng.uniform(0.4, 1.2), "gamma": rng.uniform(0.3, 1.0),
          "uniform": rng.uniform(0.2, 0.5)}[kind]
    return Distribution(kind, mean, round(cv, 3))


def _process(rng: random.Random, ids: list[str], variant: str) -> Node:
    """L'albero: una sequenza di attivita' con dentro il costrutto della variante (``ids`` ne ha abbastanza)."""
    pool = list(ids)
    take = pool.pop
    head: list[Node] = [Task(take()), Task(take())]
    tail: list[Node] = [Task(take())]
    match variant:
        case "loop":
            feature: Node = Loop("loop_1", Task(take()), round(rng.uniform(0.2, 0.4), 3))
        case "xor":
            weights = [rng.uniform(1, 3) for _ in range(3)]
            total = sum(weights)
            probabilities = [round(w / total, 3) for w in weights[:-1]]
            probabilities.append(round(1 - sum(probabilities), 3))
            feature = Xor("xor_1", tuple(zip(probabilities, (Task(take()), Task(take()), Empty()), strict=True)))
        case "and":
            feature = And((Task(take()), Sequence((Task(take()), Task(take())))))
        case "rework":
            work, check = Task(take()), Task(take())
            feature = Loop("rework_1", Sequence((work, check)), round(rng.uniform(0.15, 0.35), 3), redo=Task(take()))
        case "exceptions":
            rare = round(rng.uniform(0.03, 0.08), 3)
            feature = Xor("xor_eccezione", ((round(1 - rare, 3), Empty()), (rare, Sequence((Task(take()), Task(take()))))))
        case _:
            raise ValueError(variant)
    nodes: list[Node] = [*head, feature, *tail]
    if variant in ("and", "exceptions") or rng.random() < 0.5:
        # Una scelta in piu', sempre dove la variante non ha un loop o uno XOR da reinstradare.
        skip = round(rng.uniform(0.2, 0.5), 3)
        nodes.insert(rng.randrange(1, len(nodes)), Xor("xor_salta", ((round(1 - skip, 3), Task(take())), (skip, Empty()))))
    return Sequence(tuple(nodes))


def _shared_load(activities: tuple[Activity, ...], visits: dict[str, float]) -> dict[str, float]:
    """Secondi di lavoro per caso di ogni gruppo; un'attivita' condivisa si divide in parti uguali."""
    load: dict[str, float] = {}
    for activity in activities:
        work = visits.get(activity.id, 0.0) * activity.service.mean / len(activity.pools)
        for pool in activity.pools:
            load[pool] = load.get(pool, 0.0) + work
    return load


def _available_seconds(resource: Resource, calendars: dict[str, Calendar], horizon: float) -> float:
    """Secondi di lavoro a settimana di una risorsa: turni per capacita', meno la quota di assenza."""
    absent = sum(end - begin for begin, end in resource.absences) / horizon
    return resource.capacity * calendars[resource.calendar].weekly_hours() * HOUR * max(1.0 - absent, 0.0)


def company(company_id: str, variants: dict[str, str], seed: int) -> Company:
    rng = stream(seed, "company", company_id)
    sector = rng.choice(sorted(SECTORS))
    names, pool_names = SECTORS[sector]
    horizon, warmup = HORIZON_WEEKS * WEEK, WARMUP_WEEKS * WEEK

    ids = [f"a{i:02d}" for i in range(12)]
    rng.shuffle(ids)
    declare_model: tuple[tuple[str, str, str], ...] = ()
    if variants["control_flow"] == "declarative":
        process, constraints = declare_adapter.process(rng, ids, rng.randrange(2**31))
        declare_model = tuple((c.template, c.a, c.b) for c in constraints)
    else:
        process = _process(rng, ids, variants["control_flow"])
    used = sorted(set(tasks(process)))
    label = dict(zip(ids, rng.sample(names, len(ids)), strict=True))

    pools = list(pool_names[: rng.randint(2, 4)])
    primary = {a: rng.choice(pools) for a in used}
    activities = []
    for a in used:
        allowed = (primary[a],)
        if variants["resources"] == "skills" and rng.random() < 0.5:
            allowed = (primary[a], rng.choice([p for p in pools if p != primary[a]]))
        activities.append(Activity(a, label[a], allowed, _distribution(rng, rng.uniform(10, 75) * 60)))

    waits = variants["waits"]
    if waits == "batching":
        for index in rng.sample(range(len(activities)), k=min(2, len(activities))):
            activities[index] = replace(activities[index], batch=Batch(rng.randint(3, 10), rng.uniform(4, 24) * HOUR))
    if waits == "external_timers":
        for index in rng.sample(range(len(activities)), k=min(2, len(activities))):
            delay = Distribution("lognormal", rng.uniform(2, 48) * HOUR, round(rng.uniform(0.5, 1.2), 3))
            activities[index] = replace(activities[index], external_delay=delay)
    activities_t = tuple(activities)
    pools = [p for p in pools if any(p in a.pools for a in activities_t)]  # un gruppo senza lavoro non esiste
    priority_share = round(rng.uniform(0.15, 0.35), 3) if waits == "priority" else 0.0

    # Risorse: calendari, assenze e multitasking secondo la variante.
    load = _shared_load(activities_t, expected_visits(process))
    target = rng.uniform(0.85, 0.92) if waits == "congestion" else rng.uniform(0.55, 0.78)
    weekly_cases = rng.uniform(*WEEKLY_CASES)
    calendars = {c.id: c for c in CALENDARS}
    resources: list[Resource] = []
    multitask_pool = rng.choice(pools)
    for pool in pools:
        capacity = rng.randint(2, 3) if variants["resources"] == "multitasking" and pool == multitask_pool else 1
        need = weekly_cases * load.get(pool, 0.0) / (OFFICE.weekly_hours() * HOUR * capacity * target)
        for n in range(max(1, math.ceil(need))):
            calendar = OFFICE.id
            if variants["resources"] == "calendars":
                calendar = rng.choice([c.id for c in CALENDARS])
            absences: tuple[tuple[float, float], ...] = ()
            if variants["resources"] == "absences" and rng.random() < 0.7:
                absences = tuple(sorted(
                    (start, start + rng.randint(1, 5) * DAY)
                    for start in (rng.randrange(0, HORIZON_WEEKS * 7) * DAY for _ in range(rng.randint(1, 3)))
                ))
                absences = _merge(absences)
            slug = re.sub(r"[^a-z]", "", pool.split()[0].lower())
            resources.append(Resource(f"{slug}_{n + 1}", pool, calendar, capacity, absences))
    resources_t = tuple(resources)

    # Arrivi calibrati sul gruppo piu' carico: utilizzo = arrivi a settimana * lavoro / capacita'.
    capacity_by_pool: dict[str, float] = {}
    for r in resources_t:
        capacity_by_pool[r.pool] = capacity_by_pool.get(r.pool, 0.0) + _available_seconds(r, calendars, horizon)
    busiest = max(load.get(p, 0.0) / capacity_by_pool[p] for p in pools)
    weekly = target / busiest
    arrivals = _arrivals(rng, variants["arrivals"], WEEK / weekly, horizon)

    drift = _drift(rng, variants["dynamics"], rng.choice(used), horizon, congested=waits == "congestion")
    observation = _observation(rng, variants["data_quality"], horizon)
    base = Company(
        id=company_id,
        sector=sector,
        variants=dict(variants),
        horizon=horizon,
        warmup=warmup,
        arrivals=arrivals,
        calendars=tuple(c for c in CALENDARS if any(r.calendar == c.id for r in resources_t)),
        resources=resources_t,
        activities=activities_t,
        process=process,
        priority_share=priority_share,
        drift=drift,
        observation=observation,
        interventions=(),
        declare_model=declare_model,
    )
    return replace(base, interventions=_interventions(rng, base), declared=_declared(rng, base))


def _merge(intervals: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    merged: list[tuple[float, float]] = []
    for begin, end in intervals:
        if merged and begin <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((begin, end))
    return tuple(merged)


def _arrivals(rng: random.Random, pattern: str, mean_interarrival: float, horizon: float) -> Arrivals:
    match pattern:
        case "stationary":
            return Arrivals("stationary", round(mean_interarrival, 3))
        case "seasonal":
            # Di giorno nei feriali, poco la notte e nel fine settimana; media 1 sulla settimana.
            raw = [
                (3.0 if 8 <= hour % 24 < 18 else 0.4) * (1.0 if hour // 24 < 5 else 0.3) * (1.3 if hour // 24 == 0 else 1.0)
                for hour in range(168)
            ]
            mean = sum(raw) / len(raw)
            return Arrivals("seasonal", round(mean_interarrival, 3), weekly_profile=tuple(round(v / mean, 4) for v in raw))
        case "trend":
            end = round(rng.uniform(0.75, 1.25), 3)
            # Media del profilo sull'orizzonte (1 + end) / 2: si riporta a 1.
            return Arrivals("trend", round(mean_interarrival * (1 + end) / 2, 3), trend_end=end)
        case "spikes":
            spikes = tuple(sorted(
                (rng.uniform(WARMUP_WEEKS * WEEK, horizon - 3 * DAY), rng.uniform(1, 3) * DAY, round(rng.uniform(2, 3.5), 3))
                for _ in range(rng.randint(1, 3))
            ))
            extra = sum(length * (m - 1) for _, length, m in spikes) / horizon
            return Arrivals("spikes", round(mean_interarrival * (1 + extra), 3), spikes=spikes)
        case _:
            raise ValueError(pattern)


def _drift(rng: random.Random, kind: str, activity: str, horizon: float, *, congested: bool) -> Drift:
    factor = round(rng.uniform(0.6, 1.15) if congested else rng.choice((rng.uniform(1.25, 1.6), rng.uniform(0.6, 0.8))), 3)
    start = rng.uniform(0.35, 0.6) * horizon
    match kind:
        case "sudden":
            return Drift("sudden", activity, factor, start)
        case "gradual":
            return Drift("gradual", activity, factor, start, end=min(start + rng.uniform(2, 4) * WEEK, horizon))
        case "recurring":
            return Drift("recurring", activity, factor, rng.uniform(1, 2) * WEEK, period=rng.choice((2, 3, 4)) * WEEK)
        case _:
            raise ValueError(kind)


def _observation(rng: random.Random, variant: str, horizon: float) -> Observation:
    match variant:
        case "missing_events":
            return Observation(
                "missing_events",
                missing_events=round(rng.uniform(0.03, 0.10), 3),
                missing_resource=round(rng.uniform(0.05, 0.20), 3),
            )
        case "noise":
            return Observation("noise", timestamp_noise=round(rng.uniform(1, 15) * 60, 1))
        case "censoring":
            return Observation("censoring", censor_start=rng.randint(1, 2) * WEEK, censor_end=horizon)
        case _:
            raise ValueError(variant)


def _interventions(rng: random.Random, company: Company) -> tuple[Intervention, ...]:
    omitted = company.variants["interventions"].removeprefix("no_")
    load = _shared_load(company.activities, expected_visits(company.process))
    busiest = max(load, key=lambda p: load[p] / sum(1 for r in company.resources if r.pool == p))
    names = {a.id: a.name for a in company.activities}
    made: list[Intervention] = []
    for kind in ("staffing", "automation", "capacity", "routing"):
        if kind == omitted:
            continue
        number = len(made) + 1
        match kind:
            case "staffing":
                pool = busiest if rng.random() < 0.7 else rng.choice(sorted(load))
                added = rng.randint(1, 2)
                people = "una persona" if added == 1 else f"{added} persone"
                made.append(Intervention(f"i{number}", "staffing", f"Aggiungere {people} a {pool}",
                                         pool=pool, added_resources=added))
            case "automation":
                heavy = sorted(company.activities, key=lambda a: -a.service.mean)[:3]
                activity = rng.choice(heavy)
                factor = round(rng.uniform(0.3, 0.8), 3)
                made.append(Intervention(f"i{number}", "automation",
                                         f"Automatizzare in parte '{names[activity.id]}' (tempo x{factor})",
                                         activity=activity.id, service_factor=factor))
            case "capacity":
                pool = rng.choice(sorted(load))
                if rng.random() < 0.5:
                    hours = float(rng.choice((1, 2)))
                    made.append(Intervention(f"i{number}", "capacity", f"Estendere l'orario di {pool} di {hours:g} ore al giorno",
                                             pool=pool, added_hours=hours))
                else:
                    made.append(Intervention(f"i{number}", "capacity", f"Far gestire a {pool} un caso in piu' alla volta",
                                             pool=pool, added_capacity=1))
            case "routing":
                made.append(_routing(rng, company.process, f"i{number}", names))
    return tuple(made)


def _choices(node: Node) -> list[Xor | Loop]:
    match node:
        case Xor(_, branches):
            return [node, *(c for _, b in branches for c in _choices(b))]
        case Loop(_, body, _, redo):
            return [node, *_choices(body), *(_choices(redo) if redo is not None else [])]
        case Sequence(children) | And(children):
            return [c for child in children for c in _choices(child)]
        case _:
            return []


def _routing(rng: random.Random, process: Node, intervention_id: str, names: dict[str, str]) -> Intervention:
    target = rng.choice(_choices(process))
    if isinstance(target, Loop):
        repeat = round(target.repeat * rng.uniform(0.3, 0.7), 3)
        first = names[next(tasks(target.body))]
        return Intervention(intervention_id, "routing",
                            f"Ridurre le ripetizioni di '{first}' (dal {target.repeat:.0%} al {repeat:.0%} dei casi)",
                            node=target.id, repeat=repeat)
    probabilities = [p for p, _ in target.branches]
    # Toglie lavoro: sposta una parte del ramo con lavoro piu' frequente sul ramo vuoto (o sul meno
    # frequente). Su uno XOR d'eccezione il ramo vuoto e' il piu' frequente: si riduce l'eccezione.
    work = [i for i, (_, b) in enumerate(target.branches) if not isinstance(b, Empty)]
    source = max(work, key=probabilities.__getitem__)
    empty = [i for i, (_, b) in enumerate(target.branches) if isinstance(b, Empty)]
    others = [i for i in range(len(probabilities)) if i != source]
    sink = empty[0] if empty else min(others, key=probabilities.__getitem__)
    before = probabilities[source]
    moved = round(before * rng.uniform(0.3, 0.6), 3)
    probabilities[source] = round(before - moved, 3)
    probabilities[sink] = round(probabilities[sink] + moved, 3)
    origin = names[next(tasks(target.branches[source][1]))]
    if isinstance(target.branches[sink][1], Empty):
        text = f"Fare '{origin}' in meno casi (dal {before:.0%} al {probabilities[source]:.0%})"
    else:
        destination = names[next(tasks(target.branches[sink][1]))]
        text = f"Mandare a '{destination}' una parte dei casi di '{origin}' (dal {before:.0%} al {probabilities[source]:.0%} su '{origin}')"
    return Intervention(intervention_id, "routing", text, node=target.id, branches=tuple(probabilities))


def _declared(rng: random.Random, company: Company) -> tuple[Source, ...]:
    staff: dict[str, int] = {}
    for r in company.resources:
        staff[r.pool] = staff.get(r.pool, 0) + 1
    durations = [(a.name, round(a.service.mean / 60, 1)) for a in company.activities]
    match company.variants["uncertainty"]:
        case "hidden_parameters":
            # Si sanno i nomi, non i parametri: i tempi e l'organico sono solo nella verita'.
            return (Source("intervista", staff=tuple((pool, 0) for pool in sorted(staff))),)
        case "incomplete_sources":
            known = rng.sample(durations, k=max(1, len(durations) // 2))
            return (Source("intervista", staff=tuple(sorted(staff.items())), durations=tuple(sorted(known)),
                           hours="lun-ven 8-17"),)
        case "contradictory_sources":
            wrong = {name: round(minutes * rng.choice((0.5, 0.6, 1.6, 2.0)), 1) for name, minutes in rng.sample(durations, k=2)}
            off_staff = {pool: max(1, n + rng.choice((-1, 1, 2))) for pool, n in staff.items()}
            return (
                Source("intervista al responsabile", staff=tuple(sorted(off_staff.items())),
                       durations=tuple(sorted((n, wrong.get(n, m)) for n, m in durations)), hours="lun-ven 8-18"),
                Source("report del gestionale", staff=tuple(sorted(staff.items())),
                       durations=tuple(sorted(rng.sample(durations, k=max(1, len(durations) // 2)))), hours=""),
            )
        case variant:
            raise ValueError(variant)


def closed_unless_open(split: str) -> None:
    if split == "final" and not protocol.generated_split_open(protocol.LOCK_GT_PATH):
        raise protocol.HoldoutAccessError(
            "le aziende finali di GT-01 si generano solo in build.py final o in protocol.final_evaluation(<impronta>)"
        )


def plan(split: str, count: int, seed: int, *, generator: str = "simpy") -> list[tuple[str, dict[str, str]]]:
    """Id e varianti delle ``count`` aziende dello split (``dev`` o ``final``), stratificate sulle dimensioni.

    Le aziende ``final`` si ricostruiscono solo congelandole o a lucchetto aperto (PROTOCOL.md §13).
    """
    closed_unless_open(split)
    dimensions = {"simpy": SIMPY_DIMENSIONS, "declare": DECLARE_DIMENSIONS}[generator]
    rng = stream(seed, "stratify", split, generator)
    prefix = {"simpy": "gt01", "declare": "gt01decl"}[generator]
    return [(f"{prefix}-{split}-{index:03d}", variants) for index, variants in enumerate(stratify(count, rng, dimensions))]


def companies(split: str, count: int, seed: int, *, generator: str = "simpy") -> tuple[Company, ...]:
    """Le ``count`` aziende dello split di un generatore."""
    return tuple(company(company_id, variants, seed) for company_id, variants in plan(split, count, seed, generator=generator))
