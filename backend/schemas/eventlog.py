"""Contratto HTTP dell'import degli event log (SIM-15).

Il mapping viaggia con lo stesso modello che lo applica (``ColumnMapping``):
una sola definizione, validata al confine.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.eventlog.bpmn_match import MatchReason
from backend.eventlog.documents import Outcome as DocumentOutcome
from backend.eventlog.lifecycle import Phase
from backend.eventlog.links import Order as LinkOrder
from backend.eventlog.linked_tables import LinkedTables
from backend.eventlog.mapping import ColumnMapping, IssueCode
from backend.eventlog.relations import Doubt

EventLogStatus = Literal["uploaded", "mapped"]
JobStatus = Literal["running", "failed"]
JobStage = Literal["waiting", "reading", "checking", "measuring"]
EventLogFormat = Literal["csv", "xlsx", "xes", "ocel-json", "ocel-xml", "ocel-sqlite", "linked-tables"]
# Gli stessi di `readers.CANDIDATE_DELIMITERS`.
Delimiter = Literal[",", ";", "\t", "|"]


class EventLogTemplateRef(BaseModel):
    id: int
    template_key: str
    version: int
    name: str


class EventLogJobResponse(BaseModel):
    """L'analisi in sottofondo di un file grande. Finita bene, non c'e' piu'."""

    status: JobStatus
    stage: JobStage
    # Quota di lavoro fatta, da 0 a 1.
    share: float
    # Perche' si e' fermata, detto al consulente.
    error: str | None = None


class EventLogOrigin(BaseModel):
    """Da quale log viene una parte: i casi in cui ``column`` vale ``value``, o tutti; di un altro tipo di oggetto, se c'e'."""

    model_config = ConfigDict(frozen=True)

    event_log_id: str
    column: str | None
    value: str | None
    # ``None``: il log ha un tipo di oggetto solo, il caso.
    object_type: str | None = None


class EventLogResponse(BaseModel):
    id: str
    process_id: str
    name: str
    format: EventLogFormat
    delimiter: str | None
    # L'impronta del file: due log con la stessa sono lo stesso file su processi diversi.
    content_hash: str
    byte_size: int
    # Quanto occupa conservato: compresso, senza perdere niente.
    stored_size: int
    # Il foglio scelto, se il file e' un Excel con piu' fogli.
    sheet: str | None = None
    row_count: int
    columns: list[str]
    status: EventLogStatus
    mapping: ColumnMapping | None
    template: EventLogTemplateRef | None
    created_at: str
    mapped_at: str | None
    job: EventLogJobResponse | None = None
    origin: EventLogOrigin | None = None

    def titled(self) -> str:
        """Il nome da mostrare: due fogli dello stesso Excel sono due log."""
        return f"{self.name} · {self.sheet}" if self.sheet else self.name


class ObjectTypeChoice(BaseModel):
    """Un tipo di oggetto di un log OCEL, fra cui il consulente sceglie da dove guardare il processo."""

    name: str
    objects: int
    # Gli eventi che ne riguardano almeno uno.
    events: int


class EventLogPreviewResponse(BaseModel):
    format: EventLogFormat
    delimiter: str | None
    columns: list[str]
    row_count: int
    sample_rows: list[list[str]]
    object_types: list[ObjectTypeChoice] = Field(default_factory=list)


class EventLogLimitsResponse(BaseModel):
    """Quanto puo' essere grande un file su questa macchina, in byte, ed eventi analizzabili."""

    table: int
    xlsx: int
    #: Righe leggibili di un foglio da venti colonne.
    xlsx_rows: int
    xes: int
    ocel: int
    linked: int
    events: int


class TableColumnsResponse(BaseModel):
    """Che cosa c'e' in una tabella, prima di dire come si collega alle altre."""

    file: str
    # Il foglio, se il file e' un Excel che ne ha piu' di uno.
    sheet: str | None = None
    columns: list[str]
    sample_rows: list[list[str]]


