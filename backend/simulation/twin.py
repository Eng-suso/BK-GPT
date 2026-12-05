"""Il gemello AS-IS di un processo e quanto e' fedele (S1, `TwinReport`).

docs/agents/SIMULAZIONE_MULTI_AGENTE.md, sezione 2.2: il lavoro dell'AS-IS Twin
Agent e' un gemello del processo attuale **di cui si conosce la fedelta'**. Qui
c'e' tutto quello che il codice decide da solo; l'agente lo legge e lo spiega.

- **I parametri con la loro fonte.** Il modello del motore (IR) si ricostruisce
  dalla richiesta della baseline simulata: ogni durata, ramo, arrivo e risorsa
  porta la sua provenienza (SIM-07). Un parametro senza provenienza e' il valore
  di partenza del motore, e lo si dice: e' una lacuna, non un dato.
- **La fedelta' misurata**, se il processo ha un event log mappato e la baseline
  e' stata simulata con repliche sulla revisione attuale del BPMN: il confronto
  di `eventlog/fidelity.py`, con intervalli al 95%.
- **Lo stato lo decide il codice** (`twin_status`), mai il modello: regola 2 del
  documento.
- **Le lacune in ordine di peso.** Finche' V4 (domande per valore
  dell'informazione) non e' chiuso, il peso di un'attivita' e' la sua quota del
  tempo dei casi nell'ultimo run della baseline: un'euristica, dichiarata come
  tale nel rapporto (`gap_order`).

Le soglie di `validato` sono una **proposta** in attesa della decisione di
Sohayb (sezione 6 del documento): stanno qui, in un posto solo.
"""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, Field

from backend.schemas.simulation import CreateSimulationRunRequest
from backend.simulation.ir.model import Provenance, SimulationModel

logger = logging.getLogger(__name__)

TwinStatus = Literal["validato", "da_calibrare", "da_fonti", "insufficiente"]

# Come lo stato si dice al consulente.
STATUS_LABELS: dict[str, str] = {
    "validato": "validato",
    "da_calibrare": "da calibrare",
    "da_fonti": "costruito solo dalle fonti",
    "insufficiente": "insufficiente",
}

# Soglie di `validato` (proposta, decide Sohayb).
# Repliche minime della baseline: con meno, l'intervallo non dice niente.
MIN_REPLICATIONS = 3
# Casi completi minimi nel log reale.
MIN_REFERENCE_CASES = 30
# Il tempo medio di un caso simulato sta entro il 10% del reale, intervallo compreso.
MAX_CYCLE_ERROR = 0.10
# I percorsi simulati somigliano ai reali: distanza fra le coppie di passi (NGD).
MAX_PATH_DISTANCE = 0.20

ParameterKind = Literal["arrivi", "durata", "ramo", "risorsa"]

ORIGIN_SOURCES = {
    "observed": "misurato sull'event log",
    "inferred": "ricavato dai dati",
    "declared": "dichiarato nelle fonti e confermato dal consulente",
    "estimated": "proposto dall'AI, da confermare",
    "manual": "inserito dal consulente",
}
DEFAULT_SOURCE = "valore di partenza del motore: nessuna fonte"


class TwinParameter(BaseModel):
    kind: ParameterKind
    element_id: str
    name: str
    source: str = Field(min_length=1)
    origin: str | None = None
    confidence: Literal["high", "medium", "low"] | None = None
    references: list[str] = Field(default_factory=list)


class TwinFidelity(BaseModel):
    event_log_id: str
    run_ids: list[int]
    replications: int
    reference_cases: int
    cycle_real_s: float
    cycle_simulated_s: float
    cycle_ci95_half_s: float | None
    # |simulato - reale| + mezzo intervallo, sul reale.
    cycle_error: float
    path_distance: float
    path_distance_ci95_half: float | None


class TwinGap(BaseModel):
    what: str
    why: str
    element_id: str | None = None
    # Quota del tempo dei casi (0-1) dell'elemento nell'ultimo run; None se non si sa.
    weight: float | None = None


class TwinBaseline(BaseModel):
    scenario: str | None = None
    scenario_revision: int | None = None
    bpmn_fingerprint: str | None = None
    run_ids: list[int] = Field(default_factory=list)
    current_revision: bool = False


