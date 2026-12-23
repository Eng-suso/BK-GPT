import { describe, expect, it } from "vitest";

import { applyScenarioPatch } from "./scenarioPatch";
import { answeredIds, drawingReference, emptyAnswers, hasThousands, newElements, proposalPatch, readNumber, seedOnDrawing, withShare } from "./proposalScenario";
import { DEFAULT_SCENARIO, type ScenarioDraft } from "./simulationScenario";
import type { ScenarioTemplate } from "./simulationTypes";

const branch = (flow_id: string, target_name: string) => ({ flow_id, flow_name: "", target_name });
const today = {
  tasks: [{ element_id: "sign", name: "Prima firma", type: "task" }, { element_id: "second", name: "Seconda firma", type: "task" }],
  gateways: [{ element_id: "kind", name: "Che acquisto è?", type: "exclusiveGateway", branches: [branch("k1", "Prima firma"), branch("k2", "Fine")] }],
  resources: [{ id: "buyers", name: "Acquisti", task_ids: ["sign", "second"] }],
} as unknown as ScenarioTemplate;
const toBe = {
  tasks: [today.tasks[0]!, { element_id: "check", name: "Controllo soglia", type: "task" }],
  gateways: [today.gateways[0]!, { element_id: "limit", name: "Sopra soglia?", type: "exclusiveGateway", branches: [branch("l1", "Controllo soglia"), branch("l2", "Fine")] }],
  resources: [{ id: "control", name: "Controllo", task_ids: ["check"] }],
} as unknown as ScenarioTemplate;
const asIs: ScenarioDraft = {
  ...DEFAULT_SCENARIO,
  resources: [{ id: "buyers", name: "Acquisti", amount: 2, costPerHour: 40, parametersConfirmed: true, source: today.resources![0] }],
  tasks: Object.fromEntries(["sign", "second"].map((id) => [id, { meanMinutes: 20, distribution: "fixed" as const, resourceId: "buyers", assignmentSource: "manual" as const }])),
  gateways: { kind: { k1: 70, k2: 30 } },
};

describe("newElements", () => {
  it("finds only what today does not have", () => {
    const added = newElements(today, toBe, asIs);
    expect([added.tasks, added.gateways].flat().map((item) => item.element_id)).toEqual(["check", "limit"]);
    expect(added.resources.map((role) => role.id)).toEqual(["control"]);
    expect([...answeredIds(added)]).toEqual(["check", "limit"]);
    expect(newElements(today, today, asIs)).toEqual({ tasks: [], gateways: [], resources: [], waits: [] });
  });

  it("asks how long a new wait lasts, unless the drawing says it", () => {
    const wait = (element_id: string, seconds: number | null) => ({ element_id, name: element_id, kind: "timer" as const, seconds });
    const drawing = { ...today, waits: [wait("known", 3600), wait("unknown", null)] };
    const added = newElements(today, drawing, asIs);
    expect(added.waits.map((item) => item.element_id)).toEqual(["unknown"]);
    const answers = emptyAnswers(added, drawing);
    expect(proposalPatch(asIs, today, drawing, answers)).toBeNull();
    const patch = proposalPatch(asIs, today, drawing, { ...answers, waits: { unknown: "24" } })!;
    expect(applyScenarioPatch(asIs, patch as never).draft.waits).toEqual({ unknown: { meanMinutes: 1440, distribution: "fixed" } });
  });

  it("asks again for a decision with a new way out", () => {
    const wider = { ...today, gateways: [{ ...today.gateways[0]!, branches: [...today.gateways[0]!.branches, branch("k3", "Archivia")] }] };
    expect(newElements(today, wider, asIs).gateways.map((gateway) => gateway.element_id)).toEqual(["kind"]);
  });
});

