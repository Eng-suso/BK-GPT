import React from "react";
import { useTranslation } from "react-i18next";

import { StatTile } from "@/components/data";
import { InlineNotice } from "@/components/feedback";
import { HttpError, httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount, formatDuration, formatPercent } from "../simulationResults";
import { Choice, ConcludedCases } from "./ConcludedCases";
import type { EventLog } from "./eventLogTypes";
import { LinkedDelays } from "./LinkedDelays";
import { usePerformance, workHours, type Basis, type Meeting, type ObjectTimes, type Performance, type Spread } from "./performanceApi";
import { ResourceUse } from "./ResourceUse";
import { ServiceLevels } from "./ServiceLevels";
import { useLang } from "./useLang";
import { useCompliance, useSaveRules } from "./useRules";
import type { WorkingHours } from "./rulesApi";

const KEY = "simulation.eventLog.performance";

export type SaveChoices = (change: { closedBy?: string[]; endings?: Record<string, string[]>; hours?: WorkingHours }) => void;

/**
 * I tempi di ogni oggetto del log: durata, attesa e lavorazione, volumi, SLA, attese fra oggetti e utilizzo delle risorse.
 * Di ogni tempo si dice se è misurato, dedotto o non misurabile. Conclusioni, SLA e orario restano sul processo.
 */
export function PerformanceStep({ log, onNext }: { log: EventLog; onNext: () => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const [types, setTypes] = React.useState<string[]>([]);
  const query = usePerformance(log, types);
  const rules = useCompliance(log);
  const save = useSaveRules(log);
  const result = query.data ?? null;
  const pending = save.isPending || query.isFetching || !rules.data;
  const failed = query.isError ? query : rules.isError ? rules : null;
  const store: SaveChoices = ({ closedBy, endings, hours }) => {
    if (!rules.data) return;
    save.mutate({
      revision: rules.data.revision, closedBy: closedBy ?? null, endings: endings ? { ...rules.data.endings, ...endings } : null,
      hours: hours ?? null, rules: rules.data.rules.map(({ id, text, rule, sources }) => ({ id, text, rule, sources })),
    });
  };

  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.performance")} aria-busy={pending || undefined}>
      <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
      {failed && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)}
          action={<Button size="sm" variant="outline" onClick={() => void failed.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(failed.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {save.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.saveFailed`)}
          action={save.error instanceof HttpError && save.error.status === 409
            ? <Button size="sm" variant="outline" onClick={() => { save.reset(); void rules.refetch(); void query.refetch(); }}>{t("simulation.eventLog.rules.reload")}</Button>
            : undefined}>
          {httpErrorMessage(save.error, t(`${KEY}.saveFailed`))}
        </InlineNotice>
      )}
      {!result && !query.isError && <div role="status"><p className="sim-eventlog-hint">{t(`${KEY}.loading`)}</p><Skeleton className="h-24 w-full" /></div>}
      {result && (
        <>
          <ObjectsChoice result={result} chosen={types} onChange={setTypes} />
          <TimesTable result={result} />
          <Endings types={result.types} pending={pending} onSave={store} />
          <Volumes result={result} />
          <ServiceLevels log={log} types={result.types} />
          {result.types.length > 1 && <SharedWaits meetings={result.meetings} />}
          {result.choices.length > 1 && <LinkedDelays log={log} types={result.types} />}
          <ResourceUse result={result} pending={pending} onSave={(hours) => store({ hours })} />
        </>
      )}
      <div className="sim-eventlog-actions"><Button size="sm" onClick={onNext}>{t("simulation.eventLog.next")}</Button></div>
    </section>
  );
}

function ObjectsChoice({ result, chosen, onChange }: { result: Performance; chosen: string[]; onChange: (types: string[]) => void }): React.JSX.Element | null {
  const { t } = useTranslation("process");
  if (result.choices.length < 2) return null;
  const names = chosen.length > 0 ? chosen : result.types.map((one) => one.name);
  return (
    <div className="sim-comparison-part">
      <h4 className="sim-eventlog-title">{t(`${KEY}.objects`)}</h4>
      <div className="sim-performance-objects" role="group" aria-label={t(`${KEY}.objects`)}>
        {result.choices.map((name) => (
          <label key={name}>
            <input type="checkbox" checked={names.includes(name)} disabled={names.length === 1 && names.includes(name)}
              onChange={(event) => onChange(event.target.checked ? [...names, name] : names.filter((other) => other !== name))} />
            {name}
          </label>
        ))}
      </div>
      {result.always.length > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.always`, { names: result.always.map((name) => `«${name}»`).join(", ") })}</p>}
    </div>
  );
}

