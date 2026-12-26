import { z } from "zod";

/**
 * Contratto delle API di import degli event log (SIM-15).
 * Backend: backend/schemas/eventlog.py. I nomi restano quelli del backend
 * (snake_case): il mapping viaggia avanti e indietro identico.
 */

export const DELIMITERS = [",", ";", "\t", "|"] as const;
export type Delimiter = (typeof DELIMITERS)[number];

export const ATTRIBUTE_TYPES = ["text", "number", "category", "date"] as const;
export type AttributeType = (typeof ATTRIBUTE_TYPES)[number];

const attributeColumnSchema = z.object({
  column: z.string(),
  name: z.string(),
  type: z.enum(ATTRIBUTE_TYPES),
});

const objectColumnSchema = z.object({ column: z.string(), name: z.string() });
export type ObjectColumn = z.infer<typeof objectColumnSchema>;

export const LIFECYCLE_PHASES = ["schedule", "assign", "start", "suspend", "resume", "complete", "abort", "cancel", "ignore"] as const;
export type LifecyclePhase = (typeof LIFECYCLE_PHASES)[number];
const lifecycleValueSchema = z.object({ value: z.string(), phase: z.enum(LIFECYCLE_PHASES) });
export type LifecycleValue = z.infer<typeof lifecycleValueSchema>;

const lifecycleStateSchema = z.object({ value: z.string(), rows: z.number(), phase: z.enum(LIFECYCLE_PHASES).nullable() });
export type LifecycleState = z.infer<typeof lifecycleStateSchema>;

export const columnMappingSchema = z.object({
  case_id: z.array(z.string()).min(1),
  activity: z.array(z.string()).min(1),
  start: z.string().nullable().optional(),
  end: z.string().nullable().optional(),
  enable: z.string().nullable().optional(),
  timestamp: z.string().nullable().optional(),
  lifecycle: z.string().nullable().optional(),
  lifecycle_values: z.array(lifecycleValueSchema).optional(),
  resource: z.string().nullable().optional(),
  role: z.string().nullable().optional(),
  cost: z.string().nullable().optional(),
  case_attributes: z.array(attributeColumnSchema).default([]),
  event_attributes: z.array(attributeColumnSchema).default([]),
  objects: z.array(objectColumnSchema).optional(),
  separate: z.string().nullable().optional(),
  timestamps: z.object({ pattern: z.string().nullable().optional(), timezone: z.string() }),
  numbers: z.object({ decimal: z.enum([".", ","]), thousands: z.enum(["", ".", ",", " ", "'"]) }),
  joiner: z.string().optional(),
  merge_repeated: z.boolean().optional(),
  keep_identical: z.boolean().optional(),
  nobody: z.array(z.string()).nullable().optional(),
  period: z.object({ since: z.string().nullable().optional(), until: z.string().nullable().optional() }).nullable().optional(),
  drop_cut_cases: z.boolean().optional(),
});
export type ColumnMapping = z.infer<typeof columnMappingSchema>;
export type AttributeColumn = z.infer<typeof attributeColumnSchema>;

const templateRefSchema = z.object({
  id: z.number(),
  template_key: z.string(),
  version: z.number(),
  name: z.string(),
});

export const JOB_STAGES = ["waiting", "reading", "checking", "measuring"] as const;

/** L'analisi in sottofondo di un file grande: in corso, o fermata con il suo perche'. */
const eventLogJobSchema = z.object({
  status: z.enum(["running", "failed"]),
  stage: z.enum(JOB_STAGES),
  share: z.number(),
  error: z.string().nullable(),
});
export type EventLogJob = z.infer<typeof eventLogJobSchema>;

const eventLogFormat = z.enum(["csv", "xlsx", "xes", "ocel-json", "ocel-xml", "ocel-sqlite", "linked-tables"]);

/** Un log OCEL 2.0 elenca da solo gli oggetti di ogni evento: non ha colonne, date o separatori da interpretare. */
export function isObjectLog(log: { format: z.infer<typeof eventLogFormat> }): boolean {
  return !["csv", "xlsx", "xes"].includes(log.format);
}

