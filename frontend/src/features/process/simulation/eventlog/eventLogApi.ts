import { z } from "zod";

import { http, httpBlob, httpUpload } from "@/lib/http";

import {
  comparisonSchema,
  conformanceSchema,
  drawnProcessResponseSchema,
  eventLogAnalysisSchema,
  eventLogListSchema,
  eventLogSplitSchema,
  lifecycleDrawingSchema,
  lifecyclesSchema,
  eventLogPreviewSchema,
  eventLogSchema,
  measuredParametersSchema,
  eventLogTemplateListSchema,
  eventLogTemplateSchema,
  uploadedEventLogSchema,
  savedLinkedTablesSchema,
  tableColumnsListSchema,
  tableRelationsListSchema,
  type LinkedTablesChoices,
  type SavedLinkedTables,
  type TableColumns,
  type TableRelations,
  type ApplyMappingInput,
  type ColumnMapping,
  type Comparison,
  type ComparisonChoices,
  type Conformance,
  type Delimiter,
  type DrawingDetail,
  timingsSchema,
  type EventLogSplit,
  diagnosticsSchema,
  type DiagnosticChoices,
  type Diagnostics,
  type TimingChoices,
  type Timings,
  eventLogLimitsSchema,
  type EventLog,
  type EventLogLimits,
  type EventLogAnalysis,
  type EventLogPreview,
  type EventLogTemplate,
  type MeasuredParameters,
  type UploadedEventLog,
} from "./eventLogTypes";

const BASE = "/v1/workspace";
const MB = 1024 * 1024;

/** Sotto questa misura comprimere non fa guadagnare tempo. */
const COMPRESSED_FROM_MB = 4;

/** I file che si caricano come event log. Uno già compresso (`.gz`) si apre all'arrivo. */
const LOG_ONLY = /\.(xes|json|jsonocel|xml|xmlocel|sqlite|sqlite3)(\.gz)?$|\.(csv|tsv|txt|xlsx)\.gz$/i;
export const EVENT_LOG_FILES = ".csv,.tsv,.txt,.xlsx,.xes,.json,.jsonocel,.xml,.xmlocel,.sqlite,.sqlite3,.gz";

/** Un file che per DeliR può essere solo un event log, non un documento. */
export function isOnlyEventLog(name: string): boolean {
  return LOG_ONLY.test(name);
}

const TABLES_ONLY = /\.(csv|tsv|txt|xlsx)$/i;
const WORKBOOK = /\.xlsx(\.gz)?$/i;
const PACKED = /\.gz$/i;
const MAX_TABLES = 20;

/** Un Excel: ogni suo foglio è una tabella. */
export function isWorkbook(name: string): boolean {
  return WORKBOOK.test(name);
}

/** Perché questi file non si possono collegare, o null se si può. */
export function tablesProblem(files: Pick<File, "name" | "size">[], limits: EventLogLimits | undefined): "notTables" | "tooMany" | "tooLarge" | null {
  if (!files.every((file) => TABLES_ONLY.test(file.name))) return "notTables";
  if (files.length > MAX_TABLES) return "tooMany";
  return files.reduce((total, file) => total + file.size, 0) > (limits?.linked ?? Infinity) ? "tooLarge" : null;
}

/** L'inizio del file basta a riconoscere le colonne; si taglia a fine riga. */
const HEAD_BYTES = 64 * 1024;
const NAME_LENGTH = 255;

/** Il nome come lo conserva il server, che toglie i caratteri che non si vedono; un file già compresso arriva aperto. */
function sentName(file: File): string {
  const plain = file.name.replace(PACKED, "").replace(/[\p{C}\p{Z}]/gu, (one) => (one === " " ? one : ""));
  return Array.from(plain).slice(0, NAME_LENGTH).join("");
}