class TwinReport(BaseModel):
    bpmn_model_id: str
    status: TwinStatus
    status_label: str
    reasons: list[str]
    baseline: TwinBaseline
    parameters: list[TwinParameter]
    fidelity: TwinFidelity | None = None
    gaps: list[TwinGap]
    gap_order: str


GAP_ORDER = (
    "Le lacune sono in ordine di peso dell'elemento nel tempo dei casi dell'ultima simulazione: "
    "un'euristica, non ancora quanto ogni risposta riduce l'incertezza sul risultato."
)


# --------------------------------------------------------------------------- #
# Parametri
# --------------------------------------------------------------------------- #


def _parameter(kind: ParameterKind, element_id: str, name: str, provenance: Provenance | None) -> TwinParameter:
    if provenance is None:
        return TwinParameter(kind=kind, element_id=element_id, name=name, source=DEFAULT_SOURCE)
    return TwinParameter(
        kind=kind,
        element_id=element_id,
        name=name,
        source=ORIGIN_SOURCES[provenance.origin],
        origin=provenance.origin,
        confidence=provenance.confidence,
        references=[ref.label or f"{ref.kind} {ref.id}" for ref in provenance.sources],
    )


# Dalla fonte piu' forte alla piu' debole: un parametro vale quanto la sua parte piu' debole.
_ORIGIN_STRENGTH = ("observed", "inferred", "declared", "manual", "estimated")


def weakest(provenances) -> Provenance | None:
    """La provenienza piu' debole fra quelle di un parametro con piu' parti.

    Una durata ha piu' assegnazioni, una decisione piu' rami: se una parte non ha
    fonte, il parametro non ce l'ha.
    """
    items = list(provenances)
    if not items or any(item is None for item in items):
        return None
    return max(items, key=lambda item: _ORIGIN_STRENGTH.index(item.origin))


def twin_parameters(model: SimulationModel, names: dict[str, str] | None = None) -> list[TwinParameter]:
    """Ogni parametro del modello con la sua fonte: arrivi, durate, rami, risorse."""
    names = names or {}
    parameters = [_parameter("arrivi", "arrival", "Arrivo dei casi", model.arrival.provenance)]
    for activity in model.activities:
        name = activity.name or names.get(activity.element_id) or activity.element_id
        parameters.append(_parameter("durata", activity.element_id, name, weakest(a.provenance for a in activity.assignments)))
    for gateway in model.gateways:
        name = names.get(gateway.element_id) or gateway.element_id
        parameters.append(_parameter("ramo", gateway.element_id, name, weakest(b.provenance for b in gateway.branches)))
    for pool in model.pools:
        for resource in pool.resources:
            parameters.append(_parameter("risorsa", resource.id, resource.name, resource.provenance))
    return parameters


# --------------------------------------------------------------------------- #
# Fedelta' e stato
# --------------------------------------------------------------------------- #


def twin_fidelity(event_log_id: str, measured: dict) -> TwinFidelity:
    """La parte del confronto che serve allo stato, dal risultato di `fidelity_against_runs`.

    Raises:
        ValueError: il log reale non ha un tempo dei casi da confrontare.
    """
    cycle = measured["kpis"]["cycle"]
    path = measured["distances"]["ngd"]
    real = float(cycle["real"])
    if real <= 0:
        raise ValueError("nel log reale i casi durano zero: il tempo dei casi non si confronta.")
    half = cycle.get("ci95Half")
    error = (abs(float(cycle["mean"]) - real) + float(half or 0.0)) / real
    return TwinFidelity(
        event_log_id=event_log_id,
        run_ids=list(measured["runIds"]),
        replications=int(measured["replications"]),
        reference_cases=int(measured["referenceCases"]),
        cycle_real_s=real,
        cycle_simulated_s=float(cycle["mean"]),
        cycle_ci95_half_s=half,
        cycle_error=error,
        path_distance=float(path["mean"]),
        path_distance_ci95_half=path.get("ci95Half"),
    )


