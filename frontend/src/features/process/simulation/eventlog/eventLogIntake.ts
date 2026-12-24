import { applyEventLogMapping, exceededLimit, fetchEventLogPreview, uploadEventLog } from "./eventLogApi";
import { draftIssues, toColumnMapping } from "./eventLogMapping";
import { detectDateFormat, detectNumberFormat, suggestColumns } from "./eventLogSuggestions";
import type { ColumnMapping, EventLog, EventLogAnalysis } from "./eventLogTypes";

/**
 * Un event log caricato fuori dalla simulazione, per esempio dalle Fonti: si riconosce, si
 * collega al processo e si analizza da solo quando colonne e date hanno un solo
 * significato possibile. Altrimenti il file resta caricato e la preparazione si completa nel pannello.
 */

const TABLES = /\.(csv|tsv|txt)$/i;
const HEAD_BYTES = 64 * 1024;

export function canBeEventLog(name: string): boolean {
  return TABLES.test(name) || /\.xes$/i.test(name);
}

/** Le colonne della prima riga: basta il separatore che ne trova di più. */
function headerColumns(text: string): string[] {
  const line = text.replace(/^\uFEFF/, "").split(/\r?\n/, 1)[0] ?? "";
  return [",", ";", "\t", "|"].map((separator) => line.split(separator).map((cell) => cell.trim().replace(/^"|"$/g, "")))
    .reduce((best, cells) => (cells.length > best.length ? cells : best));
}

/** Il file ha un caso, un'attività e un momento? */
export async function looksLikeEventLog(file: File): Promise<boolean> {
  if (/\.xes$/i.test(file.name)) return true;
  if (!TABLES.test(file.name)) return false;
  return draftIssues(suggestColumns(headerColumns(await file.slice(0, HEAD_BYTES).text()))).length === 0;
}

/** Il mapping quando non c'è niente da scegliere; null se serve il consulente. */
export function automaticMapping(columns: string[], rows: string[][]): ColumnMapping | null {
  const draft = suggestColumns(columns);
  if (draftIssues(draft).length > 0) return null;
  const valuesOf = (column: string) => rows.map((row) => row[columns.indexOf(column)] ?? "");
  const moments = [draft.timeShape === "interval" ? draft.end : draft.timestamp, draft.timeShape === "interval" ? draft.start : ""].filter(Boolean);
  const dates = detectDateFormat(moments.flatMap((column) => valuesOf(column).slice(0, 10)));
  if (dates.ambiguous) return null;
  const numbers = draft.cost ? detectNumberFormat(valuesOf(draft.cost)) : null;
  return toColumnMapping({ ...draft, pattern: dates.pattern, ...(numbers ?? {}) });
}

export class EventLogTooLarge extends Error {
  constructor(readonly limit: number) {
    super(`event log over ${limit} MB`);
  }
}

/** `analysis` null: il log è in analisi (`log.job`) o aspetta che si scelgano le colonne. */
export type IntakeOutcome = { log: EventLog; analysis: EventLogAnalysis | null };

export async function intakeEventLog(processId: string, file: File, onProgress: (share: number) => void): Promise<IntakeOutcome> {
  const limit = exceededLimit(file);
  if (limit !== null) throw new EventLogTooLarge(limit);
  const log = await uploadEventLog(processId, file, onProgress);
  // Lo stesso file già analizzato tiene le scelte del consulente.
  if (log.status === "mapped" || log.job) return { log, analysis: null };
  const sample = log.preview.sample_rows.length ? log.preview : await fetchEventLogPreview(log.id);
  const mapping = automaticMapping(sample.columns, sample.sample_rows);
  if (!mapping) return { log, analysis: null };
  const applied = await applyEventLogMapping(log.id, { mapping });
  return "event_log" in applied ? { log: applied.event_log, analysis: applied } : { log: applied, analysis: null };
}
