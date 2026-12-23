import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback/InlineNotice";
import { Button } from "@/ui/button";

import { ruleSentence } from "./eventlog/ruleView";
import { RULE_STATUSES, arrivalShift, useDownstream, useRuleEffects, type DownstreamProcess, type RuleEffect, type RuleEffectStatus } from "./scenarioEffects";
import { formatDuration } from "./simulationResults";
import type { ScenarioDelta } from "./scenarioWorkspace";

const KEY = "simulation.scenarios.effects";
const TONE: Partial<Record<RuleEffectStatus, string>> = {
  broken: "far", idle: "calibrate", condition: "calibrate", people: "calibrate", not_drawn: "calibrate", kept: "close",
};

/**
 * M7: quello che tempi e costi non dicono. Le regole del processo ricontrollate sui
 * casi simulati, e quando arrivano le pratiche ai processi che vengono dopo.
 */
export function ScenarioEffects({ bpmnModelId, scenarioId, todayRunId, runId, cycle }: {
  bpmnModelId: string;
  scenarioId: number;
  todayRunId: number;
  runId: number;
  cycle: ScenarioDelta | null;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const locale = i18n.language?.startsWith("it") ? "it" : "en";
  const rules = useRuleEffects(bpmnModelId, scenarioId, todayRunId, runId);
  const downstream = useDownstream(bpmnModelId);
  const failed = [rules, downstream].filter((query) => query.isError);
  const shift = arrivalShift(cycle);
  // Prima cio' che chiede attenzione; le regole rispettate stanno in una riga sola.
  const ordered = [...rules.data ?? []].sort((a, b) => RULE_STATUSES.indexOf(a.status) - RULE_STATUSES.indexOf(b.status));
  const open = ordered.filter((rule) => rule.status !== "kept");
  const kept = ordered.filter((rule) => rule.status === "kept");

  return (
    <div className="grid gap-3 text-xs" data-sim-scenario-effects>
      {failed.length > 0 && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)}
          action={<Button size="sm" variant="outline" onClick={() => failed.forEach((query) => void query.refetch())}>{t(`${KEY}.retry`)}</Button>} />
      )}
      {rules.data && (
        <section className="grid gap-1.5" aria-label={t(`${KEY}.rules`)}>
          <h5 className="font-semibold text-foreground">{t(`${KEY}.rules`)}</h5>
          {rules.data.length === 0 ? <p className="text-muted-foreground">{t(`${KEY}.noRules`)}</p> : (
            <>
              {open.length > 0 && <RuleList rules={open} locale={locale} />}
              {kept.length > 0 && <details>
                <summary className="cursor-pointer font-medium">{t(open.length ? `${KEY}.kept` : `${KEY}.allKept`, { count: kept.length })}</summary>
                <div className="mt-1.5"><RuleList rules={kept} locale={locale} /></div>
              </details>}
            </>
          )}
        </section>
      )}
      {downstream.data && (
        <section className="grid gap-1.5" aria-label={t(`${KEY}.downstream`)}>
          <h5 className="font-semibold text-foreground">{t(`${KEY}.downstream`)}</h5>
          {downstream.data.length === 0 ? <p className="text-muted-foreground">{t(`${KEY}.noDownstream`)}</p> : (
            <>
              <ul className="sim-rules">
                {downstream.data.map((process) => <DownstreamLine key={process.process_id} process={process} shift={shift} lang={locale} />)}
              </ul>
              {shift !== null && <p className="text-muted-foreground">{t(`${KEY}.assumption`)}</p>}
            </>
          )}
        </section>
      )}
    </div>
  );
}

function RuleList({ rules, locale }: { rules: RuleEffect[]; locale: string }) {
  return <ul className="sim-rules">{rules.map((rule) => <RuleLine key={rule.id} rule={rule} locale={locale} />)}</ul>;
}

function RuleLine({ rule, locale }: { rule: RuleEffect; locale: string }) {
  const { t } = useTranslation("process");
  const number = (value: number | null) => (value ?? 0).toLocaleString(locale);
  return (
    <li data-status={rule.status}>
      <div className="sim-rule-head">
        <strong>{ruleSentence(t, rule.rule, locale)}</strong>
        <span className="sim-rule-status" data-fidelity={TONE[rule.status]}>{t(`${KEY}.status.${rule.status}`)}</span>
      </div>
      <small>{t(`${KEY}.detail.${rule.status}`, {
        after: number(rule.proposed_violated), cases: number(rule.proposed_cases),
        before: number(rule.today_violated), casesToday: number(rule.today_cases),
        column: rule.rule.when?.column ?? "",
      })}</small>
    </li>
  );
}

function DownstreamLine({ process, shift, lang }: { process: DownstreamProcess; shift: number | null; lang: "it" | "en" }) {
  const { t } = useTranslation("process");
  // Chi comincia prima che questo processo finisca non aspetta la sua fine: un anticipo non lo tocca.
  const none = process.after === 0;
  const text = shift === null ? t(`${KEY}.shift.unclear`)
    : none ? t(`${KEY}.shift.none`)
    : t(`${KEY}.shift.${shift < 0 ? "earlier" : "later"}`, { time: formatDuration(Math.abs(shift), lang) });
  return (
    <li>
      <div className="sim-rule-head">
        <strong>{process.name}</strong>
        {process.steps > 1 && <span className="text-muted-foreground">{t(`${KEY}.after`, { name: process.from_name })}</span>}
      </div>
      <span>{text}</span>
      {shift !== null && !none && <small>
        {t(`${KEY}.reach`, { after: process.after.toLocaleString(lang), linked: process.linked.toLocaleString(lang) })}
        {process.wait && <> {t(`${KEY}.wait`, { time: formatDuration(process.wait.typical, lang) })}</>}
      </small>}
    </li>
  );
}
