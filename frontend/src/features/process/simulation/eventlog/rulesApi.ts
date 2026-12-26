import { z } from "zod";

import { http } from "@/lib/http";

const BASE = "/v1/workspace";

export const RULE_KINDS = ["before", "after", "must_happen", "must_not_happen", "at_most", "different_people", "not_together", "right_after", "not_while", "linked_count", "with_all", "linked_amount", "completed_within"] as const;
export type RuleKind = (typeof RULE_KINDS)[number];
export const NUMBER_OPERATORS = ["at_least", "more_than", "at_most", "less_than"] as const;
export const VALUE_OPERATORS = ["is", "is_not"] as const;
/** La somma degli importi collegati rispetto a quello dell'oggetto. */
export const TOTALS = ["equal", "at_most", "at_least"] as const;
export type Total = (typeof TOTALS)[number];
export type RuleOperator = (typeof NUMBER_OPERATORS)[number] | (typeof VALUE_OPERATORS)[number];
/** Nell'ordine in cui si leggono: prima cio' che chiede un'azione. */
export const OUTCOMES = ["violated", "respected", "unknown", "not_applicable"] as const;
export type RuleOutcome = (typeof OUTCOMES)[number];

const conditionSchema = z.object({
  column: z.string(),
  operator: z.enum([...NUMBER_OPERATORS, ...VALUE_OPERATORS]),
  value: z.string().nullable(),
  number: z.number().nullable(),
});
export type RuleCondition = z.infer<typeof conditionSchema>;

/** Una regola che il codice sa controllare (backend: eventlog.rules.Rule). */
const ruleSchema = z.object({
  kind: z.enum(RULE_KINDS),
  step: z.string().nullable(),
  other: z.string().nullable(),
  within_days: z.number().nullable(),
  each: z.boolean().optional(),
  times: z.number().nullable(),
  when: conditionSchema.nullable(),
  /** Altre condizioni, tutte da soddisfare insieme a `when`. */
  also: z.array(conditionSchema).optional(),
  minimum: z.number().nullable().optional(),
  until: z.string().nullable().optional(),
  /** L'oggetto di cui parla la regola; senza, il caso del log. */
  object_type: z.string().nullable().optional(),
  linked: z.object({ type: z.string(), every: z.boolean() }).nullable().optional(),
  amount: z.object({ column: z.string(), linked_column: z.string(), total: z.enum(TOTALS), tolerance_percent: z.number() }).nullable().optional(),
});
export type Rule = z.infer<typeof ruleSchema>;

const sourceSchema = z.object({ quote: z.string(), source: z.string(), said_by: z.string() });
/** La frase di un'intervista o di un documento da cui viene la regola. */
export type RuleSource = z.infer<typeof sourceSchema>;

export const savedRuleSchema = z.object({ id: z.string(), text: z.string(), rule: ruleSchema, sources: z.array(sourceSchema).optional() });
export type SavedRule = z.infer<typeof savedRuleSchema>;

/** L'orario di lavoro dichiarato: giorni da lunedì (0), minuti dalla mezzanotte. */
export const hoursSchema = z.object({ days: z.array(z.number()), opens: z.number(), closes: z.number() });
export type WorkingHours = z.infer<typeof hoursSchema>;

export const PERFORMERS = ["person", "bot", "ai"] as const;
export const performerSchema = z.enum(PERFORMERS);
export type Performer = z.infer<typeof performerSchema>;
/** Di che tipo è chi esegue, valore per valore della colonna; `column` vuota: quella della risorsa. */
export type SavedPerformers = { column: string | null; kinds: Record<string, Performer> };

const rulesSchema = z.object({ revision: z.number(), closed_by: z.array(z.string()), endings: z.record(z.string(), z.array(z.string())).optional(), rules: z.array(savedRuleSchema) });

const checkedRuleSchema = savedRuleSchema.extend({
  counts: z.partialRecord(z.enum(OUTCOMES), z.number()),
  reasons: z.record(z.string(), z.number()),
  problem: z.object({ code: z.string(), name: z.string().nullable(), object: z.string().nullable().optional() }).nullable(),
});
export type CheckedRule = z.infer<typeof checkedRuleSchema>;

const endingsSchema = z.array(z.object({ activity: z.string(), cases: z.number() }));
const complianceSchema = z.object({
  revision: z.number(),
  cases: z.number(),
  concluded: z.number(),
  closed_by: z.array(z.string()),
  other_endings: endingsSchema,
  steps: z.array(z.string()),
  /** Gli altri tipi di oggetto di cui parlano le regole. */
  objects: z.array(z.object({
    name: z.string(), objects: z.number(), concluded: z.number(), closed_by: z.array(z.string()), other_endings: endingsSchema, steps: z.array(z.string()),
  })).optional(),
  endings: z.record(z.string(), z.array(z.string())).optional(),
  rules: z.array(checkedRuleSchema),
});
export type Compliance = z.infer<typeof complianceSchema>;