class TableKeyResponse(BaseModel):
    """Le colonne che identificano una riga: una, o il codice e il numero di riga."""

    model_config = ConfigDict(from_attributes=True)

    columns: list[str]
    # Falso: e' solo una colonna senza ripetizioni, da confermare.
    certain: bool
    # Righe con un codice gia' visto, quante di queste hanno altri dati, e i codici.
    repeated: int
    conflicting: int
    examples: list[str]
    without_code: int


class TableRelationResponse(BaseModel):
    """Le colonne che portano a un'altra tabella, con la prova: quante righe trovano il loro codice."""

    model_config = ConfigDict(from_attributes=True)

    columns: list[str]
    # La posizione dell'altra tabella nella risposta.
    target: int
    rows: int
    missing_rows: int
    examples: list[str]
    # Piu' righe portano allo stesso oggetto.
    many: bool
    # Vuoto: provato. Altrimenti il motivo per cui decide il consulente.
    doubt: Doubt | None


class TableRelationsResponse(BaseModel):
    file: str
    sheet: str | None = None
    key: TableKeyResponse | None
    relations: list[TableRelationResponse]


class LinkedTablesResponse(BaseModel):
    """Le tabelle di un log gia' caricato, con le scelte da cui ripartire."""

    tables: list[TableColumnsResponse]
    choices: LinkedTables


class ShareEventLogRequest(BaseModel):
    event_log_id: str = Field(min_length=1, max_length=64)


class UploadedEventLogResponse(EventLogResponse):
    created: bool
    preview: EventLogPreviewResponse


class ApplyEventLogMappingRequest(BaseModel):
    """Il mapping scritto nel wizard, oppure la versione di un template salvato."""

    model_config = ConfigDict(extra="forbid")

    mapping: ColumnMapping | None = None
    template_id: int | None = None
    # Il separatore indicato dal consulente al posto di quello riconosciuto.
    delimiter: Delimiter | None = None
    # Attivita' del log -> elemento BPMN (None = ignorata). Assente: il
    # suggerimento automatico per nomi identici.
    activity_matches: dict[str, str | None] | None = None
    # Risorsa del log -> risorsa del modello (None = ignorata). Assente: solo
    # nomi identici.
    resource_matches: dict[str, str | None] | None = None
    # Il ``mapped_at`` del log che il consulente aveva davanti (null = non ancora mappato): se un collega
    # ha salvato nel frattempo la richiesta si ferma. Assente: nessun confronto.
    seen_mapped_at: str | None = None

    @model_validator(mode="after")
    def _one_source(self):
        if (self.mapping is None) == (self.template_id is None):
            raise ValueError("indica il mapping oppure il template da applicare, non entrambi")
        return self


class QualityIssueResponse(BaseModel):
    code: IssueCode
    message: str
    count: int
    rows: list[int]
    excludes_rows: bool


class LifecycleStateResponse(BaseModel):
    """Un valore della colonna del ciclo di vita, e il significato con cui e' stato letto."""

    value: str
    rows: int
    phase: Phase | None


class QualityReportResponse(BaseModel):
    rows_read: int
    rows_excluded: int
    events: int
    cases: int
    activities: int
    resources: int
    period_start: datetime | None
    period_end: datetime | None
    events_without_start: int
    issues: list[QualityIssueResponse]
    # Il periodo senza le date isolate; assente nei report salvati prima che si calcolasse.
    usual_start: datetime | None = None
    usual_end: datetime | None = None
    lifecycle: list[LifecycleStateResponse] = Field(default_factory=list)


class ActivityMatchResponse(BaseModel):
    activity: str
    events: int
    element_id: str | None
    reason: MatchReason


class ModelElementResponse(BaseModel):
    element_id: str
    name: str


