import type { Metric, WidgetKind } from "./dashboardModel";

/**
 * What DeliR knows about each metric, so the consultant only picks a question.
 * `views` are the readings that make sense for it, best one first; `better`
 * says which side of a goal is the good one (null: a goal has no meaning).
 */
export type MetricInfo = { group: "time" | "load" | "people"; categorical: boolean; better: "low" | "high" | null; views: WidgetKind[] };

const TREND: WidgetKind[] = ["area", "line", "kpi", "gauge", "table"];
const RANKING: WidgetKind[] = ["bar", "column", "donut", "pie", "kpi", "gauge", "table"];

export const METRIC_CATALOG: Record<Metric, MetricInfo> = {
  cycle: { group: "time", categorical: false, better: "low", views: TREND },
  throughput: { group: "time", categorical: false, better: "high", views: TREND },
  completed: { group: "time", categorical: false, better: "high", views: TREND },
  active: { group: "load", categorical: false, better: "low", views: TREND },
  queued: { group: "load", categorical: false, better: "low", views: TREND },
  activityQueued: { group: "load", categorical: true, better: "low", views: RANKING },
  activityActive: { group: "load", categorical: true, better: null, views: RANKING },
  activityDone: { group: "load", categorical: true, better: null, views: RANKING },
  resourceBusy: { group: "people", categorical: true, better: "low", views: RANKING },
  cost: { group: "people", categorical: false, better: "low", views: TREND },
};

export const METRIC_GROUPS = (["time", "load", "people"] as const).map((id) => ({
  id, metrics: (Object.keys(METRIC_CATALOG) as Metric[]).filter((metric) => METRIC_CATALOG[metric].group === id),
}));

/** Views offered for a metric; a view saved by an older layout stays available. */
export function viewsFor(metric: Metric, current?: WidgetKind): WidgetKind[] {
  const views = METRIC_CATALOG[metric].views;
  return current && current !== "text" && !views.includes(current) ? [...views, current] : views;
}

/** Keep the current view when it still reads well for the new metric. */
export function viewAfterMetricChange(metric: Metric, current: WidgetKind): WidgetKind {
  return current === "text" || METRIC_CATALOG[metric].views.includes(current) ? current : METRIC_CATALOG[metric].views[0];
}
