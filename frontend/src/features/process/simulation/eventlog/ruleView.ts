import type { TFunction } from "i18next";

import { NUMBER_OPERATORS, type CheckedRule, type OpenedCase, type Rule, type RuleKind, type RuleOperator, type RuleOutcome, type RuleWords } from "./rulesApi";

const KEY = "simulation.eventLog.rules";
const TWO_STEPS: readonly RuleKind[] = ["before", "after", "different_people"];

export const needsTwoSteps = (kind: RuleKind) => TWO_STEPS.includes(kind);
export const comparesNumbers = (operator: RuleOperator) => (NUMBER_OPERATORS as readonly RuleOperator[]).includes(operator);

/** La regola com'e' davvero controllata, detta in una frase: e' questa che il consulente conferma. */
export function ruleSentence(t: TFunction<"process">, rule: Rule, locale: string): string {
  const number = (value: number) => value.toLocaleString(locale, { maximumFractionDigits: 2 });
  const names = { step: rule.step, other: rule.other ?? "" };
  let sentence: string;
  if (rule.kind === "after" && rule.within_days !== null) {
    sentence = t(`${KEY}.sentence.afterWithin`, { ...names, count: rule.within_days, value: number(rule.within_days) });
  } else if (rule.kind === "at_most") {
    sentence = t(`${KEY}.sentence.at_most`, { ...names, count: rule.times ?? 1, value: number(rule.times ?? 1) });
  } else {
    sentence = t(`${KEY}.sentence.${rule.kind}`, names);
  }
  if (!rule.when) return `${sentence}.`;
  const value = rule.when.number === null ? `«${rule.when.value ?? ""}»` : number(rule.when.number);
  return `${sentence}, ${t(`${KEY}.sentence.when`, { column: rule.when.column, operator: t(`${KEY}.operator.${rule.when.operator}`), value })}.`;
}

/** Una regola mentre la si compone: i campi sono testo, e alcuni possono mancare. */
export type RuleDraft = {
  kind: RuleKind;
  step: string;
  other: string;
  withinDays: string;
  times: string;
  column: string;
  operator: RuleOperator;
  value: string;
};

export const EMPTY_RULE: RuleDraft = { kind: "before", step: "", other: "", withinDays: "", times: "1", column: "", operator: "is", value: "" };

export function draftFromRule(rule: Rule): RuleDraft {
  return {
    kind: rule.kind,
    step: rule.step,
    other: rule.other ?? "",
    withinDays: rule.within_days === null ? "" : String(rule.within_days),
    times: String(rule.times ?? 1),
    column: rule.when?.column ?? "",
    operator: rule.when?.operator ?? "is",
    value: rule.when ? rule.when.value ?? String(rule.when.number) : "",
  };
}

/** Il numero di un campo `type="number"`, che usa sempre il punto. */
function positive(text: string): number | null {
  const value = Number(text);
  return text.trim() !== "" && Number.isFinite(value) && value > 0 ? value : null;
}

/** La regola pronta da salvare, o null finche' manca qualcosa. */
export function ruleFromDraft(draft: RuleDraft): Rule | null {
  const two = needsTwoSteps(draft.kind);
  if (!draft.step || (two && (!draft.other || draft.other === draft.step))) return null;
  const days = draft.kind === "after" && draft.withinDays.trim() ? positive(draft.withinDays) : null;
  if (draft.kind === "after" && draft.withinDays.trim() && days === null) return null;
  const times = draft.kind === "at_most" ? positive(draft.times) : null;
  if (draft.kind === "at_most" && (times === null || !Number.isInteger(times))) return null;
  let when: Rule["when"] = null;
  if (draft.column) {
    const value = draft.value.trim();
    if (!value) return null;
    const numeric = comparesNumbers(draft.operator);
    if (numeric && !Number.isFinite(Number(value))) return null;
    when = { column: draft.column, operator: draft.operator, value: numeric ? null : value, number: numeric ? Number(value) : null };
  }
  return { kind: draft.kind, step: draft.step, other: two ? draft.other : null, within_days: days, times, when };
}

/** Cambiando colonna il confronto di prima puo' non avere piu' senso. */
export function withColumn(draft: RuleDraft, name: string, words: RuleWords): RuleDraft {
  const column = words.columns.find((item) => item.name === name);
  return { ...draft, column: name, operator: column?.number ? "at_least" : "is", value: "" };
}

export type RuleStatus = "violated" | "respected" | "unknown" | "not_applicable" | "problem";

/** Il verdetto di una regola in una parola: una violazione basta, e «rispettata» vuol dire che qualche caso la rispetta. */
export function ruleStatus(rule: CheckedRule): RuleStatus {
  if (rule.problem) return "problem";
  const order: RuleOutcome[] = ["violated", "respected", "unknown"];
  return order.find((outcome) => (rule.counts[outcome] ?? 0) > 0) ?? "not_applicable";
}

/** Cio' che il file ripete uguale su ogni evento descrive il caso: si dice una volta sola. */
export function caseFacts(opened: OpenedCase) {
  const [first, ...rest] = opened.events;
  const shared = Object.entries(first?.details ?? {}).filter(([name, value]) => rest.every((event) => event.details[name] === value));
  const names = new Set(shared.map(([name]) => name));
  const events = opened.events.map((event) => ({ ...event, details: Object.entries(event.details).filter(([name]) => !names.has(name)) }));
  return { shared, events };
}
