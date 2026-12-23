import React from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/ui/button";

import { Choice } from "./ConcludedCases";
import { comparesNumbers, needsTwoSteps, ruleFromDraft, ruleSentence, withColumn, type RuleDraft } from "./ruleView";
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
  const rule = ruleFromDraft(draft);
  const column = words.columns.find((item) => item.name === draft.column);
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
        {draft.kind === "at_most" && (
          <label className="sim-field"><span>{t(`${KEY}.form.times`)}</span>
            <input type="number" min="1" step="1" value={draft.times} onChange={(event) => change({ times: event.target.value })} />
          </label>
        )}
      </div>
      <div className="sim-comparison-choices">
        <Choice label={t(`${KEY}.form.onlyIf`)} value={draft.column} options={words.columns.map((item) => item.name)} empty={t(`${KEY}.form.allCases`)} onChange={(name) => setDraft((current) => withColumn(current, name, words))} />
        {draft.column && (
          <label className="sim-field"><span>{t(`${KEY}.form.operator`)}</span>
            <select value={draft.operator} onChange={(event) => change({ operator: event.target.value as RuleOperator })}>
              {(column?.number ? [...NUMBER_OPERATORS, ...VALUE_OPERATORS] : VALUE_OPERATORS).map((operator) => <option key={operator} value={operator}>{t(`${KEY}.operator.${operator}`)}</option>)}
            </select>
          </label>
        )}
        {draft.column && (column && column.values.length > 0 && !comparesNumbers(draft.operator)
          ? <Choice label={t(`${KEY}.form.value`)} value={draft.value} options={column.values.includes(draft.value) || !draft.value ? column.values : [draft.value, ...column.values]} empty={t(`${KEY}.form.chooseValue`)} onChange={(value) => change({ value })} />
          : (
            <label className="sim-field"><span>{t(`${KEY}.form.value`)}</span>
              <input type={comparesNumbers(draft.operator) ? "number" : "text"} step="any" value={draft.value} onChange={(event) => change({ value: event.target.value })} />
            </label>
          ))}
      </div>
      {column?.minimum !== null && column?.maximum !== null && column && (
        <p className="sim-eventlog-hint">{t(`${KEY}.form.range`, { minimum: column.minimum.toLocaleString(i18n.language), maximum: column.maximum.toLocaleString(i18n.language) })}</p>
      )}
      <p className="sim-rule-preview" role="status">{rule ? ruleSentence(t, rule, i18n.language) : t(`${KEY}.form.incomplete`)}</p>
      <div className="sim-eventlog-actions">
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>{t(`${KEY}.cancel`)}</Button>
        <Button type="submit" size="sm" disabled={!rule || pending}>{submitLabel}</Button>
      </div>
    </form>
  );
}
