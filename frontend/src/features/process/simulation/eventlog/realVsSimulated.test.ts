import { describe, expect, it } from "vitest";

import type { SimulationSummary } from "../simulationTypes";
import type { EventLogSummary } from "./eventLogTypes";
import { compareRealToSimulated, fidelityOf, measuredTimes, realProcessingByElement, relativeGap, withComparableKpis, worstFidelity } from "./realVsSimulated";

const activity = (el: string | null, name: string, wait: number, processing: number, count = 10) => ({
  el,
  name,
  count,
  wait: { avg: wait, p95: wait },
  processing: { avg: processing, p95: processing },
});

function real(overrides: Partial<EventLogSummary> = {}): EventLogSummary {
  return {
    casesCompleted: 100,
    cycle: { avg: 3600, p50: 3000, p90: 6000 },
    waiting: { avg: 1200 },
    processing: { avg: 2400 },
    throughputPerHour: 2,
    cost: null,
    timing: "start_and_end",
    firstEnableObserved: true,
    enablementObserved: true,
    byActivity: [activity("Task_A", "Approva", 600, 1200), activity("Task_B", "Paga", 600, 1200), activity(null, "Archivia", 0, 60), activity("Task_D", "Sollecita", 0, 60)],
    ...overrides,
  } as EventLogSummary;
}

function simulated(overrides: Partial<SimulationSummary> = {}): SimulationSummary {
  return {
    casesCompleted: 500,
    cycle: { avg: 3960, p50: 3300, p90: 8400, p95: 9000 },
    waiting: { avg: 1500 },
    processing: { avg: 2460 },
    cost: { total: 5000, perCase: 10 },
    throughputPerHour: 2.1,
    byActivity: [activity("Task_A", "Approva", 700, 1260), activity("Task_B", "Paga", 800, 2400), activity("Task_C", "Notifica", 0, 30)],
    ...overrides,
  } as unknown as SimulationSummary;
}

describe("fidelity", () => {
  it("reads the relative gap against the real log", () => {
    expect(relativeGap(100, 110)).toBeCloseTo(0.1);
    expect(relativeGap(0, 0)).toBe(0);
    expect(relativeGap(0, 5)).toBeNull();
    expect(relativeGap(null, 5)).toBeNull();
  });

  it("buckets gaps at 10% and 25%", () => {
    expect(fidelityOf(0.1)).toBe("close");
    expect(fidelityOf(-0.2)).toBe("calibrate");
    expect(fidelityOf(0.4)).toBe("far");
    expect(fidelityOf(null)).toBeNull();
    expect(fidelityOf(relativeGap(2, 2.2))).toBe("close");
    expect(worstFidelity(["close", null, "calibrate"])).toBe("calibrate");
  });
});