export const eventLogSchema = z.object({
  id: z.string(),
  process_id: z.string(),
  name: z.string(),
  format: eventLogFormat,
  delimiter: z.string().nullable(),
  /** L'impronta del file: due log con la stessa sono lo stesso file su processi diversi. */
  content_hash: z.string(),
  byte_size: z.number(),
  /** Quanto occupa conservato: compresso, senza perdere niente. */
  stored_size: z.number(),
  /** Il foglio scelto, se il file e' un Excel con piu' fogli. */
  sheet: z.string().nullable().optional(),
  row_count: z.number(),
  columns: z.array(z.string()),
  status: z.enum(["uploaded", "mapped"]),
  mapping: columnMappingSchema.nullable(),
  template: templateRefSchema.nullable(),
  created_at: z.string(),
  mapped_at: z.string().nullable(),
  job: eventLogJobSchema.nullable().optional(),
  /** Da quale parte di un altro log viene, se il processo e' nato da un file diviso. */
  origin: z.object({ event_log_id: z.string(), column: z.string().nullable(), value: z.string().nullable(), object_type: z.string().nullable().optional() }).nullable().optional(),
});
export type EventLog = z.infer<typeof eventLogSchema>;
/** Quanto puo' essere grande un file su questa installazione, in byte. */
export const eventLogLimitsSchema = z.object({ table: z.number(), xlsx: z.number(), xlsx_rows: z.number(), xes: z.number(), ocel: z.number(), linked: z.number(), events: z.number() });
export type EventLogLimits = z.infer<typeof eventLogLimitsSchema>;
export const eventLogListSchema = z.array(eventLogSchema);

const objectTypeChoiceSchema = z.object({ name: z.string(), objects: z.number(), events: z.number() });
export type ObjectTypeChoice = z.infer<typeof objectTypeChoiceSchema>;

export const eventLogPreviewSchema = z.object({
  format: eventLogFormat,
  delimiter: z.string().nullable(),
  columns: z.array(z.string()),
  row_count: z.number(),
  sample_rows: z.array(z.array(z.string())),
  // Solo per un log a oggetti: i tipi fra cui scegliere quello da analizzare.
  object_types: z.array(objectTypeChoiceSchema).default([]),
});
export type EventLogPreview = z.infer<typeof eventLogPreviewSchema>;

export const uploadedEventLogSchema = eventLogSchema.extend({
  created: z.boolean(),
  preview: eventLogPreviewSchema,
});
export type UploadedEventLog = z.infer<typeof uploadedEventLogSchema>;

const matchReason = z.enum(["same_name", "ambiguous", "none"]);

export const qualityReportSchema = z.object({
  rows_read: z.number(),
  rows_excluded: z.number(),
  events: z.number(),
  cases: z.number(),
  activities: z.number(),
  resources: z.number(),
  period_start: z.string().nullable(),
  period_end: z.string().nullable(),
  events_without_start: z.number(),
  issues: z.array(z.object({
    code: z.string(),
    message: z.string(),
    count: z.number(),
    rows: z.array(z.number()),
    excludes_rows: z.boolean(),
  })),
  // Il periodo senza le date isolate; manca nei report salvati prima che si calcolasse.
  usual_start: z.string().nullable().optional(),
  usual_end: z.string().nullable().optional(),
  lifecycle: z.array(lifecycleStateSchema).default([]),
});
export type QualityReport = z.infer<typeof qualityReportSchema>;

export const activityReportSchema = z.object({
  bpmn_version_id: z.number().nullable(),
  confirmed: z.boolean(),
  matches: z.array(z.object({
    activity: z.string(),
    events: z.number(),
    element_id: z.string().nullable(),
    reason: matchReason,
  })),
  unmatched_activities: z.array(z.string()),
  unobserved_elements: z.array(z.object({ element_id: z.string(), name: z.string() })),
});
export type ActivityReport = z.infer<typeof activityReportSchema>;

