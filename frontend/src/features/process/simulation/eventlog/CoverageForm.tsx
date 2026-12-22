import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { Button } from "@/ui/button";

const KEY = "simulation.eventLog.coverage";

/** Il periodo da analizzare: proposto senza le date isolate, deciso dal consulente. */
export function CoverageForm({ since, until, usualStart, usualEnd, suggested, pending, onApply }: {
  since: string;
  until: string;
  usualStart: string;
  usualEnd: string;
  /** Il log ha date lontane dal resto: la scelta si apre da sola. */
  suggested: boolean;
  pending: boolean;
  onApply: (period: { since: string; until: string }) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const chosen = Boolean(since || until);
  const [from, setFrom] = React.useState(chosen ? since : usualStart);
  const [to, setTo] = React.useState(chosen ? until : usualEnd);
  const reversed = Boolean(from && to && from > to);
  return (
    <details className="sim-eventlog-advanced" open={suggested || chosen}>
      <summary>{t(`${KEY}.title`)}</summary>
      <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
      <div className="sim-comparison-choices">
        <label className="sim-field"><span>{t(`${KEY}.from`)}</span><input type="date" value={from} onChange={(event) => setFrom(event.target.value)} /></label>
        <label className="sim-field"><span>{t(`${KEY}.to`)}</span><input type="date" value={to} onChange={(event) => setTo(event.target.value)} /></label>
      </div>
      {reversed && <InlineNotice tone="warning" title={t(`${KEY}.reversed`)} />}
      <div className="sim-eventlog-actions">
        {chosen && <Button size="sm" variant="ghost" disabled={pending} onClick={() => onApply({ since: "", until: "" })}>{t(`${KEY}.clear`)}</Button>}
        <Button size="sm" variant="outline" disabled={pending || reversed || (!from && !to)} onClick={() => onApply({ since: from, until: to })}>
          {pending ? t("simulation.eventLog.applying") : t(`${KEY}.apply`)}
        </Button>
      </div>
    </details>
  );
}