class ActivityMatchReportResponse(BaseModel):
    # La versione del BPMN usata; None se il processo non ha ancora un BPMN.
    bpmn_version_id: int | None
    # True se l'abbinamento e' quello deciso dal consulente.
    confirmed: bool
    matches: list[ActivityMatchResponse]
    unmatched_activities: list[str]
    unobserved_elements: list[ModelElementResponse]


class ResourceMatchResponse(BaseModel):
    resource: str
    events: int
    model_resource_id: str | None
    reason: MatchReason


class ModelResourceResponse(BaseModel):
    resource_id: str
    name: str


class ResourceMatchReportResponse(BaseModel):
    """Le risorse del log (persone, utenti) e le risorse del modello (pool e lane)."""

    confirmed: bool
    matches: list[ResourceMatchResponse]
    unmatched_resources: list[str]
    unobserved_model_resources: list[ModelResourceResponse]
    # Eventi senza risorsa nel log: non si abbinano a niente, si contano.
    events_without_resource: int


class ObjectTypeResponse(BaseModel):
    """Un tipo di oggetto del log, e che cosa si perde guardando il log da li'."""

    name: str
    is_case: bool
    columns: list[str]
    objects: int
    # Eventi che ne riguardano almeno uno.
    events: int
    left_out: int
    # Eventi che ne riguardano piu' d'uno, e le righe in piu' che ne nascerebbero.
    copied: int
    copies: int
    # Per altro tipo: casi in cui la stessa attivita' torna su oggetti diversi.
    mixed_cases: dict[str, int]


class EventLogAnalysisResponse(BaseModel):
    event_log: EventLogResponse
    quality: QualityReportResponse
    activities: ActivityMatchReportResponse
    resources: ResourceMatchReportResponse
    # Gli stessi KPI di un run simulato; None se nessun evento e' valido.
    summary: dict[str, Any] | None
    # Il caso e gli altri oggetti indicati dal consulente; vuoto se non ne ha indicati.
    objects: list[ObjectTypeResponse] = []


class ConformanceDeviationResponse(BaseModel):
    element_id: str
    name: str
    # Casi in cui l'elemento e' stato eseguito senza che il modello lo consentisse.
    executed_out_of_order: int
    # Casi finiti con il modello ancora in attesa di questo elemento.
    left_waiting: int
    # Casi distinti con almeno una delle due deviazioni.
    cases_affected: int
    # Falso: l'attivita' sta nel modello di riferimento ma il disegno non la mostra.
    on_drawing: bool


class ConformanceVariantResponse(BaseModel):
    activities: list[str]
    cases: int
    fitness: float
    fits: bool
    out_of_order: list[str]
    waiting: list[str]
    unmodeled: list[str]


class ConformanceStepImpactResponse(BaseModel):
    """Durata mediana, in secondi, dei casi conclusi con e senza un'attivita' fuori dal modello."""

    activity: str
    cases_with: int
    cases_without: int
    typical_with: float
    typical_without: float


class ConformanceWarningResponse(BaseModel):
    """Codice stabile e parametri: il testo lo scrive il client nella sua lingua."""

    code: str
    params: dict[str, str | int]


class UnusedPathResponse(BaseModel):
    """Una strada che il disegno permette e che nessun caso ha preso. Senza ``after`` e' l'inizio del caso."""

    after: str | None
    element_id: str
    name: str
    cases: int


class ConformancePrecisionResponse(BaseModel):
    """Quanto di cio' che il disegno permette succede davvero (ETC precision)."""

    value: float
    # Il conto dietro al numero: possibilita' offerte dal disegno, passo per passo, e quelle mai prese.
    allowed: int
    unused: int
    unused_paths: list[UnusedPathResponse]


class HiddenStepResponse(BaseModel):
    """Un'attivita' del modello che il disegno non mostra, e fra quali riquadri si fa di solito (``None``: l'inizio o la fine)."""

    activity: str
    cases: int
    after: str | None
    before: str | None


