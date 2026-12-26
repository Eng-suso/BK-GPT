import type { TFunction } from "i18next";

import { NUMBER_OPERATORS, type CheckedRule, type OpenedCase, type Rule, type RuleCondition, type RuleKind, type RuleOperator, type RuleOutcome, type RuleWords, type Total } from "./rulesApi";

const KEY = "simulation.eventLog.rules";
const TWO_STEPS: readonly RuleKind[] = ["before", "after", "different_people", "not_together", "right_after", "not_while"];
/** Le forme in cui l'altra attività può stare sugli oggetti collegati, e quelle che senza non hanno senso (backend: eventlog.rules). */
const MAY_LINK: readonly RuleKind[] = ["before", "after", "different_people", "not_together", "not_while"];
const MUST_LINK: readonly RuleKind[] = ["linked_count", "with_all", "linked_amount"];
/** Le forme che non parlano di un'attività. */
export const NO_STEP: readonly RuleKind[] = ["linked_amount", "completed_within"];

export const needsTwoSteps = (kind: RuleKind) => TWO_STEPS.includes(kind);
export const mayLink = (kind: RuleKind) => MAY_LINK.includes(kind);
export const mustLink = (kind: RuleKind) => MUST_LINK.includes(kind);
export const comparesNumbers = (operator: RuleOperator) => (NUMBER_OPERATORS as readonly RuleOperator[]).includes(operator);

/** La regola com'e' davvero controllata, detta in una frase: e' questa che il consulente conferma. */
export function ruleSentence(t: TFunction<"process">, rule: Rule, locale: string): string {
  const number = (value: number) => value.toLocaleString(locale, { maximumFractionDigits: 2 });
  const names = { step: rule.step ?? "", other: rule.other ?? "", until: rule.until ?? "", linked: rule.linked?.type ?? "" };
  let sentence: string;
  if (rule.kind === "after" && rule.within_days !== null) {
    sentence = t(`${KEY}.sentence.afterWithin`, { ...names, count: rule.within_days, value: number(rule.within_days) });
  } else if (rule.kind === "completed_within") {
    sentence = t(`${KEY}.sentence.completed_within`, { count: rule.within_days ?? 0, value: number(rule.within_days ?? 0) });
  } else if (rule.kind === "linked_count") {
    const { minimum, times: maximum } = rule;
    const extent = !maximum ? "atLeast" : !minimum ? "atMost" : minimum === maximum ? "exactly" : "between";
    const limits = t(`${KEY}.limits.${extent}`, { minimum: number(minimum ?? 0), maximum: number(maximum ?? 0) });
    const form = rule.step ? "linked_count_step" : rule.object_type ? "linked_count" : "linked_count_case";
    sentence = t(`${KEY}.sentence.${form}`, { ...names, limits, count: maximum ?? minimum ?? 0 });
  } else if (rule.kind === "linked_amount" && rule.amount) {
    const { column, linked_column, total, tolerance_percent } = rule.amount;
    sentence = t(`${KEY}.sentence.linked_amount`, { ...names, column, linkedColumn: linked_column, total: t(`${KEY}.total.${total}`) })
      + (tolerance_percent ? t(`${KEY}.sentence.tolerance`, { value: number(tolerance_percent) }) : "");
  } else if (rule.kind === "not_while") {
    sentence = t(`${KEY}.sentence.${rule.until ? "not_while_until" : "not_while"}`, names);
  } else if (rule.kind === "at_most") {
    sentence = t(`${KEY}.sentence.${rule.object_type ? "at_most_object" : "at_most"}`, { ...names, count: rule.times ?? 1, value: number(rule.times ?? 1) });
  } else if (rule.each) {
    sentence = t(`${KEY}.sentence.beforeEach`, names);
  } else {
    sentence = t(`${KEY}.sentence.${rule.kind}`, names);
  }
  if (rule.linked && mayLink(rule.kind)) {
    const ordered = rule.kind === "before" || rule.kind === "after";
    const extent = rule.kind === "not_while" ? "linkedState" : !ordered ? "linkedOther" : rule.linked.every ? "linkedAll" : "linkedAny";
    sentence += ` ${t(`${KEY}.sentence.${extent}`, names)}`;
  }
  const conditions = ruleConditions(rule).map((condition, index) => t(`${KEY}.sentence.${index ? "and" : "when"}`, {
    column: condition.column,
    operator: t(`${KEY}.operator.${condition.operator}`),
    value: condition.number === null ? `«${condition.value ?? ""}»` : number(condition.number),
  }));
  const whole = `${[sentence, conditions.join(" ")].filter(Boolean).join(", ")}.`;
  return rule.object_type ? `${rule.object_type}: ${whole}` : whole.charAt(0).toUpperCase() + whole.slice(1);
}

