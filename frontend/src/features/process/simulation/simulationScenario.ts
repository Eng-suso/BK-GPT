import {
  sanitizeAttributes,
  sanitizeGatewayRules,
  sanitizePriorities,
  toModelPatch,
  type BranchRuleDraft,
  type CaseAttributeDraft,
  type GatewayRulesDraft,
} from "./caseRules";
import {
  goalIssue,
  goalSeconds,
  sanitizeSlaSegments,
  slaSegmentIssues,
  slaSegmentsInput,
  type SlaGoalDraft,
  type SlaGoalIssue,
  type SlaSegmentDraft,
} from "./slaSegments";
import { BAND_ATTRIBUTE_NAME, arrivalBandIssues, arrivalBandsInput, sanitizeArrivalBands, type ArrivalBandDraft } from "./arrivalBands";
import { instancesIssue } from "./instances";
import { arrivalMonthIssues, arrivalMonthsInput, monthsNeedPoisson, sanitizeArrivalMonths, type ArrivalMonthDraft } from "./arrivalMonths";
import { batchValid, sanitizeBatch, type BatchDraft } from "./taskBatch";
import { durationWindowIssues, durationWindowsInput, sanitizeDurationWindows, type DurationWindowDraft } from "./durationWindows";
import {
  reworkInput,
  reworkIssue,
  sanitizeRework,
  sanitizeSkip,
  skipInput,
  skipIssue,
  type ReworkDraft,
  type SkipDraft,
} from "./flowRules";
import { outcomeAttributes, outcomeInput, outcomeIssue, sanitizeOutcome, type OutcomeDraft } from "./taskOutcome";
import {
  simCalendarSchema,
  type CreateSimulationRunInput,
  type DistributionName,
  type ScenarioTemplate,
  type ScenarioTemplateResource,
  type SimCalendar,
} from "./simulationTypes";

export type ResourceDraft = {
  id: string;
  name: string;
  costPerHour: number;
  amount: number;
  source?: ScenarioTemplateResource;
  parametersConfirmed?: boolean;
  /** Assente = il calendario standard. */
  calendarId?: string;
  /** SIM-30: unità in più presenti solo nel calendario del turno. */
  shifts?: ShiftDraft[];
  /** SIM-09b: un sistema o una macchina; senza calendario lavora sempre, niente turni. */
  kind?: "system" | "agent";
};

/** Un turno di rinforzo: `amount` unità in più nel calendario `calendarId`. */
export type ShiftDraft = { amount: number; calendarId: string };

/** Un turno da correggere: unità fuori scala o calendario che non c'è (più). */
export function shiftIssue(shift: ShiftDraft, calendars: CalendarDraft[]): "amount" | "calendar" | null {
  if (!(Number.isInteger(shift.amount) && shift.amount >= 1 && shift.amount <= 1000)) return "amount";
  return calendars.some((c) => c.id === shift.calendarId) ? null : "calendar";
}

/** La durata di un'attività per un ruolo, in minuti. */
export type DurationDraft = {
  meanMinutes: number;
  distribution: DistributionName;
  /** Facoltativi: assenti, il backend applica le ipotesi standard. */
  stdMinutes?: number;
  minMinutes?: number;
  maxMinutes?: number;
};

/** Un altro ruolo che può svolgere l'attività, con la sua durata (A2-2). */
export type AssignmentDraft = DurationDraft & { resourceId: string };

export type TaskDraft = DurationDraft & {
  resourceId: string;
  assignmentSource?: "bpmn" | "manual";
  /** Gli altri ruoli: il motore dà il caso al primo libero. */
  otherAssignments?: AssignmentDraft[];
  /** Le affermazioni dei file collegate come fonte della durata (SIM-07). */
  claims?: { claimId: number; label: string }[];
  /** SIM-10: euro per ogni esecuzione, oltre al tempo delle risorse. Assente = nessuno. */
  fixedCost?: number;
  /** SIM-32: durata per categoria di un attributo; le categorie senza voce usano la base. */
  durationBy?: {
    attributeId: string;
    variants: Record<string, DurationDraft>;
    /** SIM-32b: per un attributo numerico, soglie crescenti "fino a" con la loro durata. */
    thresholds?: { upTo: number; duration: DurationDraft }[];
  };
  /** SIM-35: una quota dei casi salta l'attività. */
  skip?: SkipDraft;
  /** SIM-35: finita l'attività, una quota torna indietro a rifare il lavoro. */
  rework?: ReworkDraft;
  /** SIM-33b: la durata cambia con l'ora in cui l'attività inizia. */
  durationWindows?: DurationWindowDraft[];
  /** CORE-M7: l'attività parte a lotti, in giorni e ora fissi. */
  batch?: BatchDraft;
  /** SIM-11h: istanze per caso di una multi-istanza che il BPMN non fissa. Assente = una. */
  instances?: number;
  /** SIM-31b: finita l'attività, il caso riceve un esito che le regole a valle leggono. */
  outcome?: OutcomeDraft;
  /** SIM-22b: il consulente la segna come passo che non aggiunge valore; l'advisor propone di toglierla. */
  removable?: boolean;
};

