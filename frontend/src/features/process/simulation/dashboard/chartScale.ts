import type { Unit } from "./dashboardModel";

type Lang = "it" | "en";
const HOUR = 3600, DAY = 86_400;

/** One readable unit for a whole chart: a call centre reads minutes, a purchase days. */
export type ValueScale = { factor: number; unit: "count" | "currency" | "percent" | "seconds" | "minutes" | "hours" | "days" | "perHour" | "perDay" | "perWeek" };

export function valueScale(unit: Unit, max: number): ValueScale {
  if (unit === "duration") {
    if (max >= 2 * DAY) return { factor: 1 / DAY, unit: "days" };
    if (max >= 2 * HOUR) return { factor: 1 / HOUR, unit: "hours" };
    return max >= 120 ? { factor: 1 / 60, unit: "minutes" } : { factor: 1, unit: "seconds" };
  }
  if (unit === "rate") {
    if (max >= 1 || max <= 0) return { factor: 1, unit: "perHour" };
    return max * 24 >= 1 ? { factor: 24, unit: "perDay" } : { factor: 168, unit: "perWeek" };
  }
  return { factor: 1, unit };
}

/** 1, 2 or 5 times a power of ten: the steps people read without effort. */
function niceStep(raw: number): number {
  const power = 10 ** Math.floor(Math.log10(raw));
  const lead = raw / power;
  return (lead <= 1 ? 1 : lead <= 2 ? 2 : lead <= 5 ? 5 : 10) * power;
}

/** Ticks in the metric's own unit, from zero to just above the highest value. */
export function valueTicks(scale: ValueScale, max: number): number[] {
  if (scale.unit === "percent" && max <= 100) return [0, 25, 50, 75, 100];
  const top = Math.max(0, max) * scale.factor;
  if (!(top > 0)) return [0, 1 / scale.factor];
  const whole = scale.unit === "count";
  const step = Math.max(niceStep(top / 4), whole ? 1 : 0);
  const count = Math.max(1, Math.ceil(top / step - 1e-9));
  return Array.from({ length: count + 1 }, (_, index) => Number((index * step).toPrecision(12)) / scale.factor);
}

export function tickLabel(scale: ValueScale, value: number, lang: Lang): string {
  const shown = value * scale.factor;
  const text = new Intl.NumberFormat(lang === "it" ? "it-IT" : "en-US", { notation: Math.abs(shown) >= 10_000 ? "compact" : "standard", maximumFractionDigits: 2 }).format(shown);
  return scale.unit === "percent" ? `${text}%` : text;
}

const CLOCK_STEPS = [60, 120, 300, 600, 900, 1800, HOUR, 2 * HOUR, 3 * HOUR, 6 * HOUR, 12 * HOUR];
const DAY_STEPS = [1, 2, 5, 7, 14, 30, 60, 90, 180, 365, 730];

/** Round moments over the whole run, so the axis holds still while it plays. */
export function timeTicks(startMs: number, durationSec: number): number[] {
  const wanted = 4;
  if (!(durationSec > 0)) return [0];
  const start = new Date(startMs);
  const midnight = new Date(start.getFullYear(), start.getMonth(), start.getDate());
  const ticks: number[] = [];
  const clock = CLOCK_STEPS.find((step) => durationSec / step <= wanted);
  if (clock) {
    const first = Math.ceil((startMs - midnight.getTime()) / 1000 / clock) * clock;
    for (let second = first; ; second += clock) {
      const at = (midnight.getTime() - startMs) / 1000 + second;
      if (at > durationSec) break;
      ticks.push(at);
    }
  } else {
    const days = DAY_STEPS.find((step) => durationSec / DAY / step <= wanted) ?? Math.ceil(durationSec / DAY / wanted);
    // Calendar arithmetic keeps ticks at midnight across daylight saving changes.
    for (let index = 0; ; index++) {
      const at = (new Date(start.getFullYear(), start.getMonth(), start.getDate() + index * days).getTime() - startMs) / 1000;
      if (at > durationSec) break;
      if (at >= 0) ticks.push(at);
    }
  }
  return ticks.length ? ticks : [0];
}

/** "14:30" inside a day, "20 gen" across weeks, "gen 27" across years. */
export function timeLabel(ms: number, durationSec: number, lang: Lang, detail = false): string {
  const day: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" };
  const clock: Intl.DateTimeFormatOptions = { hour: "2-digit", minute: "2-digit" };
  const options = durationSec <= DAY ? clock
    : detail ? { ...day, ...(durationSec > 365 * DAY ? { year: "numeric" as const } : clock) }
      : durationSec <= 2 * DAY ? { ...day, ...clock }
        : durationSec > 365 * DAY ? { month: "short" as const, year: "2-digit" as const } : day;
  return new Intl.DateTimeFormat(lang === "it" ? "it-IT" : "en-GB", options).format(new Date(ms));
}