describe("proposalPatch", () => {
  const added = newElements(today, toBe, asIs);
  const empty = emptyAnswers(added, toBe);
  const answers = {
    tasks: { check: { minutes: "2,5", resourceId: "control" } },
    gateways: { limit: { l1: "10", l2: "90" } },
    resources: { control: { amount: "1", costPerHour: "30" } },
    waits: {},
  };

  it("never fills a missing answer", () => {
    expect(empty).toEqual({ tasks: { check: { minutes: "", resourceId: "control" } }, gateways: { limit: { l1: "", l2: "" } }, resources: { control: { amount: "", costPerHour: "" } }, waits: {} });
    expect(proposalPatch(asIs, today, toBe, empty)).toBeNull();
    for (const broken of [
      { ...answers, tasks: { check: { minutes: "", resourceId: "control" } } },
      { ...answers, tasks: { check: { minutes: "2", resourceId: "" } } },
      { ...answers, gateways: { limit: { l1: "10", l2: "80" } } },
      { ...answers, resources: { control: { amount: "0", costPerHour: "30" } } },
      { ...answers, resources: { control: { amount: "1", costPerHour: "" } } },
    ]) expect(proposalPatch(asIs, today, toBe, broken)).toBeNull();
  });

  it("keeps today's values and adds the answers, even when they equal a default", () => {
    const patch = proposalPatch(asIs, today, toBe, { ...answers, gateways: { limit: { l1: "50", l2: "50" } } })!;
    const { draft, conflicts } = applyScenarioPatch(asIs, patch as never);
    expect(conflicts).toEqual([]);
    const seen = seedOnDrawing(draft, toBe);
    expect(seen.tasks).toEqual({ sign: asIs.tasks.sign, check: { meanMinutes: 2.5, distribution: "fixed", resourceId: "control", assignmentSource: "manual" } });
    expect(seen.gateways).toEqual({ kind: { k1: 70, k2: 30 }, limit: { l1: 50, l2: 50 } });
    expect(patch.map((op) => op.path[0])).toContain("gateways");
    // Il ruolo di oggi resta confermato anche se il disegno nuovo non lo nomina.
    expect(seen.resources.map((role) => [role.id, role.amount, role.parametersConfirmed])).toEqual([["buyers", 2, true], ["control", 1, true]]);
  });

  it("gives a kept step to the role the drawing moves it to", () => {
    const helpers = { id: "helpers", name: "Assistenti", task_ids: ["second"] };
    const delegated = { ...today, resources: [{ ...today.resources![0]!, task_ids: ["sign"] }, helpers] } as unknown as ScenarioTemplate;
    const answers = { tasks: {}, gateways: {}, waits: {}, resources: { helpers: { amount: "3", costPerHour: "20" } } };
    const { draft } = applyScenarioPatch(asIs, proposalPatch(asIs, today, delegated, answers)! as never);
    expect([draft.tasks.sign!.resourceId, draft.tasks.second!.resourceId, draft.tasks.second!.meanMinutes]).toEqual(["buyers", "helpers", 20]);
  });

  it("asks nothing when the drawing only takes steps away", () => {
    const shorter = { ...today, tasks: [today.tasks[0]!] };
    const none = emptyAnswers(newElements(today, shorter, asIs), shorter);
    expect(proposalPatch(asIs, today, shorter, none)).toEqual([]);
    expect(Object.keys(drawingReference(asIs, today, shorter).tasks)).toEqual(["sign"]);
  });
});

it("reads the numbers people write", () => {
  expect(["2,5", " 3 ", "0", "", "-1", "1.000,5", "abc"].map(readNumber)).toEqual([2.5, 3, 0, null, null, null, null]);
});

it("never guesses what a dot before three digits means", () => {
  expect(["1.500", "1,500", "12.500", "1.000,5"].map(readNumber)).toEqual([null, null, null, null]);
  expect(["1.500", "1.000,5", "1,5", "0,125", "1500", ""].map(hasThousands)).toEqual([true, true, false, false, false, false]);
});

it("fills the other share only when there are two", () => {
  expect(withShare({ a: "", b: "" }, "a", "35")).toEqual({ a: "35", b: "65" });
  expect(withShare({ a: "35", b: "65" }, "a", "")).toEqual({ a: "", b: "" });
  expect(withShare({ a: "", b: "", c: "" }, "a", "35")).toEqual({ a: "35", b: "", c: "" });
});
