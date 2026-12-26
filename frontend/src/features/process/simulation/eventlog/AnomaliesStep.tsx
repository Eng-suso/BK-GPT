import React from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount, formatDuration, formatPercent } from "../simulationResults";
import { OUTCOME_KINDS, useAnomalies, useAssociations, type Association, type Associations, type Factor, type OutcomeAsked, type OutcomeKind, type Reason } from "./anomaliesApi";
import { Choice } from "./ConcludedCases";
import type { EventLog } from "./eventLogTypes";
import { CaseList, LinkedProof } from "./RuleCases";
import { ruleSentence } from "./ruleView";
import { useLang } from "./useLang";
import { useCompliance } from "./useRules";

const KEY = "simulation.eventLog.anomalies";
const CAUSES = `${KEY}.causes` as const;
const DAY = 86_400;
/** Le righe mostrate subito: sono in ordine, le altre si aprono. */
const FIRST_ROWS = 10;
type Lang = ReturnType<typeof useLang>;

/** Gli oggetti che non si comportano come gli altri, e che cosa si accompagna a un esito: possibili cause, mai cause. */
export function AnomaliesStep({ log, onNext }: { log: EventLog; onNext: () => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [chosen, setChosen] = React.useState("");
  const [kind, setKind] = React.useState("");
  const [page, setPage] = React.useState(0);
  const query = useAnomalies(log, chosen, kind, page);
  const result = query.data ?? null;
  const open = result ? result.objects - result.concluded : 0;
  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.anomalies")} aria-busy={query.isFetching || undefined}>
      <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
      {query.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)} action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(query.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {!result && !query.isError && <div role="status"><p className="sim-eventlog-hint">{t(`${KEY}.loading`)}</p><Skeleton className="h-24 w-full" /></div>}
      {result && (
        <>
          {result.choices.length > 1 && <Choice label={t(`${KEY}.object`)} value={chosen || result.object_type} options={result.choices} onChange={(name) => { setChosen(name); setKind(""); setPage(0); }} />}
          <div className="sim-comparison-part">
            <h4 className="sim-eventlog-title">{t(`${KEY}.found`)}</h4>
            {result.flagged === 0 ? <InlineNotice title={t(`${KEY}.none`)}>{t(`${KEY}.noneHint`)}</InlineNotice> : (
              <>
                <p className="sim-eventlog-hint">{t(`${KEY}.count`, { count: result.flagged, flagged: formatCount(result.flagged, lang), total: formatCount(result.objects, lang) })} {t(`${KEY}.foundHint`)}</p>
                <label className="sim-field">
                  <span>{t(`${KEY}.signal`)}</span>
                  <select value={kind} onChange={(event) => { setKind(event.target.value); setPage(0); }}>
                    <option value="">{t(`${KEY}.all`)}</option>
                    {result.kinds.map((one) => <option key={one.kind} value={one.kind}>{t(`${KEY}.option`, { name: t(`${KEY}.kind.${one.kind}`), value: formatCount(one.objects, lang) })}</option>)}
                  </select>
                </label>
                <CaseList key={`${result.object_type}|${kind}`} log={log} objectType={result.object_type} label={t(`${KEY}.list`)} page={page} onPage={setPage}
                  query={{ error: null, isError: false, isFetching: query.isFetching, refetch: query.refetch, data: { total: result.total, cases: result.found.map((one) => ({
                    case_id: one.object, notes: one.reasons.map((reason) => reasonText(t, reason, lang)), rows: one.reasons.flatMap((reason) => reason.row ?? []),
                  })) } }} />
              </>
            )}
            {open > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.open`, { count: open, value: formatCount(open, lang) })}</p>}
          </div>
          <div className="sim-comparison-part">
            <h4 className="sim-eventlog-title">{t(`${CAUSES}.title`)}</h4>
            <Causes key={chosen} log={log} type={chosen} steps={result.steps} />
          </div>
        </>
      )}
      <div className="sim-eventlog-actions"><Button size="sm" onClick={onNext}>{t("simulation.eventLog.next")}</Button></div>
    </section>
  );
}

function reasonText(t: TFunction<"process">, reason: Reason, lang: Lang): string {
  const size = (value: number | null) => (value === null ? "–" : reason.kind === "wait" ? formatDuration(value, lang) : formatCount(value, lang));
  return t(`${KEY}.reason.${reason.kind}`, {
    name: reason.name, other: reason.other, seen: formatCount(reason.seen, lang), among: formatCount(reason.among, lang), value: size(reason.value), usual: size(reason.usual),
  });
}

function factorText(t: TFunction<"process">, factor: Factor, lang: Lang): string {
  return t(`${CAUSES}.factor.${factor.kind}`, {
    name: factor.name, value: factor.value || t(`${CAUSES}.factor.empty`), above: factor.above?.toLocaleString(lang, { maximumFractionDigits: 2 }),
  });
}

function Causes({ log, type, steps }: { log: EventLog; type: string; steps: string[] }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [asked, setAsked] = React.useState<OutcomeAsked>({ kind: "duration", days: "", activity: "", rule: "" });
  // Finché non lo si tocca, il campo mostra il limite che propone il log.
  const [draft, setDraft] = React.useState<Omit<OutcomeAsked, "days"> & { days: string | null }>({ ...asked, days: null });
  const query = useAssociations(log, type, asked);
  const rules = useCompliance(log).data?.rules ?? [];
  const result = query.data ?? null;
  const days = draft.days ?? (result?.outcome.seconds ? String(Number((result.outcome.seconds / DAY).toPrecision(3))) : "");
  const complete = draft.kind === "anomaly" || Boolean({ duration: Number(days) > 0, activity: draft.activity, rule: draft.rule }[draft.kind]);
  return (
    <>
      <p className="sim-eventlog-hint">{t(`${CAUSES}.hint`)}</p>
      <form className="sim-rule-form" noValidate onSubmit={(event) => { event.preventDefault(); if (complete) { setDraft({ ...draft, days }); setAsked({ ...draft, days }); } }}>
        <div className="sim-comparison-choices">
          <label className="sim-field"><span>{t(`${CAUSES}.outcome`)}</span>
            <select value={draft.kind} onChange={(event) => setDraft({ ...draft, kind: event.target.value as OutcomeKind })}>
              {OUTCOME_KINDS.map((one) => <option key={one} value={one}>{t(`${CAUSES}.${one}`)}</option>)}
            </select>
          </label>
          {draft.kind === "duration" && (
            <label className="sim-field"><span>{t(`${CAUSES}.days`)}</span>
              <input type="number" min={0} max={3650} step="any" value={days} onChange={(event) => setDraft({ ...draft, days: event.target.value })} />
            </label>
          )}
          {draft.kind === "activity" && <Choice label={t(`${CAUSES}.step`)} value={draft.activity} options={steps} empty="–" onChange={(activity) => setDraft({ ...draft, activity })} />}
          {draft.kind === "rule" && rules.length > 0 && (
            <label className="sim-field"><span>{t(`${CAUSES}.chosenRule`)}</span>
              <select value={draft.rule} onChange={(event) => setDraft({ ...draft, rule: event.target.value })}>
                <option value="">–</option>
                {rules.map((one) => <option key={one.id} value={one.id}>{ruleSentence(t, one.rule, lang)}</option>)}
              </select>
            </label>
          )}
        </div>
        {draft.kind === "rule" && rules.length === 0 && <p className="sim-eventlog-hint">{t(`${CAUSES}.noRules`)}</p>}
        <div className="sim-eventlog-actions"><Button type="submit" size="sm" variant="outline" disabled={!complete || query.isFetching}>{t(`${CAUSES}.ask`)}</Button></div>
      </form>
      {query.isError && (
        <InlineNotice tone="error" title={t(`${CAUSES}.failed`)} action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(query.error, t(`${CAUSES}.failed`))}
        </InlineNotice>
      )}
      {query.isFetching && <div role="status"><p className="sim-eventlog-hint">{t(`${CAUSES}.loading`)}</p><Skeleton className="h-16 w-full" /></div>}
      {result && !query.isFetching && !query.isError && <Found key={JSON.stringify(asked)} log={log} result={result} />}
    </>
  );
}

function Found({ log, result }: { log: EventLog; result: Associations }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const possible = result.found.filter((one) => ["possible", "through", "inseparable"].includes(one.role));
  const others = result.found.filter((one) => !possible.includes(one));
  return (
    <div role="status" className="sim-change-result">
      <p className="sim-eventlog-hint">
        {t(`${CAUSES}.with`, { object: result.object_type, seen: formatCount(result.with_outcome, lang), among: formatCount(result.objects, lang), share: formatPercent(result.with_outcome / Math.max(1, result.objects)) })}
        {result.outcome.seconds !== null && ` ${t(`${CAUSES}.limit`, { limit: formatDuration(result.outcome.seconds, lang) })}`}
        {result.unknown > 0 && ` ${t(`${CAUSES}.unknown`, { count: result.unknown, value: formatCount(result.unknown, lang) })}`}
      </p>
      {result.found.length === 0 && <InlineNotice title={t(`${CAUSES}.none`)}>{t(`${CAUSES}.noneHint`, { count: result.looked_at, value: formatCount(result.looked_at, lang) })}</InlineNotice>}
      {possible.length > 0 && <Table log={log} type={result.object_type} name="possible" rows={possible} />}
      {others.length > 0 && <Table log={log} type={result.object_type} name="associated" rows={others} />}
      <p className="sim-eventlog-hint">{t(`${CAUSES}.limits`)}</p>
    </div>
  );
}

/** Quanti oggetti hanno l'esito con la caratteristica e senza; ogni riga si apre sugli oggetti che la mostrano. */
function Table({ log, type, name, rows }: { log: EventLog; type: string; name: "possible" | "associated"; rows: Association[] }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [opened, setOpened] = React.useState<number | null>(null);
  const [whole, setWhole] = React.useState(false);
  const id = React.useId();
  const points = (value: number) => `${Math.round(value * 100) === 0 ? "" : value < 0 ? "−" : "+"}${formatCount(Math.abs(value) * 100, lang)}`;
  const share = (seen: number, among: number) => <td>{formatPercent(seen / Math.max(1, among))}<small>{t(`${CAUSES}.of`, { seen: formatCount(seen, lang), among: formatCount(among, lang) })}</small></td>;
  return (
    <>
      <h5 className="sim-eventlog-title">{t(`${CAUSES}.${name}`)}</h5>
      <p className="sim-eventlog-hint">{t(`${CAUSES}.${name}Hint`)}</p>
      <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-label={t(`${CAUSES}.${name}`)}>
        <table className="sim-gap-table sim-change-table">
          <thead><tr>
            <th scope="col">{t(`${CAUSES}.column.what`)}</th><th scope="col">{t(`${CAUSES}.column.having`)}</th><th scope="col">{t(`${CAUSES}.column.others`)}</th>
            <th scope="col">{t(`${CAUSES}.column.difference`)}<small>{t(`${CAUSES}.column.margin`)}</small></th>
          </tr></thead>
          <tbody>
            {(whole ? rows : rows.slice(0, FIRST_ROWS)).map((one, index) => {
              const what = factorText(t, one.factor, lang);
              return (
                <React.Fragment key={what}>
                  <tr>
                    <th scope="row">{what}
                      {one.role !== "possible" && <small>{t(`${CAUSES}.role.${one.role}`, { other: one.other ? factorText(t, one.other, lang) : "–" })}</small>}
                      {one.same.length > 0 && <small>{t(`${CAUSES}.same`, { names: one.same.map((same) => factorText(t, same, lang)).join(", ") })}</small>}
                      {one.examples.length > 0 && (
                        <Button size="sm" variant="ghost" aria-expanded={opened === index} aria-controls={`${id}-${index}`} aria-label={t(`${CAUSES}.examplesOf`, { name: what })}
                          onClick={() => setOpened(opened === index ? null : index)}>{t(`${CAUSES}.examples`)}</Button>
                      )}
                    </th>
                    {share(one.having_outcome, one.having)}
                    {share(one.others_outcome, one.others)}
                    <td>{t(`${CAUSES}.points`, { value: points(one.difference) })}
                      <small>{t(`${CAUSES}.margin`, { low: points(one.margin[0]), high: points(one.margin[1]) })}</small>
                      {one.adjusted !== null && <small>{t(`${CAUSES}.adjusted`, { value: points(one.adjusted) })}</small>}
                    </td>
                  </tr>
                  {opened === index && <tr id={`${id}-${index}`}><td colSpan={4} className="sim-change-proof"><LinkedProof log={log} type={type} label={t(`${CAUSES}.${one.difference > 0 ? "examplesLabel" : "examplesWithout"}`)} codes={one.examples} proof={[]} open /></td></tr>}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      {!whole && rows.length > FIRST_ROWS && (
        <div className="sim-eventlog-actions"><Button size="sm" variant="ghost" onClick={() => setWhole(true)}>{t(`${CAUSES}.whole`, { value: formatCount(rows.length, lang) })}</Button></div>
      )}
    </>
  );
}