def twin_status(
    *,
    kpi_affecting: int,
    has_event_log: bool,
    fidelity: TwinFidelity | None,
    unmeasured_reason: str | None = None,
) -> tuple[TwinStatus, list[str]]:
    """Lo stato del gemello e perche'. Lo decide il codice, sulle soglie qui sopra.

    - ``insufficiente``: il motore simula il BPMN in modo diverso da com'e'
      disegnato su qualcosa che sposta i KPI, oppure c'e' un log ma la fedelta'
      non si puo' misurare (niente repliche, troppi pochi casi).
    - ``da_fonti``: nessun event log; il gemello viene dalle fonti e dal consulente.
    - ``validato``: tempo dei casi e percorsi entro le soglie, intervallo compreso.
    - ``da_calibrare``: misurato, ma fuori da almeno una soglia.
    """
    if kpi_affecting:
        return "insufficiente", [
            f"Il motore simula {kpi_affecting} elementi del BPMN in modo diverso da come sono disegnati, "
            "e questo sposta i risultati."
        ]
    if not has_event_log:
        return "da_fonti", [
            "Il processo non ha un event log: il gemello viene dalle fonti e da quanto ha inserito il "
            "consulente, e non si puo' dire quanto somiglia al processo reale."
        ]
    if fidelity is None:
        return "insufficiente", [unmeasured_reason or "La fedelta' al log reale non e' stata misurata."]
    reasons = []
    if fidelity.replications < MIN_REPLICATIONS:
        reasons.append(
            f"La baseline ha {fidelity.replications} ripetizioni: ne servono almeno {MIN_REPLICATIONS} "
            "per un intervallo che dica qualcosa."
        )
    if fidelity.reference_cases < MIN_REFERENCE_CASES:
        reasons.append(
            f"Il log reale ha {fidelity.reference_cases} casi completi: ne servono almeno {MIN_REFERENCE_CASES}."
        )
    if reasons:
        return "insufficiente", reasons
    misses = []
    if fidelity.cycle_error > MAX_CYCLE_ERROR:
        misses.append(
            "Il tempo medio di un caso simulato si allontana dal reale piu' del "
            f"{round(MAX_CYCLE_ERROR * 100)}%, contando l'incertezza."
        )
    path = fidelity.path_distance + float(fidelity.path_distance_ci95_half or 0.0)
    if path > MAX_PATH_DISTANCE:
        misses.append("I percorsi dei casi simulati sono troppo diversi da quelli reali.")
    if misses:
        return "da_calibrare", misses
    return "validato", [
        "Tempo dei casi e percorsi simulati sono vicini a quelli del log reale, contando l'incertezza."
    ]


# --------------------------------------------------------------------------- #
# Lacune
# --------------------------------------------------------------------------- #


def activity_weights(summary: dict | None) -> dict[str, float]:
    """La quota del tempo dei casi di ogni attivita' (attesa piu' lavorazione) in un run."""
    totals: dict[str, float] = {}
    for row in (summary or {}).get("byActivity") or []:
        element_id = row.get("el")
        if not element_id:
            continue
        per_event = float((row.get("wait") or {}).get("avg") or 0.0) + float((row.get("processing") or {}).get("avg") or 0.0)
        totals[element_id] = totals.get(element_id, 0.0) + per_event * float(row.get("count") or 0)
    whole = sum(totals.values())
    return {key: value / whole for key, value in totals.items()} if whole > 0 else {}


_GAP_WHY = {
    "arrivi": "Quanti casi arrivano decide le code di tutto il processo.",
    "durata": "La durata di questo passo non viene da una fonte.",
    "ramo": "La divisione dei casi fra i rami e' in parti uguali per mancanza di dati.",
    "risorsa": "Quante persone o sistemi ci lavorano non viene da una fonte.",
}


def parameter_gaps(parameters: list[TwinParameter], weights: dict[str, float]) -> list[TwinGap]:
    """Le lacune dei parametri: senza fonte, o proposti dall'AI e non confermati."""
    gaps = []
    for parameter in parameters:
        if parameter.origin not in (None, "estimated"):
            continue
        what = f"{parameter.kind.capitalize()}: {parameter.name}"
        why = _GAP_WHY[parameter.kind] if parameter.origin is None else "Il valore e' una proposta dell'AI, non confermata."
        weight = 1.0 if parameter.kind == "arrivi" else weights.get(parameter.element_id)
        gaps.append(TwinGap(what=what, why=why, element_id=parameter.element_id, weight=weight))
    return gaps