export const ruleConditions = (rule: Rule): RuleCondition[] => (rule.when ? [rule.when, ...(rule.also ?? [])] : []);

/** Una condizione mentre la si compone; senza colonna non limita niente. */
export type ConditionDraft = { column: string; operator: RuleOperator; value: string };
export const NO_CONDITION: ConditionDraft = { column: "", operator: "is", value: "" };
/** La prima piu' le quattro che accetta il backend (eventlog.rules.MAX_MORE_CONDITIONS). */
export const MAX_CONDITIONS = 5;

/** Una regola mentre la si compone: i campi sono testo, e alcuni possono mancare. */
export type RuleDraft = {
  kind: RuleKind;
  step: string;
  other: string;
  withinDays: string;
  each: boolean;
  times: string;
  conditions: ConditionDraft[];
  /** Vuoto: il caso del log. */
  objectType: string;
  /** Vuoto: l'altra attività è dello stesso oggetto. */
  linked: string;
  every: boolean;
  minimum: string;
  until: string;
  column: string;
  linkedColumn: string;
  total: Total;
  tolerance: string;
};

export const EMPTY_RULE: RuleDraft = {
  kind: "before", step: "", other: "", withinDays: "", each: false, times: "1", conditions: [NO_CONDITION],
  objectType: "", linked: "", every: true, minimum: "", until: "", column: "", linkedColumn: "", total: "equal", tolerance: "0",
};

export function draftFromRule(rule: Rule): RuleDraft {
  return {
    kind: rule.kind,
    step: rule.step ?? "",
    other: rule.other ?? "",
    withinDays: rule.within_days === null ? "" : String(rule.within_days),
    each: rule.each ?? false,
    times: rule.kind === "linked_count" ? String(rule.times ?? "") : String(rule.times ?? 1),
    objectType: rule.object_type ?? "",
    linked: rule.linked?.type ?? "",
    every: rule.linked?.every ?? true,
    minimum: String(rule.minimum ?? ""),
    until: rule.until ?? "",
    column: rule.amount?.column ?? "",
    linkedColumn: rule.amount?.linked_column ?? "",
    total: rule.amount?.total ?? "equal",
    tolerance: String(rule.amount?.tolerance_percent ?? 0),
    conditions: rule.when
      ? ruleConditions(rule).map(({ column, operator, value, number }) => ({ column, operator, value: value ?? String(number) }))
      : [NO_CONDITION],
  };
}

/** Il numero di un campo `type="number"`, che usa sempre il punto. */
function positive(text: string): number | null {
  const value = Number(text);
  return text.trim() !== "" && Number.isFinite(value) && value > 0 ? value : null;
}

function conditionFromDraft({ column, operator, value: text }: ConditionDraft): RuleCondition | null {
  const value = text.trim();
  const numeric = comparesNumbers(operator);
  if (!value || (numeric && !Number.isFinite(Number(value)))) return null;
  return { column, operator, value: numeric ? null : value, number: numeric ? Number(value) : null };
}

/** Un numero intero positivo, `null` se il campo è vuoto, `undefined` se non è valido. */
function limit(text: string): number | null | undefined {
  if (!text.trim()) return null;
  const value = positive(text);
  return value !== null && Number.isInteger(value) ? value : undefined;
}

