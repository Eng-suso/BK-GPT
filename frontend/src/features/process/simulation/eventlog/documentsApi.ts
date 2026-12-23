import { z } from "zod";

import { http } from "@/lib/http";

import { spreadSchema } from "./eventLogTypes";

/** Abbinati, dalla prova piu' forte alla piu' debole (backend: `documents.Linked`). */
export const LINKED = ["reference", "only", "order"] as const;
/** Che cosa non torna, prima cio' che puo' costare di piu'. */
export const TO_CHECK = ["repeated", "more_second", "no_first", "first_cancelled", "other_reference", "no_second", "second_cancelled", "more_first", "early"] as const;
export type Finding = (typeof TO_CHECK)[number] | (typeof LINKED)[number] | "recent";

const documentsSchema = z.object({
  cases: z.number(),
  steps: z.array(z.string()),
  kinds: z.array(z.object({
    step: z.string(),
    cancelled_by: z.string().nullable(),
    recorded: z.number(),
    cancelled: z.number(),
    stray_cancellations: z.number(),
  })),
  pairs: z.array(z.object({
    first: z.string(),
    second: z.string(),
    firsts: z.number(),
    seconds: z.number(),
    outcomes: z.array(z.object({ outcome: z.string(), cases: z.number(), firsts: z.number(), seconds: z.number() })),
    wait: spreadSchema.nullable(),
    early: z.number(),
    early_cases: z.number(),
    repeated_cases: z.number(),
  })),
  references: z.array(z.string()),
  reference: z.string().nullable(),
});
export type Documents = z.infer<typeof documentsSchema>;
export type DocumentPair = Documents["pairs"][number];

const documentCasesSchema = z.object({
  total: z.number(),
  cases: z.array(z.object({ case_id: z.string(), rows: z.array(z.number()) })),
});

export type DocumentKind = { step: string; cancelledBy: string };
/** Senza documenti scelti risponde con quelli riconosciuti dal nome. */
export type DocumentChoices = { kinds: DocumentKind[]; reference: string };

function asQuery({ kinds, reference }: DocumentChoices): URLSearchParams {
  const query = new URLSearchParams();
  for (const kind of kinds) {
    query.append("step", kind.step);
    query.append("cancelled_by", kind.cancelledBy);
  }
  if (reference) query.set("reference", reference);
  return query;
}

const path = (eventLogId: string, rest: string) => `/v1/workspace/event-logs/${encodeURIComponent(eventLogId)}/documents${rest}`;

export async function fetchDocuments(eventLogId: string, choices: DocumentChoices): Promise<Documents> {
  return documentsSchema.parse(await http<unknown>(path(eventLogId, `?${asQuery(choices)}`)));
}

export async function fetchDocumentCases(eventLogId: string, choices: DocumentChoices, pair: number, finding: Finding, offset: number, limit: number) {
  const query = asQuery(choices);
  for (const [name, value] of Object.entries({ pair, finding, offset, limit })) query.set(name, String(value));
  return documentCasesSchema.parse(await http<unknown>(path(eventLogId, `/cases?${query}`)));
}