function withoutInstances(task: TaskDraft): TaskDraft {
  const rest = { ...task };
  delete rest.instances;
  return rest;
}

/** La durata di base di un'attivita', senza ruolo ne' altro. */
export function durationOf(task: DurationDraft): DurationDraft {
  const { meanMinutes, distribution, stdMinutes, minMinutes, maxMinutes } = task;
  return { meanMinutes, distribution, stdMinutes, minMinutes, maxMinutes };
}

/** Le durate per categoria che si inviano: le categorie attuali dell'attributo, la base dove manca. */
export type DurationVariantDraft = { value?: string; upTo?: number; duration: DurationDraft };

/** Le soglie in ordine crescente e tutte finite, senza ripetizioni: altrimenti la durata va rivista. */
export function thresholdsValid(thresholds: { upTo: number }[]): boolean {
  return thresholds.length > 0 && thresholds.every((t, i) => Number.isFinite(t.upTo) && (i === 0 || t.upTo > thresholds[i - 1].upTo));
}

export function durationVariants(task: TaskDraft, attributes: CaseAttributeDraft[]): { attribute: string; variants: DurationVariantDraft[] } | null {
  const attribute = attributes.find((a) => a.id === task.durationBy?.attributeId);
  if (!task.durationBy || !attribute) return null;
  if (attribute.kind === "number") {
    const name = attribute.name.trim();
    const thresholds = task.durationBy.thresholds ?? [];
    if (!name || !thresholdsValid(thresholds)) return null;
    return { attribute: name, variants: thresholds.map((t) => ({ upTo: t.upTo, duration: t.duration })) };
  }
  // Senza nome il backend non saprebbe a quale attributo legarla: la durata va rivista.
  const name = attribute.name.trim();
  const values = attribute.categories.map((c) => c.value.trim()).filter(Boolean);
  if (!name || values.length === 0) return null;
  return {
    attribute: name,
    variants: values.map((value) => ({ value, duration: task.durationBy?.variants[value] ?? durationOf(task) })),
  };
}

/** Un calendario di lavoro dello scenario, con orari ``HH:MM``. */
export type CalendarDraft = SimCalendar;

/** element_id -> flow_id -> probability (0–100) */
export type GatewayDraft = Record<string, number>;

/** Come arrivano i casi (A2-3): la media fra due arrivi e' ``arrivalIntervalMinutes``. */
export type ArrivalDraft = Omit<DurationDraft, "meanMinutes"> & {
  /** Assente = il calendario standard. */
  calendarId?: string;
  /** SIM-08: un ritmo per fascia oraria. Presenti, contano solo loro. */
  bands?: ArrivalBandDraft[];
  /** SIM-33: la fascia di arrivo diventa l'attributo del caso `fascia_arrivo`. */
  bandAttribute?: boolean;
  /** SIM-08b: un ritmo diverso per mese, sopra le fasce o sugli arrivi esponenziali. */
  months?: ArrivalMonthDraft[];
};

/**
 * SIM-13: il caso si chiude entro ``target`` ore o giorni per almeno
 * ``sharePercent`` dei casi. SIM-13b: un gruppo di casi puo' averne uno suo.
 */
export type SlaDraft = SlaGoalDraft & { segments?: SlaSegmentDraft[] };
export type SlaIssue = SlaGoalIssue | "segments";

export const slaSeconds = goalSeconds;

export function slaIssue(sla: SlaDraft, attributes: CaseAttributeDraft[]): SlaIssue | null {
  return goalIssue(sla) ?? (slaSegmentIssues(sla.segments ?? [], attributes).some((issue) => issue !== null) ? "segments" : null);
}

/**
 * Da dove viene un valore della bozza. Se il valore attuale è diverso da
 * `value`, il consulente l'ha cambiato: vince lui, e la proposta si può ripristinare.
 */
export type ParameterOrigin = {
  value: number;
  /** L'affermazione che lo dice; assente per un valore scritto o accettato a mano. */
  claimId?: number;
  /** Il log che lo misura, al posto dell'affermazione. */
  logId?: string;
  label?: string;
  confirmed?: boolean;
  /** Il valore scritto a mano al posto di quello letto: già deciso, e la proposta resta ripristinabile. */
  manual?: number;
};

