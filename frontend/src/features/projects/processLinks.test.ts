import { describe, expect, it } from "vitest";

import type { ProjectProcess } from "@/contracts/workspace";
import { chainSteps, readPassages, type ProcessLink, type ProcessLinks, type ProcessLog } from "./processLinks";
import type { SavedHandoff } from "./savedHandoffs";

const process = (id: string) => ({ id, name: id.toUpperCase(), projectId: "p", bpmnModelId: id, owner: "", readiness: 0, stage: "AS-IS", status: "Bozza" }) as ProjectProcess;
const processes = ["a", "b", "c"].map(process);
const log = (id: string, state: ProcessLog["state"] = "ready"): ProcessLog => ({ process_id: id, state, name: null, columns: [], timezone: null });
const side = { cases: 10, linked: 8, missing: 1, outside: 1, uncoded: 0 };
const link = (from: string, to: string, over: Partial<ProcessLink> = {}): ProcessLink => ({
  from_process_id: from, to_process_id: to, from_column: "Ordine", to_column: "Ordine", chosen: false, order: "clear", codes: 8,
  sent: side, received: side, after: 8, during: 0, before: 0, wait: { cases: 8, typical: 60, average: 60, p90: 90 }, through: null, ...over,
});
const data = (over: Partial<ProcessLinks> = {}): ProcessLinks => ({ processes: processes.map(item => log(item.id)), links: [], separate: [], ...over });
const drawn = [{ from: "a", to: "b", label: "Ordine emesso" }];
const only = (answer: ProcessLinks | undefined, handoffs = drawn) => {
  const { passages } = readPassages(processes, handoffs, answer);
  expect(passages).toHaveLength(1);
  return passages[0];
};

