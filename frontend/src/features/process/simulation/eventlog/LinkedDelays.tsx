import React from "react";
import { useTranslation } from "react-i18next";

import { StatTile } from "@/components/data";
import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount, formatDuration } from "../simulationResults";
import { Choice } from "./ConcludedCases";
import type { EventLog } from "./eventLogTypes";
import { useDelays, type DelayChoice, type Delays, type ObjectTimes } from "./performanceApi";
import { LinkedProof } from "./RuleCases";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.performance.delays";

/** Il tempo da un'attività di un oggetto a un'attività di quelli collegati: dall'ordine confermato all'articolo spedito. */
export function LinkedDelays({ log, types }: { log: EventLog; types: ObjectTimes[] }): React.JSX.Element | null {
  const { t } = useTranslation("process");
  const [choice, setChoice] = React.useState<DelayChoice>({ objectType: "", first: "", linkedType: "", then: "" });
  const names = types.map((one) => one.name);
  // Un oggetto tolto dall'analisi non resta scelto qui.
  const asked = [choice.objectType, choice.linkedType].every((name) => !name || names.includes(name)) ? choice : { objectType: "", first: "", linkedType: "", then: "" };
  const query = useDelays(log, asked);
  const steps = (name: string) => types.find((one) => one.name === name)?.steps ?? [];
  if (types.length < 2) return null;
  return (
    <div className="sim-comparison-part">
      <h4 className="sim-eventlog-title">{t(`${KEY}.title`)}</h4>
      <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
      <div className="sim-comparison-choices">
        <Choice label={t(`${KEY}.object`)} value={asked.objectType} options={names} empty={t(`${KEY}.chooseObject`)}
          onChange={(objectType) => setChoice({ ...asked, objectType, first: "", ...(asked.linkedType === objectType ? { linkedType: "", then: "" } : {}) })} />
        <Choice label={t(`${KEY}.first`)} value={asked.first} options={steps(asked.objectType)} disabled={!asked.objectType} empty={t(`${KEY}.chooseActivity`)} onChange={(first) => setChoice({ ...asked, first })} />
        <Choice label={t(`${KEY}.linked`)} value={asked.linkedType} options={names.filter((name) => name !== asked.objectType)} empty={t(`${KEY}.chooseObject`)}
          onChange={(linkedType) => setChoice({ ...asked, linkedType, then: "" })} />
        <Choice label={t(`${KEY}.then`)} value={asked.then} options={steps(asked.linkedType)} disabled={!asked.linkedType} empty={t(`${KEY}.chooseActivity`)} onChange={(then) => setChoice({ ...asked, then })} />
      </div>
      {query.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)} action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(query.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {query.isFetching && !query.data && <Skeleton className="h-16 w-full" />}
      {query.data && <DelayResult key={Object.values(asked).join("|")} log={log} choice={asked} found={query.data} />}
    </div>
  );
}

function DelayResult({ log, choice, found }: { log: EventLog; choice: DelayChoice; found: Delays }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [opened, setOpened] = React.useState<number | null>(null);
  const excluded = (["missing", "reversed", "alone", "unclear"] as const).filter((name) => found[name] > 0);
  return (
    <>
      {found.pairs ? (
        <div className="sim-eventlog-tiles">
          <StatTile label={t(`${KEY}.each`)} value={formatDuration(found.pairs.typical, lang)} hint={t("simulation.eventLog.performance.p90", { value: formatDuration(found.pairs.p90, lang) })} />
          <StatTile label={t(`${KEY}.whole`)} value={found.whole ? formatDuration(found.whole.typical, lang) : "–"}
            hint={found.whole ? t("simulation.eventLog.performance.p90", { value: formatDuration(found.whole.p90, lang) }) : undefined} />
          <StatTile label={t(`${KEY}.pairs`)} value={formatCount(found.pairs.cases, lang)} />
        </div>
      ) : <InlineNotice title={t(`${KEY}.none`)} />}
      {excluded.length > 0 && (
        <p className="sim-eventlog-hint">{t(`${KEY}.excluded`)}: {excluded.map((name) => t(`${KEY}.${name}`, { count: found[name], value: formatCount(found[name], lang) })).join("; ")}.</p>
      )}
      {found.slowest.length > 0 && (
        <>
          <p className="sim-eventlog-hint">{t(`${KEY}.slowest`)}</p>
          <div className="sim-rule-cases">
            <ul aria-label={t(`${KEY}.slowest`)}>
              {found.slowest.map((pair, index) => (
                <li key={`${pair.one}|${pair.other}`}>
                  <button type="button" aria-expanded={opened === index} onClick={() => setOpened(opened === index ? null : index)}>
                    <strong>{pair.one} → {pair.other}</strong><span>{formatDuration(pair.seconds, lang)}</span>
                  </button>
                  {opened === index && (
                    <>
                      <LinkedProof log={log} type={choice.objectType} label={choice.objectType} codes={[pair.one]} proof={[]} open />
                      <LinkedProof log={log} type={choice.linkedType} label={choice.linkedType} codes={[pair.other]} proof={[]} open />
                    </>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </>
  );
}
