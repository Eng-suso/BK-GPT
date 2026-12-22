import { describe, expect, it } from "vitest";
import { tickLabel, timeLabel, timeTicks, valueScale, valueTicks } from "./chartScale";
import { ReplayEngine } from "../replay/replayEngine";
import { METRIC_CATALOG, viewAfterMetricChange, viewsFor } from "./metricCatalog";
import { METRICS, createWidget, defaultLayout, goalPatch, widgetGoal } from "./dashboardModel";

const read = (unit: Parameters<typeof valueScale>[0], max: number) => {
  const scale = valueScale(unit, max);
  return [scale.unit, valueTicks(scale, max).map((tick) => tickLabel(scale, tick, "it"))];
};

describe("chart scale", () => {
  it("reads durations in the unit people use for that process", () => {
    expect(read("duration", 95 * 86_400)).toEqual(["days", ["0", "50", "100"]]);
    expect(read("duration", 5 * 3600)).toEqual(["hours", ["0", "2", "4", "6"]]);
    expect(read("duration", 420)).toEqual(["minutes", ["0", "2", "4", "6", "8"]]);
    expect(read("duration", 40)[0]).toBe("seconds");
  });
  it("never shows fractions of a case", () => {
    expect(read("count", 1)).toEqual(["count", ["0", "1"]]);
    expect(read("count", 3)).toEqual(["count", ["0", "1", "2", "3"]]);
    expect(read("count", 476)).toEqual(["count", ["0", "200", "400", "600"]]);
  });
  it("picks a pace that is not a fraction of a case per hour", () => {
    expect(read("rate", 0.25)[0]).toBe("perDay");
    expect(read("rate", 0.0032)[0]).toBe("perWeek");
    expect(read("rate", 40)[0]).toBe("perHour");
  });
  it("covers the highest value and stays finite on empty data", () => {
    for (const max of [0, 0.004, 7, 99, 1234, 5e6]) {
      const ticks = valueTicks(valueScale("currency", max), max);
      expect(ticks.every(Number.isFinite)).toBe(true);
      expect(ticks[ticks.length - 1]).toBeGreaterThanOrEqual(max);
      expect(ticks.length).toBeLessThanOrEqual(6);
    }
  });
});

describe("time axis", () => {
  const start = new Date(2026, 0, 5, 8, 20).getTime();
  it.each([[600, 5], [8 * 3600, 5], [3 * 86_400, 5], [180 * 86_400, 5], [900 * 86_400, 5]])("has a few round moments inside a run of %i seconds", (duration, limit) => {
    const ticks = timeTicks(start, duration);
    expect(ticks.length).toBeGreaterThan(1);
    expect(ticks.length).toBeLessThanOrEqual(limit);
    expect(ticks.every((tick) => tick >= 0 && tick <= duration)).toBe(true);
    expect(new Set(ticks.map((tick) => timeLabel(start + tick * 1000, duration, "it"))).size).toBe(ticks.length);
  });
  it("shows clock times within a day and dates across months", () => {
    expect(timeLabel(start, 3600, "it")).toBe("08:20");
    expect(timeLabel(start, 90 * 86_400, "it")).toBe("5 gen");
  });
});

describe("metric catalog", () => {
  it("knows how to show every metric", () => {
    for (const metric of METRICS) expect(METRIC_CATALOG[metric].views.length).toBeGreaterThan(0);
  });
  it("moves to a readable view when the question changes, and keeps older ones available", () => {
    expect(viewAfterMetricChange("activityQueued", "area")).toBe("bar");
    expect(viewAfterMetricChange("cost", "kpi")).toBe("kpi");
    expect(viewAfterMetricChange("cost", "text")).toBe("text");
    expect(viewsFor("resourceBusy", "radial")).toContain("radial");
  });
  it("reads the goal of an older gauge but not its untouched default", () => {
    const gauge = createWidget("gauge");
    expect(widgetGoal(gauge)).toBeNull();
    expect(widgetGoal({ ...gauge, target: 40 })).toBe(40);
    expect(widgetGoal({ ...gauge, target: 40, goal: 7 })).toBe(7);
  });
});

it("starts from the analyses that have something to say for this process", () => {
  const run = (queued: number[], cost: number[]) => new ReplayEngine({
    schemaVersion: 1, meta: { start: "2026-01-01T00:00:00Z", durationSec: 200, totalCases: 2, sampledCases: 0, bucketSec: 100 },
    elements: { A: { name: "Review" } }, cases: [], flows: {},
    series: { t: [0, 100, 200], byResource: { Team: { busy: [0, 0, 0] } }, byElement: { A: { queued, active: [0, 1, 0], done: [0, 1, 2] } }, global: { wip: [1, 1, 0], done: [0, 1, 2], costAccrued: cost } },
  });
  const metrics = (engine?: ReplayEngine) => defaultLayout(engine).groups[0].widgets.map((widget) => widget.metric);
  expect(metrics(run([0, 0, 0], [0, 0, 0]))).toEqual(["cycle", "active", "throughput"]);
  expect(metrics(run([0, 3, 0], [0, 5, 9]))).toEqual(["cycle", "active", "throughput", "activityQueued", "cost"]);
  expect(metrics()).toHaveLength(6);
});

it("clears the goal of a gauge saved by an older layout", () => {
  const old = { ...createWidget("gauge", "old"), target: 80 };
  expect(widgetGoal(old)).toBe(80);
  expect(widgetGoal({ ...old, ...goalPatch(null) })).toBeNull();
  expect(widgetGoal({ ...old, ...goalPatch(60) })).toBe(60);
});
