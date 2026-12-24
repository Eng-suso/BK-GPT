import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";

import { formatCount, formatDuration, formatPercent } from "../simulationResults";
import { Choice } from "./ConcludedCases";
import type { DiagnosticChoices, Diagnostics } from "./eventLogTypes";
import { Several } from "./Several";
import { useEventLogDiagnostics } from "./useEventLogImport";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.diagnostics";
const MAX_COLUMNS = 3;

/** Dove guardare per primo: gli scostamenti che allungano di piu' i casi, e le attivita' che si fanno a lotti. */
export function LogDiagnostics({ eventLogId, mappedAt, closedBy }: { eventLogId: string; mappedAt: string | null; closedBy: string[] }): React.JSX.Element {
  const { t } = useTranslation("process");
  const [choices, setChoices] = React.useState<Omit<DiagnosticChoices, "closedBy">>({ sharedBy: "", groupBy: [] });
  const query = useEventLogDiagnostics(eventLogId, mappedAt, { ...choices, closedBy });
  const result = query.data;
  return (
    <>
      <div className="sim-comparison-part sim-segment-times" role="group" aria-label={t(`${KEY}.title`)} aria-busy={query.isFetching || undefined}>
        <h3 className="sim-eventlog-title">{t(`${KEY}.title`)}</h3>
        <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
        {query.isError && (
          <InlineNotice tone="error" title={t(`${KEY}.failed`)}
            action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
            {httpErrorMessage(query.error, t(`${KEY}.failed`))}
          </InlineNotice>
        )}
        {result && result.segment_columns.length > 0 && (
          <div className="sim-comparison-choices">
            <Several names={choices.groupBy} max={MAX_COLUMNS} options={result.segment_columns} label={t(`${KEY}.segment`)} more={t(`${KEY}.segmentMore`)}
              onChange={(groupBy) => setChoices((current) => ({ ...current, groupBy }))} />
          </div>
        )}
        {result && <Deviations deviations={result.deviations} />}
      </div>
      {result && result.recurrences.length > 0 && (
        <div className="sim-comparison-part" role="group" aria-label={t(`${KEY}.batches`)} aria-busy={query.isFetching || undefined}>
          <h3 className="sim-eventlog-title">{t(`${KEY}.batches`)}</h3>
          <p className="sim-eventlog-hint">{t(`${KEY}.batchesHint`)}</p>
          {result.shared_columns.length > 0 && (
            <Choice label={t(`${KEY}.shared`)} value={choices.sharedBy} options={result.shared_columns} empty={t(`${KEY}.sharedNone`)}
              onChange={(sharedBy) => setChoices((current) => ({ ...current, sharedBy }))} />
          )}
          <Recurrences recurrences={result.recurrences} />
        </div>
      )}
    </>
  );
}

function Deviations({ deviations }: { deviations: Diagnostics["deviations"] }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  if (deviations.length === 0) return <p className="sim-eventlog-hint">{t(`${KEY}.none`)}</p>;
  return (
    <div className="sim-comparison-scroll" role="region" aria-label={t(`${KEY}.title`)} tabIndex={0}>
      <table className="sim-gap-table">
        <thead><tr><th scope="col">{t(`${KEY}.deviation`)}</th><th scope="col">{t(`${KEY}.cases`)}</th><th scope="col">{t(`${KEY}.extra`)}</th></tr></thead>
        <tbody>
          {deviations.map((item) => (
            <tr key={`${item.kind}${item.activity}`}>
              <th scope="row">{t(`${KEY}.${item.kind}`, { activity: item.activity })}</th>
              <td>{formatCount(item.cases, lang)}<small>{formatPercent(item.share)}</small></td>
              <td>+{formatDuration(item.extra, lang)}{item.segments !== null && <small>{t(`${KEY}.segments`, { count: item.segments })}</small>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Recurrences({ recurrences }: { recurrences: Diagnostics["recurrences"] }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  // Il 5 gennaio 2026 e' un lunedi'.
  const weekday = (day: number) => new Intl.DateTimeFormat(lang, { weekday: "long", timeZone: "UTC" }).format(Date.UTC(2026, 0, 5 + day));
  return (
    <div className="sim-comparison-scroll" role="region" aria-label={t(`${KEY}.batches`)} tabIndex={0}>
      <table className="sim-gap-table">
        <thead>
          <tr>{["activity", "batched", "size", "every", "weekday"].map((name) => <th key={name} scope="col">{t(`${KEY}.${name}`)}</th>)}</tr>
        </thead>
        <tbody>
          {recurrences.map((item) => {
            const top = item.weekdays.indexOf(Math.max(...item.weekdays));
            return (
              <tr key={item.activity}>
                <th scope="row">
                  {item.activity}
                  <small>{t(`${KEY}.executions`, { count: item.executions, value: formatCount(item.executions, lang) })}</small>
                  {item.distinct !== null && <small>{t(`${KEY}.distinct`, { value: formatCount(item.distinct, lang) })}</small>}
                </th>
                {item.day_only ? <td colSpan={3}><small>{t(`${KEY}.dayOnly`)}</small></td> : (
                  <>
                    <td>{formatPercent(item.batched_share)}</td>
                    <td>{item.batch_size === null ? "—" : formatCount(item.batch_size, lang)}</td>
                    <td>{item.batch_every === null ? "—" : formatDuration(item.batch_every, lang)}</td>
                  </>
                )}
                <td>{weekday(top)}<small>{formatPercent(item.weekdays[top] ?? 0)}</small></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
