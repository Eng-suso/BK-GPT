import React from "react";
import { useTranslation } from "react-i18next";

import { StatTile } from "@/components/data";
import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount, formatDuration, formatPercent } from "../simulationResults";
import { usePerformers, WHO, type Performers, type Who } from "./changesApi";
import { Choice } from "./ConcludedCases";
import type { EventLog } from "./eventLogTypes";
import type { Spread } from "./performanceApi";
import { PERFORMERS, type Performer, type SavedPerformers } from "./rulesApi";
import { SaveFailed } from "./SaveFailed";
import { useLang } from "./useLang";
import { unchanged, useCompliance, useSaveRules } from "./useRules";

const KEY = "simulation.eventLog.performers";
const SHOWN = 12;

/** Il lavoro di persone, bot e AI: il tipo lo dice il file o il consulente, mai il nome da solo. */
export function PerformersStep({ log, onNext }: { log: EventLog; onNext: () => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const [column, setColumn] = React.useState("");
  const query = usePerformers(log, column);
  const rules = useCompliance(log);
  const save = useSaveRules(log);
  const result = query.data ?? null;
  const failed = query.isError ? query : rules.isError ? rules : null;
  const pending = save.isPending || query.isFetching || !rules.data;
  const store = (performers: SavedPerformers) => {
    if (rules.data) save.mutate({ ...unchanged(rules.data), performers }, { onSuccess: () => setColumn("") });
  };
  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.performers")} aria-busy={pending || undefined}>
      <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
      {failed && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)} action={<Button size="sm" variant="outline" onClick={() => void failed.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(failed.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      <SaveFailed save={save} onReload={() => { void rules.refetch(); void query.refetch(); }} />
      {!result && !query.isError && <div role="status"><p className="sim-eventlog-hint">{t(`${KEY}.loading`)}</p><Skeleton className="h-24 w-full" /></div>}
      {result && (
        <>
          {result.columns.length === 0 && !result.column && <InlineNotice title={t(`${KEY}.noColumn`)}>{t(`${KEY}.noColumnHint`)}</InlineNotice>}
          {(result.columns.length > 0 || result.column) && (
            <Kinds key={`${result.column}|${JSON.stringify(result.saved)}`} result={result} pending={pending} onColumn={setColumn} onSave={store} />
          )}
          {result.kinds.some((one) => one.who !== "nobody") && (
            <>
              <Work result={result} />
              <Handovers result={result} />
              <Trend result={result} />
            </>
          )}
        </>
      )}
      <div className="sim-eventlog-actions"><Button size="sm" onClick={onNext}>{t("simulation.eventLog.next")}</Button></div>
    </section>
  );
}

/** Di che tipo è ogni esecutore: la proposta dal nome si vede, ma vale solo salvata. */
function Kinds({ result, pending, onColumn, onSave }: { result: Performers; pending: boolean; onColumn: (column: string) => void; onSave: (performers: SavedPerformers) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const { saved } = result;
  const [draft, setDraft] = React.useState(saved);
  const [all, setAll] = React.useState(false);
  const proposals = result.values.filter((one) => one.proposed && !draft[one.name]);
  const same = Object.keys(draft).length === Object.keys(saved).length && Object.entries(draft).every(([name, kind]) => saved[name] === kind);
  const choose = (name: string, kind: string) => {
    const others = Object.fromEntries(Object.entries(draft).filter(([other]) => other !== name));
    setDraft(kind ? { ...others, [name]: kind as Performer } : others);
  };
  return (
    <form className="sim-comparison-part" onSubmit={(event) => { event.preventDefault(); if (!pending && result.column) onSave({ column: result.resource ? null : result.column, kinds: draft }); }}>
      <h4 id="performer-kinds" className="sim-eventlog-title">{t(`${KEY}.kinds`)}</h4>
      <p className="sim-eventlog-hint">{t(`${KEY}.kindsHint`)}</p>
      <Choice label={t(`${KEY}.columnChoice`)} value={result.column ?? ""} options={[...new Set([...(result.column ? [result.column] : []), ...result.columns])]}
        empty={result.column ? undefined : t("simulation.eventLog.comparison.chooseColumn")} disabled={pending} onChange={onColumn} />
      {result.values.length > 0 && (
        <>
          {proposals.length > 0 && (
            <InlineNotice title={t(`${KEY}.proposals`, { count: proposals.length, value: formatCount(proposals.length, lang) })}
              action={<Button type="button" size="sm" variant="outline" onClick={() => setDraft({ ...draft, ...Object.fromEntries(proposals.map((one) => [one.name, one.proposed as Performer])) })}>{t(`${KEY}.accept`)}</Button>}>
              {proposals.slice(0, 5).map((one) => `${one.name} (${t(`${KEY}.who.${one.proposed}`)})`).join(", ")}{proposals.length > 5 && "…"}
            </InlineNotice>
          )}
          <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="performer-kinds">
            <table className="sim-gap-table">
              <thead><tr>{(["performer", "events", "kind"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}</th>)}</tr></thead>
              <tbody>
                {result.values.slice(0, all ? undefined : SHOWN).map((one) => (
                  <tr key={one.name}>
                    <th scope="row">{one.name}</th>
                    <td>{formatCount(one.events, lang)}</td>
                    <td>
                      <div className="sim-field">
                        <select aria-label={t(`${KEY}.kindOf`, { name: one.name })} value={draft[one.name] ?? ""} disabled={pending} onChange={(event) => choose(one.name, event.target.value)}>
                          <option value="">{t(`${KEY}.who.unknown`)}</option>
                          {PERFORMERS.map((kind) => <option key={kind} value={kind}>{t(`${KEY}.who.${kind}`)}</option>)}
                        </select>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!all && result.values.length > SHOWN && <div><Button type="button" size="sm" variant="ghost" onClick={() => setAll(true)}>{t(`${KEY}.showAll`, { value: formatCount(result.values.length, lang) })}</Button></div>}
          {result.other_values > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.otherValues`, { count: result.other_values, value: formatCount(result.other_values, lang) })}</p>}
          <div className="sim-eventlog-actions"><Button type="submit" size="sm" variant="outline" disabled={pending || same}>{t(`${KEY}.save`)}</Button></div>
        </>
      )}
    </form>
  );
}

function Time({ spread }: { spread: Spread | null }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  if (!spread) return <span className="sim-gap-missing">{t("simulation.eventLog.performance.basis.none")}</span>;
  return <>{formatDuration(spread.typical, lang)}<small>{t("simulation.eventLog.performance.p90", { value: formatDuration(spread.p90, lang) })}</small></>;
}

function Work({ result }: { result: Performers }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  return (
    <div className="sim-comparison-part">
      <h4 id="performer-work" className="sim-eventlog-title">{t(`${KEY}.work`)}</h4>
      <div className="sim-eventlog-tiles">
        {result.kinds.map((one) => <StatTile key={one.who} label={t(`${KEY}.who.${one.who}`)} value={formatPercent(one.events / Math.max(1, result.events))} hint={t(`${KEY}.eventsOf`, { count: one.events, value: formatCount(one.events, lang) })} />)}
      </div>
      <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="performer-work">
        <table className="sim-gap-table">
          <thead>
            <tr>
              <th scope="col">{t(`${KEY}.column.kind`)}</th><th scope="col">{t(`${KEY}.column.performers`)}</th>
              {(["waiting", "processing"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}<small>{t("simulation.eventLog.comparison.median")}</small></th>)}
            </tr>
          </thead>
          <tbody>
            {result.kinds.map((one) => (
              <tr key={one.who}>
                <th scope="row">{t(`${KEY}.who.${one.who}`)}
                  {one.activities.length > 0 && <small>{t(`${KEY}.mainActivities`, { names: one.activities.slice(0, 3).map(({ activity, events }) => `${activity} (${formatCount(events, lang)})`).join(", ") })}</small>}
                </th>
                <td>{one.who === "nobody" ? "–" : formatCount(one.performers, lang)}</td>
                <td><Time spread={one.waiting} /></td>
                <td><Time spread={one.processing} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="sim-eventlog-hint">{t(`${KEY}.workHint`, { count: result.events, value: formatCount(result.events, lang) })}</p>
    </div>
  );
}

function Handovers({ result }: { result: Performers }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  return (
    <div className="sim-comparison-part">
      <h4 id="performer-handovers" className="sim-eventlog-title">{t(`${KEY}.handovers`)}</h4>
      {result.handovers.length === 0 ? <p className="sim-eventlog-hint">{t(`${KEY}.noHandovers`)}</p> : (
        <>
          <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="performer-handovers">
            <table className="sim-gap-table">
              <thead><tr><th scope="col">{t(`${KEY}.column.handover`)}</th><th scope="col">{t(`${KEY}.column.times`)}</th><th scope="col">{t(`${KEY}.column.waiting`)}<small>{t("simulation.eventLog.comparison.median")}</small></th></tr></thead>
              <tbody>
                {result.handovers.map((one) => (
                  <tr key={`${one.before}|${one.after}`}>
                    <th scope="row">{t(`${KEY}.who.${one.before}`)} → {t(`${KEY}.who.${one.after}`)}</th>
                    <td>{formatCount(one.times, lang)}</td><td><Time spread={one.waiting} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="sim-eventlog-hint">{t(`${KEY}.handoversHint`)}</p>
        </>
      )}
    </div>
  );
}

function Trend({ result }: { result: Performers }): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const lang = useLang();
  const day = new Intl.DateTimeFormat(i18n.language, { timeZone: "UTC", ...(result.step === "month" ? { month: "short", year: "numeric" } : { dateStyle: "medium" }) });
  const kinds: Who[] = WHO.filter((who) => result.kinds.some((one) => one.who === who));
  return (
    <div className="sim-comparison-part">
      <h4 id="performer-trend" className="sim-eventlog-title">{t(`${KEY}.trend.${result.step}`)}</h4>
      <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="performer-trend">
        <table className="sim-gap-table">
          <thead><tr><th scope="col">{t("simulation.eventLog.performance.column.period")}</th><th scope="col">{t(`${KEY}.column.events`)}</th>{kinds.map((who) => <th key={who} scope="col">{t(`${KEY}.who.${who}`)}</th>)}</tr></thead>
          <tbody>
            {result.periods.map((one) => {
              const total = kinds.reduce((sum, who) => sum + (one.events[who] ?? 0), 0);
              return (
                <tr key={one.since}>
                  <th scope="row">{day.format(new Date(`${one.since}T00:00:00Z`))}</th>
                  <td>{formatCount(total, lang)}</td>
                  {kinds.map((who) => <td key={who}>{total === 0 ? "–" : <>{formatPercent((one.events[who] ?? 0) / total)}<small>{formatCount(one.events[who] ?? 0, lang)}</small></>}</td>)}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {result.outside > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.outside`, { count: result.outside, value: formatCount(result.outside, lang) })}</p>}
    </div>
  );
}
