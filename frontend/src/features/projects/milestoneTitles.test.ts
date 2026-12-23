import { describe, expect, it } from "vitest";

import type { Milestone } from "@/contracts/workspace";
import { followTitles } from "./milestoneTitles";

const done: Milestone = { title: "Avvio", status: "done", completedAt: "2026-10-01" };
const next: Milestone = { title: "Rilievo", status: "planned", completedAt: null };

describe("followTitles", () => {
  it("keeps a renamed milestone reached", () => {
    expect(followTitles([done, next], ["Partenza", "Rilievo"])[0]).toEqual({ ...done, title: "Partenza" });
  });
  it("keeps each state with its own row when one is added or removed", () => {
    expect(followTitles([done, next], ["", "Avvio", "Rilievo"]).map((item) => item.status)).toEqual(["planned", "done", "planned"]);
    expect(followTitles([next, done], ["Avvio"])).toEqual([done]);
  });
});