class ReferenceModelResponse(BaseModel):
    """Il modello ricavato dal log di cui il disegno e' una vista semplificata."""

    activities: int
    shown: int
    hidden: list[HiddenStepResponse]


class EventLogConformanceResponse(BaseModel):
    """Token-based replay dei casi reali sul BPMN corrente del processo."""

    event_log: EventLogResponse
    # La versione del BPMN riprodotta e quella su cui e' stato confermato
    # l'abbinamento: se differiscono, il risultato va riletto con cautela.
    bpmn_version_id: int | None
    mapping_bpmn_version_id: int | None
    # Con che cosa si confrontano i casi. Il modello: gli scostamenti sono comportamenti insoliti, non regole violate.
    # ``None``: il disegno, che qualcuno ha scritto o cambiato.
    reference: ReferenceModelResponse | None
    fitness: float
    # None se nessun caso comincia come vuole il disegno.
    precision: ConformancePrecisionResponse | None
    cases: int
    fitting_cases: int
    fitting_share: float
    # Casi fuori dal disegno solo per attivita' che lui non riporta, e quanti eventi sono di quelle attivita':
    # `fitness` misura solo i passi disegnati.
    only_unmodeled_cases: int
    events: int
    unmodeled_events: int
    deviations: list[ConformanceDeviationResponse]
    variants: list[ConformanceVariantResponse]
    unmodeled_activities: dict[str, int]
    step_impacts: list[ConformanceStepImpactResponse]
    unobserved_elements: list[ModelElementResponse]
    excluded_variants: int
    excluded_cases: int
    warnings: list[ConformanceWarningResponse]


class ConformanceCaseResponse(BaseModel):
    case_id: str
    # I passi da togliere o aggiungere perche' il caso segua il disegno: zero se lo segue.
    corrections: int
    # Se il caso e' insolito per il log da cui viene il disegno, e quanto (piu' alto, piu' raro).
    # ``None``: il disegno non viene da un log.
    unusual: bool | None
    rarity: float | None


class ConformanceCasesResponse(BaseModel):
    """Le correzioni caso per caso, chi ne chiede di piu' prima."""

    total: int
    # Vero: il minimo possibile. Falso: una stima, il disegno ha rami che si incrociano.
    exact: bool
    # I casi delle varianti piu' rare, che non si contano.
    excluded_cases: int
    cases: list[ConformanceCaseResponse]


