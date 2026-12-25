import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { http } from "@/lib/http";
import { projectKeys } from "../api";

export const QUANTITIES = ["one", "at_most_one", "at_least_one", "many"] as const;
export const DETAIL_KINDS = ["activity", "role", "state", "rule", "exception"] as const;
const quantity = z.enum(QUANTITIES);

const sideSchema = z.object({
  object: z.string(),
  other: z.string(),
  quantity: quantity.nullable(),
  disputed: z.boolean(),
  stated: z.array(z.object({ quantity: quantity.nullable(), statement_id: z.string() })),
  decision_id: z.string().nullable(),
});

const itemSchema = z.object({
  kind: z.enum(DETAIL_KINDS),
  name: z.string().nullable(),
  detail: z.string().nullable(),
  statement_ids: z.array(z.string()),
  decision_id: z.string().nullable(),
});

const objectSchema = z.object({
  key: z.string(),
  name: z.string(),
  other_names: z.array(z.string()),
  statement_ids: z.array(z.string()),
  decision_id: z.string().nullable(),
  items: z.array(itemSchema),
  data_type: z.string().nullable(),
  data_type_decision_id: z.string().nullable(),
  name_decision_id: z.string().nullable(),
  joined: z.array(z.object({ decision_id: z.string(), name: z.string() })),
});

const removedSchema = z.object({
  decision_id: z.string(),
  fact: z.object({ kind: z.enum(["object", "link", ...DETAIL_KINDS]), object: z.string(), name: z.string().nullable(), detail: z.string().nullable() }),
});

const statementSchema = z.object({
  id: z.string(), text: z.string(), quote: z.string(), quote_verified: z.boolean(), source: z.string(), said_by: z.string(),
});

export const objectModelSchema = z.object({
  objects: z.array(objectSchema),
  links: z.array(z.tuple([sideSchema, sideSchema])),
  statements: z.array(statementSchema),
  removed: z.array(removedSchema),
  unread: z.number(),
});

const typeSchema = z.object({ type: z.string(), objects: z.number() });
const checkSchema = z.object({
  object: z.string(), other: z.string(), finding: z.enum(["holds", "broken", "never_more", "unstated"]),
  objects: z.number(), without: z.number(), several: z.number(), most: z.number(), broken: z.number(), examples: z.array(z.string()),
});
const logSchema = z.object({
  event_log_id: z.string(), name: z.string(), process_id: z.string(), process_name: z.string(), unreadable: z.string().nullable(),
  types: z.array(typeSchema),
  matches: z.array(typeSchema.extend({ key: z.string(), chosen: z.boolean() })),
  checks: z.array(checkSchema),
  undeclared: z.array(typeSchema),
});
export const comparisonSchema = z.object({ logs: z.array(logSchema) });
const readSchema = z.object({ read: z.number(), unread: z.number() });

export type Quantity = z.infer<typeof quantity>;
export type DetailKind = (typeof DETAIL_KINDS)[number];
export type LinkSide = z.infer<typeof sideSchema>;
export type ConceptItem = z.infer<typeof itemSchema>;
export type ConceptObject = z.infer<typeof objectSchema>;
export type Statement = z.infer<typeof statementSchema>;
export type Removed = z.infer<typeof removedSchema>;
export type ObjectModel = z.infer<typeof objectModelSchema>;
export type QuantityCheck = z.infer<typeof checkSchema>;
export type LogComparison = z.infer<typeof logSchema>;

/** Un punto del modello, come lo legge `POST …/object-model/decisions`. */
export type Fact = {
  kind: "object" | "link" | DetailKind | "same" | "in_data";
  object: string;
  name?: string;
  quantity?: Quantity;
  detail?: string;
};
/**
 * `replaces` è la scelta che la pagina mostrava: se un collega l'ha cambiata, il server risponde 409.
 * `adds` è un'aggiunta a mano: rimette anche ciò che era stato tolto.
 */
export type Decision = { fact: Fact; accepted?: boolean; replaces?: string | null; adds?: boolean };

const url = (projectId: string) => `/v1/workspace/projects/${projectId}/object-model`;
const modelKey = (projectId: string) => [...projectKeys.detail(projectId), "object-model"] as const;
const comparisonKey = (projectId: string) => [...modelKey(projectId), "comparison"] as const;

/** Si aspetta il modello, non il confronto: con event log grandi il confronto arriva dopo. */
function refresh(queryClient: QueryClient, projectId: string): Promise<void> {
  void queryClient.invalidateQueries({ queryKey: comparisonKey(projectId) });
  return queryClient.invalidateQueries({ queryKey: modelKey(projectId), exact: true });
}

export function useObjectModel(projectId: string) {
  return useQuery({
    queryKey: modelKey(projectId),
    queryFn: async () => objectModelSchema.parse(await http<unknown>(url(projectId))),
  });
}

export function useObjectComparison(projectId: string) {
  return useQuery({
    queryKey: comparisonKey(projectId),
    queryFn: async () => comparisonSchema.parse(await http<unknown>(`${url(projectId)}/comparison`)),
  });
}

/** Legge le fonti a gruppi, finché ne restano: ogni gruppo letto si vede subito e resta anche se il successivo fallisce. */
export function useReadSources(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      for (;;) {
        const { read, unread } = readSchema.parse(await http<unknown>(`${url(projectId)}/read`, { method: "POST" }));
        await queryClient.invalidateQueries({ queryKey: modelKey(projectId), exact: true });
        if (unread === 0 || read === 0) return;
      }
    },
    onSettled: () => refresh(queryClient, projectId),
  });
}

/** Anche dopo un errore si rilegge: un 409 vuol dire che la pagina è rimasta indietro. */
function useModelChange<Input>(projectId: string, send: (input: Input) => Promise<unknown>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSettled: () => refresh(queryClient, projectId),
  });
}

export function useDecide(projectId: string) {
  return useModelChange(projectId, (decision: Decision) => http(`${url(projectId)}/decisions`, { method: "POST", body: decision }));
}

export function useForget(projectId: string) {
  return useModelChange(projectId, (decisionId: string) => http(`${url(projectId)}/decisions/${decisionId}`, { method: "DELETE" }));
}
