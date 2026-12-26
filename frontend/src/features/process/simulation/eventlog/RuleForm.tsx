import React from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/ui/button";

import { Choice } from "./ConcludedCases";
import { comparesNumbers, conditionOn, mayLink, MAX_CONDITIONS, mustLink, needsTwoSteps, NO_CONDITION, NO_STEP, ruleFromDraft, ruleSentence, wordsOf, type ConditionDraft, type RuleDraft } from "./ruleView";
import { NUMBER_OPERATORS, RULE_KINDS, TOTALS, VALUE_OPERATORS, type Rule, type RuleKind, type RuleOperator, type RuleWords, type Total } from "./rulesApi";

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
  const objects = words.objects ?? [];
  const kinds = RULE_KINDS.filter((kind) => draft.kind === kind || ((kind !== "different_people" || words.people) && (!mustLink(kind) || objects.length > 0)));
  const two = needsTwoSteps(draft.kind);
  const linkable = mustLink(draft.kind) || (mayLink(draft.kind) && (objects.length > 0 || draft.linked !== ""));
  const linked = linkable ? draft.linked : "";
  const own = wordsOf(words, draft.objectType);
  const theirs = linked ? wordsOf(words, linked) : own;
  // L'attività che si confronta sta sugli oggetti collegati; nella precedenza è quella che viene prima.
  const [ofStep, ofOther] = draft.kind === "before" ? [theirs, own] : [own, theirs];
  const names = objects.map((one) => one.name);
  const caseName = objects.find((one) => one.is_case)?.name ?? "";
  const mine = draft.objectType || caseName;
  // Un'attività o un oggetto scritti per un altro log restano visibili anche se qui non ci sono.
  const keep = (options: string[], chosen: string) => (!chosen || options.includes(chosen) ? options : [chosen, ...options]);
  const label = (text: string, side: typeof own) => (linked ? t(`${KEY}.form.ofObject`, { label: text, object: side === own ? mine : linked }) : text);
  const numbers = (side: typeof own, chosen: string) => keep(side.columns.filter((column) => column.number).map((column) => column.name), chosen);
  // Un altro oggetto ha altre attività e altre colonne: ciò che non ha si sceglie di nuovo.
  const about = (objectType: string) => {
    const next = wordsOf(words, objectType);
    const held = (step: string) => (next.steps.includes(step) ? step : "");
    change({
      objectType, column: "", linkedColumn: "", conditions: [NO_CONDITION], linked: draft.linked === (objectType || caseName) ? "" : draft.linked,
      step: linked && draft.kind === "before" ? draft.step : held(draft.step), other: linked && draft.kind !== "before" ? draft.other : held(draft.other),
      until: linked ? draft.until : held(draft.until),
    });
  };
  const link = (type: string) => {
    const next = wordsOf(words, type || draft.objectType);
    const held = (step: string) => (next.steps.includes(step) ? step : "");
    change({ linked: type, linkedColumn: "", ...(draft.kind === "before" ? { step: held(draft.step) } : { other: held(draft.other), until: held(draft.until) }) });
  };

  return (
    <form className="sim-rule-form" onSubmit={(event) => { event.preventDefault(); if (rule && !pending) onSubmit(rule); }}>
      <label className="sim-field">
        <span>{t(`${KEY}.form.kind`)}</span>
        <select value={draft.kind} onChange={(event) => {
          const kind = event.target.value as RuleKind;
          change({ kind, times: kind === "linked_count" ? "" : draft.times || "1", ...(mayLink(kind) || mustLink(kind) ? {} : { linked: "" }) });
        }}>
          {objects.length === 0
            ? kinds.map((kind) => <option key={kind} value={kind}>{t(`${KEY}.kind.${kind}`)}</option>)
            : [false, true].map((across) => (
              <optgroup key={String(across)} label={t(`${KEY}.form.${across ? "kindsAcross" : "kindsSteps"}`)}>
                {kinds.filter((kind) => mustLink(kind) === across).map((kind) => <option key={kind} value={kind}>{t(`${KEY}.kind.${kind}`)}</option>)}
              </optgroup>
            ))}
        </select>
      </label>
      {!words.people && <p className="sim-eventlog-hint">{t(`${KEY}.form.noPeople`)}</p>}
      {(objects.length > 0 || draft.objectType || draft.linked) && (
        <div className="sim-comparison-choices">
          <Choice label={t(`${KEY}.form.object`)} value={mine} options={keep(names, mine)} onChange={(name) => about(name === caseName ? "" : name)} />
          {linkable && (
            <Choice label={t(`${KEY}.form.linked`)} value={draft.linked} options={keep(names, draft.linked).filter((name) => name !== mine)}
              empty={t(`${KEY}.form.${mustLink(draft.kind) ? "chooseObject" : "sameObject"}`)} onChange={link} />
          )}
        </div>
      )}
      <div className="sim-comparison-choices">
        {!NO_STEP.includes(draft.kind) && (
          <Choice label={label(t(`${KEY}.form.step.${draft.kind}`), ofStep)} value={draft.step} options={keep(ofStep.steps, draft.step)}
            empty={t(`${KEY}.form.${draft.kind === "linked_count" ? "wholeLife" : "chooseStep"}`)} onChange={(step) => change({ step })} />
        )}
        {two && (
          <Choice label={label(t(`${KEY}.form.other.${draft.kind}`), ofOther)} value={draft.other}
            options={keep(ofOther.steps, draft.other).filter((step) => linked || step !== draft.step)} empty={t(`${KEY}.form.chooseStep`)} onChange={(other) => change({ other })} />
        )}
        {draft.kind === "not_while" && (
          <Choice label={label(t(`${KEY}.form.until`), theirs)} value={draft.until} options={keep(theirs.steps, draft.until).filter((step) => step !== draft.other)}
            empty={t(`${KEY}.form.noUntil`)} onChange={(until) => change({ until })} />
        )}
        {linked && (draft.kind === "before" || draft.kind === "after") && (
          <label className="sim-field"><span>{t(`${KEY}.form.extent`)}</span>
            <select value={draft.every ? "all" : "any"} onChange={(event) => change({ every: event.target.value === "all" })}>
              <option value="all">{t(`${KEY}.form.extentAll`)}</option>
              <option value="any">{t(`${KEY}.form.extentAny`)}</option>
            </select>
          </label>
        )}
        {draft.kind === "linked_count" && (
          <>
            <label className="sim-field"><span>{t(`${KEY}.form.minimum`)}</span>
              <input type="number" min="1" step="1" value={draft.minimum} placeholder={t(`${KEY}.form.noMinimum`)} onChange={(event) => change({ minimum: event.target.value })} />
            </label>
            <label className="sim-field"><span>{t(`${KEY}.form.maximum`)}</span>
              <input type="number" min="1" step="1" value={draft.times} placeholder={t(`${KEY}.form.noMaximum`)} onChange={(event) => change({ times: event.target.value })} />
            </label>
          </>
        )}
        {draft.kind === "linked_amount" && (
          <>
            <Choice label={label(t(`${KEY}.form.linkedColumn`), theirs)} value={draft.linkedColumn} options={linked ? numbers(theirs, draft.linkedColumn) : []} empty={t(`${KEY}.form.chooseColumn`)} onChange={(linkedColumn) => change({ linkedColumn })} />
            <label className="sim-field"><span>{t(`${KEY}.form.operator`)}</span>
              <select value={draft.total} onChange={(event) => change({ total: event.target.value as Total })}>
                {TOTALS.map((total) => <option key={total} value={total}>{t(`${KEY}.total.${total}`)}</option>)}
              </select>
            </label>
            <Choice label={label(t(`${KEY}.form.column`), own)} value={draft.column} options={numbers(own, draft.column)} empty={t(`${KEY}.form.chooseColumn`)} onChange={(column) => change({ column })} />
            <label className="sim-field"><span>{t(`${KEY}.form.tolerance`)}</span>
              <input type="number" min="0" max="100" step="any" value={draft.tolerance} onChange={(event) => change({ tolerance: event.target.value })} />
            </label>
          </>
        )}
        {(draft.kind === "after" || draft.kind === "completed_within") && (
          <label className="sim-field"><span>{t(`${KEY}.form.withinDays`)}</span>
            <input type="number" min="0" step="any" value={draft.withinDays} placeholder={draft.kind === "after" ? t(`${KEY}.form.noLimit`) : undefined} onChange={(event) => change({ withinDays: event.target.value })} />
          </label>
        )}
        {draft.kind === "before" && !linked && (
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
        <ConditionFields key={index} condition={condition} words={own} everything={t(`${KEY}.form.${draft.objectType ? "allObjects" : "allCases"}`)} first={index === 0} onChange={(next) => setCondition(index, next)} />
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
function ConditionFields({ condition, words, everything, first, onChange }: {
  condition: ConditionDraft;
  words: Pick<RuleWords, "columns">;
  /** Che cosa vale senza condizione. */
  everything: string;
  first: boolean;
  onChange: (condition: ConditionDraft) => void;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const column = words.columns.find((item) => item.name === condition.column);
  const numeric = comparesNumbers(condition.operator);
  return (
    <>
      <div className="sim-comparison-choices">
        <Choice label={t(`${KEY}.form.${first ? "onlyIf" : "andIf"}`)} value={condition.column} options={words.columns.map((item) => item.name)} empty={first ? everything : t(`${KEY}.form.noCondition`)} onChange={(name) => onChange(conditionOn(name, words))} />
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
