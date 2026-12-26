import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Textarea } from "@/ui/textarea";

import { RuleForm } from "./RuleForm";
import { draftFromRule, EMPTY_RULE, ruleSentence } from "./ruleView";
import type { Rule, RuleWords } from "./rulesApi";
import { useInterpretRule } from "./useRules";

const KEY = "simulation.eventLog.rules";
const MAX_SENTENCE = 400;

type Proposal = { id: string; rule: Rule };

/**
 * Una regola si scrive a parole o si compone con le scelte. La frase tradotta non si
 * salva da sola: il consulente la rilegge come verra' controllata, la corregge, la conferma.
 */
export function RuleComposer({ asked: initial = "", eventLogId, words, pending, onSave }: {
  /** Una frase già scritta in una fonte, da interpretare. */
  asked?: string;
  eventLogId: string;
  words: RuleWords;
  pending: boolean;
  /** Risolve a salvataggio riuscito. */
  onSave: (rules: Rule[], text: string) => Promise<unknown>;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const [sentence, setSentence] = React.useState(initial);
  const [proposals, setProposals] = React.useState<Proposal[]>([]);
  const [editing, setEditing] = React.useState<string | null>(null);
  const [byHand, setByHand] = React.useState(false);
  const interpret = useInterpretRule(eventLogId);
  const fieldId = React.useId();
  const trimmed = sentence.trim();
  const asked = interpret.variables ?? "";
  const leftOut = interpret.data?.not_understood ?? null;

  const read = (event: React.SyntheticEvent) => {
    event.preventDefault();
    if (!trimmed || interpret.isPending) return;
    setProposals([]);
    setEditing(null);
    interpret.mutate(trimmed, { onSuccess: ({ rules }) => setProposals(rules.map((rule) => ({ id: crypto.randomUUID(), rule }))) });
  };
  const clear = () => { setProposals([]); setEditing(null); interpret.reset(); };
  // Un errore di salvataggio lo mostra il passo: qui la proposta resta, per riprovare.
  const save = (rules: Rule[], text: string, done: () => void) => void onSave(rules, text).then(done, () => undefined);

  return (
    <div className="sim-comparison-part">
      <form className="sim-rule-form" onSubmit={read}>
        <label htmlFor={fieldId} className="sim-eventlog-title">{t(`${KEY}.write`)}</label>
        <Textarea
          id={fieldId}
          autoFocus={initial !== ""}
          rows={2}
          maxLength={MAX_SENTENCE}
          value={sentence}
          placeholder={t(`${KEY}.placeholder`)}
          aria-describedby={`${fieldId}-hint`}
          onChange={(event) => setSentence(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) read(event); }}
        />
        <p id={`${fieldId}-hint`} className="sim-eventlog-hint">{t(`${KEY}.writeHint`)}</p>
        <div className="sim-eventlog-actions">
          {!byHand && <Button type="button" size="sm" variant="outline" onClick={() => setByHand(true)}>{t(`${KEY}.byHand`)}</Button>}
          <Button type="submit" size="sm" disabled={!trimmed || interpret.isPending}>{interpret.isPending ? t(`${KEY}.reading`) : t(`${KEY}.read`)}</Button>
        </div>
      </form>

      {interpret.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.readFailed`)}>{httpErrorMessage(interpret.error, t(`${KEY}.readFailed`))}</InlineNotice>
      )}
      {leftOut && (
        <InlineNotice tone="warning" title={t(`${KEY}.leftOut`, { text: leftOut })}>{t(`${KEY}.leftOutHint`)}</InlineNotice>
      )}
      {proposals.length > 0 && (
        <section className="sim-rule-proposal" aria-label={t(`${KEY}.understood`)}>
          <strong role="status">{t(`${KEY}.understood`)}</strong>
          <ul>
            {proposals.map(({ id, rule }) => (
              <li key={id}>
                {editing === id ? (
                  <RuleForm initial={draftFromRule(rule)} words={words} pending={pending} submitLabel={t(`${KEY}.confirmEdit`)} onCancel={() => setEditing(null)}
                    onSubmit={(edited) => { setProposals((current) => current.map((item) => (item.id === id ? { ...item, rule: edited } : item))); setEditing(null); }} />
                ) : (
                  <>
                    <p>{ruleSentence(t, rule, i18n.language)}</p>
                    <div className="sim-rule-actions">
                      <Button size="sm" variant="ghost" onClick={() => setEditing(id)}>{t(`${KEY}.edit`)}</Button>
                      {proposals.length > 1 && <Button size="sm" variant="ghost" onClick={() => setProposals((current) => current.filter((item) => item.id !== id))}>{t(`${KEY}.drop`)}</Button>}
                    </div>
                  </>
                )}
              </li>
            ))}
          </ul>
          <div className="sim-eventlog-actions">
            <Button size="sm" variant="ghost" onClick={clear}>{t(`${KEY}.discard`)}</Button>
            <Button size="sm" disabled={pending || editing !== null} onClick={() => save(proposals.map(({ rule }) => rule), asked, () => { clear(); setSentence(""); })}>
              {t(`${KEY}.save`, { count: proposals.length })}
            </Button>
          </div>
        </section>
      )}
      {byHand && (
        <section className="sim-rule-proposal" aria-label={t(`${KEY}.byHand`)}>
          <strong>{t(`${KEY}.byHand`)}</strong>
          <RuleForm initial={EMPTY_RULE} words={words} pending={pending} submitLabel={t(`${KEY}.save`, { count: 1 })} onCancel={() => setByHand(false)} onSubmit={(rule) => save([rule], "", () => setByHand(false))} />
        </section>
      )}
    </div>
  );
}
