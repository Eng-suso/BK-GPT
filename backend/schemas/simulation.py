from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.simulation.ir.model import Rework, Skip
from backend.simulation.ir.patch import ModelPatch


SimulationRunStatus = Literal["pending", "completed", "failed"]
# I nomi di Prosimos 2.1. Triangolare, Weibull e Beta non ci sono: il motore
# non le esegue (docs/simulation-prosimos-2x-spike.md).
DistributionName = Literal["fixed", "expon", "uniform", "norm", "lognorm", "gamma"]
Weekday = Literal["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]


class SimCalendarPeriodConfig(BaseModel):
    """Da un giorno a un altro (inclusi), fra due orari ``HH:MM`` o ``HH:MM:SS``."""

    from_day: Weekday
    to_day: Weekday
    begin: str = Field(min_length=5, max_length=12)
    end: str = Field(min_length=5, max_length=12)


class SimCalendarConfig(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    periods: list[SimCalendarPeriodConfig] = Field(min_length=1, max_length=50)


class SimResourceShiftConfig(BaseModel):
    """Un turno di rinforzo: ``amount`` unita' in piu' nel calendario ``calendar_id``."""

    amount: int = Field(ge=1, le=1000)
    calendar_id: str = Field(min_length=1, max_length=64)


class SimResourceConfig(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    cost_per_hour: float = Field(ge=0)
    amount: int = Field(ge=1, le=1000)
    # Il calendario di lavoro della risorsa; assente = il calendario standard.
    calendar_id: str | None = Field(default=None, max_length=64)
    # SIM-30: unita' in piu' presenti solo in un altro calendario (un turno di rinforzo).
    shifts: list[SimResourceShiftConfig] = Field(default_factory=list, max_length=10)
    # SIM-09b: un sistema o una macchina; senza calendario lavora sempre.
    kind: Literal["person", "system", "agent"] = "person"


def _positive_unless_fixed(config):
    """Durata zero solo fissa: un passo istantaneo (comune nei log reali). Le
    altre distribuzioni hanno bisogno di una media positiva."""
    if config.distribution != "fixed" and config.mean_seconds <= 0:
        raise ValueError("la durata media deve essere maggiore di zero (zero solo con durata fissa)")
    return config


class SimTaskAssignmentConfig(BaseModel):
    """Un'altra risorsa che puo' svolgere l'attivita', con la sua durata.

    I parametri della durata seguono le stesse regole di ``SimTaskConfig``.
    """

    resource_id: str = Field(min_length=1, max_length=64)
    mean_seconds: float = Field(ge=0)
    distribution: DistributionName = "norm"
    std_seconds: float | None = Field(default=None, gt=0)
    min_seconds: float | None = Field(default=None, ge=0)
    max_seconds: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _zero_only_when_fixed(self):
        return _positive_unless_fixed(self)


class SimArrivalBandConfig(SimCalendarPeriodConfig):
    """In questa fascia i casi arrivano in media ogni ``mean_seconds`` (SIM-08)."""

    mean_seconds: float = Field(gt=0)


class SimWaitConfig(BaseModel):
    """SIM-11d: quanto il caso aspetta a un evento intermedio (un messaggio, un segnale).

    I parametri della durata seguono le stesse regole di ``SimTaskConfig``.
    """

    element_id: str = Field(min_length=1, max_length=128)
    mean_seconds: float = Field(gt=0)
    distribution: DistributionName = "norm"
    std_seconds: float | None = Field(default=None, gt=0)
    min_seconds: float | None = Field(default=None, ge=0)
    max_seconds: float | None = Field(default=None, gt=0)


class SimDurationWindowConfig(SimCalendarPeriodConfig):
    """SIM-33b: un'attivita' che inizia in questa fascia dura ``factor`` volte tanto."""

    factor: float = Field(gt=0, le=10, allow_inf_nan=False)


class SimBatchConfig(BaseModel):
    """CORE-M7: l'attivita' parte a lotti, nei giorni ``days`` all'ora ``time``."""

    days: list[Weekday] = Field(min_length=1, max_length=7)
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")


class SimArrivalMonthConfig(BaseModel):
    """SIM-08b: nel mese ``month`` (1 = gennaio) i casi arrivano ``factor`` volte piu' spesso."""

    month: int = Field(ge=1, le=12)
    factor: float = Field(gt=0, le=10)


class SimArrivalConfig(BaseModel):
    """Come arrivano i casi: la distribuzione del tempo fra un arrivo e il
    successivo e il calendario in cui arrivano.

    I parametri seguono le regole della durata di ``SimTaskConfig``; per
    l'esponenziale, assenti, i limiti sono 0 e 10 volte la media. Senza
    ``calendar_id`` i casi arrivano nel calendario standard.
    """

    mean_seconds: float = Field(gt=0)
    distribution: DistributionName = "expon"
    std_seconds: float | None = Field(default=None, gt=0)
    min_seconds: float | None = Field(default=None, ge=0)
    max_seconds: float | None = Field(default=None, gt=0)
    calendar_id: str | None = Field(default=None, max_length=64)
    # SIM-08: un ritmo per fascia oraria. Presenti, gli arrivi seguono le fasce
    # e non piu' distribuzione e calendario.
    bands: list[SimArrivalBandConfig] = Field(default_factory=list, max_length=21)
    # SIM-33: un attributo del caso a categorie che riceve la fascia di arrivo.
    band_attribute: str | None = Field(default=None, min_length=1, max_length=64)
    # SIM-08b: un ritmo diverso per mese, sopra le fasce o sugli arrivi esponenziali.
    months: list[SimArrivalMonthConfig] = Field(default_factory=list, max_length=12)


class SimSlaSegment(BaseModel):
    """L'obiettivo di un gruppo di casi: quelli con ``attribute`` uguale a ``value`` (SIM-13b)."""

    model_config = ConfigDict(strict=True)

    attribute: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=120)
    target_seconds: float = Field(gt=0)
    share: float = Field(gt=0, le=1)


class SimSlaConfig(BaseModel):
    """L'obiettivo di servizio dello scenario (SIM-13): il caso si chiude entro
    ``target_seconds`` per almeno la quota ``share`` dei casi (0-1)."""

    # Stretto: "86400" come stringa e' un errore del client, non un numero da indovinare.
    model_config = ConfigDict(strict=True)

    target_seconds: float = Field(gt=0)
    share: float = Field(gt=0, le=1)
    # SIM-13b: obiettivi propri per gruppo di casi ("premium entro 24 ore").
    segments: list[SimSlaSegment] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _distinct_segments(self) -> Self:
        keys = [(segment.attribute, segment.value) for segment in self.segments]
        if len(keys) != len(set(keys)):
            raise ValueError("due obiettivi per lo stesso gruppo di casi")
        return self


class SimClaimRef(BaseModel):
    """Un'affermazione di un file del cliente che il consulente ha collegato all'attivita'."""

    claim_id: int = Field(ge=1)
    label: str = Field(default="", max_length=200)


class SimDurationVariantConfig(BaseModel):
    """La durata per i casi con una categoria dell'attributo (SIM-32), oppure,
    per un attributo numerico, per i casi sotto ``up_to`` e sopra la soglia precedente."""

    value: str | None = Field(default=None, min_length=1, max_length=120)
    up_to: float | None = Field(default=None, allow_inf_nan=False)
    mean_seconds: float = Field(gt=0)
    distribution: DistributionName = "norm"
    std_seconds: float | None = Field(default=None, gt=0)
    min_seconds: float | None = Field(default=None, ge=0)
    max_seconds: float | None = Field(default=None, gt=0)


class SimDurationByConfig(BaseModel):
    """La durata dell'attivita' cambia con un attributo a categorie del caso."""

    attribute: str = Field(min_length=1, max_length=64)
    variants: list[SimDurationVariantConfig] = Field(min_length=1, max_length=20)


class SimOutcomeOption(BaseModel):
    value: str = Field(min_length=1, max_length=120)
    probability: float = Field(gt=0, le=1)


class SimOutcomeConfig(BaseModel):
    """SIM-31b: l'esito dell'attivita'. A ogni completamento ``attribute``
    prende una delle ``options``, con la sua probabilita'.

    E' un attributo dell'attivita', non del caso: all'arrivo non c'e' (il
    motore non lascia un evento cambiare un attributo del caso). Le regole a
    valle lo leggono; per chi non e' passato dall'attivita' non sono mai vere.
    """

    attribute: str = Field(min_length=1, max_length=64)
    options: list[SimOutcomeOption] = Field(min_length=1, max_length=20)


class SimTaskConfig(BaseModel):
    """La durata di un'attivita'. Oltre alla media, i parametri facoltativi:

    - ``std_seconds`` (normale, lognormale, gamma): assente = 10% della media;
    - ``min_seconds``/``max_seconds``: i limiti della distribuzione. Assenti,
      +-3 deviazioni standard (mai sotto zero), o 0 e 10 volte la media per
      l'esponenziale. L'uniforme li richiede entrambi.

    ``other_assignments``: le altre risorse che possono svolgerla, ognuna con
    la sua durata. Il motore da' il caso alla prima risorsa libera fra
    ``resource_id`` e queste.
    """

    element_id: str = Field(min_length=1)
    mean_seconds: float = Field(ge=0)
    distribution: DistributionName = "norm"
    resource_id: str | None = None
    std_seconds: float | None = Field(default=None, gt=0)
    min_seconds: float | None = Field(default=None, ge=0)
    max_seconds: float | None = Field(default=None, gt=0)
    # I log reali (BPIC 2017: 78 persone su un'attivita') superano di molto la
    # decina: il tetto ferma gli abusi, non i processi veri.
    other_assignments: list[SimTaskAssignmentConfig] = Field(default_factory=list, max_length=500)
    # Le affermazioni confermate dal consulente (SIM-07): diventano la fonte
    # ``declared`` della durata. Il valore resta quello del pannello.
    claims: list[SimClaimRef] = Field(default_factory=list, max_length=10)
    # SIM-32: durate diverse per categoria di un attributo del caso.
    duration_by: SimDurationByConfig | None = None
    # SIM-10: euro per ogni esecuzione dell'attivita', oltre al tempo delle risorse.
    fixed_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    # SIM-35: una parte dei casi salta l'attivita' o, finita, torna a rifare il lavoro.
    skip: Skip | None = None
    rework: Rework | None = None
    # SIM-33b: la durata cambia con l'ora in cui l'attivita' inizia.
    duration_windows: list[SimDurationWindowConfig] = Field(default_factory=list, max_length=21)
    batch: SimBatchConfig | None = None
    # SIM-11h: quante istanze per caso di una multi-istanza che il BPMN non fissa.
    instances: int | None = Field(default=None, ge=1, le=50)
    # SIM-31b: l'esito dell'attivita' cambia un attributo del caso.
    outcome: SimOutcomeConfig | None = None
    # SIM-22b: il consulente la segna come passo che non aggiunge valore; il
    # motore la esegue come le altre, l'advisor propone di toglierla.
    removable: bool = False

    @model_validator(mode="after")
    def _zero_only_when_fixed(self):
        return _positive_unless_fixed(self)


class SimGatewayBranchConfig(BaseModel):
    flow_id: str = Field(min_length=1)
    probability: float = Field(ge=0, le=1)


class SimGatewayConfig(BaseModel):
    element_id: str = Field(min_length=1)
    branches: list[SimGatewayBranchConfig] = Field(default_factory=list)


# Il seed piu' alto che il motore accetta (numpy: 32 bit senza segno).
SEED_MAX = 2**32 - 1


# SIM-25: un'ipotesi incerta da far variare. ``element_id`` per durate e
# decisioni; gli arrivi sono uno solo e non lo hanno.
SensitivityKind = Literal["duration", "arrival", "gateway"]


class SensitivityFactor(BaseModel):
    kind: SensitivityKind
    element_id: str | None = Field(default=None, min_length=1, max_length=200)
    label: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def _element_when_needed(self) -> Self:
        if (self.kind == "arrival") != (self.element_id is None):
            raise ValueError("Gli arrivi non hanno un elemento; durate e decisioni si.")
        return self


class SensitivityMark(SensitivityFactor):
    """Scritto dal servizio su ogni run dello studio: quale ipotesi, in che verso, di quanto."""

    # Il run centrale, lo scenario cosi' com'e', ha lo studio ma nessuna variante.
    direction: Literal["low", "high"]
    delta: float = Field(gt=0, lt=1)


class WorkspaceScenarioRef(BaseModel):
    """Lo scenario del workspace (SIM-14) da cui parte il run, alle revisioni usate.

    Il pannello confronta queste revisioni con quelle di oggi: un run fatto su
    una versione precedente dello scenario o dell'AS-IS e' da rifare.
    """

    id: int = Field(ge=1)
    revision: int = Field(ge=1)
    baseline_revision: int = Field(ge=1)


class CreateSimulationRunRequest(BaseModel):
    scenario_name: str = "Baseline AS-IS"
    total_cases: int = Field(default=100, ge=1, le=100_000)
    start_date: str | None = None
    current_bpmn_xml: str | None = None
    arrival_interval_seconds: int = Field(default=1800, ge=1)
    # Gli arrivi con distribuzione e calendario (A2-3). Se c'e', prevale su
    # ``arrival_interval_seconds``.
    arrival: SimArrivalConfig | None = None
    # L'obiettivo di servizio: il motore non lo usa, il run ne misura l'esito.
    sla: SimSlaConfig | None = None
    # SIM-04: quante volte ripetere lo scenario, con seed consecutivi. Ogni
    # ripetizione e' un run; insieme danno a ogni KPI un intervallo.
    replications: int = Field(default=1, ge=1, le=20)
    # Scritti dal servizio, non dal client: il gruppo e la posizione nel gruppo.
    replication_group: str | None = Field(default=None, max_length=64)
    replication_index: int | None = Field(default=None, ge=1, le=20)
    # SIM-03: i primi casi escono dai KPI (il sistema parte vuoto). Il replay li mostra.
    warmup_cases: int = Field(default=0, ge=0, le=10_000)
    # SIM-03: un periodo da simulare, in giorni, invece di un numero di casi.
    # Il servizio fissa l'inizio e stima ``total_cases`` dagli arrivi.
    horizon_days: int | None = Field(default=None, ge=1, le=366)
    # SIM-10: euro per ogni caso completato, oltre al tempo delle risorse.
    case_fixed_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    default_task_duration_seconds: int = Field(default=900, ge=1)
    default_cost_per_hour: float = Field(default=35.0, ge=0)
    resource_amount: int = Field(default=1, ge=1, le=1000)
    resource_name: str = "Operatore"
    # Optional per-element overrides (phase 2). When omitted, the global
    # defaults above drive every task / gateway / resource — unchanged behaviour.
    resources: list[SimResourceConfig] | None = None
    # Calendari di lavoro citati dalle risorse, oltre a quello standard.
    calendars: list[SimCalendarConfig] | None = Field(default=None, max_length=50)
    tasks: list[SimTaskConfig] | None = None
    gateways: list[SimGatewayConfig] | None = None
    # SIM-11d: quanto il caso aspetta ai messaggi e segnali del BPMN.
    waits: list[SimWaitConfig] = Field(default_factory=list, max_length=100)
    # Cio' che i campi qui sopra non sanno dire (attributi del caso, rami per
    # regola, priorita'): una ``ModelPatch`` dell'IR applicata dopo la
    # traduzione della richiesta e verificata di nuovo sul BPMN.
    model_patch: ModelPatch | None = None
    # Optional client-supplied retry token. When absent the server derives a key
    # from the scenario inputs so a duplicate submit while a run is still
    # in flight returns the existing run instead of launching a second one.
    idempotency_key: str | None = Field(default=None, max_length=128)
    # Seed del motore. Con lo stesso seed e lo stesso scenario il runner rifa'
    # lo stesso log; senza, ne sceglie uno e lo restituisce nel risultato.
    seed: int | None = Field(default=None, ge=0, le=SEED_MAX)
    # SIM-14: lo scenario del workspace che il run simula. Assente per i run
    # lanciati fuori dal workspace (API, run anteriori).
    workspace_scenario: WorkspaceScenarioRef | None = None
    # SIM-14b: l'impronta del BPMN simulato. La scrive il servizio, quella
    # mandata dal client non conta.
    bpmn_fingerprint: str | None = None
    # SIM-25: lo studio di sensitivita' e la variante di questo run. Li scrive
    # il servizio, quelli mandati dal client non contano.
    sensitivity_study: str | None = Field(default=None, max_length=64)
    sensitivity: SensitivityMark | None = None


# Quante ipotesi al massimo: 2 run per ipotesi piu' il centrale stanno in coda.
SENSITIVITY_MAX_FACTORS = 8


class CreateSensitivityRequest(BaseModel):
    """SIM-25: lo scenario di partenza e le ipotesi incerte da far variare di +-``delta``."""

    base: CreateSimulationRunRequest
    factors: list[SensitivityFactor] = Field(min_length=1, max_length=SENSITIVITY_MAX_FACTORS)
    delta: float = Field(default=0.2, ge=0.05, le=0.5)

    @model_validator(mode="after")
    def _distinct_factors(self) -> Self:
        keys = [(f.kind, f.element_id) for f in self.factors]
        if len(keys) != len(set(keys)):
            raise ValueError("La stessa ipotesi compare due volte.")
        return self


class ScenarioTemplateRequest(BaseModel):
    current_bpmn_xml: str | None = None


class ScenarioTemplateTask(BaseModel):
    element_id: str
    name: str
    type: str
    # SIM-11f/h: un'attivita' multi-istanza, in sequenza o in parallelo. ``instances``
    # e' il numero fisso del BPMN; assente, lo imposta il consulente.
    multi_instance: Literal["sequential", "parallel"] | None = None
    instances: int | None = None


class ScenarioTemplateBranch(BaseModel):
    flow_id: str
    flow_name: str
    target_name: str


class ScenarioTemplateEscalation(BaseModel):
    """SIM-35: la decisione e' un timer: la quota dei rami viene dalla durata dell'attivita'."""

    activity_id: str
    after_seconds: float
    normal_flow_id: str
    # SIM-11g: False per un timer non interrompente, che fa partire il ramo senza fermare l'attivita'.
    interrupting: bool = True


class ScenarioTemplateGateway(BaseModel):
    element_id: str
    name: str
    type: str
    branches: list[ScenarioTemplateBranch]
    escalation: ScenarioTemplateEscalation | None = None


class ScenarioTemplateWait(BaseModel):
    """SIM-11c/d: un evento intermedio che il caso aspetta; un timer porta la sua durata."""

    element_id: str
    name: str
    kind: Literal["timer", "message", "signal", "conditional"]
    seconds: float | None = None


class ScenarioTemplateResource(BaseModel):
    id: str
    name: str
    kind: Literal["pool", "lane"]
    bpmn_id: str
    pool_name: str | None = None
    parent_name: str | None = None
    task_ids: list[str] = Field(default_factory=list)


class ScenarioTemplateResponse(BaseModel):
    resources: list[ScenarioTemplateResource] = Field(default_factory=list)
    tasks: list[ScenarioTemplateTask] = Field(default_factory=list)
    gateways: list[ScenarioTemplateGateway] = Field(default_factory=list)
    waits: list[ScenarioTemplateWait] = Field(default_factory=list)
    # Porte di sola unione: nessuna scelta da impostare, il consulente non le associa.
    merges: list[str] = Field(default_factory=list)
    # Il calendario che usano gli arrivi e le risorse senza calendario proprio.
    standard_calendar: SimCalendarConfig | None = None


# --- Affermazioni dei file come fonti dei parametri (SIM-07, C3) -------------


class SimulationClaimsRequest(BaseModel):
    current_bpmn_xml: str | None = None


class DurationHintResponse(BaseModel):
    text: str
    seconds: float


class ClaimProposalResponse(BaseModel):
    claim_id: int
    statement: str
    quote: str
    quote_verified: bool
    source_id: str
    source_name: str
    # Quanto del nome dell'attivita' l'affermazione nomina (0-1).
    score: float
    # Una durata citata nella fonte: un riferimento, mai il valore del parametro.
    duration_hint: DurationHintResponse | None = None
    # "llm": proposta dal ripiego con il modello (C3), il punteggio non c'e'.
    match: Literal["lexical", "llm"] = "lexical"


class ActivityClaimsResponse(BaseModel):
    element_id: str
    name: str
    proposals: list[ClaimProposalResponse] = Field(default_factory=list)


class SimulationClaimsResponse(BaseModel):
    """Per ogni attivita' del BPMN, le affermazioni dei file che la nominano."""

    sources: int = 0
    activities: list[ActivityClaimsResponse] = Field(default_factory=list)


class ParameterAlternativeResponse(BaseModel):
    """Un valore letto in una fonte, nell'unita' della bozza: minuti, unita', euro l'ora, percentuale."""

    value: float
    claim_id: int
    statement: str
    quote: str
    quote_verified: bool
    source_id: str
    source_name: str
    # Perche' va guardato: fonti in disaccordo, attesa o scadenza, intervallo, conversione sul calendario...
    reasons: list[Literal["conflict", "elapsed", "limit", "unclassified", "range", "working_calendar", "unverified", "derived"]] = (
        Field(default_factory=list))


class ParameterProposalResponse(BaseModel):
    kind: Literal["duration", "arrival", "headcount", "hourly_cost", "branch"]
    # Attivita', ruolo o ramo; assente per gli arrivi. Per un ramo, ``parent_id`` e' la decisione.
    target_id: str | None = None
    parent_id: str | None = None
    alternatives: list[ParameterAlternativeResponse]
    # L'alternativa che si puo' inserire subito; assente se la scelta e' del consulente.
    suggested: int | None = None


class SimulationParametersResponse(BaseModel):
    """I valori della simulazione letti in interviste e documenti."""

    sources: int = 0
    method: Literal["llm", "lexical"] = "llm"
    proposals: list[ParameterProposalResponse] = Field(default_factory=list)


# --- Compatibilita' del BPMN con il motore (SIM-05) ---------------------------

CompatibilityStatus = Literal["preserved", "approximated", "flattened", "removed"]
KpiImpact = Literal["none", "low", "medium", "high"]


class BpmnCompatibilityRequest(BaseModel):
    current_bpmn_xml: str | None = None


class BpmnElementCompatibility(BaseModel):
    """Che cosa il normalizer ha fatto di un elemento del BPMN del consulente."""

    element_id: str
    name: str = ""
    bpmn_type: str
    status: CompatibilityStatus
    impact: KpiImpact
    # Come il motore vede l'elemento: il tipo dopo la normalizzazione, oppure
    # l'elemento che lo assorbe (sottoprocesso, evento di inizio superstite).
    simulated_as: str | None = None
    # Il sottoprocesso che contiene l'elemento, quando e' stato appiattito.
    parent_id: str | None = None
    note: str = ""

    @property
    def affects_kpi(self) -> bool:
        """Il motore lo simula diversamente da com'e' disegnato, e questo sposta i KPI."""
        return self.status != "preserved" and self.impact != "none"


class BpmnCompatibilityResponse(BaseModel):
    """Ogni elemento del BPMN, con lo stato dopo la normalizzazione.

    ``undeclared`` conta gli elementi che il normalizer ha cambiato senza una
    voce nel report: deve essere sempre zero, e un test lo controlla.
    """

    elements: list[BpmnElementCompatibility] = Field(default_factory=list)
    counts: dict[CompatibilityStatus, int] = Field(default_factory=dict)
    # Elementi non preservati che spostano i KPI (impatto diverso da "none").
    kpi_affecting: int = 0
    undeclared: int = 0


class SimulationQueueView(BaseModel):
    """Dove sta un run ``pending`` (P0.3): in coda, con la posizione, o in corso."""

    state: Literal["queued", "running"]
    position: int | None = None


class SimulationRunResponse(BaseModel):
    id: int
    bpmn_model_id: str
    process_id: str
    scenario_name: str
    engine: str
    status: SimulationRunStatus
    idempotency_key: str | None = None
    request: dict[str, Any] = Field(default_factory=dict)
    scenario: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    outputs: list[str] = Field(default_factory=list)
    # Full-log KPI summary (cycle/waiting/cost percentiles, per-activity stats,
    # diagnostic bottleneck). None until the run completes with an event log.
    summary: dict[str, Any] | None = None
    error: str | None = None
    created_at: str
    completed_at: str | None = None
    # Per un run ``pending`` (P0.3): ``{"state": "queued", "position": n}`` mentre
    # aspetta il suo turno, ``{"state": "running", "position": None}`` mentre gira.
    queue: SimulationQueueView | None = None


class SimulationReplayResponse(BaseModel):
    """The heavy display artifact — sampled case paths + bucketed time series +
    flow volumes. Served by its own endpoint so run list / detail stay lean."""

    run_id: int
    schema_version: int
    replay: dict[str, Any] = Field(default_factory=dict)


# --- Input confidence / scenario provenance (phase 5) ------------------------


class ScenarioProvenanceRequest(BaseModel):
    current_bpmn_xml: str | None = None


class ProvenanceRef(BaseModel):
    """Pointer back into the process-understanding artifact that grounds a value."""

    field: str
    id: str | None = None
    label: str | None = None


class ParameterSourceRef(BaseModel):
    """Mirror of the IR ``SourceRef`` (``backend/simulation/ir/model.py``).

    Kept as a plain schema: importing the IR from here would close an import
    cycle (``ir.from_request`` reads this module). A test pins the literals.
    """

    kind: Literal["claim", "source", "event_log", "document", "interview", "user"]
    id: str
    label: str | None = None


class ParameterProvenance(BaseModel):
    """Mirror of the IR ``Provenance``: the five-level origin (SIM-07)."""

    origin: Literal["observed", "inferred", "declared", "estimated", "manual"]
    confidence: Literal["high", "medium", "low"] | None = None
    sources: list[ParameterSourceRef] = Field(default_factory=list)
    note: str | None = None


class ScenarioElementProvenance(BaseModel):
    element_id: str
    kind: Literal["activity", "gateway"]
    name: str
    # Which scenario parameter the consultant sets for this element.
    parameter: Literal["duration", "branching"]
    # Where the element came from, on the IR scale (SIM-38): ``declared`` when
    # discovery grounds it, ``estimated`` when the model invented it.
    provenance: ParameterProvenance
    # How well grounded the parameter is, before the consultant confirms it.
    confidence: Literal["high", "medium", "low"]
    # Short verbatim snippets from the interview / discovery notes.
    evidence: list[str] = Field(default_factory=list)
    # Gateway outcomes still flagged as inferred / assumed (0 for activities).
    open_questions: int = 0
    hint_ref: ProvenanceRef | None = None


class ScenarioProvenanceResponse(BaseModel):
    """Per-element structural provenance for the scenario builder. The frontend
    combines this with the local draft (default vs consultant-set) to roll up a
    Simulation Readiness score."""

    has_discovery: bool = False
    process_confidence: Literal["high", "medium", "low"] | None = None
    # Discovery readiness, rescaled to 0–100 from the 1–10 quality score.
    readiness_score: int | None = None
    missing_information: list[str] = Field(default_factory=list)
    weak_points: list[str] = Field(default_factory=list)
    elements: list[ScenarioElementProvenance] = Field(default_factory=list)
