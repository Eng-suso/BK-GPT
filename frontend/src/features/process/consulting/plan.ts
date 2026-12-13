import { z } from "zod";

export const states = ["todo", "doing", "blocked", "done"] as const;
const item = z.object({
  title: z.string(), role: z.string(), due: z.string().nullable(),
  status: z.enum(states), note: z.string(),
});
export const recordSchema = z.object({
  plan: z.object({
    revision: z.number(), discovery: z.array(item), actions: z.array(item),
    baseline: z.number().nullable(), alternative: z.number().nullable(),
    volume: z.number().nullable(), investment: z.number().nullable(), recurring: z.number().nullable(),
    feedback_enabled: z.boolean(),
  }),
  replies: z.array(z.object({
    id: z.string(), topic: z.string(), received: z.string(), scenario: z.string().nullable(), version: z.number().nullable(),
  })),
});
// Same limit as the server: past it the oldest replies are no longer kept.
export const MAX_REPLIES = 100;
export type ConsultingRecord = z.infer<typeof recordSchema>;
export type Plan = ConsultingRecord["plan"];
export type PlanItem = z.infer<typeof item>;

export function estimate(plan: Plan, before?: number, after?: number) {
  const { volume, investment, recurring } = plan;
  if (before == null || after == null || !volume || volume < 0 || !Number.isInteger(volume)
    || investment == null || investment < 0 || recurring == null || recurring < 0
    || plan.baseline === plan.alternative) return null;
  const annual = (before - after) * volume - recurring;
  return {
    annual, firstYear: annual - investment,
    months: annual > 0 ? 12 * investment / annual : null,
    roi: investment > 0 ? 100 * (annual - investment) / investment : null,
  };
}