class SaveEventLogTemplateRequest(BaseModel):
    """Salva un mapping. Con ``template_key`` aggiunge una versione a un template esistente."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    mapping: ColumnMapping
    columns: list[str] = Field(min_length=1, max_length=500)
    template_key: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def _mapping_uses_these_columns(self):
        missing = sorted(self.mapping.columns() - set(self.columns))
        if missing:
            raise ValueError(f"il mapping usa colonne che il template non ha: {', '.join(missing)}")
        return self


class ComparisonSpreadResponse(BaseModel):
    """Durate in secondi: mediana, media e il valore entro cui stanno 9 casi su 10."""

    model_config = ConfigDict(from_attributes=True)

    cases: int
    typical: float
    average: float
    p90: float


class ComparisonRepeatResponse(BaseModel):
    activity: str
    cases: int
    # Esecuzioni oltre la prima, su tutti i casi.
    extra: int


class ComparisonTransitionResponse(BaseModel):
    # None se nessun caso ha i due passi in quest'ordine.
    spread: ComparisonSpreadResponse | None
    unfinished: int
    # Casi in cui il secondo passo finisce mentre il primo e' in corso.
    overlapping: int


class ComparisonEndingResponse(BaseModel):
    activity: str
    cases: int


class ComparisonGroupResponse(BaseModel):
    value: str
    duration: ComparisonSpreadResponse
    transition: ComparisonSpreadResponse | None
    repeated_share: float
    # Casi del gruppo con il passo scelto; None se non se ne e' scelto uno.
    step_share: float | None


class ComparisonEffectResponse(BaseModel):
    """Differenza di durata, in secondi, fra i casi con e senza un passo."""

    cases_with: int
    cases_without: int
    typical: float
    average: float
    # Meta' dell'intervallo di confidenza al 95% della media.
    average_margin: float


class ComparisonParityResponse(ComparisonEffectResponse):
    # Gruppi con abbastanza casi da tutte e due le parti.
    groups: int


class EventLogComparisonResponse(BaseModel):
    """Confronti fra gruppi di casi del log: non serve un BPMN."""

    cases: int
    concluded: int
    closed_by: list[str]
    # Con quale passo finiscono i casi non conclusi, i piu' frequenti.
    other_endings: list[ComparisonEndingResponse]
    steps: list[str]
    columns: list[str]
    repeats: list[ComparisonRepeatResponse]
    repeated_cases: int
    transition: ComparisonTransitionResponse | None
    groups: list[ComparisonGroupResponse]
    other_groups: int
    effect: ComparisonEffectResponse | None
    parity: ComparisonParityResponse | None


class SegmentTimeResponse(BaseModel):
    value: str
    cases: int
    # None con troppo pochi tempi misurati.
    spread: ComparisonSpreadResponse | None
    measured: int


class PairTimeResponse(BaseModel):
    first: str
    then: str
    spread: ComparisonSpreadResponse | None
    unfinished: int
    overlapping: int
    segments: list[SegmentTimeResponse]


class RecurrenceResponse(BaseModel):
    activity: str
    executions: int
    # Senza una colonna del documento scelta: None.
    distinct: int | None
    day_only: bool
    batches: int
    batched_share: float
    batch_size: float | None
    batch_every: float | None
    # Da lunedi': la somma e' 1.
    weekdays: list[float]


class DeviationResponse(BaseModel):
    kind: Literal["present", "repeated"]
    activity: str
    cases: int
    share: float
    extra: float
    impact: float
    segments: int | None


class EventLogDiagnosticsResponse(BaseModel):
    """Lotti, esecuzioni condivise e scostamenti ordinati per impatto."""

    cases: int
    concluded: int
    closed_by: list[str]
    shared_columns: list[str]
    segment_columns: list[str]
    recurrences: list[RecurrenceResponse]
    deviations: list[DeviationResponse]


class CasePopulationsResponse(BaseModel):
    concluded: int
    cancelled: int
    open: int


class EventLogTimingsResponse(BaseModel):
    """Tempi fra coppie di attivita', per popolazione di casi e per segmento."""

    cases: int
    closed_by: list[str]
    cancelled_by: list[str]
    # Ogni caso sta in una sola: la somma e' ``cases``.
    populations: CasePopulationsResponse
    steps: list[str]
    columns: list[str]
    pairs: list[PairTimeResponse]
    other_segments: int
    unassigned: int


class DocumentKindResponse(BaseModel):
    step: str
    cancelled_by: str | None
    recorded: int
    cancelled: int
    # Annullamenti senza un documento valido prima di loro.
    stray_cancellations: int


class DocumentOutcomeResponse(BaseModel):
    outcome: DocumentOutcome
    cases: int
    firsts: int
    seconds: int


class DocumentBalanceResponse(BaseModel):
    """I totali dei casi con documenti di entrambi i tipi: la somma degli esiti e' ``cases``."""

    cases: int
    balanced: int
    over: int
    under: int
    ahead: int
    unknown: int


class DocumentPairResponse(BaseModel):
    first: str
    second: str
    # Documenti validi: la somma degli esiti.
    firsts: int
    seconds: int
    outcomes: list[DocumentOutcomeResponse]
    # ``cases`` qui conta le coppie.
    wait: ComparisonSpreadResponse | None
    # Coppie con il documento successivo registrato prima dell'altro.
    early: int
    early_cases: int
    repeated_cases: int
    balance: DocumentBalanceResponse | None


