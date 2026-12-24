import { z } from "zod";
import { evaluateExpression } from "./dashboardExpressions";

import type { SimulationSummary } from "../simulationTypes";
import type { ReplayEngine, ReplayFrame } from "../replay/replayEngine";

export const KINDS = ["line", "area", "bar", "column", "pie", "donut", "gauge", "radial", "kpi", "table", "text"] as const;
export const METRICS = ["active", "queued", "completed", "throughput", "cost", "cycle", "activityActive", "activityQueued", "activityDone", "resourceBusy"] as const;
export type WidgetKind = typeof KINDS[number];
export type Metric = typeof METRICS[number];
export type Unit = "count" | "rate" | "currency" | "duration" | "percent";

export const canvasRectSchema = z.object({
  x: z.number().finite().min(-10000).max(10000), y: z.number().finite().min(-10000).max(10000),
  width: z.number().finite().min(280).max(2400), height: z.number().finite().min(240).max(1600),
});
export type CanvasRect = z.infer<typeof canvasRectSchema>;

export const widgetSchema = z.object({
  id: z.string().min(1).max(80),
  title: z.string().max(120),
  kind: z.enum(KINDS),
  metric: z.enum(METRICS),
  width: z.enum(["half", "full"]),
  text: z.string().max(4000),
  metricExpression: z.string().max(512).default(""),
  target: z.number().positive().finite(),
  goal: z.number().positive().finite().nullable().default(null),
  followFilter: z.boolean(),
  activityId: z.string().max(200).default(""),
  showLabels: z.boolean(),
  color: z.enum(["blue", "amber", "teal", "violet"]),
  canvas: canvasRectSchema.optional(),
});
export type DashboardWidget = z.infer<typeof widgetSchema>;
export const layoutSchema = z.object({
  version: z.literal(1),
  process: z.object({
    canvas: canvasRectSchema.optional(),
    groupId: z.string().max(80), beforeId: z.string().max(80).nullable(),
    width: z.enum(["half", "full"]), height: z.number().int().min(340).max(720),
  }).default({ groupId: "", beforeId: "__first__", width: "half", height: 440 }),
  groups: z.array(z.object({
    id: z.string().min(1).max(80),
    title: z.string().max(120),
    widgets: z.array(widgetSchema).max(24),
  })).min(1).max(12),
}).superRefine((layout, ctx) => {
  const ids = layout.groups.flatMap((group) => [group.id, ...group.widgets.map((widget) => widget.id)]);
  if (new Set(ids).size !== ids.length) ctx.addIssue({ code: "custom", message: "Duplicate identifiers" });
});
export type DashboardLayout = z.infer<typeof layoutSchema>;

export function createWidget(kind: WidgetKind, id: string = crypto.randomUUID()): DashboardWidget {
  return { id, title: "", kind, metric: ["bar", "column", "pie", "donut", "radial"].includes(kind) ? "activityQueued" : "completed",
    width: "half", activityId: "", metricExpression: "", text: "**${metric}**", target: 100, goal: null, followFilter: true, showLabels: true, color: "blue" };
}

/** Metrics whose silence over a whole run is an answer, not a flat line. */
export function isNothingToShow(metric: Metric): boolean {
  return metric === "cost" || metric === "queued" || metric === "activityQueued" || metric === "resourceBusy";
}

/** Whether a metric ever moves from zero during the run. */
export function hasSignal(engine: ReplayEngine, metric: Metric): boolean {
  const { byElement, byResource, global } = engine.payload.series;
  const some = (values?: (number | null)[]) => values?.some((value) => typeof value === "number" && value > 0) ?? false;
  if (metric === "resourceBusy") return Object.values(byResource).some((item) => some(item.busy));
  if (metric === "activityQueued") return Object.values(byElement).some((item) => some(item.queued));
  return metric === "cost" ? some(global.costAccrued) : metric === "queued" ? some(global.queued) : true;
}

