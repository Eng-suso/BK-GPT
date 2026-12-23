import { describe, expect, it } from "vitest";

import type { MacroProcess } from "@/contracts/workspace";

import { macroChange, parentChoices, siblingsOf } from "./macroProcesses";

const macro = (id: string, parent_id: string | null = null, process_ids: string[] = []): MacroProcess =>
  ({ id, parent_id, process_ids, name: id, owner: "", level: 0, client_id: "c", framework_code: null });
// Come li manda il server: ogni padre prima dei figli.
const tree = [macro("acquisti", null, ["a", "b"]), macro("ordini", "acquisti"), macro("urgenti", "ordini"), macro("vendite")];
const draft = { name: "acquisti", owner: "", parentId: null, position: 0, processIds: ["a", "b"] };

describe("macroProcesses", () => {
  it("never offers a container that would close a loop", () => {
    expect(parentChoices(tree, tree[0]).map(one => one.id)).toEqual(["vendite"]);
    expect(parentChoices(tree, tree[1]).map(one => one.id)).toEqual(["acquisti", "vendite"]);
    expect(parentChoices(tree, null)).toHaveLength(4);
  });

  it("lists only the ones at the same level", () => {
    expect(siblingsOf(tree, null, tree[0]).map(one => one.id)).toEqual(["vendite"]);
    expect(siblingsOf(tree, "acquisti", null).map(one => one.id)).toEqual(["ordini"]);
  });

  it("sends only what the consultant changed", () => {
    expect(macroChange(draft, tree[0], tree)).toEqual({});
    expect(macroChange({ ...draft, owner: " Anna " }, tree[0], tree)).toEqual({ owner: "Anna" });
    expect(macroChange({ ...draft, processIds: ["b", "a"] }, tree[0], tree)).toEqual({ process_ids: ["b", "a"], previous_process_ids: ["a", "b"] });
    expect(macroChange({ ...draft, parentId: "vendite" }, tree[0], tree)).toEqual({ parent_id: "vendite", position: 0 });
    expect(macroChange({ ...draft, position: 1 }, tree[0], tree)).toEqual({ position: 1 });
    expect(macroChange(draft, null, tree)).toEqual({ name: "acquisti", owner: "", parent_id: null, position: 0, process_ids: ["a", "b"] });
  });
});