export type ScenarioDraft = {
  scenarioName: string;
  totalCases: number;
  arrivalIntervalMinutes: number;
  arrival?: ArrivalDraft;
  /** L'obiettivo di servizio: facoltativo, il run ne misura l'esito. */
  sla?: SlaDraft;
  /** SIM-10: euro per ogni caso completato. Assente = nessuno. */
  caseFixedCost?: number;
  /** SIM-03: i primi casi restano fuori dai KPI. Assente = nessuno. */
  warmupCases?: number;
  /** SIM-03: un periodo in giorni invece di un numero di casi. Presente = si simula il periodo. */
  horizonDays?: number;
  /** SIM-04: quante volte ripetere lo scenario (1-20). Assente = una. */
  replications?: number;
  /** fallback duration for tasks without their own config */
  defaultTaskMinutes: number;
  resources: ResourceDraft[];
  excludedResourceIds?: string[];
  tasks: Record<string, TaskDraft>;
  gateways: Record<string, GatewayDraft>;
  calendars?: CalendarDraft[];
  /** Attributi che ogni caso riceve all'arrivo (A2-1). */
  caseAttributes?: CaseAttributeDraft[];
  /** Decisioni instradate per regola: element_id -> flow_id -> gruppi di condizioni. */
  gatewayRules?: Record<string, GatewayRulesDraft>;
  /** SIM-12: chi passa prima in coda. Indice 0 = priorita' 1, servita per prima. */
  casePriorities?: BranchRuleDraft[];
  /** Proposte di fonti scartate dal consulente: element_id -> id delle affermazioni. */
  dismissedClaims?: Record<string, number[]>;
  /** L'origine dei valori letti nelle interviste o confermati, per chiave di `parameterReview.ts`. */
  parameterOrigins?: Record<string, ParameterOrigin>;
  /** SIM-11d: element_id -> quanto il caso aspetta a quel messaggio o segnale. Assente = prosegue subito. */
  waits?: Record<string, DurationDraft>;
};

export const DEFAULT_SCENARIO: ScenarioDraft = {
  scenarioName: "Baseline AS-IS",
  totalCases: 100,
  arrivalIntervalMinutes: 30,
  defaultTaskMinutes: 15,
  resources: [],
  tasks: {},
  gateways: {},
};

export function resourceParametersValid(resource: ResourceDraft): boolean {
  return Boolean(resource.id) && Boolean(resource.name.trim()) && Number.isFinite(resource.costPerHour) &&
    resource.costPerHour >= 0 && Number.isInteger(resource.amount) &&
    resource.amount >= 1 && resource.amount <= 1000;
}

export function scenarioResourceIssues(draft: ScenarioDraft) {
  const missingResources = draft.resources.length === 0;
  const pending = draft.resources.filter((r) => r.parametersConfirmed === false || !resourceParametersValid(r)).length;
  const ids = new Set(draft.resources.map((r) => r.id));
  const unassigned = Object.values(draft.tasks).filter((task) => !ids.has(task.resourceId)).length;
  return { missingResources, pending, unassigned,
    ready: !missingResources && ids.size === draft.resources.length && pending === 0 && unassigned === 0 && Object.keys(draft.tasks).length > 0 };
}

/** Quali parametri della durata ha senso indicare per ogni distribuzione. */
export const DISTRIBUTION_PARAMETERS: Record<DistributionName, { mean: boolean; std: boolean; bounds: boolean }> = {
  fixed: { mean: true, std: false, bounds: false },
  expon: { mean: true, std: false, bounds: true },
  uniform: { mean: false, std: false, bounds: true },
  norm: { mean: true, std: true, bounds: true },
  lognorm: { mean: true, std: true, bounds: true },
  gamma: { mean: true, std: true, bounds: true },
};

export type TaskDurationIssue = "uniformBounds" | "boundsOrder" | "meanOutsideBounds";

/** Minuti in secondi, preservando i decimali accettati dal backend. */
const seconds = (minutes: number | undefined) =>
  minutes === undefined ? undefined : minutes * 60;

/** Cosa manca alla durata per costruire la richiesta; il resto lo valida il backend. */
export function taskDurationIssue(task: DurationDraft): TaskDurationIssue | null {
  if (!DISTRIBUTION_PARAMETERS[task.distribution].bounds) return null;
  if (task.distribution === "uniform" && (task.minMinutes === undefined || task.maxMinutes === undefined)) {
    return "uniformBounds";
  }
  // Confronto sugli stessi secondi decimali inviati al backend.
  const minimum = seconds(task.minMinutes);
  const maximum = seconds(task.maxMinutes);
  if (minimum !== undefined && maximum !== undefined && minimum >= maximum) return "boundsOrder";
  // Le regole del backend: l'esponenziale vuole la media strettamente dentro i limiti,
  // la normale anche sui limiti. Lognormale e gamma non la vincolano.
  const mean = task.meanMinutes * 60;
  if (task.distribution === "expon" && ((minimum !== undefined && mean <= minimum) || (maximum !== undefined && mean >= maximum))) {
    return "meanOutsideBounds";
  }
  if (task.distribution === "norm" && ((minimum !== undefined && mean < minimum) || (maximum !== undefined && mean > maximum))) {
    return "meanOutsideBounds";
  }
  return null;
}

export type CalendarIssue = "name" | "periods" | "periodOrder";

export function calendarIssue(calendar: CalendarDraft): CalendarIssue | null {
  if (!calendar.name.trim()) return "name";
  if (calendar.periods.length === 0) return "periods";
  // Un periodo che passa la mezzanotte va diviso in due.
  if (calendar.periods.some((period) => !period.begin || !period.end || period.begin >= period.end)) return "periodOrder";
  return null;
}