describe("compareRealToSimulated", () => {
  it("compares process KPIs and judges on the worst of cycle avg and P90", () => {
    const result = compareRealToSimulated(real(), simulated());
    const cycle = result.process.find((row) => row.key === "cycleAvg");
    expect(cycle?.gap).toBeCloseTo(0.1);
    expect(cycle?.fidelity).toBe("close");
    expect(result.process.find((row) => row.key === "cycleP90")?.fidelity).toBe("far");
    expect(result.fidelity).toBe("far");
  });

  it("keeps cost as not comparable when the log has no cost column", () => {
    const cost = compareRealToSimulated(real(), simulated()).process.find((row) => row.key === "costPerCase");
    expect(cost).toMatchObject({ real: null, simulated: 10, gap: null, notComparable: "noCost" });
  });

  it("does not compare waiting and processing when the log has only completions", () => {
    const result = compareRealToSimulated(real({ timing: "complete_only" }), simulated());
    expect(result.process.find((row) => row.key === "waitingAvg")?.notComparable).toBe("noStart");
    expect(result.process.find((row) => row.key === "processingAvg")?.notComparable).toBe("noStart");
    expect(result.activities.every((row) => row.processingGap === null && row.realWait === null && row.realProcessing === null)).toBe(true);
  });

  it("trusts waiting and processing only when they were measured on events with a start", () => {
    expect(measuredTimes(real())).toEqual({ waiting: { avg: 1200 }, processing: { avg: 2400 } });
    expect(measuredTimes(real({ timing: "mixed", timedCases: 5 }))).not.toBeNull();
    expect(measuredTimes(real({ timing: "mixed", timedCases: 0, waiting: null, processing: null }))).toBeNull();
    // Analisi salvate prima della regola: valori presenti, ma la lavorazione contiene l'attesa.
    expect(measuredTimes(real({ timing: "mixed" }))).toBeNull();
    expect(realProcessingByElement(real({ timing: "mixed" })).size).toBe(0);
    expect(measuredTimes(real({ timing: "complete_only" }))).toBeNull();
  });

  it("weighs activity times only on the executions that have a start", () => {
    const untimed = { el: "Task_A", name: "Approva a mano", count: 30, timedCount: 0, wait: null, processing: null };
    const log = real({
      timing: "mixed",
      timedCases: 0,
      waiting: null,
      processing: null,
      byActivity: [{ ...activity("Task_A", "Approva", 600, 1200, 10), timedCount: 4 }, untimed, { ...untimed, el: "Task_B", name: "Paga" }],
    });
    const result = compareRealToSimulated(log, simulated());
    expect(result.process.find((row) => row.key === "waitingAvg")?.notComparable).toBe("noStart");
    expect(result.process.find((row) => row.key === "processingAvg")?.notComparable).toBe("noStart");
    expect(result.activities.find((row) => row.el === "Task_A")).toMatchObject({ realCount: 40, realWait: 600, realProcessing: 1200 });
    expect(result.activities.find((row) => row.el === "Task_B")).toMatchObject({ realProcessing: null, realWait: null, simulatedWait: null, processingGap: null });
    expect(realProcessingByElement(log)).toEqual(new Map([["Task_A", { seconds: 1200, count: 4 }]]));
  });

  it("does not judge raw cycle and waiting gaps when initial enablement is unobserved", () => {
    const result = compareRealToSimulated(real({ firstEnableObserved: false, enablementObserved: false }), simulated());
    for (const key of ["cycleAvg", "cycleP50", "cycleP90", "waitingAvg"]) {
      expect(result.process.find((row) => row.key === key)?.notComparable).toBe("noFirstEnable");
    }
    expect(result.fidelity).toBeNull();
  });

  it("uses the validator's matching definitions for one run instead of raw enable-to-end times", () => {
    const raw = compareRealToSimulated(real({ firstEnableObserved: false, enablementObserved: false }), simulated());
    const matched = withComparableKpis(raw, {
      cycle: { real: 2160, mean: 2100 }, p50: { real: 2400, mean: 2400 },
      p90: { real: 2940, mean: 2880 }, between: { real: 360, mean: 330 },
      processing: { real: 1860, mean: 1830 }, throughput: { real: 173, mean: 174 },
    }, ["Task_A"]);
    expect(matched.process.find((row) => row.key === "cycleAvg")).toMatchObject({ real: 2160, simulated: 2100 });
    expect(matched.process.find((row) => row.key === "cycleAvg")?.notComparable).toBeUndefined();
    expect(matched.process.find((row) => row.key === "waitingAvg")?.gap).toBeCloseTo(-1 / 12);
    expect(matched.fidelity).toBe("close");
    expect(matched.activities.find((row) => row.el === "Task_A")).toMatchObject({ realWait: null, simulatedWait: 700, initialWaitUnobserved: true });
  });

  it("joins activities on the BPMN element, largest gap first", () => {
    const result = compareRealToSimulated(real(), simulated());
    expect(result.activities.map((row) => row.el)).toEqual(["Task_B", "Task_A"]);
    expect(result.activities[0]).toMatchObject({ processingGap: 1, fidelity: "far", realWait: 600, simulatedWait: 800 });
    expect(result.unmatchedReal).toEqual(["Archivia"]);
    expect(result.notSimulated).toEqual(["Sollecita"]);
    expect(result.unobservedSimulated).toEqual(["Notifica"]);
  });

  it("merges log activities mapped to the same element, weighted by executions", () => {
    const merged = real({
      byActivity: [activity("Task_A", "Approva", 600, 1200, 30), activity("Task_A", "Approva (2° livello)", 1200, 2400, 10)],
    } as Partial<EventLogSummary>);
    const [row] = compareRealToSimulated(merged, simulated()).activities;
    expect(compareRealToSimulated(merged, simulated()).activities).toHaveLength(1);
    expect(row).toMatchObject({ el: "Task_A", name: "Approva", logNames: ["Approva", "Approva (2° livello)"], realCount: 40, realWait: 750, realProcessing: 1500 });
  });

  it("does not invent times for an element whose executions are not counted", () => {
    const uncounted = real({ byActivity: [activity("Task_A", "Approva", 600, 1200, 0)] } as Partial<EventLogSummary>);
    const [row] = compareRealToSimulated(uncounted, simulated()).activities;
    expect(row).toMatchObject({ realCount: 0, realWait: null, realProcessing: null, processingGap: null, fidelity: null });
  });
});

describe("activities with the same name", () => {
  const twins = [activity("T1", "Approva", 100, 1000, 30), activity("T2", "Approva (2)", 500, 200, 10)];
  const sameNameActivities = [{ name: "Approva", els: ["T1", "T2"] }];

  it("compares the one that ran when the log's own never did", () => {
    const { activities, notSimulated } = compareRealToSimulated(
      real({ byActivity: [activity("T1", "Approva", 0, 200)] } as Partial<EventLogSummary>),
      simulated({ byActivity: [twins[1]], sameNameActivities } as unknown as Partial<SimulationSummary>));

    expect(activities).toHaveLength(1);
    expect(activities[0]).toMatchObject({ el: "T1", simulatedCount: 10, simulatedProcessing: 200 });
    expect(notSimulated).toEqual([]);
  });


  it("compares both with a log that has one name for them", () => {
    const { activities, unobservedSimulated } = compareRealToSimulated(
      real({ byActivity: [activity("T1", "APPROVA", 200, 800, 40)] } as Partial<EventLogSummary>), simulated({ byActivity: twins, sameNameActivities } as unknown as Partial<SimulationSummary>));

    expect(activities).toHaveLength(1);
    expect(activities[0]).toMatchObject({ el: "T1", simulatedCount: 40, simulatedWait: 200, simulatedProcessing: 800, processingGap: 0 });
    expect(unobservedSimulated).toEqual([]);
  });

  it.each([
    ["maps each of them", [activity("T1", "Approva", 0, 1000), activity("T2", "Approva pagamento", 0, 200)], []],
    ["has its own name for one of them", [activity("T1", "Approva richiesta", 0, 1000)], ["Approva (2)"]],
  ])("keeps them apart when the log %s", (_case, byActivity, unobserved) => {
    const result = compareRealToSimulated(
      real({ byActivity } as Partial<EventLogSummary>), simulated({ byActivity: twins, sameNameActivities } as unknown as Partial<SimulationSummary>));

    expect(result.activities.find((row) => row.el === "T1")?.simulatedProcessing).toBe(1000);
    expect(result.unobservedSimulated).toEqual(unobserved);
  });
});
