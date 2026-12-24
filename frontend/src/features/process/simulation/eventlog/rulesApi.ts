import { z } from "zod";

import { http } from "@/lib/http";

const BASE = "/v1/workspace";

export const RULE_KINDS = ["before", "after", "must_happen", "must_not_happen", "at_most", "different_people", "not_together", "right_after"] as const;
export type RuleKind = (typeof RULE_KINDS)[number];
export const NUMBER_OPERATORS = ["at_least", "more_than", "at_most", "less_than"] as const;
export const VALUE_OPERATORS = ["is", "is_not"] as const;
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
  step: z.string(),
  other: z.string().nullable(),
  within_days: z.number().nullable(),
  each: z.boolean().optional(),
  times: z.number().nullable(),
  when: conditionSchema.nullable(),
  /** Altre condizioni, tutte da soddisfare insieme a `when`. */
  also: z.array(conditionSchema).optional(),
});
export type Rule = z.infer<typeof ruleSchema>;

export const savedRuleSchema = z.object({ id: z.string(), text: z.string(), rule: ruleSchema });
export type SavedRule = z.infer<typeof savedRuleSchema>;

const rulesSchema = z.object({ revision: z.number(), closed_by: z.array(z.string()), rules: z.array(savedRuleSchema) });

const checkedRuleSchema = savedRuleSchema.extend({
  counts: z.partialRecord(z.enum(OUTCOMES), z.number()),
  reasons: z.record(z.string(), z.number()),
  problem: z.object({ code: z.string(), name: z.string().nullable() }).nullable(),
});
export type CheckedRule = z.infer<typeof checkedRuleSchema>;

const complianceSchema = z.object({
  revision: z.number(),
  cases: z.number(),
  concluded: z.number(),
  closed_by: z.array(z.string()),
  other_endings: z.array(z.object({ activity: z.string(), cases: z.number() })),
  steps: z.array(z.string()),
  rules: z.array(checkedRuleSchema),
});
export type Compliance = z.infer<typeof complianceSchema>;

const wordsSchema = z.object({
  steps: z.array(z.string()),
  columns: z.array(z.object({
    name: z.string(),
    number: z.boolean(),
    minimum: z.number().nullable(),
    maximum: z.number().nullable(),
    values: z.array(z.string()),
  })),
  people: z.boolean(),
});
export type RuleWords = z.infer<typeof wordsSchema>;

const ruleCasesSchema = z.object({
  total: z.number(),
  cases: z.array(z.object({ case_id: z.string(), reason: z.string().nullable(), rows: z.array(z.number()) })),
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

export async function fetchCase(eventLogId: string, caseId: string): Promise<OpenedCase> {
  return openedCaseSchema.parse(await http<unknown>(logPath(eventLogId, `case?${new URLSearchParams({ case_id: caseId })}`)));
}

export async function interpretRule(eventLogId: string, sentence: string): Promise<InterpretedRules> {
  return interpretedSchema.parse(await http<unknown>(logPath(eventLogId, "compliance/interpret"), { method: "POST", body: { sentence } }));
}

/** `closedBy` null lascia i finali gia' scelti. */
export async function saveRules(processId: string, input: { revision: number; closedBy: string[] | null; rules: SavedRule[] }) {
  const raw = await http<unknown>(`${BASE}/processes/${encodeURIComponent(processId)}/compliance-rules`, {
    method: "PUT",
    body: { revision: input.revision, closed_by: input.closedBy, rules: input.rules.map(({ id, text, rule }) => ({ id, text, rule })) },
  });
  return rulesSchema.parse(raw);
}
