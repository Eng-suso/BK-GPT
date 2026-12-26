import React from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount, formatDuration } from "../simulationResults";
import { dayBefore, signedValue, signValue, useChanges, usePeriods, type Change, type Difference, type PeriodsAsked, type PeriodsFound, type Sign, type Stretch } from "./changesApi";
import { Choice } from "./ConcludedCases";
import type { EventLog } from "./eventLogTypes";
import { LinkedProof } from "./RuleCases";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.changes";
const EMPTY: PeriodsAsked = { firstSince: "", firstUntil: "", secondSince: "", secondUntil: "" };

/** Quando il processo è cambiato e che cosa, e due periodi a confronto: ogni differenza dice se la sostengono i dati. */
export function ChangesStep({ log, onNext }: { log: EventLog; onNext: () => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [chosen, setChosen] = React.useState("");
  const [asked, setAsked] = React.useState<PeriodsAsked | null>(null);
  // Il cambiamento da cui il modulo prende i giorni: solo allora si riscrive.
  const [origin, setOrigin] = React.useState("");
  const periods = React.useRef<HTMLDivElement>(null);
  const query = useChanges(log, chosen);
  const result = query.data ?? null;
  const compare = (change: Change) => {
    setOrigin(change.at);
    setAsked({ firstSince: change.before.since, firstUntil: dayBefore(change.after.since), secondSince: change.after.since, secondUntil: change.after.until });
    periods.current?.scrollIntoView?.({ block: "start" });
    periods.current?.focus({ preventScroll: true });
  };
  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.changes")} aria-busy={query.isFetching || undefined}>
      <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
      {query.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)} action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(query.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {!result && !query.isError && <div role="status"><p className="sim-eventlog-hint">{t(`${KEY}.loading`)}</p><Skeleton className="h-24 w-full" /></div>}
      {result && (
        <>
          {result.choices.length > 1 && <Choice label={t(`${KEY}.object`)} value={result.object_type} options={result.choices} onChange={(name) => { setChosen(name); setAsked(null); setOrigin(""); }} />}
          <div className="sim-comparison-part">
            <h4 className="sim-eventlog-title">{t(`${KEY}.found`)}</h4>
            {result.watched === null ? <InlineNotice title={t(`${KEY}.tooFew`)}>{t(`${KEY}.tooFewHint`)}</InlineNotice>
              : result.changes.length === 0 ? <InlineNotice title={t(`${KEY}.none`)}>{t(`${KEY}.noneHint`)}</InlineNotice> : null}
            {result.changes.map((change, index) => (
              <ChangeFound key={`${result.object_type}|${change.at}`} log={log} type={result.object_type} change={change} watched={result.watched} open={index === 0} onCompare={() => compare(change)} />
            ))}
            {result.watched !== null && (
              <p className="sim-eventlog-hint">
                {t(`${KEY}.method`, { count: result.objects, value: formatCount(result.objects, lang), watched: formatDuration(result.watched, lang) })}
                {result.recent > 0 && ` ${t(`${KEY}.recent`, { count: result.recent, value: formatCount(result.recent, lang) })}`}
                {result.cut_at_start > 0 && ` ${t(`${KEY}.cut`, { count: result.cut_at_start, value: formatCount(result.cut_at_start, lang) })}`}
              </p>
            )}
          </div>
          <div className="sim-comparison-part" ref={periods} tabIndex={-1}>
            <h4 className="sim-eventlog-title">{t(`${KEY}.periods.title`)}</h4>
            <Periods key={`${result.object_type}|${origin}`} log={log} type={result.object_type} asked={asked} onAsk={setAsked} />
          </div>
        </>
      )}
      <div className="sim-eventlog-actions"><Button size="sm" onClick={onNext}>{t("simulation.eventLog.next")}</Button></div>
    </section>
  );
}

function useDays() {
  const { i18n } = useTranslation("process");
  const day = new Intl.DateTimeFormat(i18n.language, { dateStyle: "medium", timeZone: "UTC" });
  // Il giorno è già quello del fuso del file: i primi dieci caratteri.
  return (text: string) => day.format(new Date(`${text.slice(0, 10)}T00:00:00Z`));
}

