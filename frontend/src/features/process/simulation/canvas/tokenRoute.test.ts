import { describe, expect, it } from "vitest";

import type { BpmnElementRegistry, BpmnShape } from "./bpmnViewer";
import { groupAlong, locateToken, pointOnFlow, routeBetween } from "./tokenRoute";

/** start -> A -> gw -> B -> end, with gw -> A as a rework loop. */
function registry(): BpmnElementRegistry {
  const flow = (id: string, from: string, to: string, ...pts: [number, number][]): BpmnShape => ({
    id, type: "bpmn:SequenceFlow", source: { id: from }, target: { id: to }, waypoints: pts.map(([x, y]) => ({ x, y })),
  });
  const elements: BpmnShape[] = [
    { id: "start", type: "bpmn:StartEvent" },
    { id: "A", type: "bpmn:UserTask" },
    { id: "gw", type: "bpmn:ExclusiveGateway" },
    { id: "B", type: "bpmn:UserTask" },
    { id: "end", type: "bpmn:EndEvent" },
    flow("f1", "start", "A", [0, 0], [10, 0]),
    flow("f2", "A", "gw", [20, 0], [30, 0]),
    flow("f3", "gw", "B", [34, 4], [34, 10], [40, 10]),
    flow("f4", "gw", "A", [30, 0], [15, -10], [15, 0]),
    flow("f5", "B", "end", [50, 10], [60, 10]),
  ];
  return {
    get: (id: string) => elements.find((el) => el.id === id),
    filter: (fn: (el: BpmnShape) => boolean) => elements.filter(fn),
  } as BpmnElementRegistry;
}

describe("routeBetween", () => {
  it("skips the space inside the gateway and stays on each drawn edge", () => {
    const route = routeBetween(registry(), "A", "B")!;
    expect(route.flows.map(flow => flow.id)).toEqual(["f2", "f3"]);
    expect(route.length).toBe(22);
    const before = locateToken(route, 9 / 22);
    const after = locateToken(route, 11 / 22);
    expect(pointOnFlow(before.flow, before.distance)).toEqual({ x: 29, y: 0 });
    expect(pointOnFlow(after.flow, after.distance)).toEqual({ x: 34, y: 5 });
    expect(pointOnFlow(after.flow, 8)).toEqual({ x: 36, y: 10 });
  });

  it("takes the rework loop back to an earlier step", () => {
    expect(routeBetween(registry(), "A", "A")?.flows.map(flow => flow.id)).toEqual(["f2", "f4"]);
    expect(routeBetween(registry(), "B", "A")).toBeNull();
  });

  it("starts at the start event and ends at the end event", () => {
    expect(routeBetween(registry(), null, "A")?.flows.map(flow => flow.id)).toEqual(["f1"]);
    expect(routeBetween(registry(), "B", null)?.flows.map(flow => flow.id)).toEqual(["f5"]);
  });
});

describe("groupAlong", () => {
  it("keeps a crowd of simultaneous cases in a single position on the edge", () => {
    expect(groupAlong(Array<number>(100).fill(5), 16)).toEqual([{ distance: 5, count: 100 }]);
  });

  it("keeps distant groups separate and counts all their cases", () => {
    expect(groupAlong([30, 0, 4, 33, 60], 16)).toEqual([
      { distance: 2, count: 2 }, { distance: 31.5, count: 2 }, { distance: 60, count: 1 },
    ]);
  });
});