export const resourceReportSchema = z.object({
  confirmed: z.boolean(),
  matches: z.array(z.object({
    resource: z.string(),
    events: z.number(),
    model_resource_id: z.string().nullable(),
    reason: matchReason,
  })),
  unmatched_resources: z.array(z.string()),
  unobserved_model_resources: z.array(z.object({ resource_id: z.string(), name: z.string() })),
  events_without_resource: z.number(),
});
export type ResourceReport = z.infer<typeof resourceReportSchema>;

/**
 * I KPI del log reale: lo stesso calcolo dei run simulati, ma un log reale puo'
 * non sapere il costo (`cost: null`) ne' l'inizio delle attivita' (`timing`): allora
 * attesa e lavorazione mancano, o valgono solo sui casi completi (`timedCases`).
 */
export const eventLogSummarySchema = z
  .object({
    casesCompleted: z.number(),
    cycle: z.object({ avg: z.number(), p50: z.number(), p90: z.number() }).loose(),
    waiting: z.object({ avg: z.number() }).loose().nullable(),
    processing: z.object({ avg: z.number() }).loose().nullable(),
    timedCases: z.number().optional(),
    // La parte dell'attesa in cui il lavoro era sospeso, se il log lo registra.
    paused: z.object({ avg: z.number() }).optional(),
    throughputPerHour: z.number(),
    cost: z.object({ total: z.number(), perCase: z.number().nullable() }).loose().nullable(),
    timing: z.enum(["start_and_end", "complete_only", "mixed"]),
    firstEnableObserved: z.boolean().optional(),
    enablementObserved: z.boolean().optional(),
  })
  .loose();
export type EventLogSummary = z.infer<typeof eventLogSummarySchema>;

/** Un tipo di oggetto del log (il caso, una fattura, un fornitore) e gli eventi che lo riguardano. */
const logObjectSchema = z.object({
  name: z.string(),
  is_case: z.boolean(),
  objects: z.number(),
  events: z.number(),
  left_out: z.number(),
  /** Per altro oggetto: i casi in cui la stessa attività torna su oggetti diversi. */
  mixed_cases: z.record(z.string(), z.number()),
});
export type LogObject = z.infer<typeof logObjectSchema>;

export const eventLogAnalysisSchema = z.object({
  event_log: eventLogSchema,
  quality: qualityReportSchema,
  activities: activityReportSchema,
  resources: resourceReportSchema,
  summary: eventLogSummarySchema.nullable(),
  objects: z.array(logObjectSchema).default([]),
});
export type EventLogAnalysis = z.infer<typeof eventLogAnalysisSchema>;

export const eventLogTemplateSchema = z.object({
  id: z.number(),
  template_key: z.string(),
  version: z.number(),
  name: z.string(),
  mapping: columnMappingSchema,
  columns: z.array(z.string()),
  created_at: z.string(),
});
export type EventLogTemplate = z.infer<typeof eventLogTemplateSchema>;
export const eventLogTemplateListSchema = z.array(eventLogTemplateSchema);

export const measuredParameterSchema = z.object({
  kind: z.enum(["arrival", "duration", "headcount", "branch"]),
  target_id: z.string().nullable(),
  parent_id: z.string().nullable(),
  /** Nell'unità della bozza: minuti di lavoro, persone, percentuale. */
  value: z.number(),
  observations: z.number(),
  reasons: z.array(z.enum(["few_cases", "outside_calendar", "partial_fit"])),
});
export type MeasuredParameter = z.infer<typeof measuredParameterSchema>;

/** I valori della simulazione misurati sull'ultimo log analizzato del processo. */
export const measuredParametersSchema = z.object({
  event_log: eventLogSchema.nullable(),
  parameters: z.array(measuredParameterSchema),
});
export type MeasuredParameters = z.infer<typeof measuredParametersSchema>;

