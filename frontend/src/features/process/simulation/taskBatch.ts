/**
 * CORE-M7: un'attività che parte a lotti, in giorni e ora fissi ("i pagamenti
 * partono il giovedì alle 17"). Lo applica il runner DeliR
 * (ops/prosimos/runner/batch_schedule.py); nel log l'attesa del lotto si vede.
 */
import { WEEKDAYS, type Weekday } from "./simulationTypes";

export type BatchDraft = { days: Weekday[]; time: string };

export const NEW_BATCH: BatchDraft = { days: ["FRIDAY"], time: "09:00" };

export function batchValid(batch: BatchDraft | undefined): boolean {
  return batch === undefined || (batch.days.length > 0 && batch.time !== "");
}

/** I giorni scelti, sempre nell'ordine della settimana. */
export function withDay(batch: BatchDraft, day: Weekday, chosen: boolean): BatchDraft {
  return { ...batch, days: WEEKDAYS.filter((known) => (known === day ? chosen : batch.days.includes(known))) };
}

/** Bozze lette da fuori: ciò che non torna si scarta, non rompe il pannello. */
export function sanitizeBatch(raw: unknown): BatchDraft | undefined {
  const { days, time } = (raw ?? {}) as Partial<BatchDraft>;
  return Array.isArray(days) && typeof time === "string" ? { days: WEEKDAYS.filter((day) => days.includes(day)), time } : undefined;
}
