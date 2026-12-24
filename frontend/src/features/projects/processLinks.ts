import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import type { ProjectProcess } from "@/contracts/workspace";
import { http } from "@/lib/http";
import { spreadSchema } from "@/features/process/simulation/eventlog/eventLogTypes";
import { projectKeys } from "./api";
import { processHandoffs, type Boundaries, type Handoff } from "./processHandoffs";

const sideSchema = z.object({ cases: z.number(), linked: z.number(), missing: z.number(), outside: z.number(), uncoded: z.number() });
const linkSchema = z.object({
  from_process_id: z.string(),
  to_process_id: z.string(),
  from_column: z.string(),
  to_column: z.string(),
  chosen: z.boolean(),
  order: z.enum(["clear", "mixed", "none"]),
  codes: z.number(),
  sent: sideSchema,
  received: sideSchema,
  after: z.number(),
  during: z.number(),
  before: z.number(),
  wait: spreadSchema.nullable(),
  through: z.string().nullable(),
});
const processLogSchema = z.object({
  process_id: z.string(),
  state: z.enum(["ready", "no_log", "not_mapped", "failed"]),
  name: z.string().nullable(),
  columns: z.array(z.string()),
  timezone: z.string().nullable(),
});
const processLinksSchema = z.object({
  processes: z.array(processLogSchema),
  links: z.array(linkSchema),
  separate: z.array(z.object({ process_id: z.string(), other_process_id: z.string() })),
});
const linkedCasesSchema = z.object({
  total: z.number(),
  cases: z.array(z.object({
    code: z.string().nullable(),
    from_case: z.string().nullable(),
    from_end: z.string().nullable(),
    to_case: z.string().nullable(),
    to_start: z.string().nullable(),
  })),
});

export type ProcessLink = z.infer<typeof linkSchema>;
export type ProcessLog = z.infer<typeof processLogSchema>;
export type ProcessLinks = z.infer<typeof processLinksSchema>;
export type LinkFinding = "after" | "during" | "before" | "not_arrived" | "no_origin";
/** Le colonne con lo stesso codice, `null` = i due processi non sono collegati, `"auto"` = torna a riconoscerlo. */
export type LinkChoice = { column: string; other_column: string } | null | "auto";

export const LINKED_CASES_PER_PAGE = 10;

const path = (clientId: string, ...rest: string[]) => ["/v1/workspace/clients", clientId, "process-links", ...rest]
  .map((part, index) => (index ? encodeURIComponent(part) : part)).join("/");
const linksKey = (clientId: string) => [...projectKeys.clientProcesses(clientId), "links"] as const;

export function useProcessLinks(clientId: string) {
  return useQuery({
    queryKey: linksKey(clientId),
    enabled: Boolean(clientId),
    queryFn: async () => processLinksSchema.parse(await http<unknown>(path(clientId))),
    // Chi torna dal caricamento di un file vede subito la mappa aggiornata; il server tiene le risposte pronte.
    staleTime: 0,
    retry: false,
  });
}

export function useLinkedCases(clientId: string, from: string, to: string, finding: LinkFinding, page: number) {
  return useQuery({
    queryKey: [...linksKey(clientId), from, to, finding, page] as const,
    queryFn: async () => {
      const query = new URLSearchParams({ finding, offset: String(page * LINKED_CASES_PER_PAGE), limit: String(LINKED_CASES_PER_PAGE) });
      return linkedCasesSchema.parse(await http<unknown>(`${path(clientId, from, to, "cases")}?${query}`));
    },
    placeholderData: keepPreviousData,
    retry: false,
  });
}

export function useChooseLink(clientId: string, from: string, to: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (choice: LinkChoice) => choice === "auto"
      ? http<void>(path(clientId, from, to), { method: "DELETE" })
      : http<void>(path(clientId, from, to), { method: "PUT", body: choice ?? {} }),
    onSuccess: () => client.invalidateQueries({ queryKey: linksKey(clientId) }),
  });
}

/** Che cosa dicono i dati di una freccia. `found`: nessuno l'aveva disegnata, la mostrano i dati. */
export type PassageState = "confirmed" | "found" | "contradicted" | "unverified";
/** Perche' una freccia non si puo' verificare, o in che modo i dati la smentiscono. */
export type PassageReason = "reversed" | "no_cases" | "mixed" | "no_code" | "separate" | "no_data" | "failed" | "checking" | null;
export type Passage = {
  from: ProjectProcess;
  to: ProjectProcess;
  /** Gli eventi con lo stesso nome nei due disegni; vuoto se il passaggio viene solo dai dati. */
  events: string[];
  state: PassageState;
  reason: PassageReason;
  link: ProcessLink | null;
  /** I processi senza dati utilizzabili, quando mancano. */
  missing: ProjectProcess[];
};

export type SetAside = (readonly [ProjectProcess, ProjectProcess])[];

/**
 * Le frecce della mappa: quelle suggerite dai nomi, con quello che ne dicono i dati, e quelle che si vedono
 * solo nei dati. Un collegamento che passa da un altro processo non e' una freccia in piu': si conta soltanto.
 */
