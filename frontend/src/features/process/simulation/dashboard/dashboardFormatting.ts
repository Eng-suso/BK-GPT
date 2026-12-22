import { formatCurrency, formatDuration } from "../simulationResults";
import type { Unit } from "./dashboardModel";
import { valueScale } from "./chartScale";

export const WIDGET_COLORS = { blue: "var(--sim-chart-wip)", amber: "var(--sim-chart-queue)", teal: "var(--sim-chart-cost)", violet: "var(--sim-chart-cycle)" };

const RATE = { it: { perHour: "all’ora", perDay: "al giorno", perWeek: "a settimana" }, en: { perHour: "per hour", perDay: "per day", perWeek: "per week" } };

export function formatMetric(value: number | null, unit: Unit, lang: "it" | "en", peak: number = value ?? 0): string {
  if (value === null || !Number.isFinite(value)) return "—";
  if (unit === "duration") return formatDuration(value, lang);
  if (unit === "currency") return formatCurrency(value, lang);
  const scale = valueScale(unit, peak);
  const number = new Intl.NumberFormat(lang === "it" ? "it-IT" : "en-US", unit === "rate" ? { maximumSignificantDigits: 2 } : { maximumFractionDigits: 1 }).format(value * scale.factor);
  if (unit === "rate") return `${number} ${RATE[lang][scale.unit as keyof typeof RATE.it]}`;
  return unit === "percent" ? `${number}%` : number;
}
