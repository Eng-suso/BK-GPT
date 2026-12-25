import { HttpError } from "@/lib/http";

import { applyEventLogMapping, exceededLimit, fetchEventLogLimits, fetchEventLogPreview, fetchEventLogs, isOnlyEventLog, isWorkbook, uploadEventLog } from "./eventLogApi";
import { draftIssues, toColumnMapping } from "./eventLogMapping";
import { detectDateFormat, detectNumberFormat, suggestColumns } from "./eventLogSuggestions";
import { isObjectLog, type ColumnMapping, type EventLog, type EventLogAnalysis } from "./eventLogTypes";

/**
 * Un event log caricato fuori dalla simulazione, per esempio dalle Fonti: si riconosce, si
 * collega al processo e si analizza da solo quando colonne e date hanno un solo
 * significato possibile. Altrimenti il file resta caricato e la preparazione si completa nel pannello.
 */

const TABLES = /\.(csv|tsv|txt)$/i;
/** Dove rileggere il file quando le prime righe non bastano a capire le date, e quante righe. */
const FURTHER = [1 / 4, 1 / 2, 3 / 4, 1];
const FURTHER_ROWS = 50;
const HEAD_BYTES = 64 * 1024;

export function canBeEventLog(name: string): boolean {
  return TABLES.test(name) || isWorkbook(name) || isOnlyEventLog(name);
}

/** Le colonne della prima riga: basta il separatore che ne trova di più. */
function headerColumns(text: string): string[] {
  const line = text.replace(/^\uFEFF/, "").split(/\r?\n/, 1)[0] ?? "";
  return [",", ";", "\t", "|"].map((separator) => line.split(separator).map((cell) => cell.trim().replace(/^"|"$/g, "")))
    .reduce((best, cells) => (cells.length > best.length ? cells : best));
}

/** Le colonne hanno un caso, un'attività e un momento? */
export function looksLikeEventLogColumns(columns: string[]): boolean {
  return draftIssues(suggestColumns(columns)).length === 0;
}

export async function looksLikeEventLog(file: File): Promise<boolean> {
  if (isOnlyEventLog(file.name)) return true;
  if (!TABLES.test(file.name)) return false;
  return looksLikeEventLogColumns(headerColumns(await file.slice(0, HEAD_BYTES).text()));
}

/** Il mapping quando non c'è niente da scegliere; null se serve il consulente. */
export function automaticMapping(columns: string[], rows: string[][]): ColumnMapping | null {
  const draft = suggestColumns(columns);
  if (draftIssues(draft).length > 0) return null;
  const valuesOf = (column: string) => rows.map((row) => row[columns.indexOf(column)] ?? "");
  const moments = [draft.timeShape === "interval" ? draft.end : draft.timestamp, draft.timeShape === "interval" ? draft.start : ""].filter(Boolean);
  const dates = detectDateFormat(moments.flatMap((column) => valuesOf(column)));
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

export async function intakeEventLog(processId: string, file: File, onProgress: (share: number) => void, sheet?: string | null): Promise<IntakeOutcome> {
  const limit = exceededLimit(file, await fetchEventLogLimits().catch(() => undefined));
  if (limit !== null) throw new EventLogTooLarge(limit);
  const log = await uploadEventLog(processId, file, onProgress, sheet);
  // Lo stesso file già analizzato tiene le scelte del consulente.
  // Di un log a oggetti l'oggetto da analizzare lo sceglie il consulente.
  if (log.status === "mapped" || log.job || isObjectLog(log)) return { log, analysis: null };
  const sample = log.preview.sample_rows.length ? log.preview : await fetchEventLogPreview(log.id);
  let mapping = automaticMapping(sample.columns, sample.sample_rows);
  if (!mapping && draftIssues(suggestColumns(sample.columns)).length === 0) {
    // «02/03/2026» si capisce da una data più avanti nel file, dove il giorno supera il 12.
    const further = await Promise.all(FURTHER.map((share) =>
      fetchEventLogPreview(log.id, undefined, Math.max(0, Math.floor(log.row_count * share) - FURTHER_ROWS), FURTHER_ROWS)))
      // Il file è già arrivato: se non si rilegge, le date le indica il consulente.
      .catch(() => []);
    mapping = automaticMapping(sample.columns, [sample, ...further].flatMap((page) => page.sample_rows));
  }
  if (!mapping) return { log, analysis: null };
  let applied: EventLogAnalysis | EventLog;
  try {
    applied = await applyEventLogMapping(log.id, { mapping, seenMappedAt: log.mapped_at });
  } catch (error) {
    if (!(error instanceof HttpError) || error.status !== 409) throw error;
    // Un collega ha analizzato lo stesso file nel frattempo: vale la sua scelta.
    const saved = (await fetchEventLogs(processId)).find((one) => one.id === log.id);
    if (!saved) throw error;
    return { log: saved, analysis: null };
  }
  return "event_log" in applied ? { log: applied.event_log, analysis: applied } : { log: applied, analysis: null };
}