export function readPassages(processes: ProjectProcess[], handoffs: Handoff[], data: ProcessLinks | undefined): { passages: Passage[]; indirect: number; setAside: SetAside } {
  const byId = new Map(processes.map(process => [process.id, process]));
  const pair = (from: string, to: string) => JSON.stringify([from, to]);
  const events = new Map<string, { from: string; to: string; events: string[] }>();
  for (const { from, to, label } of handoffs) {
    const item = events.get(pair(from, to)) ?? { from, to, events: [] };
    item.events.push(label);
    events.set(pair(from, to), item);
  }
  const links = new Map((data?.links ?? []).map(link => [pair(link.from_process_id, link.to_process_id), link]));
  const separate = new Set((data?.separate ?? []).flatMap(item => [pair(item.process_id, item.other_process_id), pair(item.other_process_id, item.process_id)]));
  const logs = new Map((data?.processes ?? []).map(log => [log.process_id, log]));

  let indirect = 0;
  for (const link of data?.links ?? []) {
    const { from_process_id: from, to_process_id: to } = link;
    if (!byId.has(from) || !byId.has(to) || events.has(pair(from, to)) || events.has(pair(to, from))) continue;
    // Un codice scelto dal consulente resta in vista anche se non collega niente: da qui si corregge.
    if (link.chosen || (link.order === "clear" && !link.through)) events.set(pair(from, to), { from, to, events: [] });
    else if (link.order === "clear") indirect += 1;
  }

  const passages: Passage[] = [];
  for (const item of events.values()) {
    const from = byId.get(item.from);
    const to = byId.get(item.to);
    if (!from || !to) continue;
    const link = links.get(pair(from.id, to.id)) ?? links.get(pair(to.id, from.id)) ?? null;
    const states = [from, to].map(process => logs.get(process.id)?.state);
    const missing = [from, to].filter((_, index) => states[index] !== "ready");
    const told = (state: PassageState, reason: PassageReason): Passage => ({ from, to, events: item.events, state, reason, link, missing: data ? missing : [] });
    if (!data) passages.push(told("unverified", "checking"));
    else if (separate.has(pair(from.id, to.id))) passages.push(told("contradicted", "separate"));
    else if (link?.order === "clear") passages.push(link.from_process_id === from.id ? told(item.events.length ? "confirmed" : "found", null) : told("contradicted", "reversed"));
    else if (link) passages.push(link.order === "none" ? told("contradicted", "no_cases") : told("unverified", "mixed"));
    else if (states.includes("failed")) passages.push(told("unverified", "failed"));
    else passages.push(told("unverified", missing.length ? "no_data" : "no_code"));
  }
  // Una freccia che nessuno ha disegnato e che il consulente ha tolto: non si disegna, ma si puo' rimettere.
  const setAside = (data?.separate ?? []).flatMap(item => {
    const [one, other] = [byId.get(item.process_id), byId.get(item.other_process_id)];
    const drawn = events.has(pair(item.process_id, item.other_process_id)) || events.has(pair(item.other_process_id, item.process_id));
    return one && other && !drawn ? [[one, other] as const] : [];
  });
  // Nell'ordine in cui il lavoro passa, lo stesso del disegno.
  const steps = chainSteps(passages.map(({ from, to }) => ({ from: from.id, to: to.id })));
  passages.sort((one, other) => steps.get(one.from.id)! - steps.get(other.from.id)! || steps.get(one.to.id)! - steps.get(other.to.id)!);
  return { passages, indirect, setAside };
}

/** Le frecce fra i processi in vista, con quello che ne dicono i dati dell'azienda. */
export function usePassages(clientId: string, processes: ProjectProcess[], boundaries: Boundaries) {
  const query = useProcessLinks(clientId);
  return {
    ...readPassages(processes, processHandoffs(boundaries), query.data),
    logs: new Map((query.data?.processes ?? []).map(log => [log.process_id, log])),
    query,
  };
}

/** Il tono di una freccia: continua se i dati la mostrano, rossa se la smentiscono, tratteggiata se e' solo un nome. */
export const PASSAGE_TONES = { confirmed: "green", found: "green", contradicted: "red", unverified: undefined } as const;

/** Una freccia fra aree ne riassume tante: smentita se una lo e', vista nei dati solo se lo sono tutte. */
export function weakestState(one: PassageState, other: PassageState): PassageState {
  const order: PassageState[] = ["contradicted", "unverified", "found", "confirmed"];
  return order[Math.min(order.indexOf(one), order.indexOf(other))];
}

/** A che passo della catena sta ogni nodo, dal primo in poi. */
export function chainSteps(links: { from: string; to: string }[]): Map<string, number> {
  const steps = new Map(links.flatMap(link => [[link.from, 1], [link.to, 1]]));
  // Con un giro le frecce non finiscono mai: tanti passaggi quanti i nodi bastano.
  for (let turn = 1; turn < steps.size; turn += 1) {
    for (const link of links) steps.set(link.to, Math.max(steps.get(link.to)!, Math.min(steps.size, steps.get(link.from)! + 1)));
  }
  return steps;
}