export type ApplyMappingInput = {
  mapping?: ColumnMapping;
  templateId?: number;
  delimiter?: Delimiter;
  activityMatches?: Record<string, string | null>;
  resourceMatches?: Record<string, string | null>;
  /** `mapped_at` del log da cui parte la modifica: se un collega ha salvato nel frattempo il server risponde 409. */
  seenMappedAt?: string | null;
};

/** Token replay dei casi reali sul BPMN (backend: EventLogConformanceResponse). */
export const conformanceSchema = z.object({
  event_log: eventLogSchema,
  bpmn_version_id: z.number().nullable(),
  mapping_bpmn_version_id: z.number().nullable(),
  fitness: z.number(),
  // Quanto di cio' che il disegno permette succede davvero; null se nessun caso comincia come vuole il disegno.
  precision: z.object({
    value: z.number(),
    allowed: z.number(),
    unused: z.number(),
    unused_paths: z.array(z.object({ after: z.string().nullable(), element_id: z.string(), name: z.string(), cases: z.number() })),
  }).nullable(),
  // Il modello ricavato dal log di cui il disegno e' una vista. Null: i casi si confrontano con il disegno.
  reference: z.object({
    activities: z.number(),
    shown: z.number(),
    hidden: z.array(z.object({ activity: z.string(), cases: z.number(), after: z.string().nullable(), before: z.string().nullable() })),
  }).nullable(),
  cases: z.number(),
  fitting_cases: z.number(),
  fitting_share: z.number(),
  only_unmodeled_cases: z.number(),
  events: z.number(),
  unmodeled_events: z.number(),
  deviations: z.array(z.object({
    element_id: z.string(),
    name: z.string(),
    executed_out_of_order: z.number(),
    left_waiting: z.number(),
    cases_affected: z.number(),
    on_drawing: z.boolean(),
  })),
  variants: z.array(z.object({
    activities: z.array(z.string()),
    cases: z.number(),
    fitness: z.number(),
    fits: z.boolean(),
    out_of_order: z.array(z.string()),
    waiting: z.array(z.string()),
    unmodeled: z.array(z.string()),
  })),
  unmodeled_activities: z.record(z.string(), z.number()),
  // Durata mediana (secondi) dei casi conclusi con e senza un passo che il disegno non ha.
  step_impacts: z.array(z.object({
    activity: z.string(),
    cases_with: z.number(),
    cases_without: z.number(),
    typical_with: z.number(),
    typical_without: z.number(),
  })).default([]),
  unobserved_elements: z.array(z.object({ element_id: z.string(), name: z.string() })),
  excluded_variants: z.number(),
  excluded_cases: z.number(),
  warnings: z.array(z.object({ code: z.string(), params: z.record(z.string(), z.union([z.string(), z.number()])) })),
});
export type Conformance = z.infer<typeof conformanceSchema>;

export const spreadSchema = z.object({ cases: z.number(), typical: z.number(), average: z.number(), p90: z.number() });
const effectSchema = z.object({ cases_with: z.number(), cases_without: z.number(), typical: z.number(), average: z.number(), average_margin: z.number() });

/** Confronti fra gruppi di casi, durate in secondi (backend: EventLogComparisonResponse). */
export const comparisonSchema = z.object({
  cases: z.number(),
  concluded: z.number(),
  closed_by: z.array(z.string()),
  other_endings: z.array(z.object({ activity: z.string(), cases: z.number() })),
  steps: z.array(z.string()),
  columns: z.array(z.string()),
  repeats: z.array(z.object({ activity: z.string(), cases: z.number(), extra: z.number() })),
  repeated_cases: z.number(),
  transition: z.object({ spread: spreadSchema.nullable(), unfinished: z.number(), overlapping: z.number() }).nullable(),
  groups: z.array(z.object({
    value: z.string(),
    duration: spreadSchema,
    transition: spreadSchema.nullable(),
    repeated_share: z.number(),
    step_share: z.number().nullable(),
  })),
  other_groups: z.number(),
  effect: effectSchema.nullable(),
  parity: effectSchema.extend({ groups: z.number() }).nullable(),
});
export type Comparison = z.infer<typeof comparisonSchema>;