export function scenarioParameterIssues(draft: ScenarioDraft) {
  const attributes = draft.caseAttributes ?? [];
  const durations = Object.values(draft.tasks).filter((task) =>
    [task, ...(task.otherAssignments ?? []), ...(durationVariants(task, attributes)?.variants.map((v) => v.duration) ?? [])]
      .some((duration) => taskDurationIssue(duration) !== null)
    // Una durata per categoria su un attributo tolto o non a categorie va rivista.
    || (task.durationBy !== undefined && durationVariants(task, attributes) === null)
    || durationWindowIssues(task.durationWindows ?? []).some((issue) => issue !== null)
    || !batchValid(task.batch)
    || instancesIssue(task.instances) !== null).length
    + Object.values(draft.waits ?? {}).filter((wait) => taskDurationIssue(wait) !== null).length;
  const calendars = (draft.calendars ?? []).filter((calendar) => calendarIssue(calendar) !== null).length;
  const arrival = taskDurationIssue(arrivalDuration(draft)) !== null
    || arrivalBandIssues(draft.arrival?.bands ?? []).some((issue) => issue !== null)
    || arrivalMonthIssues(draft.arrival?.months ?? []).some((issue) => issue !== null)
    || monthsNeedPoisson(draft.arrival?.months, Boolean(draft.arrival?.bands?.length), arrivalDuration(draft).distribution);
  const sla = draft.sla ? slaIssue(draft.sla, attributes) !== null : false;
  const badCost = (value: number | undefined) => value !== undefined && !(Number.isFinite(value) && value >= 0);
  const costs = badCost(draft.caseFixedCost) || Object.values(draft.tasks).some((task) => badCost(task.fixedCost));
  const activityIds = new Set(Object.keys(draft.tasks));
  // Salti e rilavorazioni leggono anche gli esiti delle attività (SIM-31b).
  const outcomes = outcomeAttributes(draft.tasks);
  const ruleAttributes = [...attributes, ...outcomes];
  const flowRules = Object.values(draft.tasks).filter((task) =>
    (task.skip !== undefined && skipIssue(task.skip, ruleAttributes) !== null)
    || (task.rework !== undefined && reworkIssue(task.rework, ruleAttributes, activityIds) !== null)).length;
  const badOutcomes = Object.entries(draft.tasks).filter(([elementId, task]) =>
    task.outcome !== undefined && outcomeIssue(elementId, task.outcome, attributes, outcomes) !== null).length;
  const shifts = draft.resources.filter((r) => (r.shifts ?? []).some((shift) => shiftIssue(shift, draft.calendars ?? []) !== null)).length;
  const warmup = warmupIssue(draft) !== null;
  const replications = draft.replications !== undefined && !(Number.isInteger(draft.replications) && draft.replications >= 1 && draft.replications <= 20);
  const horizon = horizonIssue(draft) !== null;
  return { durations, calendars, arrival, sla, costs, warmup, replications, horizon, flowRules, shifts, outcomes: badOutcomes,
    ready: durations === 0 && calendars === 0 && !arrival && !sla && !costs && !warmup && !replications && !horizon && flowRules === 0 && shifts === 0
      && badOutcomes === 0 };
}

export type WarmupIssue = "notWhole" | "noCaseLeft";

/** Il riscaldamento: un numero intero di casi, che lasci almeno un caso da misurare. */
export function warmupIssue(draft: ScenarioDraft): WarmupIssue | null {
  const warmup = draft.warmupCases;
  if (warmup === undefined || warmup === 0) return null;
  if (!Number.isInteger(warmup) || warmup < 0) return "notWhole";
  // Con un periodo i casi li stima il servizio, che rifiuta un riscaldamento senza casi da misurare.
  if (draft.horizonDays !== undefined) return null;
  return warmup >= draft.totalCases ? "noCaseLeft" : null;
}

export const MAX_HORIZON_DAYS = 366;

/** SIM-03: il periodo da simulare, in giorni interi da 1 a 366. */
export function horizonIssue(draft: ScenarioDraft): "range" | null {
  const days = draft.horizonDays;
  if (days === undefined) return null;
  return Number.isInteger(days) && days >= 1 && days <= MAX_HORIZON_DAYS ? null : "range";
}

/** IMP-01: oltre questo scarto fra media scritta e media simulata il ritmo dei casi cambia. */
const ARRIVAL_DRIFT = 0.1;

export type ArrivalsFaster = { meanSeconds: number; maxSeconds: number; producedSeconds: number; morePercent: number; suggestedMaxMinutes: number };

/**
 * Gli arrivi esponenziali con il massimo vicino alla media arrivano piu' fitti di quanto
 * scritto: Prosimos 2.1 scarta gli intervalli oltre il massimo e ne estrae altri
 * (esponenziale troncata). Stessa regola di ``prosimos_exponential_mean`` nel backend.
 */