/** Un tempo con la sua base; senza misura lo dice, e non vale zero. `known` è falso quando nessun oggetto è concluso. */
function Time({ spread, basis, known = true }: { spread: Spread | null; basis: Basis; known?: boolean }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  if (!known) return <>–</>;
  if (!spread) return <span className="sim-gap-missing">{t(`${KEY}.basis.none`)}</span>;
  return (
    <>
      {formatDuration(spread.typical, lang)}
      <small>{t(`${KEY}.p90`, { value: formatDuration(spread.p90, lang) })}</small>
      <small>{t(`${KEY}.basis.${basis}`)}</small>
    </>
  );
}

function TimesTable({ result }: { result: Performance }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const { types, work } = result;
  const many = types.length > 1;
  const cut = types.reduce((sum, one) => sum + one.cut_at_start, 0);
  return (
    <div className="sim-comparison-part">
      <h4 id="performance-times" className="sim-eventlog-title">{t(`${KEY}.times`)}</h4>
      <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="performance-times">
        <table className="sim-gap-table">
          <thead>
            <tr>
              <th scope="col">{t(`${KEY}.column.object`)}</th>
              <th scope="col">{t(`${KEY}.column.concluded`)}</th>
              {(["duration", "waiting", "processing"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}<small>{t("simulation.eventLog.comparison.median")}</small></th>)}
              {many && <th scope="col">{t(`${KEY}.column.forOthers`)}<small>{t("simulation.eventLog.comparison.median")}</small></th>}
            </tr>
          </thead>
          <tbody>
            {types.map((one) => (
              <tr key={one.name}>
                <th scope="row">{one.name}{one.is_case && many && <small>{t("simulation.eventLog.objects.case")}</small>}</th>
                <td>{formatCount(one.concluded, lang)}<small>{t(`${KEY}.of`, { total: formatCount(one.objects, lang) })}</small></td>
                <td><Time spread={one.duration} basis={one.duration_basis} known={one.concluded > 0} /></td>
                <td><Time spread={one.waiting} basis={one.waiting_basis} known={one.concluded > 0} /></td>
                <td><Time spread={one.processing} basis="measured" known={one.concluded > 0} /></td>
                {many && (
                  <td>
                    <Time spread={one.for_others} basis="derived" known={one.concluded > 0} />
                    {one.for_others && <small>{t(`${KEY}.waited`, { share: formatPercent(one.waited_for_others / Math.max(1, one.concluded)) })}</small>}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="sim-eventlog-hint">
        {t(`${KEY}.method`)}{" "}
        {types.some((one) => one.concluded > 0 && !one.waiting) && `${t(`${KEY}.noStart`)} `}
        {cut > 0 && t(`${KEY}.cut`, { count: cut, value: formatCount(cut, lang) })}
      </p>
      <p className="sim-eventlog-hint">
        {t(`${KEY}.work`, { count: work.events, value: formatCount(work.events, lang) })}
        {work.seconds !== null && ` ${t(`${KEY}.workHours`, { value: workHours(work.seconds, lang) })}`}
        {work.repeated > 0 && ` ${t(`${KEY}.workRepeated`, { value: formatCount(work.repeated, lang) })}`}
      </p>
    </div>
  );
}

function Endings({ types, pending, onSave }: { types: ObjectTimes[]; pending: boolean; onSave: SaveChoices }): React.JSX.Element {
  const { t } = useTranslation("process");
  const many = types.length > 1;
  return (
    <details className="sim-eventlog-advanced">
      <summary>{t(`${KEY}.endings`)}</summary>
      {types.map((one) => (
        <ConcludedCases key={one.name} object={many || !one.is_case ? one.name : undefined} report={{ ...one, cases: one.objects }}
          note={t(`${KEY}.endingsNote`)} disabled={pending} onChange={(steps) => onSave(one.is_case ? { closedBy: steps } : { endings: { [one.name]: steps } })} />
      ))}
    </details>
  );
}

function Volumes({ result }: { result: Performance }): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const lang = useLang();
  const [chosen, setChosen] = React.useState("");
  const flow = result.flow.find((one) => one.name === chosen) ?? result.flow[0];
  const day = new Intl.DateTimeFormat(i18n.language, { timeZone: "UTC", ...(result.step === "month" ? { month: "short", year: "numeric" } : { dateStyle: "medium" }) });
  const total = (name: "started" | "concluded") => flow.periods.reduce((sum, one) => sum + one[name], 0);
  const perPeriod = (count: number) => (count / Math.max(1, flow.periods.length)).toLocaleString(i18n.language, { maximumFractionDigits: 1 });
  return (
    <div className="sim-comparison-part">
      <h4 className="sim-eventlog-title">{t(`${KEY}.volumes`)}</h4>
      {result.flow.length > 1 && <Choice label={t(`${KEY}.column.object`)} value={flow.name} options={result.flow.map((one) => one.name)} onChange={setChosen} />}
      <div className="sim-eventlog-tiles">
        <StatTile label={t(`${KEY}.startedPer.${result.step}`)} value={perPeriod(total("started"))} />
        <StatTile label={t(`${KEY}.concludedPer.${result.step}`)} value={perPeriod(total("concluded"))} />
        <StatTile label={t(`${KEY}.openAtEnd`)} value={formatCount(flow.periods.at(-1)?.open ?? 0, lang)} />
      </div>
      {flow.outside > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.outside`, { count: flow.outside, value: formatCount(flow.outside, lang) })}</p>}
      <details className="sim-eventlog-advanced">
        <summary>{t(`${KEY}.byPeriod.${result.step}`)}</summary>
        <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-label={t(`${KEY}.volumes`)}>
          <table className="sim-gap-table">
            <thead><tr>{(["period", "started", "concluded", "open"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}</th>)}</tr></thead>
            <tbody>
              {flow.periods.map((one) => (
                <tr key={one.since}>
                  <th scope="row">{day.format(new Date(one.since))}</th>
                  <td>{formatCount(one.started, lang)}</td><td>{formatCount(one.concluded, lang)}</td><td>{formatCount(one.open, lang)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}

function SharedWaits({ meetings }: { meetings: Meeting[] }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  // Dove gli oggetti arrivano sempre insieme non c'è niente da leggere.
  const waiting = meetings.filter((one) => one.synchronization.average > 0);
  const share = (one: Meeting, last: number) => formatPercent(last / one.events);
  return (
    <div className="sim-comparison-part">
      <h4 id="performance-shared" className="sim-eventlog-title">{t(`${KEY}.shared`)}</h4>
      {waiting.length === 0 ? <p className="sim-eventlog-hint">{t(`${KEY}.noShared`)}</p> : (
        <>
          <p className="sim-eventlog-hint">{t(`${KEY}.sharedHint`)}</p>
          <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="performance-shared">
            <table className="sim-gap-table sim-lifecycle-shared">
              <thead>
                <tr>
                  <th scope="col">{t(`${KEY}.column.activity`)}</th>
                  <th scope="col">{t(`${KEY}.column.synchronization`)}<small>{t("simulation.eventLog.comparison.median")}</small></th>
                  <th scope="col">{t(`${KEY}.column.pooling`)}<small>{t("simulation.eventLog.comparison.median")}</small></th>
                  <th scope="col">{t(`${KEY}.column.last`)}</th>
                </tr>
              </thead>
              <tbody>
                {waiting.map((one) => {
                  const pooled = one.arrivals.filter((part) => part.pooling && part.pooling.average > 0);
                  const late = one.arrivals.filter((part) => part.last > 0).sort((a, b) => b.last - a.last);
                  return (
                    <tr key={one.activity}>
                      <th scope="row">{one.activity}<small>{t(`${KEY}.events`, { count: one.events, value: formatCount(one.events, lang) })}</small></th>
                      <td><Time spread={one.synchronization} basis="derived" /></td>
                      <td>{pooled.length === 0 ? "–" : pooled.map((part) => part.pooling && <div key={part.object_type}>{formatDuration(part.pooling.typical, lang)}<small>{part.object_type}</small></div>)}</td>
                      <td>{late.length === 0 ? "–" : late.map((part) => part.delay && (
                        <div key={part.object_type}>{part.object_type}<small>{t(`${KEY}.lastIn`, { share: share(one, part.last), value: formatDuration(part.delay.typical, lang) })}</small></div>
                      ))}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