class EventLogDocumentsResponse(BaseModel):
    """Consegne, fatture, pagamenti: ogni documento con il suo successivo, o il motivo per cui non si associa."""

    cases: int
    steps: list[str]
    # Vuoto: nessun documento scelto ne' riconosciuto dal nome dei passi.
    kinds: list[DocumentKindResponse]
    pairs: list[DocumentPairResponse]
    references: list[str]
    reference: str | None
    amounts: list[str]
    flat_amounts: list[str]
    amount: str | None
    copies: int


class DocumentCaseResponse(BaseModel):
    case_id: str
    # Righe del file che provano l'esito.
    rows: list[int]


class DocumentCasesResponse(BaseModel):
    total: int
    cases: list[DocumentCaseResponse]


class MeasuredParameterResponse(BaseModel):
    """Un valore della simulazione misurato sui casi reali, nell'unita' della bozza."""

    kind: Literal["arrival", "duration", "headcount", "branch"]
    # Attivita', ruolo o ramo; assente per gli arrivi. Per un ramo, ``parent_id`` e' la decisione.
    target_id: str | None = None
    parent_id: str | None = None
    value: float
    observations: int
    # Perche' va guardato prima di usarlo; vuoto = si puo' inserire subito.
    reasons: list[Literal["few_cases", "outside_calendar", "partial_fit"]] = Field(default_factory=list)


class MeasuredParametersResponse(BaseModel):
    """I valori misurati sull'ultimo event log analizzato del processo; ``event_log`` assente se non ce n'e'."""

    event_log: EventLogResponse | None = None
    parameters: list[MeasuredParameterResponse] = Field(default_factory=list)


DrawingDetail = Literal["essential", "balanced", "detailed"]
#: Colonne di segmentazione oltre alla prima.
MAX_MORE_COLUMNS = 2


class SplitColumnResponse(BaseModel):
    name: str
    groups: int


class DrawnProcessRef(BaseModel):
    id: str
    name: str


class SplitGroupResponse(BaseModel):
    """Un gruppo di casi e il disegno che se ne ricaverebbe."""

    # None: tutti i casi del file, senza dividerli.
    value: str | None
    cases: int
    events: int
    steps: list[str]
    # I passi troppo rari per stare nel disegno, con i casi in cui compaiono.
    left_out: list[ComparisonEndingResponse]
    # I processi gia' creati da questo gruppo.
    processes: list[DrawnProcessRef]


class EventLogSplitResponse(BaseModel):
    columns: list[SplitColumnResponse]
    column: str | None
    detail: DrawingDetail
    groups: list[SplitGroupResponse]
    other_groups: int
    # Casi senza un valore, o con due valori diversi: non stanno in nessun gruppo.
    ungrouped_cases: int


class LifecycleResponse(BaseModel):
    """Il ciclo di vita di un tipo di oggetto."""

    name: str
    is_case: bool
    objects: int
    events: int
    activities: int
    # Per altro tipo: gli oggetti in cui la stessa attivita' torna su oggetti diversi di quel tipo.
    mixed: dict[str, int]
    # I processi gia' creati da questo ciclo di vita.
    processes: list[DrawnProcessRef]


class ActivityTouchResponse(BaseModel):
    """Gli oggetti di un tipo in un'attivita'."""

    model_config = ConfigDict(from_attributes=True)

    object_type: str
    events: int
    # Eventi che ne riguardano piu' d'uno insieme, e il massimo in un evento solo.
    several: int
    most: int


class LifecycleActivityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    events: int
    # Eventi che riguardano almeno due tipi di oggetto.
    together: int
    touches: list[ActivityTouchResponse]


class EventLogLifecyclesResponse(BaseModel):
    types: list[LifecycleResponse]
    activities: list[LifecycleActivityResponse]


class LifecycleStepResponse(BaseModel):
    activity: str
    # ``None``: troppo raro per stare nel disegno.
    element_id: str | None
    # Gli oggetti che hanno il passo.
    objects: int