export function arrivalsRunFaster(arrival: DurationDraft): ArrivalsFaster | null {
  if (arrival.distribution !== "expon" || arrival.maxMinutes === undefined) return null;
  const mean = arrival.meanMinutes * 60;
  const minimum = (arrival.minMinutes ?? 0) * 60;
  const scale = mean - minimum;
  const maximum = arrival.maxMinutes * 60;
  const span = maximum - minimum;
  if (!(scale > 0) || !(span > 0)) return null;
  const tail = Math.exp(-span / scale);
  const produced = minimum + scale - (span * tail) / (1 - tail);
  if (produced >= mean * (1 - ARRIVAL_DRIFT)) return null;
  return {
    meanSeconds: mean,
    maxSeconds: maximum,
    producedSeconds: produced,
    morePercent: Math.round(((mean / produced - 1) * 100) / 5) * 5,
    suggestedMaxMinutes: arrival.meanMinutes * 5,
  };
}

/**
 * L'avviso per la bozza: con fasce o ritmi per mese gli arrivi li genera il runner dalla
 * sola media (nessun taglio); con limiti non validi il pannello mostra prima l'errore.
 */
export function draftArrivalsRunFaster(draft: ScenarioDraft): ArrivalsFaster | null {
  if (draft.arrival?.bands?.length || draft.arrival?.months?.length) return null;
  const arrival = arrivalDuration(draft);
  return taskDurationIssue(arrival) === null ? arrivalsRunFaster(arrival) : null;
}

/** Gli arrivi come una durata: la stessa forma, gli stessi controlli, gli stessi campi. */
export function arrivalDuration(draft: ScenarioDraft): DurationDraft {
  const arrival = draft.arrival;
  return {
    meanMinutes: draft.arrivalIntervalMinutes,
    distribution: arrival?.distribution ?? "expon",
    stdMinutes: arrival?.stdMinutes,
    minMinutes: arrival?.minMinutes,
    maxMinutes: arrival?.maxMinutes,
  };
}

/** Aggiorna gli arrivi della bozza da una durata modificata nel pannello. */
/**
 * Aggiorna gli arrivi della bozza. Senza terzo argomento il calendario resta quello
 * di prima; con ``undefined`` esplicito torna il calendario standard.
 */
export function withArrival(draft: ScenarioDraft, next: DurationDraft, ...calendar: [calendarId: string | undefined] | []): ScenarioDraft {
  const { meanMinutes, ...rest } = next;
  const calendarId = calendar.length ? calendar[0] : draft.arrival?.calendarId;
  return {
    ...draft,
    arrivalIntervalMinutes: meanMinutes,
    arrival: { ...rest, calendarId, bands: draft.arrival?.bands, bandAttribute: draft.arrival?.bandAttribute, months: draft.arrival?.months },
  };
}

export function newCalendarId(existing: CalendarDraft[]): string {
  let n = existing.length + 1;
  while (existing.some((c) => c.id === `cal-${n}`)) n += 1;
  return `cal-${n}`;
}

/** Il nome del ruolo come lo mostra il pannello: per una lane anche la pool. */
export function roleLabel(resource: ResourceDraft): string {
  return resource.source?.pool_name && resource.source.kind === "lane" ? `${resource.source.pool_name} / ${resource.name}` : resource.name;
}

/** I ruoli dell'attività, il principale per primo. */
export function taskResourceIds(task: TaskDraft): string[] {
  return [task.resourceId, ...(task.otherAssignments ?? []).map((a) => a.resourceId)];
}

/**
 * Tiene solo gli altri ruoli che esistono ancora e che non ripetono un ruolo già
 * presente: un ruolo tolto dalle risorse, o diventato il principale, sparisce.
 */
export function withValidOtherAssignments(task: TaskDraft, resourceIds: ReadonlySet<string>): TaskDraft {
  if (task.otherAssignments === undefined) return task;
  // Una bozza salvata a mano o da una versione vecchia non deve rompere il pannello.
  if (!Array.isArray(task.otherAssignments)) return { ...task, otherAssignments: undefined };
  const seen = new Set([task.resourceId]);
  const kept = task.otherAssignments.filter((a) => {
    if (!a || typeof a !== "object" || !resourceIds.has(a.resourceId) || seen.has(a.resourceId)) return false;
    seen.add(a.resourceId);
    return true;
  });
  return kept.length === task.otherAssignments.length ? task : { ...task, otherAssignments: kept };
}

/** Un altro ruolo per l'attività: il primo non ancora usato, con la stessa durata come punto di partenza. */
export function newOtherAssignment(task: TaskDraft, resources: ResourceDraft[]): AssignmentDraft | null {
  const used = new Set(taskResourceIds(task));
  const free = resources.find((r) => !used.has(r.id));
  if (!free) return null;
  const { meanMinutes, distribution, stdMinutes, minMinutes, maxMinutes } = task;
  return { resourceId: free.id, meanMinutes, distribution, stdMinutes, minMinutes, maxMinutes };
}

function taskMeanSeconds(task: DurationDraft): number {
  const minutes = task.distribution === "uniform" && task.minMinutes !== undefined && task.maxMinutes !== undefined
    ? (task.minMinutes + task.maxMinutes) / 2
    : task.meanMinutes;
  return minutes * 60;
}