async function headOf(file: File): Promise<Blob> {
  if (PACKED.test(file.name)) return new Blob([await new Response(file.stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer()]);
  // Un Excel è un archivio: a metà non si apre.
  if (file.size <= HEAD_BYTES || isWorkbook(file.name)) return file;
  const bytes = new Uint8Array(await file.slice(0, HEAD_BYTES).arrayBuffer());
  const wide = bytes[0] === 0xff || bytes[0] === 0xfe;
  const end = bytes.lastIndexOf(10);
  // In UTF-16 la fine riga occupa due byte: si tiene un numero pari di byte.
  return new Blob([bytes.slice(0, wide || end < 0 ? HEAD_BYTES : end + 1)]);
}

export async function fetchTableColumns(files: File[]): Promise<TableColumns[]> {
  const body = new FormData();
  for (const file of files) body.append("files", await headOf(file), sentName(file));
  return tableColumnsListSchema.parse(await httpUpload<unknown>(`${BASE}/event-log-tables/columns`, body));
}

export async function fetchLinkedTables(eventLogId: string): Promise<SavedLinkedTables> {
  return savedLinkedTablesSchema.parse(await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/tables`));
}

/** I file interi: per dire se un codice si trova servono tutte le righe. */
async function tablesBody(files: File[]): Promise<FormData> {
  const body = new FormData();
  const packed = files.some((file) => file.size > COMPRESSED_FROM_MB * MB || PACKED.test(file.name)) && typeof CompressionStream !== "undefined";
  if (packed) body.append("compression", "gzip");
  let sent = 0;
  for (const file of files) {
    const part = packed ? await gzipped(file) : file;
    sent += part.size;
    body.append("files", part, sentName(file));
  }
  if (sent > SENT_MB * MB) throw new UploadTooHeavy();
  return body;
}

export async function fetchTableRelations(files: File[]): Promise<TableRelations[]> {
  return tableRelationsListSchema.parse(await httpUpload<unknown>(`${BASE}/event-log-tables/relations`, await tablesBody(files)));
}

export async function fetchLinkedRelations(eventLogId: string): Promise<TableRelations[]> {
  return tableRelationsListSchema.parse(await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/tables/relations`));
}

export async function uploadLinkedTables(processId: string, files: File[], choices: LinkedTablesChoices, onProgress?: (share: number) => void): Promise<UploadedEventLog> {
  // Un foglio escluso può lasciare fuori il suo file.
  const body = await tablesBody(files.filter((file) => choices.tables.some((table) => table.file === sentName(file))));
  body.append("choices", JSON.stringify(choices));
  return uploadedEventLogSchema.parse(await httpUpload<unknown>(`${BASE}/processes/${encodeURIComponent(processId)}/event-log-tables`, body, onProgress));
}

