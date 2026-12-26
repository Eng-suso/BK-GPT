import React from "react";
import { useTranslation } from "react-i18next";

import { ConfirmDialog } from "@/components/feedback";
import { Button } from "@/ui/button";

import { formatCount } from "../simulationResults";
import { RuleSources } from "./DeclaredRules";
import type { EventLog } from "./eventLogTypes";
import { RuleCases } from "./RuleCases";
import { RuleForm } from "./RuleForm";
import { draftFromRule, reasonWords, ruleSentence, ruleStatus } from "./ruleView";
import { OUTCOMES, type CheckedRule, type Rule, type RuleOutcome, type RuleWords } from "./rulesApi";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.rules";
const TONE = { violated: "far", unknown: "calibrate", problem: "calibrate", respected: "close", not_applicable: "none" } as const;

/** Una regola con i suoi esiti: ognuno apre i casi che lo hanno. */
export function RuleCard({ log, rule, revision, words, pending, onChange, onDelete }: {
  log: EventLog;
  rule: CheckedRule;
  revision: number;
  words: RuleWords;
  pending: boolean;
  onChange: (rule: Rule) => Promise<unknown>;
  onDelete: () => Promise<unknown>;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const lang = useLang();
  const [shown, setShown] = React.useState<RuleOutcome | null>(null);
  const [editing, setEditing] = React.useState(false);
  const [deleting, setDeleting] = React.useState(false);
  const status = ruleStatus(rule);
  const sentence = ruleSentence(t, rule.rule, i18n.language);
  const objects = Boolean(rule.rule.object_type);
  const count = (outcome: RuleOutcome) => rule.counts[outcome] ?? 0;

  if (editing) {
    return (
      <li>
        <RuleForm initial={draftFromRule(rule.rule)} words={words} pending={pending} submitLabel={t(`${KEY}.saveEdit`)} onCancel={() => setEditing(false)}
          onSubmit={(changed) => { setShown(null); void onChange(changed).then(() => setEditing(false), () => undefined); }} />
      </li>
    );
  }
  return (
    <li>
      <div className="sim-rule-head">
        <strong>{sentence}</strong>
        <span className="sim-rule-status" data-fidelity={TONE[status]}>{t(`${KEY}.status.${status}`)}</span>
      </div>
      {rule.text && <small>{t(`${KEY}.wrote`, { text: rule.text })}</small>}
      <RuleSources sources={rule.sources ?? []} />
      {rule.problem ? (
        <p className="sim-eventlog-hint">{t(`${KEY}.problem.${rule.problem.code}`, { name: rule.problem.name ?? "", object: rule.problem.object ?? "" })}</p>
      ) : (
        <>
          <div className="sim-rule-outcomes" role="group" aria-label={t(`${KEY}.${objects ? "objectOutcomes" : "outcomes"}`)}>
            {OUTCOMES.map((outcome) => (
              <button key={outcome} type="button" data-outcome={outcome} aria-pressed={shown === outcome} disabled={count(outcome) === 0} onClick={() => setShown(shown === outcome ? null : outcome)}>
                <b>{formatCount(count(outcome), lang)}</b>{" "}
                <span>{t(`${KEY}.${objects ? "objectOutcome" : "outcome"}.${outcome}`, { count: count(outcome) })}</span>
              </button>
            ))}
          </div>
          {Object.keys(rule.reasons).length > 0 && (
            <ul className="sim-rule-reasons">
              {Object.entries(rule.reasons).map(([reason, cases]) => (
                <li key={reason}>{t(objects ? `${KEY}.objects` : "simulation.eventLog.conformance.cases", { count: cases, value: formatCount(cases, lang) })}: {reasonWords(t, reason, rule.rule.object_type)}</li>
              ))}
            </ul>
          )}
          {shown && <RuleCases key={shown} log={log} revision={revision} rule={rule} outcome={shown} />}
        </>
      )}
      <div className="sim-rule-actions">
        <Button size="sm" variant="ghost" disabled={pending} onClick={() => setEditing(true)}>{t(`${KEY}.edit`)}</Button>
        <Button size="sm" variant="ghost" disabled={pending} onClick={() => setDeleting(true)}>{t(`${KEY}.delete`)}</Button>
      </div>
      <ConfirmDialog open={deleting} onOpenChange={setDeleting} title={t(`${KEY}.deleteTitle`)} description={t(`${KEY}.deleteDescription`, { sentence })} confirmLabel={t(`${KEY}.delete`)} destructive
        onConfirm={async () => { await onDelete(); }} />
    </li>
  );
}
