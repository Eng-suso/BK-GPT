import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { z } from "zod";

import { http } from "@/lib/http";

import { hoursSchema } from "./rulesApi";
import { complianceKey } from "./useRules";

export const spreadSchema = z.object({ cases: z.number(), typical: z.number(), average: z.number(), p90: z.number() });
/** Durate in secondi: mediana, media, 90° percentile. */
export type Spread = z.infer<typeof spreadSchema>;
const basisSchema = z.enum(["measured", "derived"]);
export type Basis = z.infer<typeof basisSchema>;

const performanceSchema = z.object({
  types: z.array(z.object({
    name: z.string(), is_case: z.boolean(), objects: z.number(), concluded: z.number(), cut_at_start: z.number(),
    closed_by: z.array(z.string()), other_endings: z.array(z.object({ activity: z.string(), cases: z.number() })), steps: z.array(z.string()),
    duration: spreadSchema.nullable(), duration_basis: basisSchema,
    waiting: spreadSchema.nullable(), waiting_basis: basisSchema,
    processing: spreadSchema.nullable(), for_others: spreadSchema.nullable(), waited_for_others: z.number(),
  })),
  always: z.array(z.string()),
  choices: z.array(z.string()),
  step: z.enum(["day", "week", "month"]),
  flow: z.array(z.object({ name: z.string(), periods: z.array(z.object({ since: z.string(), started: z.number(), concluded: z.number(), open: z.number() })), outside: z.number() })),
  meetings: z.array(z.object({
    activity: z.string(), events: z.number(), synchronization: spreadSchema,
    arrivals: z.array(z.object({ object_type: z.string(), pooling: spreadSchema.nullable(), last: z.number(), delay: spreadSchema.nullable() })),
  })),
  work: z.object({ events: z.number(), repeated: z.number(), timed: z.number(), seconds: z.number().nullable(), repeated_seconds: z.number().nullable() }),
  resources: z.array(z.object({
    name: z.string(), events: z.number(), days: z.number(), busy: z.number().nullable(), overlapping: z.number().nullable(),
    utilization: z.number().nullable(), outside: z.number().nullable(),
  })),
  other_resources: z.number(),
  nobody: z.number(),
  hours: hoursSchema.nullable(),
});
export type Performance = z.infer<typeof performanceSchema>;
export type ObjectTimes = Performance["types"][number];
export type Meeting = Performance["meetings"][number];
export type ResourceTimes = Performance["resources"][number];

const delaysSchema = z.object({
  objects: z.number(), alone: z.number(), unclear: z.number(), pairs: spreadSchema.nullable(), reversed: z.number(), missing: z.number(),
  whole: spreadSchema.nullable(), slowest: z.array(z.object({ one: z.string(), other: z.string(), seconds: z.number() })),
});
export type Delays = z.infer<typeof delaysSchema>;
export type DelayChoice = { objectType: string; first: string; linkedType: string; then: string };

const path = (eventLogId: string, rest: string) => `/v1/workspace/event-logs/${encodeURIComponent(eventLogId)}/${rest}`;
const FRESH = 5 * 60_000;
type LogRef = { id: string; mapped_at: string | null };

/** Dipende dalle conclusioni e dall'orario salvati con le regole: si rifà quando cambiano. */
export function usePerformance(log: LogRef, types: string[]) {
  const query = new URLSearchParams(types.map((name) => ["types", name]));
  return useQuery({
    queryKey: [...complianceKey, log.id, log.mapped_at, "performance", types] as const,
    queryFn: async () => performanceSchema.parse(await http<unknown>(path(log.id, `performance?${query}`))),
    placeholderData: keepPreviousData,
    staleTime: FRESH,
    retry: false,
  });
}

export function useDelays(log: LogRef, { objectType, first, linkedType, then }: DelayChoice) {
  const query = new URLSearchParams({ object_type: objectType, first, linked_type: linkedType, then });
  return useQuery({
    queryKey: ["workspace", "event-log-delays", log.id, log.mapped_at, objectType, first, linkedType, then] as const,
    queryFn: async () => delaysSchema.parse(await http<unknown>(path(log.id, `delays?${query}`))),
    enabled: Boolean(objectType && first && linkedType && then),
    staleTime: Infinity,
    retry: false,
  });
}

/** Ore di lavoro: mai in giorni, che per una persona non sono di 24 ore. */
export function workHours(seconds: number, lang: string): string {
  return `${(seconds / 3600).toLocaleString(lang, { maximumFractionDigits: 1 })} h`;
}