describe("readPassages", () => {
  it("does not call an arrow confirmed before the data is read", () => {
    expect(only(undefined)).toMatchObject({ state: "unverified", reason: "checking", missing: [] });
  });

  it.each([
    ["the data goes the same way", data({ links: [link("a", "b")] }), "confirmed", null],
    ["the data goes the other way", data({ links: [link("b", "a")] }), "contradicted", "reversed"],
    ["the chosen code never matches", data({ links: [link("a", "b", { order: "none", codes: 0, chosen: true, wait: null })] }), "contradicted", "no_cases"],
    ["the consultant says they are not linked", data({ separate: [{ process_id: "b", other_process_id: "a" }] }), "contradicted", "separate"],
    ["neither process comes first", data({ links: [link("a", "b", { order: "mixed" })] }), "unverified", "mixed"],
    ["no code is shared", data(), "unverified", "no_code"],
    ["one file cannot be read", data({ processes: [log("a", "failed"), log("b")] }), "unverified", "failed"],
  ] as const)("%s", (_, answer, state, reason) => {
    expect(only(answer)).toMatchObject({ state, reason });
  });

  it("names the processes that still need data", () => {
    const passage = only(data({ processes: [log("a", "no_log"), log("b", "not_mapped"), log("c")] }));
    expect(passage.reason).toBe("no_data");
    expect(passage.missing.map(item => item.id)).toEqual(["a", "b"]);
  });

  it("keeps an indirect link confirmed when somebody drew it", () => {
    expect(only(data({ links: [link("a", "b", { through: "c" })] })).state).toBe("confirmed");
  });

  it("adds what only the data shows, and only counts what goes through another process", () => {
    const answer = data({ links: [link("a", "b"), link("b", "c"), link("a", "c", { through: "b" })] });
    const { passages, indirect } = readPassages(processes, drawn, answer);
    expect(passages.map(item => [item.from.id, item.to.id, item.state])).toEqual([["a", "b", "confirmed"], ["b", "c", "found"]]);
    expect(indirect).toBe(1);
  });

  it("does not draw an arrow when the order is not clear or a process is out of view", () => {
    const answer = data({ links: [link("a", "b", { order: "mixed" }), link("b", "elsewhere")] });
    expect(readPassages(processes, [], answer).passages).toEqual([]);
  });

  it("lists the arrows in the order the work moves", () => {
    const { passages } = readPassages(processes, [{ from: "b", to: "c", label: "x" }, { from: "a", to: "b", label: "y" }], data());
    expect(passages.map(item => item.from.id)).toEqual(["a", "b"]);
  });

  it("keeps a way back for a found arrow the consultant removed or gave a wrong code", () => {
    const removed = readPassages(processes, [], data({ separate: [{ process_id: "a", other_process_id: "b" }] }));
    expect(removed.passages).toEqual([]);
    expect(removed.setAside.map(pair => pair.map(item => item.id))).toEqual([["a", "b"]]);
    expect(readPassages(processes, drawn, data({ separate: [{ process_id: "b", other_process_id: "a" }] })).setAside).toEqual([]);
    expect(only(data({ links: [link("a", "b", { chosen: true, order: "none", codes: 0, wait: null })] }), [])).toMatchObject({ state: "contradicted", reason: "no_cases" });
  });

  it("draws two events between the same processes as one arrow", () => {
    expect(only(data(), [...drawn, { from: "a", to: "b", label: "Ordine urgente" }]).events).toEqual(["Ordine emesso", "Ordine urgente"]);
  });

  describe("with what the consultant decided", () => {
    const saved = (from: string, to: string, over: Partial<SavedHandoff> = {}): SavedHandoff => ({ from_process_id: from, to_process_id: to, state: "confirmed", origin: "name", goes_back: false, missing_events: [], ...over });
    const read = (answer: ProcessLinks | undefined, ...kept: SavedHandoff[]) => readPassages(processes, drawn, answer, kept);

    it.each([
      ["no code is shared", data(), "agreed"],
      ["the data is still being read", undefined, "agreed"],
      ["the data goes the other way", data({ links: [link("b", "a")] }), "agreed"],
      ["the data shows it too", data({ links: [link("a", "b")] }), "confirmed"],
      ["the two files were said to be separate", data({ separate: [{ process_id: "a", other_process_id: "b" }] }), "contradicted"],
    ] as const)("a confirmed arrow when %s", (_, answer, state) => {
      expect(read(answer, saved("a", "b")).passages.map(item => item.state)).toEqual([state]);
    });

    it("draws a link that no event and no data explain", () => {
      const { passages } = read(data(), saved("b", "c", { state: "suggested", origin: "split" }));
      expect(passages.map(item => [item.from.id, item.to.id, item.state, item.events.length])).toEqual([["a", "b", "unverified", 1], ["b", "c", "unverified", 0]]);
    });

    it("takes a rejected arrow away, but not the opposite one the data shows", () => {
      const refused = saved("a", "b", { state: "rejected" });
      expect(read(data({ links: [link("a", "b")] }), refused)).toMatchObject({ passages: [], rejected: [[{ id: "a" }, { id: "b" }]] });
      expect(read(data({ links: [link("b", "a")] }), refused).passages.map(item => [item.from.id, item.to.id, item.state])).toEqual([["b", "a", "found"]]);
    });

    it("does not let a return decide who comes first", () => {
      const back = saved("b", "a", { state: "suggested", origin: "split", goes_back: true });
      expect(read(data(), back).passages.map(item => [item.from.id, item.to.id])).toEqual([["a", "b"], ["b", "a"]]);
    });

    it("ignores a link with a process out of view", () => {
      expect(read(data(), saved("c", "elsewhere"), saved("elsewhere", "a", { state: "rejected" }))).toMatchObject({ passages: [{ from: { id: "a" } }], rejected: [] });
    });
  });
});

describe("chainSteps", () => {
  it("puts each process after the ones it waits for, and does not hang on a loop", () => {
    expect([...chainSteps([])]).toEqual([]);
    expect(chainSteps([{ from: "b", to: "c" }, { from: "a", to: "b" }, { from: "a", to: "c" }])).toEqual(new Map([["a", 1], ["b", 2], ["c", 3]]));
    expect(chainSteps([{ from: "a", to: "b" }, { from: "b", to: "a" }]).size).toBe(2);
  });
});