/** Given a run, the first canvas leaves out the analyses that would be empty. */
export function defaultLayout(engine?: ReplayEngine): DashboardLayout {
  const spec: [id: number, WidgetKind, Metric][] = [
    [5, "area", "cycle"], [0, "area", "active"], [1, "area", "throughput"],
    [2, "bar", "activityQueued"], [3, "bar", "resourceBusy"], [4, "area", "cost"],
  ];
  const shown = spec.filter(([, , metric]) => !engine || !isNothingToShow(metric) || hasSignal(engine, metric));
  const palette: Partial<Record<Metric, DashboardWidget["color"]>> = {
    cycle: "violet", cost: "teal", throughput: "teal", activityQueued: "amber", resourceBusy: "violet",
  };
  return { version: 1, process: { groupId: "operations", beforeId: "default-5", width: "half", height: 440 }, groups: [{ id: "operations", title: "", widgets: shown.map(([id, kind, metric]) => ({
    ...createWidget(kind, `default-${id}`), metric, color: palette[metric] ?? "blue",
  })) }] };
}

/** Reorder within a section or move across sections without dropping widgets. */
export function moveWidget(layout: DashboardLayout, id: string, groupId: string, beforeId?: string): DashboardLayout {
  const widget = layout.groups.flatMap((group) => group.widgets).find((item) => item.id === id);
  if (!widget || !layout.groups.some((group) => group.id === groupId) || beforeId === id) return layout;
  const groups = layout.groups.map((group) => ({ ...group, widgets: group.widgets.filter((item) => item.id !== id) }));
  const group = groups.find((item) => item.id === groupId)!;
  const index = beforeId ? group.widgets.findIndex((item) => item.id === beforeId) : -1;
  group.widgets.splice(index < 0 ? group.widgets.length : index, 0, widget);
  if (group.widgets.length > 24) return layout;
  return { ...layout, groups };
}

const SERIES: Partial<Record<Metric, string>> = {
  active: "wip", queued: "queued", completed: "done", throughput: "throughputPerHour", cost: "costAccrued", cycle: "avgCycleSec",
};
export const UNITS: Record<Metric, Unit> = {
  active: "count", queued: "count", completed: "count", throughput: "rate", cost: "currency", cycle: "duration",
  activityActive: "count", activityQueued: "count", activityDone: "count", resourceBusy: "percent",
};
export type DashboardPoint = { label: string; value: number; t?: number };

/** The goal in the metric's own unit. Older gauges keep theirs in `target`,
 * where 100 is only the untouched default and means no goal was chosen. */
export function widgetGoal(widget: DashboardWidget): number | null {
  return widget.goal ?? (widget.kind === "gauge" && widget.target !== 100 ? widget.target : null);
}

/** Set or clear the goal; an older gauge must not fall back to the goal it had. */
export function goalPatch(goal: number | null): Partial<DashboardWidget> {
  return { goal, target: 100 };
}

/** Cases close one at a time: a trailing mean shows the pace, not the single closures. */
function trailingMean(values: (number | null)[]): (number | null)[] {
  const span = Math.max(1, Math.round(values.length / 12));
  return values.map((value, index) => {
    const recent = values.slice(Math.max(0, index - span + 1), index + 1).filter((item): item is number => typeof item === "number" && Number.isFinite(item));
    return typeof value === "number" && recent.length ? recent.reduce((sum, item) => sum + item, 0) / recent.length : value;
  });
}