function byCategory(task: TaskDraft, attributes: CaseAttributeDraft[]) {
  const variants = durationVariants(task, attributes);
  return variants
    ? { durationBy: { attribute: variants.attribute, variants: variants.variants.map((v) => ({
      ...(v.upTo !== undefined ? { upTo: v.upTo } : { value: v.value ?? "" }), ...durationInput(v.duration),
    })) } }
    : {};
}

function durationInput(duration: DurationDraft) {
  const parameters = DISTRIBUTION_PARAMETERS[duration.distribution];
  return {
    meanSeconds: taskMeanSeconds(duration),
    distribution: duration.distribution,
    stdSeconds: parameters.std && duration.stdMinutes !== undefined ? duration.stdMinutes * 60 : undefined,
    minSeconds: parameters.bounds ? seconds(duration.minMinutes) : undefined,
    maxSeconds: parameters.bounds ? seconds(duration.maxMinutes) : undefined,
  };
}

export function scenarioToInput(
  draft: ScenarioDraft,
  currentBpmnXml: string | null,
): Omit<CreateSimulationRunInput, "idempotencyKey"> {
  const primary = draft.resources[0];
  const calendarIds = new Set((draft.calendars ?? []).map((c) => c.id));
  const base = {
    scenarioName: draft.scenarioName,
    totalCases: draft.totalCases,
    currentBpmnXml,
    // Legacy fallback fields are integer seconds in the API contract. The
    // detailed distribution below retains fractional seconds exactly.
    arrivalIntervalSeconds: Math.max(1, Math.round(draft.arrivalIntervalMinutes * 60)),
    defaultTaskDurationSeconds: Math.max(1, Math.round(draft.defaultTaskMinutes * 60)),
    defaultCostPerHour: primary?.costPerHour ?? 0,
    resourceAmount: primary?.amount ?? 1,
    resourceName: primary?.name ?? "",
  };

  const arrivalCalendar = draft.arrival?.calendarId;
  const ruleAttributes = [...(draft.caseAttributes ?? []), ...outcomeAttributes(draft.tasks)];
  return {
    ...base,
    ...(draft.caseFixedCost ? { caseFixedCost: draft.caseFixedCost } : {}),
    ...(draft.warmupCases ? { warmupCases: draft.warmupCases } : {}),
    ...(draft.horizonDays !== undefined ? { horizonDays: draft.horizonDays } : {}),
    ...(draft.replications && draft.replications > 1 ? { replications: draft.replications } : {}),
    ...(draft.sla ? { sla: {
      targetSeconds: slaSeconds(draft.sla),
      share: draft.sla.sharePercent / 100,
      ...(draft.sla.segments?.length ? { segments: slaSegmentsInput(draft.sla.segments, draft.caseAttributes ?? []) } : {}),
    } } : {}),
    arrival: {
      ...durationInput(arrivalDuration(draft)),
      calendarId: arrivalCalendar && calendarIds.has(arrivalCalendar) ? arrivalCalendar : undefined,
      ...(draft.arrival?.bands?.length ? { bands: arrivalBandsInput(draft.arrival.bands) } : {}),
      ...(draft.arrival?.bands?.length && draft.arrival.bandAttribute ? { bandAttribute: BAND_ATTRIBUTE_NAME } : {}),
      ...(draft.arrival?.months?.length ? { months: arrivalMonthsInput(draft.arrival.months) } : {}),
    },
    resources: draft.resources.map((r) => ({
      id: r.id,
      name: r.name,
      costPerHour: r.costPerHour,
      amount: r.amount,
      calendarId: calendarIds.has(r.calendarId ?? "") ? r.calendarId : undefined,
      ...(r.shifts?.length ? { shifts: r.shifts.map(({ amount, calendarId }) => ({ amount, calendarId })) } : {}),
      ...(r.kind === "system" || r.kind === "agent" ? { kind: r.kind } : {}),
    })),
    tasks: Object.entries(draft.tasks).map(([elementId, task]) => {
      const others = task.otherAssignments ?? [];
      return {
        elementId,
        ...durationInput(task),
        resourceId: task.resourceId,
        ...(task.claims?.length ? { claims: task.claims } : {}),
        ...(task.fixedCost ? { fixedCost: task.fixedCost } : {}),
        ...(byCategory(task, draft.caseAttributes ?? [])),
        ...(task.skip ? { skip: skipInput(task.skip, ruleAttributes) } : {}),
        ...(task.rework ? { rework: reworkInput(task.rework, ruleAttributes) } : {}),
        ...(task.outcome ? { outcome: outcomeInput(task.outcome) } : {}),
        ...(task.removable ? { removable: true } : {}),
        ...(task.durationWindows?.length ? { durationWindows: durationWindowsInput(task.durationWindows) } : {}),
        ...(task.batch ? { batch: task.batch } : {}),
        ...(typeof task.instances === "number" && task.instances > 1 ? { instances: task.instances } : {}),
        ...(others.length ? { otherAssignments: others.map((a) => ({ resourceId: a.resourceId, ...durationInput(a) })) } : {}),
      };
    }),
    calendars: draft.calendars ?? [],
    ...(Object.keys(draft.waits ?? {}).length
      ? { waits: Object.entries(draft.waits ?? {}).map(([elementId, wait]) => ({ elementId, ...durationInput(wait) })) }
      : {}),
    modelPatch: toModelPatch(draft.caseAttributes ?? [], draft.gatewayRules ?? {}, draft.casePriorities ?? [], ruleAttributes),
    gateways: Object.entries(draft.gateways).map(([elementId, branches]) => ({
      elementId,
      branches: Object.entries(branches).map(([flowId, probability]) => ({
        flowId,
        probability: Math.max(0, Math.min(1, probability / 100)),
      })),
    })),
  };
}