export const POPULATIONS = ["concluded", "cancelled", "open"] as const;
export type Population = (typeof POPULATIONS)[number];
export const timingsSchema = z.object({
  cases: z.number(),
  closed_by: z.array(z.string()),
  cancelled_by: z.array(z.string()),
  populations: z.object({ concluded: z.number(), cancelled: z.number(), open: z.number() }),
  steps: z.array(z.string()),
  columns: z.array(z.string()),
  pairs: z.array(z.object({
    first: z.string(),
    then: z.string(),
    spread: spreadSchema.nullable(),
    unfinished: z.number(),
    overlapping: z.number(),
    segments: z.array(z.object({ value: z.string(), cases: z.number(), spread: spreadSchema.nullable(), measured: z.number() })),
  })),
  other_segments: z.number(),
  unassigned: z.number(),
});
export type Timings = z.infer<typeof timingsSchema>;
export const diagnosticsSchema = z.object({
  cases: z.number(),
  concluded: z.number(),
  closed_by: z.array(z.string()),
  shared_columns: z.array(z.string()),
  segment_columns: z.array(z.string()),
  recurrences: z.array(z.object({
    activity: z.string(), executions: z.number(), distinct: z.number().nullable(), day_only: z.boolean(), batches: z.number(),
    batched_share: z.number(), batch_size: z.number().nullable(), batch_every: z.number().nullable(), weekdays: z.array(z.number()),
  })),
  deviations: z.array(z.object({
    kind: z.enum(["present", "repeated"]), activity: z.string(), cases: z.number(), share: z.number(), extra: z.number(), impact: z.number(), segments: z.number().nullable(),
  })),
});
export type Diagnostics = z.infer<typeof diagnosticsSchema>;
export type DiagnosticChoices = { closedBy: string[]; sharedBy: string; groupBy: string[] };

/** `population` vuota: tutti i casi. */
export type TimingChoices = { pairs: { first: string; then: string }[]; population: Population | ""; closedBy: string[]; cancelledBy: string[]; groupBy: string[] };

export const DRAWING_DETAILS = ["essential", "balanced", "detailed"] as const;
export type DrawingDetail = (typeof DRAWING_DETAILS)[number];
const drawnProcessSchema = z.object({ id: z.string(), name: z.string() });
export const eventLogSplitSchema = z.object({
  columns: z.array(z.object({ name: z.string(), groups: z.number() })),
  column: z.string().nullable(),
  detail: z.enum(DRAWING_DETAILS),
  groups: z.array(z.object({
    value: z.string().nullable(),
    cases: z.number(),
    events: z.number(),
    steps: z.array(z.string()),
    left_out: z.array(z.object({ activity: z.string(), cases: z.number() })),
    processes: z.array(drawnProcessSchema),
  })),
  other_groups: z.number(),
  ungrouped_cases: z.number(),
});
export type EventLogSplit = z.infer<typeof eventLogSplitSchema>;
export type SplitGroup = EventLogSplit["groups"][number];
/** I cicli di vita dei tipi di oggetto, e gli oggetti di ognuno in ogni attività. */
export const lifecyclesSchema = z.object({
  types: z.array(z.object({
    name: z.string(), is_case: z.boolean(), objects: z.number(), events: z.number(), activities: z.number(),
    /** Per altro tipo: gli oggetti in cui la stessa attività torna su oggetti diversi. */
    mixed: z.record(z.string(), z.number()), processes: z.array(drawnProcessSchema),
  })),
  activities: z.array(z.object({
    name: z.string(), events: z.number(), /** Eventi che riguardano almeno due tipi. */ together: z.number(),
    touches: z.array(z.object({ object_type: z.string(), events: z.number(), several: z.number(), /** Il massimo in un evento. */ most: z.number() })),
  })),
});
export type LifecycleType = z.infer<typeof lifecyclesSchema>["types"][number];
export type LifecycleActivity = z.infer<typeof lifecyclesSchema>["activities"][number];
export const lifecycleDrawingSchema = z.object({
  object_type: z.string(), detail: z.enum(DRAWING_DETAILS), objects: z.number(), bpmn_xml: z.string(),
  steps: z.array(z.object({ activity: z.string(), /** null: troppo raro per il modello. */ element_id: z.string().nullable(), objects: z.number() })),
});
export type LifecycleDrawing = z.infer<typeof lifecycleDrawingSchema>;
export const drawnProcessResponseSchema = z.object({ process: drawnProcessSchema, event_log: eventLogSchema });