export function widgetData(engine: ReplayEngine, frame: ReplayFrame, metric: Metric, activityId = "all", summary?: SimulationSummary | null) {
  const field = SERIES[metric];
  const unit = UNITS[metric];
  const numeric = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
  if (field) {
    const recorded = engine.payload.series.global[field];
    const series = metric === "throughput" && recorded ? trailingMean(recorded) : recorded;
    const finalValues: Partial<Record<Metric, number>> = summary ? { completed: summary.casesCompleted, cycle: summary.cycle.avg, cost: summary.cost.total, throughput: summary.throughputPerHour } : {};
    const value = metric in finalValues ? finalValues[metric] : series?.[frame.bucket];
    const observed = metric !== "cycle" || (summary?.casesCompleted ?? frame.global.completedCases) > 0;
    const points: DashboardPoint[] = engine.payload.series.t.slice(0, frame.bucket + 1).flatMap((t, index) => {
      const v = series?.[index];
      const done = engine.payload.series.global.done?.[index] ?? 0;
      return numeric(v) && (metric !== "cycle" || done > 0) ? [{ label: String(t), t, value: v }] : [];
    });
    const peak = Math.max(0, ...(series ?? []).filter(numeric));
    return { unit, categorical: false, filtered: false, value: numeric(value) && observed ? value : null, points, peak };
  }
  const resource = metric === "resourceBusy";
  const all: (DashboardPoint & { id?: string })[] = resource
    ? summary ? summary.byResource.flatMap(item => typeof item.utilizationPct === "number" && Number.isFinite(item.utilizationPct) ? [{ label: String(item.name ?? item.pool ?? item.id ?? "—"), value: item.utilizationPct }] : []) : Object.entries(frame.resources).map(([label, state]) => ({ id: label, label, value: state.busy * 100 }))
    : Object.entries(frame.elements).filter(([id]) => activityId === "all" || id === activityId).map(([id, state]) => ({
      id, label: engine.payload.elements[id]?.name ?? id,
      value: metric === "activityQueued" ? state.queued : metric === "activityDone" ? state.done : state.active,
    }));
  // Ranked by their peak over the whole run: the order never jumps while it plays.
  const peakOf = (id: string) => (resource ? 100 : 1) * Math.max(0, ...((resource ? engine.payload.series.byResource[id]?.busy : metric === "activityQueued" ? engine.payload.series.byElement[id]?.queued : metric === "activityDone" ? engine.payload.series.byElement[id]?.done : engine.payload.series.byElement[id]?.active) ?? []).filter(numeric));
  const weight = (point: DashboardPoint & { id?: string }) => point.id === undefined ? point.value : peakOf(point.id);
  const points: DashboardPoint[] = all.filter((point) => numeric(point.value)).sort((a, b) => weight(b) - weight(a)).map(({ label, value }) => ({ label, value }));
  const peak = Math.max(0, ...all.filter((point) => numeric(point.value)).map(weight));
  const total = points.reduce((sum, point) => sum + point.value, 0);
  return { unit, categorical: true, filtered: !resource && activityId !== "all", value: points.length ? (resource ? total / points.length : total) : null, points, peak };
}

/** Numeric formulas keep the source metric's unit and use only observed data. */
export function resolveWidgetData(engine: ReplayEngine, frame: ReplayFrame, widget: DashboardWidget, activityId: string, lang: "it" | "en", summary?: SimulationSummary | null) {
  const data = widgetData(engine, frame, widget.metric, widget.activityId || (widget.followFilter ? activityId : "all"), summary);
  if (!widget.metricExpression.trim()) return { ...data, expressionValid: true };
  const calculate = (metric: number, bucket: number) => {
    const total = (engine.payload.series.global.wip?.[bucket] ?? 0) + (engine.payload.series.global.done?.[bucket] ?? 0);
    const result = evaluateExpression(widget.metricExpression, { metric, total, currentTime: engine.startMs + engine.payload.series.t[bucket] * 1000 }, lang);
    if (typeof result !== "number" || !Number.isFinite(result) || result < 0) throw new Error("numeric metric");
    return result;
  };
  try {
    const value = calculate(data.value ?? 0, frame.bucket);
    const points = data.points.flatMap((point) => {
      // A zero denominator at an earlier time is a missing observation.
      try { return [{ ...point, value: calculate(point.value, point.t === undefined ? frame.bucket : engine.payload.series.t.indexOf(point.t)) }]; }
      catch { return []; }
    });
    return { ...data, value: data.value === null ? null : value, points, peak: Math.max(0, ...points.map((point) => point.value)), expressionValid: true };
  } catch { return { ...data, value: null, points: [], expressionValid: false }; }
}
