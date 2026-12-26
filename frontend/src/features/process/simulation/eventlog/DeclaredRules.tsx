import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { Button } from "@/ui/button";

import type { EventLog } from "./eventLogTypes";
import { ruleSentence } from "./ruleView";
import type { DeclaredRule, RuleSource, SavedRule } from "./rulesApi";
import { useDeclaredRules } from "./useRules";

const KEY = "simulation.eventLog.rules";

/**
 * Le regole emerse da interviste e documenti. Una quantità dichiarata è già una regola e si aggiunge;
 * una frase passa dall'interpretazione, come quelle scritte dal consulente.
 */
export function DeclaredRules({ log, saved, pending, onAdd, onInterpret }: {
  log: EventLog;
  saved: SavedRule[];
  pending: boolean;
  onAdd: (declared: DeclaredRule) => void;
  onInterpret: (declared: DeclaredRule) => void;
}): React.JSX.Element | null {
  const { t, i18n } = useTranslation("process");
  const query = useDeclaredRules(log);
  if (query.isError) {
    return (
      <InlineNotice tone="error" title={t(`${KEY}.declaredFailed`)}
        action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>} />
    );
  }
  const left = (query.data ?? []).filter((one) => !saved.some((rule) => isFrom(rule, one)));
  if (left.length === 0) return null;
  return (
    <section className="sim-comparison-part" aria-label={t(`${KEY}.declared`)}>
      <h3 className="sim-eventlog-title">{t(`${KEY}.declared`)}</h3>
      <p className="sim-eventlog-hint">{t(`${KEY}.declaredHint`)}</p>
      <ul className="sim-rules">
        {left.map((one, index) => {
          const sentence = one.rule ? ruleSentence(t, one.rule, i18n.language) : (one.sentence ?? "");
          return (
            <li key={`${index} ${sentence}`}>
              <strong>{sentence}</strong>
              <RuleSources sources={one.sources} />
              <div className="sim-rule-actions">
                <Button size="sm" variant="ghost" disabled={pending} aria-label={`${t(`${KEY}.${one.rule ? "declaredAdd" : "read"}`)}: ${sentence}`} onClick={() => (one.rule ? onAdd(one) : onInterpret(one))}>
                  {t(`${KEY}.${one.rule ? "declaredAdd" : "read"}`)}
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Se la regola salvata è quella dichiarata, anche con altri limiti. Una frase sola può dichiararne più d'una. */
function isFrom({ text, rule, sources = [] }: SavedRule, declared: DeclaredRule): boolean {
  if (!sources.some((source) => declared.sources.some(({ quote }) => quote === source.quote))) return false;
  if (!declared.rule) return text === declared.sentence;
  return !text && (rule.object_type ?? null) === (declared.rule.object_type ?? null) && rule.linked?.type === declared.rule.linked?.type;
}

/** Le frasi da cui viene una regola, con la fonte e chi le ha dette. */
export function RuleSources({ sources }: { sources: RuleSource[] }): React.JSX.Element | null {
  const { t } = useTranslation("process");
  if (sources.length === 0) return null;
  return (
    <ul className="sim-rule-sources" aria-label={t(`${KEY}.sources`)}>
      {sources.map((one, index) => (
        <li key={index}><q>{one.quote}</q> <span>{[one.source, one.said_by].filter(Boolean).join(" · ")}</span></li>
      ))}
    </ul>
  );
}