class LifecycleDrawingResponse(BaseModel):
    object_type: str
    detail: DrawingDetail
    objects: int
    bpmn_xml: str
    steps: list[LifecycleStepResponse]


class DrawProcessRequest(BaseModel):
    """Un gruppo del log che diventa un processo, con il suo disegno e il suo file."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    column: str | None = Field(default=None, max_length=500)
    # Altre colonne: il valore e' la combinazione, come la dice EventLogSplitResponse.
    also: list[Annotated[str, Field(max_length=500)]] = Field(default=[], max_length=MAX_MORE_COLUMNS)
    value: str | None = Field(default=None, max_length=2000)
    # Il ciclo di vita di questo tipo di oggetto, al posto di un gruppo di casi.
    object_type: str | None = Field(default=None, max_length=500)
    detail: DrawingDetail = "balanced"

    @model_validator(mode="after")
    def _column_with_value(self):
        if self.object_type is not None and self.column is not None:
            raise ValueError("indica un gruppo di casi o un tipo di oggetto, non tutti e due")
        if (self.column is None) != (self.value is None):
            raise ValueError("indica la colonna e il suo valore, o nessuno dei due")
        if self.also and self.column is None:
            raise ValueError("indica prima la colonna principale")
        return self


class DrawnProcessResponse(BaseModel):
    process: DrawnProcessRef
    event_log: EventLogResponse


class EventLogTemplateResponse(BaseModel):
    id: int
    template_key: str
    version: int
    name: str
    mapping: ColumnMapping
    columns: list[str]
    created_at: str


class ProcessLogResponse(BaseModel):
    """Il log con cui un processo entra nella mappa: l'ultimo mappato."""

    process_id: str
    # ``no_log``: nessun file. ``not_mapped``: il file c'e', le colonne non sono confermate. ``failed``: non si legge.
    state: Literal["ready", "no_log", "not_mapped", "failed"]
    event_log_id: str | None = None
    name: str | None = None
    columns: list[str] = Field(default_factory=list)
    # Il fuso con cui si leggono le date del file.
    timezone: str | None = None


class LinkSideResponse(BaseModel):
    """I casi di un processo: ``linked + missing + outside + uncoded = cases``."""

    cases: int
    linked: int
    missing: int
    outside: int
    uncoded: int


class ProcessLinkResponse(BaseModel):
    """Un passaggio fra due processi visto nei dati."""

    from_process_id: str
    to_process_id: str
    from_column: str
    to_column: str
    # Le colonne le ha scelte il consulente.
    chosen: bool
    order: LinkOrder
    codes: int
    sent: LinkSideResponse
    received: LinkSideResponse
    after: int
    during: int
    before: int
    wait: ComparisonSpreadResponse | None
    # Il processo attraverso cui passa: il collegamento c'e', ma non e' diretto.
    through: str | None = None


class SeparateProcessesResponse(BaseModel):
    """Due processi che il consulente ha detto non collegati."""

    process_id: str
    other_process_id: str


class ProcessLinksResponse(BaseModel):
    processes: list[ProcessLogResponse]
    links: list[ProcessLinkResponse]
    separate: list[SeparateProcessesResponse]


class ChooseLinkRequest(BaseModel):
    """Le due colonne con lo stesso codice; tutte e due vuote = i processi non sono collegati."""

    model_config = ConfigDict(extra="forbid")

    column: str | None = Field(default=None, max_length=500)
    other_column: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _both_or_none(self):
        if bool(self.column) != bool(self.other_column):
            raise ValueError("indica una colonna per ognuno dei due file, o nessuna")
        return self


class LinkedCaseResponse(BaseModel):
    code: str | None
    from_case: str | None
    from_end: datetime | None
    to_case: str | None
    to_start: datetime | None


class LinkedCasesResponse(BaseModel):
    total: int
    cases: list[LinkedCaseResponse]
