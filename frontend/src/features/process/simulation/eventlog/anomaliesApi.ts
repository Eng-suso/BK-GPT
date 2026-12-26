import { z } from "zod";

import { useReport, type LogRef } from "./changesApi";
import { CASES_PER_PAGE } from "./useRules";

const REASONS = ["activity", "together", "missing", "repeat", "early", "late", "wait", "performer", "linked", "unlinked"] as const;
const reasonSchema = z.object({
  kind: z.enum(REASONS), name: z.string(), other: z.string(), seen: z.number(), among: z.number(),
  value: z.number().nullable(), usual: z.number().nullable(), row: z.number().nullable(),
});
export type Reason = z.infer<typeof reasonSchema>;
const anomaliesSchema = z.object({
  object_type: z.string(), choices: z.array(z.string()), objects: z.number(), concluded: z.number(), closed_by: z.array(z.string()),
  steps: z.array(z.string()), flagged: z.number(), kinds: z.array(z.object({ kind: z.enum(REASONS), objects: z.number() })),
  /** Gli oggetti del segnale chiesto; `found` ne è una pagina. */
  total: z.number(), found: z.array(z.object({ object: z.string(), reasons: z.array(reasonSchema) })),
});
export type Anomalies = z.infer<typeof anomaliesSchema>;

export const OUTCOME_KINDS = ["duration", "activity", "rule", "anomaly"] as const;
export type OutcomeKind = (typeof OUTCOME_KINDS)[number];
const factorSchema = z.object({ kind: z.enum(["value", "amount", "activity", "repeat", "performer", "linked"]), name: z.string(), value: z.string(), above: z.number().nullable() });
export type Factor = z.infer<typeof factorSchema>;
const associationSchema = z.object({
  factor: factorSchema, having: z.number(), having_outcome: z.number(), others: z.number(), others_outcome: z.number(),
  difference: z.number(), margin: z.tuple([z.number(), z.number()]),
  role: z.enum(["possible", "through", "inseparable", "explained", "after", "undated"]),
  /** La caratteristica che la spiega, la porta all'esito o non se ne distingue. */
  other: factorSchema.nullable(), adjusted: z.number().nullable(), same: z.array(factorSchema), examples: z.array(z.string()),
});
export type Association = z.infer<typeof associationSchema>;
const associationsSchema = z.object({
  object_type: z.string(), choices: z.array(z.string()),
  outcome: z.object({ kind: z.enum(OUTCOME_KINDS), seconds: z.number().nullable(), activity: z.string().nullable() }),
  objects: z.number(), with_outcome: z.number(), unknown: z.number(), looked_at: z.number(), found: z.array(associationSchema),
});
export type Associations = z.infer<typeof associationsSchema>;
/** `days` vuoto: il limite lo propone il log. */
export type OutcomeAsked = { kind: OutcomeKind; days: string; activity: string; rule: string };

export function useAnomalies(log: LogRef, objectType: string, kind: string, page: number) {
  return useReport(log, "anomalies", { object_type: objectType, kind, offset: String(page * CASES_PER_PAGE), limit: String(CASES_PER_PAGE) }, anomaliesSchema);
}

export function useAssociations(log: LogRef, objectType: string, asked: OutcomeAsked) {
  const only = (kind: OutcomeKind, value: string) => (asked.kind === kind ? value : "");
  return useReport(log, "associations", {
    object_type: objectType, outcome: asked.kind, days: only("duration", asked.days), activity: only("activity", asked.activity), rule_id: only("rule", asked.rule),
  }, associationsSchema);
}
