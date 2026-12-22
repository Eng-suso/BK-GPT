import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  applyEventLogMapping,
  deleteEventLog,
  fetchEventLogAnalysis,
  fetchEventLogComparison,
  fetchEventLogConformance,
  fetchEventLogPreview,
  fetchEventLogs,
  fetchEventLogTemplates,
  saveEventLogTemplate,
  uploadEventLog,
} from "./eventLogApi";
import type { ApplyMappingInput, ColumnMapping, ComparisonAnswer, ComparisonChoices, Delimiter } from "./eventLogTypes";

export const eventLogKeys = {
  list: (processId: string) => ["workspace", "event-logs", processId] as const,
  preview: (eventLogId: string, delimiter: Delimiter | null, offset: number, limit: number) => ["workspace", "event-log-preview", eventLogId, delimiter, offset, limit] as const,
  analysis: (eventLogId: string) => ["workspace", "event-log-analysis", eventLogId] as const,
  conformance: (eventLogId: string, mappedAt: string | null) => ["workspace", "event-log-conformance", eventLogId, mappedAt] as const,
  comparison: (eventLogId: string, mappedAt: string | null, choices: ComparisonChoices) => ["workspace", "event-log-comparison", eventLogId, mappedAt, choices] as const,
  templates: ["workspace", "event-log-templates"] as const,
};

export function useEventLogs(processId: string) {
  return useQuery({ queryKey: eventLogKeys.list(processId), queryFn: () => fetchEventLogs(processId) });
}

export function useEventLogPreview(eventLogId: string | null, delimiter: Delimiter | null, offset = 0, limit = 20) {
  return useQuery({
    queryKey: eventLogKeys.preview(eventLogId ?? "", delimiter, offset, limit),
    queryFn: () => fetchEventLogPreview(eventLogId!, delimiter ?? undefined, offset, limit),
    enabled: Boolean(eventLogId),
  });
}

export function useEventLogAnalysis(eventLogId: string | null, mapped: boolean) {
  return useQuery({
    queryKey: eventLogKeys.analysis(eventLogId ?? ""),
    queryFn: () => fetchEventLogAnalysis(eventLogId!),
    enabled: Boolean(eventLogId) && mapped,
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

export function useEventLogTemplates() {
  return useQuery({ queryKey: eventLogKeys.templates, queryFn: fetchEventLogTemplates });
}

export function useUploadEventLog(processId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ file, delimiter }: { file: File; delimiter?: Delimiter }) => uploadEventLog(processId, file, delimiter),
    onSuccess: () => client.invalidateQueries({ queryKey: eventLogKeys.list(processId) }),
  });
}

export function useApplyEventLogMapping(processId: string, eventLogId: string | null) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: ApplyMappingInput) => applyEventLogMapping(eventLogId!, input),
    onSuccess: (analysis) => {
      client.setQueryData(eventLogKeys.analysis(analysis.event_log.id), analysis);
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