/** Gli stessi file con altri collegamenti: nasce un log nuovo, quello di prima resta. */
export async function changeLinkedTables(eventLogId: string, choices: LinkedTablesChoices): Promise<UploadedEventLog> {
  return uploadedEventLogSchema.parse(await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/tables`, { method: "POST", body: choices }));
}

/** Un log di un altro processo del progetto, usato anche in questo. */
export async function shareEventLog(processId: string, eventLogId: string): Promise<EventLog> {
  return eventLogSchema.parse(await http<unknown>(`${BASE}/processes/${encodeURIComponent(processId)}/event-logs/shared`, { method: "POST", body: { event_log_id: eventLogId } }));
}

async function gzipped(file: File): Promise<Blob> {
  if (PACKED.test(file.name)) return file;
  return new Response(file.stream().pipeThrough(new CompressionStream("gzip"))).blob();
}

/** Un log grande parte compresso: pesa un decimo e passa dai proxy che fermano gli invii oltre 100 MB. */
export async function eventLogUploadForm(file: File): Promise<FormData> {
  const body = new FormData();
  if (PACKED.test(file.name) || (file.size > COMPRESSED_FROM_MB * MB && typeof CompressionStream !== "undefined")) {
    body.append("compression", "gzip");
    body.append("file", await gzipped(file), file.name.replace(PACKED, ""));
  } else {
    body.append("file", file);
  }
  return body;
}

export async function fetchEventLogLimits(): Promise<EventLogLimits> {
  return eventLogLimitsSchema.parse(await http<unknown>(`${BASE}/event-log-limits`));
}

/** Il limite superato dal file, in MB, o null se si può caricare: un file troppo grande si ferma prima di spedirlo. Senza i limiti decide il server. */
export function exceededLimit(file: Pick<File, "name" | "size">, limits: EventLogLimits | undefined): number | null {
  if (!limits) return null;
  const name = file.name.replace(PACKED, "");
  const limit = /\.xes$/i.test(name) ? limits.xes : isWorkbook(name) ? limits.xlsx : isOnlyEventLog(name) ? limits.ocel : limits.table;
  return file.size > limit ? Math.floor(limit / MB) : null;
}

/** Quanto passa in un invio solo: la rete ferma le richieste oltre 100 MB. */
const SENT_MB = 95;

export class UploadTooHeavy extends Error {
  constructor() {
    super(`over ${SENT_MB} MB once compressed`);
  }
}

export async function uploadEventLog(processId: string, file: File, onProgress?: (share: number) => void, sheet?: string | null): Promise<UploadedEventLog> {
  const body = await eventLogUploadForm(file);
  if ((body.get("file") as Blob).size > SENT_MB * MB) throw new UploadTooHeavy();
  if (sheet) body.append("sheet", sheet);
  const raw = await httpUpload<unknown>(`${BASE}/processes/${encodeURIComponent(processId)}/event-logs`, body, onProgress);
  return uploadedEventLogSchema.parse(raw);
}

export async function fetchEventLogs(processId: string): Promise<EventLog[]> {
  const raw = await http<unknown>(`${BASE}/processes/${encodeURIComponent(processId)}/event-logs`);
  return eventLogListSchema.parse(raw);
}

/** I log di tutti i processi del progetto, per la scheda Fonti. */
export async function fetchProjectEventLogs(projectId: string): Promise<EventLog[]> {
  const raw = await http<unknown>(`${BASE}/projects/${encodeURIComponent(projectId)}/event-logs`);
  return eventLogListSchema.parse(raw);
}

export async function fetchMeasuredParameters(processId: string): Promise<MeasuredParameters> {
  const raw = await http<unknown>(`${BASE}/processes/${encodeURIComponent(processId)}/measured-parameters`);
  return measuredParametersSchema.parse(raw);
}

export async function fetchEventLogPreview(eventLogId: string, delimiter?: Delimiter, offset = 0, limit = 20): Promise<EventLogPreview> {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  if (delimiter) query.set("delimiter", delimiter);
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/preview?${query}`);
  return eventLogPreviewSchema.parse(raw);
}

export const OCEL_DOWNLOADS = ["json", "xml", "sqlite"] as const;
export type OcelDownload = (typeof OCEL_DOWNLOADS)[number];

export async function downloadOcel(log: Pick<EventLog, "id" | "name">, format: OcelDownload): Promise<void> {
  const url = URL.createObjectURL(await httpBlob(`${BASE}/event-logs/${encodeURIComponent(log.id)}/ocel?format=${format}`));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${log.name.replace(/\.[^.]+$/, "")}.${format}`;
  link.click();
  URL.revokeObjectURL(url);
}

/** L'analisi pronta, oppure - per un file grande - il log con la sua analisi avviata (`job`). */
export async function applyEventLogMapping(eventLogId: string, input: ApplyMappingInput): Promise<EventLogAnalysis | EventLog> {
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/mapping`, {
    method: "POST",
    body: {
      mapping: input.mapping,
      template_id: input.templateId,
      delimiter: input.delimiter,
      activity_matches: input.activityMatches,
      resource_matches: input.resourceMatches,
      seen_mapped_at: input.seenMappedAt,
    },
  });
  return z.union([eventLogAnalysisSchema, eventLogSchema]).parse(raw);
}

