import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { z } from "zod";

import { http } from "@/lib/http";

import { formatCount, formatDuration, formatPercent } from "../simulationResults";
import { spreadSchema } from "./performanceApi";
import { performerSchema } from "./rulesApi";
import { complianceKey } from "./useRules";

const signSchema = z.object({ kind: z.enum(["activity", "repeat", "step", "wait", "duration", "linked", "performer"]), name: z.string(), then: z.string() });
export type Sign = z.infer<typeof signSchema>;
const differenceSchema = z.object({
  sign: signSchema, before: z.number().nullable(), after: z.number().nullable(), margin: z.tuple([z.number(), z.number()]).nullable(),
  supported: z.boolean(), examples: z.array(z.string()),
});
export type Difference = z.infer<typeof differenceSchema>;
const stretchSchema = z.object({ since: z.string(), until: z.string(), objects: z.number() });
export type Stretch = z.infer<typeof stretchSchema>;

const changesSchema = z.object({
  object_type: z.string(), choices: z.array(z.string()), objects: z.number(), cut_at_start: z.number(), recent: z.number(),
  /** Secondi per cui si osserva ogni oggetto; vuoto se gli oggetti sono troppo pochi. */
  watched: z.number().nullable(),
  changes: z.array(z.object({ at: z.string(), before: stretchSchema, after: stretchSchema, differences: z.array(differenceSchema), more: z.number() })),
});
export type Changes = z.infer<typeof changesSchema>;
export type Change = Changes["changes"][number];

const periodsSchema = z.object({
  object_type: z.string(), first: stretchSchema, second: stretchSchema, first_rate: z.number(), second_rate: z.number(), recent: z.number(),
  watched: z.number(), differences: z.array(differenceSchema), more: z.number(),
});
export type PeriodsFound = z.infer<typeof periodsSchema>;
/** Giorni compresi, come `AAAA-MM-GG`. */
export type PeriodsAsked = { firstSince: string; firstUntil: string; secondSince: string; secondUntil: string };

export const WHO = ["person", "bot", "ai", "unknown", "nobody"] as const;
const whoSchema = z.enum(WHO);
export type Who = z.infer<typeof whoSchema>;
const performersSchema = z.object({
  /** La colonna letta; vuota se il file non dice chi ha lavorato. */
  column: z.string().nullable(), columns: z.array(z.string()), resource: z.boolean(),
  /** I tipi salvati per questa colonna, anche di chi in questo log non compare. */
  saved: z.record(z.string(), performerSchema),
  values: z.array(z.object({ name: z.string(), events: z.number(), kind: performerSchema.nullable(), proposed: performerSchema.nullable() })),
  other_values: z.number(), events: z.number(),
  kinds: z.array(z.object({
    who: whoSchema, events: z.number(), performers: z.number(), activities: z.array(z.object({ activity: z.string(), events: z.number() })),
    waiting: spreadSchema.nullable(), processing: spreadSchema.nullable(),
  })),
  handovers: z.array(z.object({ before: whoSchema, after: whoSchema, times: z.number(), waiting: spreadSchema.nullable() })),
  step: z.enum(["day", "week", "month"]),
  periods: z.array(z.object({ since: z.string(), events: z.partialRecord(whoSchema, z.number()) })),
  /** Eventi con date lontane dal periodo del log. */
  outside: z.number(),
});
export type Performers = z.infer<typeof performersSchema>;

export type LogRef = { id: string; mapped_at: string | null };
const FRESH = 5 * 60_000;

/** Dipendono da conclusioni, regole ed esecutori salvati sul processo: si rifanno quando cambiano. */
export function useReport<T>(log: LogRef, name: string, asked: Record<string, string>, schema: z.ZodType<T>, enabled = true) {
  const query = new URLSearchParams(Object.entries(asked).filter(([, value]) => value !== ""));
  return useQuery({
    queryKey: [...complianceKey, log.id, log.mapped_at, name, asked] as const,
    queryFn: async () => schema.parse(await http<unknown>(`/v1/workspace/event-logs/${encodeURIComponent(log.id)}/${name}?${query}`)),
    placeholderData: keepPreviousData,
    staleTime: FRESH,
    enabled,
    retry: false,
  });
}

export function useChanges(log: LogRef, objectType: string) {
  return useReport(log, "changes", { object_type: objectType }, changesSchema);
}

export function usePeriods(log: LogRef, objectType: string, asked: PeriodsAsked | null) {
  return useReport(log, "periods", {
    object_type: objectType, first_since: asked?.firstSince ?? "", first_until: asked?.firstUntil ?? "", second_since: asked?.secondSince ?? "", second_until: asked?.secondUntil ?? "",
  }, periodsSchema, asked !== null);
}

export function usePerformers(log: LogRef, column: string) {
  return useReport(log, "performers", { column }, performersSchema);
}

type Lang = "it" | "en";
const isTime = (sign: Sign) => sign.kind === "wait" || sign.kind === "duration";
const decimal = (value: number, lang: Lang) => value.toLocaleString(lang, { maximumFractionDigits: 1 });

/** Un valore del segno: quota di oggetti, durata o numero di oggetti collegati. */
export function signValue(sign: Sign, value: number | null, lang: Lang): string {
  if (value === null) return "–";
  if (isTime(sign)) return formatDuration(value, lang);
  return sign.kind === "linked" ? decimal(value, lang) : formatPercent(value);
}

/** Una differenza con il suo verso; le quote in punti percentuali. */
export function signedValue(sign: Sign, value: number, lang: Lang): string {
  const size = Math.abs(value);
  const text = isTime(sign) ? formatDuration(size, lang) : sign.kind === "linked" ? decimal(size, lang) : formatCount(size * 100, lang);
  const zero = isTime(sign) ? size < 0.5 : text === "0";
  return zero ? text : `${value < 0 ? "−" : "+"}${text}`;
}

/** Il giorno prima, per far finire un periodo dove comincia il successivo. */
export function dayBefore(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() - 1);
  return date.toISOString().slice(0, 10);
}