/** Ciò che la regola dice di altri oggetti; null finche' manca qualcosa. Senza oggetti non aggiunge niente. */
function objectsFromDraft(draft: RuleDraft): Partial<Rule> | null {
  const { kind } = draft;
  const rule: Partial<Rule> = draft.objectType ? { object_type: draft.objectType } : {};
  if (mustLink(kind) && !draft.linked) return null;
  if (draft.linked && (mustLink(kind) || mayLink(kind))) {
    rule.linked = { type: draft.linked, every: kind === "before" || kind === "after" ? draft.every : true };
  }
  if (kind === "not_while" && draft.until) {
    if (draft.until === draft.other) return null;
    rule.until = draft.until;
  }
  if (kind === "linked_count") {
    const [minimum, maximum] = [limit(draft.minimum), limit(draft.times)];
    if (minimum === undefined || maximum === undefined || (minimum === null && maximum === null)) return null;
    if (minimum !== null && maximum !== null && minimum > maximum) return null;
    if (minimum !== null) rule.minimum = minimum;
  }
  if (kind === "linked_amount") {
    const tolerance = Number(draft.tolerance || "0");
    if (!draft.column || !draft.linkedColumn || !(tolerance >= 0 && tolerance <= 100)) return null;
    rule.amount = { column: draft.column, linked_column: draft.linkedColumn, total: draft.total, tolerance_percent: tolerance };
  }
  return rule;
}

/** La regola pronta da salvare, o null finche' manca qualcosa. */
export function ruleFromDraft(draft: RuleDraft): Rule | null {
  const two = needsTwoSteps(draft.kind);
  const objects = objectsFromDraft(draft);
  if (!objects) return null;
  const step = NO_STEP.includes(draft.kind) ? null : draft.step || null;
  if (!step && !NO_STEP.includes(draft.kind) && draft.kind !== "linked_count") return null;
  // La stessa attività due volte ha senso solo su due oggetti diversi.
  if (two && (!draft.other || (draft.other === draft.step && !objects.linked))) return null;
  const timed = draft.kind === "after" || draft.kind === "completed_within";
  const days = timed && draft.withinDays.trim() ? positive(draft.withinDays) : null;
  if (timed && days === null && (draft.withinDays.trim() || draft.kind === "completed_within")) return null;
  const times = draft.kind === "at_most" || draft.kind === "linked_count" ? positive(draft.times) : null;
  if (draft.kind === "at_most" && (times === null || !Number.isInteger(times))) return null;
  const conditions: RuleCondition[] = [];
  for (const item of draft.conditions.filter(({ column }) => column)) {
    const condition = conditionFromDraft(item);
    if (!condition) return null;
    conditions.push(condition);
  }
  const [when = null, ...also] = conditions;
  return { kind: draft.kind, step, other: two ? draft.other : null, within_days: days, ...(draft.kind === "before" && draft.each && !objects.linked ? { each: true } : {}), times, when, ...(also.length ? { also } : {}), ...objects };
}

/** Attività e colonne con cui si parla di un oggetto; vuoto = il caso. */
export function wordsOf(words: RuleWords, object: string): Pick<RuleWords, "steps" | "columns"> {
  return words.objects?.find((one) => (object ? one.name === object : one.is_case)) ?? (object ? { steps: [], columns: [] } : words);
}

/** Cambiando colonna il confronto ricomincia: quello di prima puo' non avere piu' senso. */
export function conditionOn(name: string, words: Pick<RuleWords, "columns">): ConditionDraft {
  const column = words.columns.find((item) => item.name === name);
  return { column: name, operator: column?.number ? "at_least" : "is", value: "" };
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

/** Il motivo di un esito; di un oggetto non si dice «caso». */
export function reasonWords(t: TFunction<"process">, reason: string, objectType: string | null | undefined): string {
  return objectType ? t([`${KEY}.objectReason.${reason}`, `${KEY}.reason.${reason}`]) : t(`${KEY}.reason.${reason}`);
}
