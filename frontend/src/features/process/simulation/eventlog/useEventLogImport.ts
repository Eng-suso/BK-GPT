import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { projectKeys } from "@/features/projects/api";

import {
  applyEventLogMapping,
  changeLinkedTables,
  createProcessFromLog,
  fetchLifecycleDrawing,
  fetchLifecycles,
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
  fetchLinkedRelations,
  fetchLinkedTables,
  fetchMeasuredParameters,
  fetchEventLogLimits,
  fetchTableColumns,
  fetchTableRelations,
  fetchProjectEventLogs,
  saveEventLogTemplate,
  shareEventLog,
  uploadEventLog,
  uploadLinkedTables,
} from "./eventLogApi";
import { intakeEventLog } from "./eventLogIntake";
import type { LinkedSource } from "./LinkedTables";
import { latestMappedLog } from "./realVsSimulated";
import type { ApplyMappingInput, ColumnMapping, ComparisonAnswer, ComparisonChoices, Delimiter, DrawingDetail, EventLog, EventLogSplit, LinkedTablesChoices, DiagnosticChoices, TimingChoices } from "./eventLogTypes";

export const eventLogKeys = {
  list: (processId: string) => ["workspace", "event-logs", processId] as const,
  preview: (eventLogId: string, delimiter: Delimiter | null, offset: number, limit: number) => ["workspace", "event-log-preview", eventLogId, delimiter, offset, limit] as const,
  analysis: (eventLogId: string, mappedAt: string | null) => ["workspace", "event-log-analysis", eventLogId, mappedAt] as const,
  conformance: (eventLogId: string, mappedAt: string | null) => ["workspace", "event-log-conformance", eventLogId, mappedAt] as const,
  comparison: (eventLogId: string, mappedAt: string | null, choices: ComparisonChoices) => ["workspace", "event-log-comparison", eventLogId, mappedAt, choices] as const,
  lifecycles: (eventLogId: string) => ["workspace", "event-log-lifecycles", eventLogId] as const,
  split: (eventLogId: string) => ["workspace", "event-log-split", eventLogId] as const,
  projects: ["workspace", "project-event-logs"] as const,
  project: (projectId: string) => ["workspace", "project-event-logs", projectId] as const,
  measured: (processId: string, mappedAt: string | null) => ["workspace", "measured-parameters", processId, mappedAt] as const,
  templates: ["workspace", "event-log-templates"] as const,
  limits: ["workspace", "event-log-limits"] as const,
};

/** I log del processo sono anche quelli del progetto: gli altri processi li propongono. */
function refreshLogs(client: QueryClient, processId: string) {
  return Promise.all([
    client.invalidateQueries({ queryKey: eventLogKeys.list(processId) }),
    client.invalidateQueries({ queryKey: eventLogKeys.projects }),
  ]);
}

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

export function useProjectEventLogs(projectId: string) {
  return useQuery({
    queryKey: eventLogKeys.project(projectId),
    queryFn: () => fetchProjectEventLogs(projectId),
    refetchInterval: ({ state }) => (state.data?.some(isAnalysing) ? 2000 : false),
  });
}

/** I valori misurati sull'ultimo log analizzato: `mapped_at` nella chiave li rilegge dopo ogni analisi. */
export function useMeasuredParameters(processId: string) {
  const logs = useEventLogs(processId);
  const latest = latestMappedLog(logs.data);
  return useQuery({
    queryKey: eventLogKeys.measured(processId, latest?.mapped_at ?? null),
    queryFn: () => fetchMeasuredParameters(processId),
    enabled: latest !== null,
    staleTime: 5 * 60_000,
    retry: false,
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

/** Il ciclo di vita di ogni tipo di oggetto e le attività condivise. */
export function useLifecycles(eventLogId: string, mappedAt: string | null) {
  return useQuery({
    queryKey: [...eventLogKeys.lifecycles(eventLogId), mappedAt] as const,
    queryFn: () => fetchLifecycles(eventLogId),
    staleTime: 5 * 60_000,
    retry: false,
  });
}

/** Il modello del ciclo di vita di un tipo di oggetto. */
export function useLifecycleDrawing(eventLogId: string, mappedAt: string | null, objectType: string, detail: DrawingDetail) {
  return useQuery({
    queryKey: ["workspace", "event-log-lifecycle-drawing", eventLogId, mappedAt, objectType, detail] as const,
    queryFn: () => fetchLifecycleDrawing(eventLogId, objectType, detail),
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
      client.invalidateQueries({ queryKey: eventLogKeys.lifecycles(eventLogId) }),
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
    mutationFn: ({ file, sheet, onProgress }: { file: File; sheet?: string | null; onProgress: (share: number) => void }) => uploadEventLog(processId, file, onProgress, sheet),
    onSuccess: () => refreshLogs(client, processId),
  });
}

/** Quanto può essere grande un file su questa installazione. */
export function useEventLogLimits(enabled = true) {
  return useQuery({ enabled, queryKey: eventLogKeys.limits, queryFn: fetchEventLogLimits, staleTime: Infinity });
}

/** I fogli di un Excel che contengono una tabella. */
export function useReadSheets() {
  return useMutation({ mutationFn: (file: File) => fetchTableColumns([file]) });
}

const linkedKey = (what: string, source: LinkedSource) =>
  ["workspace", what, "files" in source ? source.files.map((file) => [file.name, file.size, file.lastModified]) : source.log.id];

/** I codici e i legami che i valori dimostrano. Legge i file interi: arriva dopo le colonne, e non ferma le scelte. */
export function useTableRelations(source: LinkedSource) {
  return useQuery({
    queryKey: linkedKey("linked-relations", source),
    queryFn: () => ("files" in source ? fetchTableRelations(source.files) : fetchLinkedRelations(source.log.id)),
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  });
}

/** Le colonne delle tabelle da collegare e, di un log già caricato, le scelte da cui ripartire. */
export function useTableColumns(source: LinkedSource) {
  return useQuery({
    queryKey: linkedKey("linked-tables", source),
    queryFn: async () => ("files" in source ? { tables: await fetchTableColumns(source.files), choices: null } : fetchLinkedTables(source.log.id)),
    // Mentre si sceglie non deve cambiare niente sotto le mani.
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  });
}

export function useLinkTables(processId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ source, choices, onProgress }: { source: LinkedSource; choices: LinkedTablesChoices; onProgress: (share: number) => void }) =>
      "files" in source ? uploadLinkedTables(processId, source.files, choices, onProgress) : changeLinkedTables(source.log.id, choices),
    onSuccess: () => refreshLogs(client, processId),
  });
}

export function useShareEventLog(processId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (eventLogId: string) => shareEventLog(processId, eventLogId),
    onSuccess: () => refreshLogs(client, processId),
  });
}

/** Carica un event log e lo analizza da solo, se si può: lo usa la scheda Fonti. */
export function useEventLogIntake() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ processId, file, sheet, onProgress }: { processId: string; file: File; sheet?: string | null; onProgress: (share: number) => void }) => intakeEventLog(processId, file, onProgress, sheet),
    // Anche dopo un errore: il file può essere già arrivato, e fermarsi solo l'analisi.
    onSettled: (_done, _error, { processId }) => refreshLogs(client, processId),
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
    onSuccess: () => refreshLogs(client, processId),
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