def ranked(gaps: list[TwinGap]) -> list[TwinGap]:
    """Prima le lacune con piu' peso; quelle di peso ignoto dopo, nell'ordine dato."""
    return sorted(gaps, key=lambda gap: (gap.weight is None, -(gap.weight or 0.0)))


# --------------------------------------------------------------------------- #
# Lettura dai dati del workspace
# --------------------------------------------------------------------------- #


def _is_baseline_run(run: dict, baseline_id: int | None) -> bool:
    request = run.get("request") or {}
    if run.get("status") != "completed" or request.get("sensitivity"):
        return False
    scenario = request.get("workspace_scenario")
    # Con un AS-IS salvato contano solo i suoi run: un run a mano con altri
    # parametri non e' la baseline. Senza AS-IS, il run del pannello lo e'.
    if baseline_id is not None:
        return isinstance(scenario, dict) and scenario.get("id") == baseline_id
    return scenario is None


def _baseline_group(runs: list[dict], baseline_id: int | None) -> list[dict]:
    """Le repliche completate dell'ultima simulazione della baseline (newest first in `runs`)."""
    latest = next((run for run in runs if _is_baseline_run(run, baseline_id)), None)
    if latest is None:
        return []
    group = (latest.get("request") or {}).get("replication_group")
    if not group:
        return [latest]
    return sorted(
        (run for run in runs if _is_baseline_run(run, baseline_id) and (run.get("request") or {}).get("replication_group") == group),
        key=lambda run: run["id"],
    )


def _mapped_event_log(process_id: str) -> str | None:
    from backend.eventlog.storage import list_event_logs

    logs = [log for log in list_event_logs(process_id) or [] if log.status == "mapped"]
    return max(logs, key=lambda log: log.mapped_at or log.created_at).id if logs else None


def _arrivals_untouched(request: CreateSimulationRunRequest) -> bool:
    """Arrivi lasciati al valore di partenza: l'IR li segna `manual` comunque.

    `ir/from_request._arrival` da' provenienza `manual` anche all'intervallo
    storico di default; per il gemello quello non e' una fonte. Un consulente che
    ha scritto proprio quel valore non si distingue: resta una lacuna da confermare.
    """
    default = type(request).model_fields["arrival_interval_seconds"].default
    return request.arrival is None and request.arrival_interval_seconds == default


def _baseline_request(bpmn_model, latest: dict | None, baseline) -> CreateSimulationRunRequest:
    """La richiesta della baseline: quella dell'ultimo run, o la bozza dell'AS-IS tradotta
    come la manda il pannello (`draft_request`), o i valori di partenza."""
    from backend.schemas.simulation import CreateSimulationRunRequest
    from backend.simulation.draft_request import DraftTranslationError, expected_request_body
    from backend.simulation.service import scenario_template_for_model

    if latest is not None and latest.get("request"):
        return CreateSimulationRunRequest.model_validate(latest["request"])
    if baseline is not None:
        try:
            template = scenario_template_for_model(bpmn_model=bpmn_model, current_bpmn_xml=None)
            return CreateSimulationRunRequest.model_validate(expected_request_body(baseline.draft, baseline.name, template))
        except (DraftTranslationError, ValueError):
            logger.info("bozza dell'AS-IS non traducibile per %s: valori di partenza", bpmn_model.id, exc_info=True)
    return CreateSimulationRunRequest()


def _model(bpmn_xml: str, request: CreateSimulationRunRequest) -> SimulationModel:
    from backend.simulation.engine import get_engine
    from backend.simulation.ir import model_from_request
    from backend.simulation.scenario_builder import parse_bpmn_for_simulation

    prepared = get_engine().prepare_bpmn(bpmn_xml)
    tasks, gateways = parse_bpmn_for_simulation(prepared)
    return model_from_request(request, tasks, gateways)


def _names(bpmn_xml: str) -> dict[str, str]:
    from xml.etree import ElementTree

    try:
        root = ElementTree.fromstring(bpmn_xml)
    except ElementTree.ParseError:
        return {}
    return {element.get("id", ""): element.get("name") or "" for element in root.iter() if element.get("id") and element.get("name")}