function ChangeFound({ log, type, change, watched, open, onCompare }: { log: EventLog; type: string; change: Change; watched: number | null; open: boolean; onCompare: () => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const day = useDays();
  const first = change.differences[0];
  return (
    <details className="sim-eventlog-advanced sim-change" open={open}>
      <summary>
        <strong>{day(change.at)}</strong>
        {first && <span>{signWords(t, first.sign)}: {valueWords(t, first.sign, first.before, watched, lang)} → {valueWords(t, first.sign, first.after, watched, lang)}</span>}
      </summary>
      {change.differences.length > 0
        ? <Differences log={log} type={type} name={t(`${KEY}.differencesOf`, { date: day(change.at) })} differences={change.differences} before={change.before} after={change.after} more={change.more} watched={watched} />
        : <p className="sim-eventlog-hint">{t(`${KEY}.unnamed`)}</p>}
      <div className="sim-eventlog-actions"><Button size="sm" variant="outline" onClick={onCompare}>{t(`${KEY}.compare`)}</Button></div>
    </details>
  );
}

function Periods({ log, type, asked, onAsk }: { log: EventLog; type: string; asked: PeriodsAsked | null; onAsk: (asked: PeriodsAsked) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const [draft, setDraft] = React.useState(asked ?? EMPTY);
  const query = usePeriods(log, type, asked);
  // Un periodo può restare aperto da un lato, non tutti e due senza giorni.
  const reversed = (since: string, until: string) => Boolean(since && until && since > until);
  const wrong = reversed(draft.firstSince, draft.firstUntil) || reversed(draft.secondSince, draft.secondUntil);
  const valid = Boolean((draft.firstSince || draft.firstUntil) && (draft.secondSince || draft.secondUntil)) && !wrong;
  const date = (name: keyof PeriodsAsked, label: "since" | "until") => (
    <label className="sim-field"><span>{t(`${KEY}.periods.${label}`)}</span>
      <input type="date" value={draft[name]} aria-invalid={wrong || undefined} onChange={(event) => setDraft({ ...draft, [name]: event.target.value })} />
    </label>
  );
  return (
    <>
      <p className="sim-eventlog-hint">{t(`${KEY}.periods.hint`)}</p>
      <form className="sim-rule-form" onSubmit={(event) => { event.preventDefault(); if (valid) onAsk(draft); }}>
        <fieldset className="sim-change-period"><legend>{t(`${KEY}.periods.first`)}</legend>{date("firstSince", "since")}{date("firstUntil", "until")}</fieldset>
        <fieldset className="sim-change-period"><legend>{t(`${KEY}.periods.second`)}</legend>{date("secondSince", "since")}{date("secondUntil", "until")}</fieldset>
        {wrong && <p className="sim-eventlog-hint" role="alert">{t(`${KEY}.periods.reversed`)}</p>}
        <div className="sim-eventlog-actions"><Button type="submit" size="sm" variant="outline" disabled={!valid || query.isFetching}>{t(`${KEY}.periods.ask`)}</Button></div>
      </form>
      {asked && query.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.periods.failed`)} action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(query.error, t(`${KEY}.periods.failed`))}
        </InlineNotice>
      )}
      {asked && query.isFetching && <Skeleton className="h-16 w-full" />}
      {asked && query.data && !query.isFetching && !query.isError && <PeriodsResult key={JSON.stringify(asked)} log={log} found={query.data} />}
    </>
  );
}

function PeriodsResult({ log, found }: { log: EventLog; found: PeriodsFound }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const supported = found.differences.filter((one) => one.supported);
  const chance = found.differences.filter((one) => !one.supported);
  const rate = (value: number) => value.toLocaleString(lang, { maximumFractionDigits: 1 });
  const table = (differences: Difference[], more: number, name: string) => (
    <Differences log={log} type={found.object_type} name={name} differences={differences} before={found.first} after={found.second} more={more} watched={found.watched} />
  );
  return (
    <div role="status" className="sim-change-result">
      <p className="sim-eventlog-hint">{t(`${KEY}.periods.rate`, { first: rate(found.first_rate), second: rate(found.second_rate) })} {t(`${KEY}.within`, { watched: formatDuration(found.watched, lang) })}</p>
      <h5 className="sim-eventlog-title">{t(`${KEY}.supported`)}</h5>
      {supported.length > 0 ? table(supported, found.more, t(`${KEY}.supported`)) : <p className="sim-eventlog-hint">{t(`${KEY}.periods.none`)}</p>}
      {chance.length > 0 && (
        <details className="sim-eventlog-advanced">
          <summary>{t(`${KEY}.chance`)}</summary>
          <p className="sim-eventlog-hint">{t(`${KEY}.chanceHint`)}</p>
          {table(chance, 0, t(`${KEY}.chance`))}
        </details>
      )}
    </div>
  );
}

function signWords(t: TFunction<"process">, sign: Sign): string {
  if (sign.kind === "step" && !sign.name) return t(`${KEY}.sign.startsWith`, { then: sign.then });
  if (sign.kind === "performer") return t(`${KEY}.sign.performer`, { name: t(`simulation.eventLog.performers.who.${sign.name}`) });
  return t(`${KEY}.sign.${sign.kind}`, { name: sign.name, then: sign.then });
}

/** Una durata che non si conosce va oltre il tempo di osservazione: è un limite, non una misura. */
function valueWords(t: TFunction<"process">, sign: Sign, value: number | null, watched: number | null, lang: ReturnType<typeof useLang>): string {
  if (value === null && sign.kind === "duration" && watched !== null) return t(`${KEY}.beyond`, { watched: formatDuration(watched, lang) });
  return signValue(sign, value, lang);
}

/** Prima, dopo, differenza con il suo margine; ogni riga si apre sugli oggetti che la mostrano. */
function Differences({ log, type, name, differences, before, after, more, watched }: {
  log: EventLog; type: string; name: string; differences: Difference[]; before: Stretch; after: Stretch; more: number; watched: number | null;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const day = useDays();
  const [opened, setOpened] = React.useState<number | null>(null);
  const id = React.useId();
  const head = (label: "before" | "after", stretch: Stretch) => (
    <th scope="col">{t(`${KEY}.column.${label}`)}
      <small>{t(`${KEY}.stretch`, { since: day(stretch.since), until: day(stretch.until) })}</small>
      <small>{t(`${KEY}.objects`, { count: stretch.objects, value: formatCount(stretch.objects, lang) })}</small>
    </th>
  );
  return (
    <>
      <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-label={name}>
        <table className="sim-gap-table sim-change-table">
          <thead><tr><th scope="col">{t(`${KEY}.column.what`)}</th>{head("before", before)}{head("after", after)}<th scope="col">{t(`${KEY}.column.difference`)}<small>{t(`${KEY}.column.margin`)}</small></th></tr></thead>
          <tbody>
            {differences.map((one, index) => {
              const share = !["wait", "duration", "linked"].includes(one.sign.kind);
              const points = (value: number) => (share ? t(`${KEY}.points`, { value: signedValue(one.sign, value, lang) }) : signedValue(one.sign, value, lang));
              const [low, high] = (one.margin ?? []).map((value) => signedValue(one.sign, value, lang));
              return (
                <React.Fragment key={Object.values(one.sign).join("|")}>
                  <tr>
                    <th scope="row">{signWords(t, one.sign)}
                      {(one.sign.kind === "wait" || one.sign.kind === "duration") && <small>{t("simulation.eventLog.comparison.median")}</small>}
                      {share && <small>{t(`${KEY}.share`)}</small>}
                      {one.sign.kind === "linked" && <small>{t(`${KEY}.average`)}</small>}
                      {one.examples.length > 0 && (
                        <Button size="sm" variant="ghost" aria-expanded={opened === index} aria-controls={`${id}-${index}`} aria-label={t(`${KEY}.examplesOf`, { name: signWords(t, one.sign) })}
                          onClick={() => setOpened(opened === index ? null : index)}>{t(`${KEY}.examples`)}</Button>
                      )}
                    </th>
                    <td>{valueWords(t, one.sign, one.before, watched, lang)}</td>
                    <td>{valueWords(t, one.sign, one.after, watched, lang)}</td>
                    <td>{one.before === null || one.after === null ? "–" : points(one.after - one.before)}
                      {low !== high && <small>{t(`${KEY}.margin`, { low, high })}</small>}
                    </td>
                  </tr>
                  {opened === index && <tr id={`${id}-${index}`}><td colSpan={4} className="sim-change-proof"><LinkedProof log={log} type={type} label={t(`${KEY}.examplesLabel`)} codes={one.examples} proof={[]} open /></td></tr>}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      {more > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.more`, { count: more, value: formatCount(more, lang) })}</p>}
    </>
  );
}