/** Fill in defaults for template elements, drop stale ones. */
export function seedDraftFromTemplate(
  draft: ScenarioDraft,
  template: ScenarioTemplate,
): ScenarioDraft {
  const candidates = template.resources ?? [];
  // Model membership is evidence, never evidence of staffing or hourly rates.
  const resources = draft.resources.map((r) => {
    const source = candidates.find((candidate) => candidate.id === r.id);
    return source ? { ...r, source, name: r.name === r.source?.name ? source.name : r.name } : r.source ? { ...r, source: undefined, parametersConfirmed: false } : r;
  });
  for (const source of candidates) {
    if (!resources.some((r) => r.id === source.id) && !draft.excludedResourceIds?.includes(source.id)) {
      resources.push({ id: source.id, name: source.name, costPerHour: 0, amount: 1,
        source, parametersConfirmed: false });
    }
  }

  const tasks: Record<string, TaskDraft> = {};
  const resourceIds = new Set(resources.map((r) => r.id));
  for (const task of template.tasks) {
    const modelResourceId = candidates.find((r) => r.task_ids.includes(task.element_id) && resources.some((resource) => resource.id === r.id))?.id ?? "";
    const existing = draft.tasks[task.element_id];
    const cfg = existing ?? {
      meanMinutes: draft.defaultTaskMinutes,
      distribution: "norm" as const,
      resourceId: modelResourceId,
      assignmentSource: "bpmn" as const,
    };
    let next: TaskDraft = cfg;
    if (cfg.assignmentSource === "bpmn") {
      next = { ...cfg, resourceId: modelResourceId };
    } else if (cfg.resourceId && !resources.some((r) => r.id === cfg.resourceId)) {
      next = { ...cfg, resourceId: modelResourceId, assignmentSource: "bpmn" };
    }
    const seeded = withValidOtherAssignments(next, resourceIds);
    // SIM-11h: le istanze per caso valgono solo dove il BPMN non le fissa.
    const open = task.multi_instance != null && task.instances == null;
    tasks[task.element_id] = seeded.instances !== undefined && !open ? withoutInstances(seeded) : seeded;
  }

  const gateways: Record<string, GatewayDraft> = {};
  for (const gateway of template.gateways) {
    const existing = draft.gateways[gateway.element_id];
    const flows = gateway.branches.map((b) => b.flow_id);
    if (existing && flows.every((f) => f in existing)) {
      gateways[gateway.element_id] = Object.fromEntries(
        flows.map((f) => [f, existing[f]]),
      );
    } else {
      const even = Math.round((100 / flows.length) * 10) / 10;
      gateways[gateway.element_id] = Object.fromEntries(
        flows.map((f, i) => [
          f,
          i === flows.length - 1 ? 100 - even * (flows.length - 1) : even,
        ]),
      );
    }
  }

  // Una decisione per regola resta solo se il BPMN ha ancora la stessa decisione con le stesse uscite.
  const gatewayRules: Record<string, GatewayRulesDraft> = {};
  for (const gateway of template.gateways) {
    const rules = draft.gatewayRules?.[gateway.element_id];
    const flows = gateway.branches.map((b) => b.flow_id);
    if (rules && flows.length === Object.keys(rules).length && flows.every((f) => f in rules)) gatewayRules[gateway.element_id] = rules;
  }

  // Keep imported event durations, including timer overrides, when refreshing the BPMN template.
  const settable = new Set((template.waits ?? []).map((w) => w.element_id));
  const waits = draft.waits ? { waits: Object.fromEntries(Object.entries(draft.waits).filter(([id]) => settable.has(id))) } : {};

  return { ...draft, resources, tasks, gateways, gatewayRules, ...waits };
}

// --- localStorage persistence (best-effort, per bpmn model) ------------------

const KEY = (bpmnModelId: string) => `delir-sim-scenario:${bpmnModelId}`;

export function loadScenarioDraft(bpmnModelId: string): ScenarioDraft {
  try {
    const raw = window.localStorage.getItem(KEY(bpmnModelId));
    return raw ? parseScenarioDraft(JSON.parse(raw)) : structuredClone(DEFAULT_SCENARIO);
  } catch {
    return structuredClone(DEFAULT_SCENARIO);
  }
}