export async function fetchEventLogAnalysis(eventLogId: string): Promise<EventLogAnalysis> {
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/analysis`);
  return eventLogAnalysisSchema.parse(raw);
}

export async function fetchEventLogConformance(eventLogId: string): Promise<Conformance> {
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/conformance`);
  return conformanceSchema.parse(raw);
}

export async function fetchEventLogComparison(eventLogId: string, choices: ComparisonChoices): Promise<Comparison> {
  const query = new URLSearchParams();
  for (const step of choices.closedBy) query.append("closed_by", step);
  for (const column of choices.groupBy) query.append("group_by", column);
  const wanted = { first: choices.first, then: choices.then, step: choices.step };
  for (const [name, value] of Object.entries(wanted)) if (value) query.set(name, value);
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/comparison?${query}`);
  return comparisonSchema.parse(raw);
}

export async function fetchEventLogDiagnostics(eventLogId: string, choices: DiagnosticChoices): Promise<Diagnostics> {
  const query = new URLSearchParams();
  for (const step of choices.closedBy) query.append("closed_by", step);
  if (choices.sharedBy) query.set("shared_by", choices.sharedBy);
  for (const column of choices.groupBy) query.append("group_by", column);
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/diagnostics?${query}`);
  return diagnosticsSchema.parse(raw);
}

export async function fetchEventLogTimings(eventLogId: string, choices: TimingChoices): Promise<Timings> {
  const query = new URLSearchParams();
  for (const { first, then } of choices.pairs) {
    query.append("first", first);
    query.append("then", then);
  }
  if (choices.population) query.set("population", choices.population);
  for (const step of choices.closedBy) query.append("closed_by", step);
  for (const step of choices.cancelledBy) query.append("cancelled_by", step);
  for (const column of choices.groupBy) query.append("group_by", column);
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/timings?${query}`);
  return timingsSchema.parse(raw);
}

export async function fetchEventLogSplit(eventLogId: string, columns: string[], detail: DrawingDetail): Promise<EventLogSplit> {
  const query = new URLSearchParams({ detail });
  const [column, ...also] = columns;
  if (column !== undefined) query.set("column", column);
  for (const name of also) query.append("also", name);
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/groups?${query}`);
  return eventLogSplitSchema.parse(raw);
}

export async function fetchLifecycles(eventLogId: string) {
  return lifecyclesSchema.parse(await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/lifecycles`));
}

export async function fetchLifecycleDrawing(eventLogId: string, objectType: string, detail: DrawingDetail) {
  const query = new URLSearchParams({ object_type: objectType, detail });
  return lifecycleDrawingSchema.parse(await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/lifecycles/drawing?${query}`));
}

export async function createProcessFromLog(
  eventLogId: string,
  input: { name: string; detail: DrawingDetail } & ({ column: string | null; also?: string[]; value: string | null } | { object_type: string }),
) {
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/processes`, {
    method: "POST",
    body: input,
  });
  return drawnProcessResponseSchema.parse(raw);
}

export async function deleteEventLog(eventLogId: string): Promise<void> {
  await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}`, { method: "DELETE" });
}

export async function fetchEventLogTemplates(): Promise<EventLogTemplate[]> {
  const raw = await http<unknown>(`${BASE}/event-log-templates`);
  return eventLogTemplateListSchema.parse(raw);
}

export async function saveEventLogTemplate(input: {
  name: string;
  mapping: ColumnMapping;
  columns: string[];
  templateKey?: string;
}): Promise<EventLogTemplate> {
  const raw = await http<unknown>(`${BASE}/event-log-templates`, {
    method: "POST",
    body: { name: input.name, mapping: input.mapping, columns: input.columns, template_key: input.templateKey },
  });
  return eventLogTemplateSchema.parse(raw);
}
