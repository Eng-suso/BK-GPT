import React from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/ui/button";

import { Choice } from "./ConcludedCases";
import { comparesNumbers, conditionOn, MAX_CONDITIONS, needsTwoSteps, NO_CONDITION, ruleFromDraft, ruleSentence, type ConditionDraft, type RuleDraft } from "./ruleView";
import { NUMBER_OPERATORS, RULE_KINDS, VALUE_OPERATORS, type Rule, type RuleKind, type RuleOperator, type RuleWords } from "./rulesApi";

const KEY = "simulation.eventLog.rules";

/** Una regola composta con le scelte: solo passi e colonne che il log ha davvero, e la frase che ne esce. */
export function RuleForm({ initial, words, pending, submitLabel, onSubmit, onCancel }: {
  initial: RuleDraft;
  words: RuleWords;
  pending: boolean;
  submitLabel: string;
  onSubmit: (rule: Rule) => void;
  onCancel: () => void;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const [draft, setDraft] = React.useState(initial);
  const change = (patch: Partial<RuleDraft>) => setDraft((current) => ({ ...current, ...patch }));
  const setCondition = (index: number, next: ConditionDraft) => change({ conditions: draft.conditions.map((item, at) => (at === index ? next : item)) });
  const rule = ruleFromDraft(draft);
  const kinds = RULE_KINDS.filter((kind) => kind !== "different_people" || words.people || draft.kind === kind);
  const two = needsTwoSteps(draft.kind);
  // Un passo scritto per un altro log resta visibile anche se qui non c'e'.
  const steps = (chosen: string) => (!chosen || words.steps.includes(chosen) ? words.steps : [chosen, ...words.steps]);

  return (
    <form className="sim-rule-form" onSubmit={(event) => { event.preventDefault(); if (rule && !pending) onSubmit(rule); }}>
      <label className="sim-field">
        <span>{t(`${KEY}.form.kind`)}</span>
        <select value={draft.kind} onChange={(event) => change({ kind: event.target.value as RuleKind })}>
          {kinds.map((kind) => <option key={kind} value={kind}>{t(`${KEY}.kind.${kind}`)}</option>)}
        </select>
      </label>
      {!words.people && <p className="sim-eventlog-hint">{t(`${KEY}.form.noPeople`)}</p>}
      <div className="sim-comparison-choices">
        <Choice label={t(`${KEY}.form.step.${draft.kind}`)} value={draft.step} options={steps(draft.step)} empty={t(`${KEY}.form.chooseStep`)} onChange={(step) => change({ step })} />
        {two && <Choice label={t(`${KEY}.form.other.${draft.kind}`)} value={draft.other} options={steps(draft.other).filter((step) => step !== draft.step)} empty={t(`${KEY}.form.chooseStep`)} onChange={(other) => change({ other })} />}
        {draft.kind === "after" && (
          <label className="sim-field"><span>{t(`${KEY}.form.withinDays`)}</span>
            <input type="number" min="0" step="any" value={draft.withinDays} placeholder={t(`${KEY}.form.noLimit`)} onChange={(event) => change({ withinDays: event.target.value })} />
          </label>
        )}
        {draft.kind === "before" && (
          <label className="sim-field"><span>{t(`${KEY}.form.count`)}</span>
            <select value={draft.each ? "each" : "first"} onChange={(event) => change({ each: event.target.value === "each" })}>
              <option value="first">{t(`${KEY}.form.countFirst`)}</option>
              <option value="each">{t(`${KEY}.form.countEach`)}</option>
            </select>
          </label>
        )}
        {draft.kind === "at_most" && (
          <label className="sim-field"><span>{t(`${KEY}.form.times`)}</span>
            <input type="number" min="1" step="1" value={draft.times} onChange={(event) => change({ times: event.target.value })} />
          </label>
        )}
      </div>
      {draft.conditions.map((condition, index) => (
        <ConditionFields key={index} condition={condition} words={words} first={index === 0} onChange={(next) => setCondition(index, next)} />
      ))}
      {draft.conditions.length < MAX_CONDITIONS && draft.conditions.every((condition) => condition.column) && (
        <div><Button type="button" size="sm" variant="outline" onClick={() => change({ conditions: [...draft.conditions, NO_CONDITION] })}>{t(`${KEY}.form.addCondition`)}</Button></div>
      )}
      <p className="sim-rule-preview" role="status">{rule ? ruleSentence(t, rule, i18n.language) : t(`${KEY}.form.incomplete`)}</p>
      <div className="sim-eventlog-actions">
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>{t(`${KEY}.cancel`)}</Button>
        <Button type="submit" size="sm" disabled={!rule || pending}>{submitLabel}</Button>
      </div>
    </form>
  );
}

/** Una condizione: colonna, confronto e valore, con l'intervallo che il file contiene. */
function ConditionFields({ condition, words, first, onChange }: {
  condition: ConditionDraft;
  words: RuleWords;
  first: boolean;
  onChange: (condition: ConditionDraft) => void;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const column = words.columns.find((item) => item.name === condition.column);
  const numeric = comparesNumbers(condition.operator);
  return (
    <>
      <div className="sim-comparison-choices">
        <Choice label={t(`${KEY}.form.${first ? "onlyIf" : "andIf"}`)} value={condition.column} options={words.columns.map((item) => item.name)} empty={t(`${KEY}.form.${first ? "allCases" : "noCondition"}`)} onChange={(name) => onChange(conditionOn(name, words))} />
        {condition.column && (
          <label className="sim-field"><span>{t(`${KEY}.form.operator`)}</span>
            <select value={condition.operator} onChange={(event) => onChange({ ...condition, operator: event.target.value as RuleOperator })}>
              {(column?.number ? [...NUMBER_OPERATORS, ...VALUE_OPERATORS] : VALUE_OPERATORS).map((operator) => <option key={operator} value={operator}>{t(`${KEY}.operator.${operator}`)}</option>)}
            </select>
          </label>
        )}
        {condition.column && (column && column.values.length > 0 && !numeric
          ? <Choice label={t(`${KEY}.form.value`)} value={condition.value} options={column.values.includes(condition.value) || !condition.value ? column.values : [condition.value, ...column.values]} empty={t(`${KEY}.form.chooseValue`)} onChange={(value) => onChange({ ...condition, value })} />
          : (
            <label className="sim-field"><span>{t(`${KEY}.form.value`)}</span>
              <input type={numeric ? "number" : "text"} step="any" value={condition.value} onChange={(event) => onChange({ ...condition, value: event.target.value })} />
            </label>
          ))}
      </div>
      {column && column.minimum !== null && column.maximum !== null && (
        <p className="sim-eventlog-hint">{t(`${KEY}.form.range`, { minimum: column.minimum.toLocaleString(i18n.language), maximum: column.maximum.toLocaleString(i18n.language) })}</p>
      )}
    </>
  );
}
