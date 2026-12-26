import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { http, httpBlob } from "@/lib/http";
import { saveBlob } from "@/lib/saveBlob";
import { projectKeys } from "./api";

/** La tabella ordinata di un foglio (ONB-8): lo stato, le righe, le correzioni. */

/** Gli stessi limiti del backend: si fermano qui prima di mandare. */
export const TIDY_LIMITS = { columns: 12, title: 80, cell: 32_767 } as const;
export const TIDY_PAGE = 25;

const kindSchema = z.enum(["text", "date", "number"]);
const doubtSchema = z.enum([
  "reworded", "number_missing", "not_a_number", "date_missing", "date_completed", "weekday_mismatch", "not_a_date",
]);
export type ColumnKind = z.infer<typeof kindSchema>;
export type Doubt = z.infer<typeof doubtSchema>;

export const tidyColumnSchema = z.object({ key: z.string(), title: z.string(), kind: kindSchema });
export type TidyColumn = z.infer<typeof tidyColumnSchema>;

export const tidySchema = z.object({
  available: z.boolean(),
  status: z.enum(["none", "pending", "done", "failed"]),
  paused: z.boolean(),
  error: z.string().nullable(),
  titles: z.array(z.string()),
  columns: z.array(tidyColumnSchema),
  rows: z.number(),
  removed: z.number(),
  to_check: z.number(),
  doubts: z.partialRecord(doubtSchema, z.number()),
  edited: z.number(),
  unplaced: z.number(),
  left_out: z.number(),
  updated_at: z.string().nullable(),
});
export type SourceTidy = z.infer<typeof tidySchema>;

export const tidyOriginSchema = z.object({ ref: z.string(), text: z.string() });
export const tidyRowSchema = z.object({
  id: z.number(),
  number: z.number(),
  values: z.record(z.string(), z.string()),
  origins: z.record(z.string(), z.array(tidyOriginSchema)),
  doubts: z.record(z.string(), doubtSchema),
  removed: z.boolean(),
  edited: z.boolean(),
});
export type TidyRow = z.infer<typeof tidyRowSchema>;
export const tidyRowsSchema = z.object({ total: z.number(), rows: z.array(tidyRowSchema) });
export const tidyUnplacedSchema = z.object({ total: z.number(), cells: z.array(tidyOriginSchema) });

export type TidyView = "kept" | "to_check" | "removed" | "unplaced";
export type Lang = "it" | "en";

/** Solo un foglio ha righe e colonne da riordinare. */
export const isSheet = (name: string): boolean => /\.(xlsx|csv)$/i.test(name);

const path = (sourceId: string, rest = "") => `/v1/workspace/sources/${encodeURIComponent(sourceId)}/tidy${rest}`;
const key = (sourceId: string) => [...projectKeys.all, "source", sourceId, "tidy"] as const;

export function useSourceTidy(sourceId: string, enabled = true) {
  return useQuery({
    queryKey: key(sourceId),
    enabled,
    queryFn: async () => tidySchema.parse(await http<unknown>(path(sourceId))),
    refetchInterval: query => (query.state.data?.status === "pending" ? 2_500 : false),
  });
}

export function useTidyRows(sourceId: string, view: Exclude<TidyView, "unplaced">, page: number, enabled: boolean) {
  const query = new URLSearchParams({ only: view, offset: String((page - 1) * TIDY_PAGE), limit: String(TIDY_PAGE) });
  return useQuery({
    queryKey: [...key(sourceId), "rows", view, page],
    enabled,
    placeholderData: keepPreviousData,
    queryFn: async () => tidyRowsSchema.parse(await http<unknown>(path(sourceId, `/rows?${query}`))),
  });
}

export function useTidyUnplaced(sourceId: string, page: number, enabled: boolean) {
  const query = new URLSearchParams({ offset: String((page - 1) * TIDY_PAGE), limit: String(TIDY_PAGE) });
  return useQuery({
    queryKey: [...key(sourceId), "unplaced", page],
    enabled,
    placeholderData: keepPreviousData,
    queryFn: async () => tidyUnplacedSchema.parse(await http<unknown>(path(sourceId, `/unplaced?${query}`))),
  });
}

export type TidyChange =
  | { do: "request"; titles: string[] }
  | { do: "rename"; columns: { key: string; title: string }[] }
  | { do: "add"; values: Record<string, string> }
  | { do: "change"; row: number; values: Record<string, string> }
  | { do: "remove"; row: number; removed: boolean }
  | { do: "confirm"; doubt: Doubt };

function send(sourceId: string, change: TidyChange): Promise<unknown> {
  switch (change.do) {
    case "request": return http(path(sourceId), { method: "POST", body: { titles: change.titles } });
    case "rename": return http(path(sourceId, "/columns"), { method: "PUT", body: { columns: change.columns } });
    case "add": return http(path(sourceId, "/rows"), { method: "POST", body: { values: change.values } });
    case "change": return http(path(sourceId, `/rows/${change.row}`), { method: "PUT", body: { values: change.values } });
    case "remove": return http(path(sourceId, `/rows/${change.row}/removed`), { method: "PUT", body: { removed: change.removed } });
    case "confirm": return http(path(sourceId, "/confirm"), { method: "POST", body: { doubt: change.doubt } });
  }
}

export function useChangeTidy(sourceId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (change: TidyChange) => send(sourceId, change),
    onSuccess: () => client.invalidateQueries({ queryKey: key(sourceId) }),
  });
}

/** Il file corretto, salvato con un nome che ricorda l'originale. */
export function useDownloadTidy(source: { id: string; name: string }, language: Lang) {
  return useMutation({
    mutationFn: async () => saveBlob(await httpBlob(path(source.id, `/export?language=${language}`)), tidyFileName(source.name, language)),
  });
}

export const tidyFileName = (name: string, language: Lang): string =>
  `${name.replace(/\.[^.]+$/, "")}-${language === "it" ? "riordinato" : "tidied"}.xlsx`;

/** Un valore come lo legge il consulente: `2026-09-07` → `07/09/2026`, `2.5` → `2,5`. */
export function showValue(value: string, kind: ColumnKind, lang: Lang): string {
  if (kind === "date" && isDate(value)) {
    return new Intl.DateTimeFormat(lang === "it" ? "it-IT" : "en-GB", {
      day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC",
    }).format(Date.parse(value));
  }
  return kind === "number" && isNumber(value) && lang === "it" ? value.replace(".", ",") : value;
}

export const isDate = (value: string): boolean =>
  /^\d{4}-\d{2}-\d{2}$/.test(value) && new Date(`${value}T00:00:00Z`).toJSON()?.slice(0, 10) === value;
const isNumber = (value: string): boolean => /^-?\d{1,15}(\.\d{1,6})?$/.test(value);

/** Il numero scritto dal consulente, nella forma del backend: `1.200,5` in italiano, `1,200.5` in inglese. */
export function readTyped(text: string, lang: Lang): string | null {
  const [group, decimal] = lang === "it" ? [".", ","] : [",", "."];
  const clean = text.trim();
  const grouped = new RegExp(`^-?\\d{1,3}(\\${group}\\d{3})+(\\${decimal}\\d+)?$`).test(clean);
  // In italiano anche «2.5» e' due e mezzo: il punto delle migliaia ha sempre tre cifre dopo.
  const plain = (grouped ? clean.split(group).join("") : clean).replace(decimal, ".");
  return isNumber(plain) ? plain : null;
}
