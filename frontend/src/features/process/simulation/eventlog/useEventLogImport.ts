import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { projectKeys } from "@/features/projects/api";

import {
  applyEventLogMapping,
  createProcessFromLog,
  deleteEventLog,
  fetchEventLogAnalysis,
  fetchEventLogComparison,
  fetchEventLogConformance,
  fetchEventLogPreview,
  fetchEventLogs,
  fetchEventLogSplit,
  fetchEventLogDiagnostics,
  fetchEventLogTimings,
  fetchEventLogTemplates,
  saveEventLogTemplate,
  uploadEventLog,
} from "./eventLogApi";
import type { ApplyMappingInput, ColumnMapping, ComparisonAnswer, ComparisonChoices, Delimiter, DrawingDetail, EventLog, EventLogSplit, DiagnosticChoices, TimingChoices } from "./eventLogTypes";

export const eventLogKeys = {
  list: (processId: string) => ["workspace", "event-logs", processId] as const,
  preview: (eventLogId: string, delimiter: Delimiter | null, offset: number, limit: number) => ["workspace", "event-log-preview", eventLogId, delimiter, offset, limit] as const,
  analysis: (eventLogId: string, mappedAt: string | null) => ["workspace", "event-log-analysis", eventLogId, mappedAt] as const,
  conformance: (eventLogId: string, mappedAt: string | null) => ["workspace", "event-log-conformance", eventLogId, mappedAt] as const,
  comparison: (eventLogId: string, mappedAt: string | null, choices: ComparisonChoices) => ["workspace", "event-log-comparison", eventLogId, mappedAt, choices] as const,
  split: (eventLogId: string) => ["workspace", "event-log-split", eventLogId] as const,
  templates: ["workspace", "event-log-templates"] as const,
};

export function isAnalysing(log: EventLog): boolean {
  return log.job?.status === "running";
}

export function useEventLogs(processId: string) {
  return useQuery({
    queryKey: eventLogKeys.list(processId),
    queryFn: () => fetchEventLogs(processId),
    // Finche' un file grande e' in analisi si segue l'avanzamento, da qualunque schermata.
    refetchInterval: ({ state }) => (state.data?.some(isAnalysing) ? 1000 : false),
  });
}

export function useEventLogPreview(eventLogId: string | null, delimiter: Delimiter | null, offset = 0, limit = 20) {
  return useQuery({
    queryKey: eventLogKeys.preview(eventLogId ?? "", delimiter, offset, limit),
    queryFn: () => fetchEventLogPreview(eventLogId!, delimiter ?? undefined, offset, limit),
    enabled: Boolean(eventLogId),
  });
}

/** `mapped_at` nella chiave: finita un'analisi in sottofondo si legge quella nuova. */
export function useEventLogAnalysis(log: EventLog | null) {
  return useQuery({
    queryKey: eventLogKeys.analysis(log?.id ?? "", log?.mapped_at ?? null),
    queryFn: () => fetchEventLogAnalysis(log!.id),
    enabled: log?.status === "mapped",
  });
}

/** Il replay dipende dall'ultimo mapping: `mappedAt` nella chiave lo ricalcola dopo ogni conferma. */
export function useEventLogConformance(eventLogId: string, mappedAt: string | null) {
  return useQuery({
    queryKey: eventLogKeys.conformance(eventLogId, mappedAt),
    queryFn: () => fetchEventLogConformance(eventLogId),
    // Il replay rilegge tutto il log: si ricalcola quando cambia il mapping (nella chiave), non a ogni ritorno sul passo.
    staleTime: 5 * 60_000,
    retry: false,
  });
}

/** Ogni scelta e' una domanda nuova: intanto resta a schermo la risposta di prima. */
export function useEventLogComparison(eventLogId: string, mappedAt: string | null, choices: ComparisonChoices) {
  return useQuery({
    queryKey: eventLogKeys.comparison(eventLogId, mappedAt, choices),
    queryFn: async (): Promise<ComparisonAnswer> => ({ ...(await fetchEventLogComparison(eventLogId, choices)), asked: choices }),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

export function useEventLogDiagnostics(eventLogId: string, mappedAt: string | null, choices: DiagnosticChoices) {
  return useQuery({
    queryKey: ["workspace", "event-log-diagnostics", eventLogId, mappedAt, choices] as const,
    queryFn: () => fetchEventLogDiagnostics(eventLogId, choices),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

export function useEventLogTimings(eventLogId: string, mappedAt: string | null, choices: TimingChoices) {
  return useQuery({
    queryKey: ["workspace", "event-log-timings", eventLogId, mappedAt, choices] as const,
    queryFn: () => fetchEventLogTimings(eventLogId, choices),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

/** I gruppi di una colonna, con il disegno che ognuno avrebbe. Intanto resta a schermo la risposta di prima. */
export function useEventLogSplit(eventLogId: string, mappedAt: string | null, columns: string[], detail: DrawingDetail) {
  return useQuery({
    queryKey: [...eventLogKeys.split(eventLogId), mappedAt, columns, detail] as const,
    queryFn: (): Promise<EventLogSplit> => fetchEventLogSplit(eventLogId, columns, detail),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

/** Un gruppo di casi diventa un processo dello stesso progetto. */
export function useCreateProcessFromLog(eventLogId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: Parameters<typeof createProcessFromLog>[1]) => createProcessFromLog(eventLogId, input),
    onSuccess: () => Promise.all([
      client.invalidateQueries({ queryKey: eventLogKeys.split(eventLogId) }),
      client.invalidateQueries({ queryKey: projectKeys.all }),
    ]),
  });
}

export function useEventLogTemplates() {
  return useQuery({ queryKey: eventLogKeys.templates, queryFn: fetchEventLogTemplates });
}

export function useUploadEventLog(processId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ file, onProgress }: { file: File; onProgress: (share: number) => void }) => uploadEventLog(processId, file, onProgress),
    onSuccess: () => client.invalidateQueries({ queryKey: eventLogKeys.list(processId) }),
  });
}

export function useApplyEventLogMapping(processId: string, eventLogId: string | null) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: ApplyMappingInput) => applyEventLogMapping(eventLogId!, input),
    onSuccess: async (applied) => {
      if ("event_log" in applied) {
        client.setQueryData(eventLogKeys.analysis(applied.event_log.id, applied.event_log.mapped_at), applied);
      } else {
        // Una lista chiesta prima dell'avvio non deve nascondere l'analisi appena partita.
        await client.cancelQueries({ queryKey: eventLogKeys.list(processId) });
        client.setQueryData<EventLog[]>(eventLogKeys.list(processId), (logs) => logs?.map((log) => (log.id === applied.id ? applied : log)));
      }
      void client.invalidateQueries({ queryKey: eventLogKeys.list(processId) });
    },
  });
}

export function useDeleteEventLog(processId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (eventLogId: string) => deleteEventLog(eventLogId),
    onSuccess: () => client.invalidateQueries({ queryKey: eventLogKeys.list(processId) }),
  });
}

export function useSaveEventLogTemplate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { name: string; mapping: ColumnMapping; columns: string[]; templateKey?: string }) =>
      saveEventLogTemplate(input),
    onSuccess: () => client.invalidateQueries({ queryKey: eventLogKeys.templates }),
  });
}
