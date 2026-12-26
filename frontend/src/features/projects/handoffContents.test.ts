import { describe, expect, it } from "vitest";

import { draftOf, readDraft, type HandoffContentDraft } from "./handoffContents";

const draft = (over: Partial<HandoffContentDraft> = {}): HandoffContentDraft => ({ what: "Ordine", channel: "", wait: "", unit: "hours", incomplete: "", note: "", ...over });

describe("readDraft", () => {
  it.each([["4", "hours", 240], ["1,5", "days", 2160], ["1.5", "hours", 90], ["0", "minutes", 0], ["", "days", null]] as const)("reads a wait of %s %s", (wait, unit, minutes) => {
    expect(readDraft(draft({ wait, unit }))).toMatchObject({ input: { wait_minutes: minutes } });
  });

  it.each([
    [{ what: "  " }, "whatRequired"], [{ wait: "-1" }, "waitInvalid"], [{ wait: "due" }, "waitInvalid"], [{ wait: "1e9" }, "waitInvalid"],
    [{ wait: "400", unit: "days" }, "waitTooLong"], [{ incomplete: "101" }, "incompleteInvalid"], [{ incomplete: "12,5" }, "incompleteInvalid"], [{ incomplete: "molti" }, "incompleteInvalid"],
  ] as const)("refuses %o", (change, problem) => {
    expect(readDraft(draft(change))).toEqual({ problem });
  });

  it("accepts a percentage with its sign and trims the text", () => {
    expect(readDraft(draft({ what: " Ordine ", incomplete: "30 %" }))).toMatchObject({ input: { what: "Ordine", incomplete_percent: 30 } });
  });
});

describe("draftOf", () => {
  it.each([[960, "16", "hours"], [2880, "2", "days"], [90, "90", "minutes"], [0, "0", "hours"], [null, "", "hours"]] as const)("reads %s minutes back as %s %s", (minutes, wait, unit) => {
    const saved = { from_process_id: "a", to_process_id: "b", what: "x", channel: "", note: "", incomplete_percent: null, updated_at: "", wait_minutes: minutes };
    expect(draftOf(saved)).toMatchObject({ wait, unit });
    expect(readDraft(draftOf(saved))).toMatchObject({ input: { wait_minutes: minutes } });
  });
});
