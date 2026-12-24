import { describe, expect, it } from "vitest";

import { i18n } from "@/lib/i18n";

import { caseFacts, conditionOn, draftFromRule, EMPTY_RULE, ruleFromDraft, ruleSentence, ruleStatus } from "./ruleView";
import type { CheckedRule, Rule } from "./rulesApi";

const RULE: Rule = {
  kind: "before", step: "Merce", other: "Paga", within_days: null, times: null,
  when: { column: "Importo", operator: "at_least", value: null, number: 10_000 },
};
const sentence = async (rule: Rule, locale = "it") => {
  await i18n.changeLanguage(locale);
  return ruleSentence(i18n.getFixedT(locale, "process"), rule, locale);
};

describe("ruleSentence", () => {
  it("says the rule as it is checked, condition included", async () => {
    expect(await sentence(RULE)).toBe("«Paga» richiede «Merce» come attività precedente, se Importo almeno 10.000.");
    expect(await sentence({ ...RULE, kind: "after", step: "Fattura", within_days: 60, when: null })).toBe("«Fattura» richiede «Paga» come attività successiva entro 60 giorni.");
    expect(await sentence({ ...RULE, kind: "at_most", other: null, times: 1, when: null }, "en")).toBe("“Merce”: maximum 1 execution per case.");
    expect(await sentence({ ...RULE, each: true, also: [{ column: "Sede", operator: "is", value: "Roma", number: null }] })).toBe("Ogni «Paga» richiede un «Merce» precedente distinto, se Importo almeno 10.000 e Sede uguale a «Roma».");
  });
});

describe("ruleFromDraft", () => {
  it("gives back the rule it started from", () => {
    expect(ruleFromDraft(draftFromRule(RULE))).toEqual(RULE);
    const more: Rule = { ...RULE, each: true, also: [{ column: "Sede", operator: "is", value: "Roma", number: null }] };
    expect(ruleFromDraft(draftFromRule(more))).toEqual(more);
  });

  it("is not ready while something is missing or makes no sense", () => {
    const ready = draftFromRule(RULE);
    for (const patch of [{ step: "" }, { other: "" }, { other: "Merce" }]) {
      expect(ruleFromDraft({ ...ready, ...patch })).toBeNull();
    }
    const [condition] = ready.conditions;
    for (const value of ["", "tanto"]) expect(ruleFromDraft({ ...ready, conditions: [{ ...condition!, value }] })).toBeNull();
    const base = { ...EMPTY_RULE, step: "Merce", other: "Paga" };
    expect(ruleFromDraft({ ...base, kind: "after", withinDays: "-1" })).toBeNull();
    expect(ruleFromDraft({ ...base, kind: "at_most", times: "1.5" })).toBeNull();
    // Cio' che resta da un'altra forma non finisce nella regola.
    expect(ruleFromDraft({ ...base, kind: "must_happen", withinDays: "3", each: true })).toEqual({ kind: "must_happen", step: "Merce", other: null, within_days: null, times: null, when: null });
  });

  it("starts the comparison over when the column changes", () => {
    const words = { steps: [], people: true, columns: [{ name: "Sede", number: false, minimum: null, maximum: null, values: ["Roma"] }] };
    expect(conditionOn("Sede", words)).toEqual({ column: "Sede", operator: "is", value: "" });
  });
});

describe("ruleStatus", () => {
  const checked = (counts: CheckedRule["counts"], problem: CheckedRule["problem"] = null): CheckedRule => ({ id: "r", text: "", rule: RULE, counts, reasons: {}, problem });

  it("one violation is enough, and unknown never looks like respected", () => {
    expect(ruleStatus(checked({ violated: 1, respected: 900 }))).toBe("violated");
    expect(ruleStatus(checked({ violated: 0, respected: 5, unknown: 9 }))).toBe("respected");
    expect(ruleStatus(checked({ violated: 0, respected: 0, unknown: 9 }))).toBe("unknown");
    expect(ruleStatus(checked({ not_applicable: 9 }))).toBe("not_applicable");
    expect(ruleStatus(checked({}, { code: "unknown_step", name: "X" }))).toBe("problem");
  });
});

describe("caseFacts", () => {
  it("says once what the file repeats on every event", () => {
    const event = (details: Record<string, string>) => ({ activity: "A", start: null, end: "2026-01-01T00:00:00Z", person: null, row: 2, details });
    const facts = caseFacts({ case_id: "1", events: [event({ Sede: "Roma", Nota: "x" }), event({ Sede: "Roma" })] });
    expect(facts.shared).toEqual([["Sede", "Roma"]]);
    expect(facts.events.map((item) => item.details)).toEqual([[["Nota", "x"]], []]);
  });
});
