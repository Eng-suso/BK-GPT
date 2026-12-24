import { describe, expect, it } from "vitest";

import type { ProjectProcess } from "@/contracts/workspace";
import { archivedBy, divideBefore, familyOf, joinNext, problemOf, startingGroups, withoutDivided } from "./splitPlan";

const phases = [
  { id: "f1", name: "Richiesta", unit: "Produzione", steps: 3 },
  { id: "f2", name: "Ordine", unit: "Acquisti", steps: 5 },
  { id: "f3", name: "Conferma", unit: "Acquisti", steps: 2 },
];
const proposal = [
  { name: "Richiesta", unit: "Produzione", phase_ids: ["f1"] },
  { name: "Ordine", unit: "Acquisti", phase_ids: ["f2", "f3"] },
];
const decision = (ids: string[][]) => ({
  choice: "separate" as const, detail: "phases" as const, outdated: false,
  processes: ids.map((phase_ids, index) => ({ name: `Scelto ${index}`, unit: "", phase_ids, process_id: `p${index}`, node_id: `n${index}`, outdated: false })),
});

describe("i processi che nascerebbero", () => {
  it("parte dalla scelta fatta, se copre ancora le stesse fasi", () => {
    expect(startingGroups({ phases, proposal, decision: decision([["f1", "f2"], ["f3"]]) }).map(one => one.name)).toEqual(["Scelto 0", "Scelto 1"]);
    expect(startingGroups({ phases, proposal, decision: decision([["f1"], ["f9"]]) })).toEqual(proposal);
    expect(startingGroups({ phases, proposal: [], decision: null }).map(one => one.phase_ids)).toEqual([["f1"], ["f2"], ["f3"]]);
  });

  it("unire e dividere non perdono né spostano una fase", () => {
    const one = joinNext(proposal, 0);
    expect(one).toEqual([{ name: "Richiesta", unit: "Produzione", phase_ids: ["f1", "f2", "f3"] }]);
    expect(joinNext(one, 0)).toBe(one);
    const two = divideBefore(one, 0, "f2", phases);
    expect(two).toEqual(proposal);
    expect(divideBefore(two, 0, "f1", phases)).toBe(two);
  });

  it("dividere non lascia due processi con lo stesso nome", () => {
    const named = [{ name: "Conferma", unit: "Acquisti", phase_ids: ["f2", "f3"] }];
    expect(divideBefore(named, 0, "f3", phases).map(group => group.name)).toEqual(["Ordine", "Conferma"]);
  });

  it("dice che cosa impedisce di salvare", () => {
    expect(problemOf(proposal)).toBeNull();
    expect(problemOf(proposal.slice(1))).toBe("few");
    expect(problemOf([proposal[0], { ...proposal[1], name: " " }])).toBe("blank");
    expect(problemOf([proposal[0], { ...proposal[1], name: " RICHIESTA " }])).toBe("twin");
  });

  it("archivia solo i processi con fasi diverse da prima", () => {
    const before = decision([["f1"], ["f2", "f3"]]);
    expect(archivedBy(before, [{ ...proposal[0], name: "Altro nome" }, proposal[1]])).toEqual([]);
    before.processes[1].outdated = true;
    expect(archivedBy(before, proposal)).toEqual(["Scelto 1"]);
    expect(archivedBy(before, [])).toEqual(["Scelto 0", "Scelto 1"]);
  });
});

describe("la famiglia di un processo diviso", () => {
  const process = (id: string, processIds?: string[]) => ({ id, name: id, split: processIds ? { choice: "separate", detail: "phases", processIds } : null }) as ProjectProcess;
  const all = [process("intero", ["b", "a", "archiviato"]), process("a"), process("b"), process("altro")];

  it("è la stessa vista dal processo intero o da uno dei suoi", () => {
    for (const id of ["intero", "a"]) expect(familyOf(all, id)?.parts.map(one => one.id)).toEqual(["b", "a"]);
    expect(familyOf(all, "altro")).toBeNull();
  });

  it("sulle mappe il processo intero lascia il posto ai suoi, se ce ne sono", () => {
    expect(withoutDivided(all).map(one => one.id)).toEqual(["a", "b", "altro"]);
    const alone = [process("intero", ["archiviato"])];
    expect(withoutDivided(alone)).toBe(alone);
  });
});
