import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback/InlineNotice";
import { Button } from "@/ui/button";

import { arrivalShift, byAttention, downstreamWords, ruleWords, shiftNote, useDownstream, useRuleEffects, type DownstreamProcess, type RuleEffect, type RuleEffectStatus } from "./scenarioEffects";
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
  const rules = useRuleEffects({ bpmnModelId, scenarioId, todayRunId, runId });
  const downstream = useDownstream(bpmnModelId);
  const failed = [rules, downstream].filter((query) => query.isError);
  const shift = arrivalShift(cycle);
  // Prima cio' che chiede attenzione; le regole rispettate stanno in una riga sola.
  const ordered = byAttention(rules.data ?? []);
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
              {shift !== null && <p className="text-muted-foreground">{shiftNote(t, cycle)}</p>}
            </>
          )}
        </section>
      )}
    </div>
  );
}

function RuleList({ rules, locale }: { rules: RuleEffect[]; locale: "it" | "en" }) {
  return <ul className="sim-rules">{rules.map((rule) => <RuleLine key={rule.id} rule={rule} locale={locale} />)}</ul>;
}

function RuleLine({ rule, locale }: { rule: RuleEffect; locale: "it" | "en" }) {
  const { t } = useTranslation("process");
  const words = ruleWords(t, rule, locale);
  return (
    <li data-status={rule.status}>
      <div className="sim-rule-head">
        <strong>{words.sentence}</strong>
        <span className="sim-rule-status" data-fidelity={TONE[rule.status]}>{words.status}</span>
      </div>
      <small>{words.detail}</small>
    </li>
  );
}

function DownstreamLine({ process, shift, lang }: { process: DownstreamProcess; shift: number | null; lang: "it" | "en" }) {
  const { t } = useTranslation("process");
  const words = downstreamWords(t, process, shift, lang);
  return (
    <li>
      <div className="sim-rule-head">
        <strong>{process.name}</strong>
        {words.via && <span className="text-muted-foreground">{words.via}</span>}
      </div>
      <span>{words.shift}</span>
      {words.detail && <small>{words.detail}</small>}
    </li>
  );
}
