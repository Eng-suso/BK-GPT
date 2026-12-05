import { describe, expect, it } from "vitest";

import { readPlanSteps } from "./agentPlan";

describe("readPlanSteps", () => {
  it("keeps well-formed steps and drops the rest", () => {
    expect(
      readPlanSteps({
        steps: [
          { title: "A", status: "done", note: "" },
          { title: "B", status: "blocked", note: "manca il file" },
          { title: "", status: "done" },
          { title: "C", status: "finito" },
          null,
        ],
      }),
    ).toEqual([
      { title: "A", status: "done" },
      { title: "B", status: "blocked", note: "manca il file" },
    ]);
  });

  it("returns null when nothing usable arrives", () => {
    expect(readPlanSteps(undefined)).toBeNull();
    expect(readPlanSteps({ steps: "no" })).toBeNull();
    expect(readPlanSteps({ steps: [{ title: "", status: "done" }] })).toBeNull();
  });
});