/**
 * Una bozza letta da fuori (il browser, o il workspace sul server): i campi
 * mancanti prendono i default, quelli rotti si scartano.
 */
export function parseScenarioDraft(value: unknown): ScenarioDraft {
  if (!value || typeof value !== "object" || Array.isArray(value)) return structuredClone(DEFAULT_SCENARIO);
  const parsed = value as Partial<ScenarioDraft>;
  const resources = Array.isArray(parsed.resources) ? parsed.resources : [];
  // Migrate the old untouched, generated operator; retain explicit custom roles.
  const legacyDefault = (resource: ResourceDraft) => resource.id === "res-1" &&
    resource.name === "Operatore" && resource.amount === 1 && resource.costPerHour === 35 &&
    resource.parametersConfirmed === undefined && !resource.source;
  const migratedResources = resources.filter((r) => !legacyDefault(r)).map((r) => ({
    ...r, parametersConfirmed: r.parametersConfirmed ?? false,
    kind: r.kind === "system" || r.kind === "agent" ? r.kind : undefined,
  }));
  return {
    ...structuredClone(DEFAULT_SCENARIO),
    ...parsed,
    resources: migratedResources,
    tasks: sanitizeTasks(parsed.tasks),
    gateways: parsed.gateways ?? {},
    // Una bozza vecchia o modificata a mano non deve rompere il pannello.
    calendars: Array.isArray(parsed.calendars)
      ? parsed.calendars.filter((c) => simCalendarSchema.safeParse(c).success)
      : [],
    caseAttributes: sanitizeAttributes(parsed.caseAttributes),
    arrival: sanitizeArrival(parsed.arrival),
    sla: sanitizeSla(parsed.sla),
    horizonDays: typeof parsed.horizonDays === "number" && Number.isFinite(parsed.horizonDays) ? parsed.horizonDays : undefined,
    gatewayRules: sanitizeGatewayRules(parsed.gatewayRules),
    casePriorities: sanitizePriorities(parsed.casePriorities),
    ...(parsed.parameterOrigins === undefined ? {} : { parameterOrigins: sanitizeOrigins(parsed.parameterOrigins) }),
  };
}

function sanitizeOrigins(raw: unknown): Record<string, ParameterOrigin> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  return Object.fromEntries(Object.entries(raw as Record<string, ParameterOrigin>)
    .filter(([, origin]) => origin && typeof origin === "object" && Number.isFinite(origin.value)));
}

function sanitizeTasks(raw: unknown): Record<string, TaskDraft> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  return Object.fromEntries(Object.entries(raw as Record<string, TaskDraft>).map(([id, task]) => {
    if (!task || typeof task !== "object") return [id, task];
    const flow = task.skip === undefined && task.rework === undefined ? task
      : { ...task, skip: sanitizeSkip(task.skip), rework: sanitizeRework(task.rework) };
    const clean = task.outcome === undefined ? flow : { ...flow, outcome: sanitizeOutcome(task.outcome) };
    const batched = task.batch === undefined ? clean : { ...clean, batch: sanitizeBatch(task.batch) };
    return [id, task.durationWindows === undefined ? batched : { ...batched, durationWindows: sanitizeDurationWindows(task.durationWindows) }];
  }));
}

function sanitizeSla(raw: unknown): SlaDraft | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const value = raw as Partial<SlaDraft>;
  const finite = (n: unknown): n is number => typeof n === "number" && Number.isFinite(n);
  if (!finite(value.target) || !finite(value.sharePercent)) return undefined;
  const segments = sanitizeSlaSegments(value.segments);
  return { target: value.target, sharePercent: value.sharePercent, unit: value.unit === "hours" ? "hours" : "days", ...(segments ? { segments } : {}) };
}

function sanitizeArrival(raw: unknown): ArrivalDraft | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const value = raw as Partial<ArrivalDraft>;
  if (!value.distribution || !(value.distribution in DISTRIBUTION_PARAMETERS)) return undefined;
  const number = (n: unknown) => (typeof n === "number" && Number.isFinite(n) ? n : undefined);
  return {
    distribution: value.distribution,
    stdMinutes: number(value.stdMinutes),
    minMinutes: number(value.minMinutes),
    maxMinutes: number(value.maxMinutes),
    calendarId: typeof value.calendarId === "string" ? value.calendarId : undefined,
    bands: sanitizeArrivalBands(value.bands),
    ...(value.bandAttribute === true ? { bandAttribute: true } : {}),
    months: sanitizeArrivalMonths(value.months),
  };
}

export function saveScenarioDraft(bpmnModelId: string, draft: ScenarioDraft): void {
  try {
    window.localStorage.setItem(KEY(bpmnModelId), JSON.stringify(draft));
  } catch {
    /* storage unavailable / quota — the draft still lives in component state */
  }
}

export function newResourceId(existing: ResourceDraft[]): string {
  let n = existing.length + 1;
  while (existing.some((r) => r.id === `res-${n}`)) n += 1;
  return `res-${n}`;
}