const columnsSchema = z.array(z.object({
  name: z.string(),
  number: z.boolean(),
  minimum: z.number().nullable(),
  maximum: z.number().nullable(),
  values: z.array(z.string()),
}));
const wordsSchema = z.object({
  steps: z.array(z.string()),
  columns: columnsSchema,
  people: z.boolean(),
  /** I tipi di oggetto, il caso per primo; vuoto se il log ne ha uno solo. */
  objects: z.array(z.object({ name: z.string(), is_case: z.boolean(), steps: z.array(z.string()), columns: columnsSchema })).optional(),
});
export type RuleWords = z.infer<typeof wordsSchema>;

const ruleCasesSchema = z.object({
  total: z.number(),
  cases: z.array(z.object({ case_id: z.string(), reason: z.string().nullable(), rows: z.array(z.number()), linked: z.array(z.string()).optional() })),
});
export type RuleCase = z.infer<typeof ruleCasesSchema>["cases"][number];

const openedCaseSchema = z.object({
  case_id: z.string(),
  events: z.array(z.object({
    activity: z.string(),
    start: z.string().nullable(),
    end: z.string(),
    person: z.string().nullable(),
    row: z.number().nullable(),
    details: z.record(z.string(), z.string()),
  })),
});
export type OpenedCase = z.infer<typeof openedCaseSchema>;

const interpretedSchema = z.object({ rules: z.array(ruleSchema), not_understood: z.string().nullable() });
export type InterpretedRules = z.infer<typeof interpretedSchema>;

const logPath = (eventLogId: string, path: string) => `${BASE}/event-logs/${encodeURIComponent(eventLogId)}/${path}`;

export async function fetchCompliance(eventLogId: string): Promise<Compliance> {
  return complianceSchema.parse(await http<unknown>(logPath(eventLogId, "compliance")));
}

export async function fetchRuleWords(eventLogId: string): Promise<RuleWords> {
  return wordsSchema.parse(await http<unknown>(logPath(eventLogId, "compliance/words")));
}

export async function fetchRuleCases(eventLogId: string, ruleId: string, outcome: RuleOutcome, offset: number, limit: number) {
  const query = new URLSearchParams({ rule_id: ruleId, outcome, offset: String(offset), limit: String(limit) });
  return ruleCasesSchema.parse(await http<unknown>(logPath(eventLogId, `compliance/cases?${query}`)));
}

/** Senza `objectType`, un caso del log; altrimenti un oggetto di quel tipo. */
export async function fetchCase(eventLogId: string, caseId: string, objectType: string | null = null): Promise<OpenedCase> {
  const query = new URLSearchParams({ case_id: caseId, ...(objectType ? { object_type: objectType } : {}) });
  return openedCaseSchema.parse(await http<unknown>(logPath(eventLogId, `case?${query}`)));
}

const declaredSchema = z.array(z.object({ rule: ruleSchema.nullable(), sentence: z.string().nullable(), sources: z.array(sourceSchema) }));
export type DeclaredRule = z.infer<typeof declaredSchema>[number];

/** Le regole dette nelle interviste e nei documenti del progetto. */
export async function fetchDeclaredRules(eventLogId: string): Promise<DeclaredRule[]> {
  return declaredSchema.parse(await http<unknown>(logPath(eventLogId, "compliance/declared")));
}

export async function interpretRule(eventLogId: string, sentence: string): Promise<InterpretedRules> {
  return interpretedSchema.parse(await http<unknown>(logPath(eventLogId, "compliance/interpret"), { method: "POST", body: { sentence } }));
}

/** `closedBy`, `endings`, `hours` e `performers` assenti lasciano ciò che è salvato; un orario senza giorni lo toglie. */
export type RulesInput = { revision: number; closedBy: string[] | null; endings: Record<string, string[]> | null; hours?: WorkingHours | null; performers?: SavedPerformers | null; rules: SavedRule[] };

export async function saveRules(processId: string, input: RulesInput) {
  const raw = await http<unknown>(`${BASE}/processes/${encodeURIComponent(processId)}/compliance-rules`, {
    method: "PUT",
    body: { revision: input.revision, closed_by: input.closedBy, endings: input.endings, hours: input.hours ?? null, performers: input.performers ?? null, rules: input.rules.map(({ id, text, rule, sources }) => ({ id, text, rule, sources: sources ?? [] })) },
  });
  return rulesSchema.parse(raw);
}