/** Le scelte del consulente; vuoto = non ancora scelto. */
export type ComparisonChoices = { closedBy: string[]; groupBy: string[]; first: string; then: string; step: string };
/** Una risposta con le scelte a cui risponde: le etichette non anticipano mai i numeri. */
export type ComparisonAnswer = Comparison & { asked: ComparisonChoices };

/** Una tabella da collegare: che cosa c'e' nel file, prima di dire che cosa vuol dire. */
const tableColumnsSchema = z.object({ file: z.string(), /** Il foglio, se il file e' un Excel con piu' fogli. */ sheet: z.string().nullable().optional(), columns: z.array(z.string()), sample_rows: z.array(z.array(z.string())) });
export const tableColumnsListSchema = z.array(tableColumnsSchema);
export type TableColumns = z.infer<typeof tableColumnsSchema>;

/** Il codice di una tabella e i suoi legami con le altre, con le prove trovate nei valori. */
const tableRelationsSchema = z.object({
  file: z.string(),
  sheet: z.string().nullable().optional(),
  key: z.object({
    columns: z.array(z.string()), certain: z.boolean(), repeated: z.number(), conflicting: z.number(), examples: z.array(z.string()), without_code: z.number(),
  }).nullable(),
  relations: z.array(z.object({
    columns: z.array(z.string()), target: z.number(), rows: z.number(), missing_rows: z.number(), examples: z.array(z.string()), many: z.boolean(),
    doubt: z.enum(["several", "small_numbers", "few", "missing", "either_way", "other_name"]).nullable(),
  })),
});
export const tableRelationsListSchema = z.array(tableRelationsSchema);
export type TableRelations = z.infer<typeof tableRelationsSchema>;
export type TableRelation = TableRelations["relations"][number];

/** `LinkedTables` del backend: come piu' tabelle diventano un log solo. */
const linkedTablesSchema = z.object({
  tables: z.array(z.object({
    file: z.string(),
    sheet: z.string().nullable().optional(),
    type: z.string().nullable(),
    id: z.string().nullable(),
    /** Il numero di riga, se il codice da solo si ripete. */
    line: z.string().nullable().optional(),
    links: z.array(z.object({ column: z.string(), line: z.string().nullable().optional(), type: z.string() })),
    events: z.array(z.object({ column: z.string(), activity: z.string().nullable(), activity_column: z.string().nullable() })),
    resource: z.string().nullable(),
    attributes: z.array(attributeColumnSchema),
    dates: z.record(z.string(), z.string().nullable()),
  })),
  timezone: z.string(),
  numbers: z.object({ decimal: z.enum([".", ","]), thousands: z.enum(["", ".", ",", " ", "'"]) }),
});
export type LinkedTablesChoices = z.infer<typeof linkedTablesSchema>;
export const savedLinkedTablesSchema = z.object({ tables: tableColumnsListSchema, choices: linkedTablesSchema });
export type SavedLinkedTables = z.infer<typeof savedLinkedTablesSchema>;

/** Il nome di un log negli elenchi: due fogli dello stesso Excel sono due log. */
export function logName(log: Pick<EventLog, "name" | "sheet">): string {
  return log.sheet ? `${log.name} · ${log.sheet}` : log.name;
}
