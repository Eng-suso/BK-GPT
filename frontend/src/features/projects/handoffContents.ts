import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { http } from "@/lib/http";
import { projectKeys } from "./api";

/** Che cosa passa da un processo all'altro, come l'ha descritto il consulente. */
export const handoffContentSchema = z.object({
  from_process_id: z.string(),
  to_process_id: z.string(),
  what: z.string(),
  channel: z.string(),
  wait_minutes: z.number().nullable(),
  incomplete_percent: z.number().nullable(),
  note: z.string(),
  updated_at: z.string(),
});
export type HandoffContent = z.infer<typeof handoffContentSchema>;
export type HandoffContentInput = Omit<HandoffContent, "from_process_id" | "to_process_id" | "updated_at">;

/** Gli stessi limiti di `backend/schemas/process_handoffs.py`: qui servono a dirlo prima di mandare. */
export const CONTENT_LIMITS = { what: 1000, channel: 120, note: 1000, waitMinutes: 366 * 24 * 60 } as const;

export const WAIT_UNITS = { minutes: 1, hours: 60, days: 24 * 60 } as const;
export type WaitUnit = keyof typeof WAIT_UNITS;
/** Quello che c'e' nei campi: testo, finche' non si salva. */
export type HandoffContentDraft = { what: string; channel: string; wait: string; unit: WaitUnit; incomplete: string; note: string };
export type DraftProblem = "whatRequired" | "waitInvalid" | "waitTooLong" | "incompleteInvalid";

/** «1,5» e «1.5»; `null` se non e' un numero positivo. */
function readNumber(text: string): number | null {
  const clean = text.trim().replace(",", ".");
  return /^\d+(\.\d+)?$/.test(clean) ? Number(clean) : null;
}

export function draftOf(content: HandoffContent | undefined): HandoffContentDraft {
  const minutes = content?.wait_minutes ?? null;
  // L'unita' piu' grande che non lascia resto: 960 minuti si rileggono «16 ore».
  const unit = minutes ? (["days", "hours", "minutes"] as const).find(one => minutes % WAIT_UNITS[one] === 0)! : "hours";
  return {
    what: content?.what ?? "", channel: content?.channel ?? "", note: content?.note ?? "", unit,
    wait: minutes === null ? "" : String(minutes / WAIT_UNITS[unit]),
    incomplete: content?.incomplete_percent == null ? "" : String(content.incomplete_percent),
  };
}

/** Il corpo da mandare, o il primo problema da correggere. */
export function readDraft(draft: HandoffContentDraft): { input: HandoffContentInput } | { problem: DraftProblem } {
  if (!draft.what.trim()) return { problem: "whatRequired" };
  let minutes: number | null = null;
  if (draft.wait.trim()) {
    const value = readNumber(draft.wait);
    if (value === null) return { problem: "waitInvalid" };
    minutes = Math.round(value * WAIT_UNITS[draft.unit]);
    if (minutes > CONTENT_LIMITS.waitMinutes) return { problem: "waitTooLong" };
  }
  let incomplete: number | null = null;
  if (draft.incomplete.trim()) {
    incomplete = readNumber(draft.incomplete.replace("%", ""));
    if (incomplete === null || incomplete > 100 || !Number.isInteger(incomplete)) return { problem: "incompleteInvalid" };
  }
  return { input: {
    what: draft.what.trim(), channel: draft.channel.trim(), note: draft.note.trim(),
    wait_minutes: minutes, incomplete_percent: incomplete,
  } };
}

const path = (clientId: string, ...pair: string[]) =>
  ["/v1/workspace/clients", encodeURIComponent(clientId), "handoff-contents", ...pair.map(encodeURIComponent)].join("/");
const contentsKey = (clientId: string) => [...projectKeys.clientProcesses(clientId), "handoff-contents"] as const;

export function useHandoffContents(clientId: string) {
  return useQuery({
    queryKey: contentsKey(clientId),
    enabled: Boolean(clientId),
    queryFn: async () => z.array(handoffContentSchema).parse(await http<unknown>(path(clientId))),
    retry: false,
  });
}

/** `null` toglie la descrizione; il collegamento resta. */
export function useSaveHandoffContent(clientId: string, from: string, to: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: HandoffContentInput | null) => input
      ? http<unknown>(path(clientId, from, to), { method: "PUT", body: input })
      : http<unknown>(path(clientId, from, to), { method: "DELETE" }),
    onSuccess: () => client.invalidateQueries({ queryKey: contentsKey(clientId) }),
  });
}
