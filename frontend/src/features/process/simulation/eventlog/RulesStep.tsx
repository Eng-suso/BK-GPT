import React from "react";
import { useTranslation } from "react-i18next";

import { ConfirmDialog, InlineNotice } from "@/components/feedback";
import { HttpError, httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount } from "../simulationResults";
import { ConcludedCases } from "./ConcludedCases";
import { DeclaredRules, RuleSources } from "./DeclaredRules";
import { useLang } from "./useLang";
import type { EventLog } from "./eventLogTypes";
import { RuleCases } from "./RuleCases";
import { RuleComposer } from "./RuleComposer";
import { RuleForm } from "./RuleForm";
import { draftFromRule, reasonWords, ruleSentence, ruleStatus } from "./ruleView";
import { OUTCOMES, type CheckedRule, type DeclaredRule, type Rule, type RuleOutcome, type RuleWords, type SavedRule } from "./rulesApi";
import { useCompliance, useRuleWords, useSaveRules } from "./useRules";

const KEY = "simulation.eventLog.rules";

/**
 * Le regole del cliente controllate caso per caso, senza bisogno di un disegno. Quattro
 * esiti: rispettata, violata, non si puo' sapere (e perche'), non riguarda. Le regole
 * restano sul processo e valgono anche sul prossimo file.
 */
export function RulesStep({ log, onNext }: { log: EventLog; onNext: () => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const check = useCompliance(log);
  const words = useRuleWords(log);
  const save = useSaveRules(log);
  const result = check.data ?? null;
  const pending = save.isPending || check.isFetching;
  const failed = check.isError ? check : words.isError ? words : null;

  // La frase di una fonte da interpretare: la regola conserva la fonte finché la frase è quella.
  const [asked, setAsked] = React.useState<DeclaredRule | null>(null);

  const store = (rules: SavedRule[], finals: { closedBy?: string[]; endings?: Record<string, string[]> } = {}) =>
    save.mutateAsync({ revision: result?.revision ?? 0, closedBy: finals.closedBy ?? null, endings: finals.endings ?? null, rules });
  // Una regola uguale a una gia' salvata non si aggiunge: il server ne tiene una.
  const repeated = save.isSuccess && save.data.rules.length < save.variables.rules.length;
  const saved = result?.rules ?? [];

  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.rules")} aria-busy={pending || undefined}>
      <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
      {failed && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)}
          action={<Button size="sm" variant="outline" onClick={() => void failed.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(failed.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {(!result || !words.data) && !failed && <Skeleton className="h-24 w-full" />}
      {result && words.data && (
        <>
          <DeclaredRules log={log} saved={saved} pending={pending} onInterpret={setAsked}
            onAdd={({ rule, sources }) => { if (rule) void store([...saved, { id: crypto.randomUUID(), text: "", rule, sources }]).catch(() => undefined); }} />
          <RuleComposer key={asked?.sentence ?? ""} asked={asked?.sentence ?? ""} eventLogId={log.id} words={words.data} pending={pending}
            onSave={(rules, text) => store([...saved, ...rules.map((rule) => ({ id: crypto.randomUUID(), text, rule, sources: asked && text === asked.sentence ? asked.sources : [] }))]).then(() => setAsked(null))} />
          {save.isError && (
            <InlineNotice tone="error" title={t(`${KEY}.saveFailed`)}
              action={save.error instanceof HttpError && save.error.status === 409
                ? <Button size="sm" variant="outline" onClick={() => { save.reset(); void check.refetch(); }}>{t(`${KEY}.reload`)}</Button>
                : undefined}>
              {httpErrorMessage(save.error, t(`${KEY}.saveFailed`))}
            </InlineNotice>
          )}
          <div aria-live="polite">{repeated && <InlineNotice title={t(`${KEY}.repeated`)}>{t(`${KEY}.repeatedHint`)}</InlineNotice>}</div>
          {saved.length === 0 ? <p className="sim-eventlog-hint">{t(`${KEY}.empty`)}</p> : (
            <>
              <h3 className="sim-eventlog-title">{t(`${KEY}.list`)}</h3>
              <ul className="sim-rules">
                {saved.map((rule) => (
                  <RuleCard key={rule.id} log={log} rule={rule} revision={result.revision} words={words.data} pending={pending}
                    onChange={(changed) => store(saved.map((item) => (item.id === rule.id ? { ...item, text: "", rule: changed } : item)))}
                    onDelete={() => store(saved.filter((item) => item.id !== rule.id))} />
                ))}
              </ul>
              <ConcludedCases report={result} note={t(`${KEY}.onlyConcluded`)} disabled={pending} onChange={(closedBy) => store(saved, { closedBy }).catch(() => undefined)} />
              {(result.objects ?? []).map((one) => (
                <ConcludedCases key={one.name} object={one.name} report={{ ...one, cases: one.objects }} note={t(`${KEY}.onlyConcludedObjects`)} disabled={pending}
                  onChange={(steps) => store(saved, { endings: { ...result.endings, [one.name]: steps } }).catch(() => undefined)} />
              ))}
            </>
          )}
        </>
      )}
      <div className="sim-eventlog-actions"><Button size="sm" onClick={onNext}>{t("simulation.eventLog.next")}</Button></div>
    </section>
  );
}

const TONE = { violated: "far", unknown: "calibrate", problem: "calibrate", respected: "close", not_applicable: "none" } as const;

function RuleCard({ log, rule, revision, words, pending, onChange, onDelete }: {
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