def assess_twin(bpmn_model_id: str) -> TwinReport:
    """Il `TwinReport` del modello BPMN, dai dati salvati. Non lancia simulazioni.

    Raises:
        ValueError: il modello BPMN non c'e' o non ha un BPMN salvato.
    """
    from backend.eventlog.fidelity import MappedLogNotFound, fidelity_against_runs
    from backend.schemas.workspace import BpmnModelResponse
    from backend.simulation.scenarios import bpmn_fingerprint, get_scenario_workspace
    from backend.simulation.service import compatibility_report_for_model
    from backend.simulation.storage import list_simulation_runs
    from backend.workspace_database import get_bpmn_model

    row = get_bpmn_model(bpmn_model_id)
    if row is None:
        raise ValueError("Modello BPMN non trovato.")
    bpmn_model = BpmnModelResponse(**row)
    bpmn_xml = (bpmn_model.xml or "").strip()
    if not bpmn_xml:
        raise ValueError("Il modello non ha un BPMN salvato: il gemello parte da li'.")

    compatibility = compatibility_report_for_model(bpmn_model=bpmn_model, current_bpmn_xml=None)
    workspace = get_scenario_workspace(bpmn_model_id)
    baseline_id = workspace.baseline.id if workspace.baseline else None
    group = _baseline_group(list_simulation_runs(bpmn_model_id), baseline_id)
    latest = group[-1] if group else None
    request = _baseline_request(bpmn_model, latest, workspace.baseline)
    fingerprint = ((latest or {}).get("request") or {}).get("bpmn_fingerprint")
    current = latest is not None and fingerprint == bpmn_fingerprint(bpmn_xml)
    baseline = TwinBaseline(
        scenario=workspace.baseline.name if workspace.baseline else None,
        scenario_revision=workspace.baseline.revision if workspace.baseline else None,
        bpmn_fingerprint=fingerprint,
        run_ids=[run["id"] for run in group],
        current_revision=current,
    )

    names = _names(bpmn_xml)
    try:
        parameters = twin_parameters(_model(bpmn_xml, request), names)
    except ValueError:
        # Una richiesta che non si traduce piu' (BPMN cambiato): i valori di partenza.
        logger.info("baseline non traducibile per %s: valori di partenza", bpmn_model_id, exc_info=True)
        request = CreateSimulationRunRequest()
        parameters = twin_parameters(_model(bpmn_xml, request), names)

    if _arrivals_untouched(request):
        parameters[0] = parameters[0].model_copy(update={"source": DEFAULT_SOURCE, "origin": None, "confidence": None})
    gaps = parameter_gaps(parameters, activity_weights((latest or {}).get("summary")))
    for item in compatibility.elements:
        # Gli stessi elementi che contano in `kpi_affecting`.
        if item.status != "preserved" and item.impact != "none":
            gaps.append(TwinGap(what=f"Elemento simulato diversamente: {item.name or item.element_id}", why=item.note or "", element_id=item.element_id, weight=1.0))

    event_log_id = _mapped_event_log(bpmn_model.process_id)
    fidelity = None
    unmeasured = None
    if event_log_id and not group:
        unmeasured = "La baseline non e' ancora stata simulata: serve una simulazione con ripetizioni per confrontarla con il log."
    elif event_log_id and not current:
        unmeasured = "L'ultima simulazione della baseline e' di una versione precedente del BPMN: va rifatta."
    elif event_log_id:
        try:
            fidelity = twin_fidelity(event_log_id, fidelity_against_runs(event_log_id, baseline.run_ids))
        except (MappedLogNotFound, ValueError) as exc:
            unmeasured = f"Il confronto con il log reale non si puo' fare: {exc}"
    if unmeasured:
        gaps.append(TwinGap(what="Confronto con il log reale", why=unmeasured, weight=1.0))
    elif not event_log_id:
        gaps.append(
            TwinGap(
                what="Event log del processo",
                why="Con un event log del processo si misura quanto il gemello somiglia alla realta'.",
                weight=1.0,
            )
        )

    status, reasons = twin_status(
        kpi_affecting=compatibility.kpi_affecting,
        has_event_log=event_log_id is not None,
        fidelity=fidelity,
        unmeasured_reason=unmeasured,
    )
    return TwinReport(
        bpmn_model_id=bpmn_model_id,
        status=status,
        status_label=STATUS_LABELS[status],
        reasons=reasons,
        baseline=baseline,
        parameters=parameters,
        fidelity=fidelity,
        gaps=ranked(gaps),
        gap_order=GAP_ORDER,
    )
