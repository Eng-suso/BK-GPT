import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { HttpError, httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { ConcludedCases } from "./ConcludedCases";
import { DeclaredRules } from "./DeclaredRules";
import type { EventLog } from "./eventLogTypes";
import { RuleCard } from "./RuleCard";
import { RuleComposer } from "./RuleComposer";
import type { DeclaredRule, SavedRule } from "./rulesApi";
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
