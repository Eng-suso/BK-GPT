import React from "react";
import { useTranslation } from "react-i18next";

import { StatTile } from "@/components/data";
import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { X } from "lucide-react";

import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount, formatDuration, formatPercent } from "../simulationResults";
import { crossesZero, parityReading } from "./comparisonView";
import type { ComparisonAnswer, ComparisonChoices } from "./eventLogTypes";
import { useEventLogComparison } from "./useEventLogImport";

const KEY = "simulation.eventLog.comparison";

/**
 * Confronti che non hanno bisogno del disegno: tempo fra due passi, passi ripetuti,
 * gruppi di casi, e quanto pesa un passo a parita' di gruppo. Una scelta per domanda;
 * mediana e media stanno sempre insieme, perche' possono dire cose diverse.
 */
export function ComparisonStep({ eventLogId, mappedAt, onNext }: {
  eventLogId: string;
  mappedAt: string | null;
  onNext: () => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const [choices, setChoices] = React.useState<ComparisonChoices>({ closedBy: [], groupBy: "", first: "", then: "", step: "" });
  const query = useEventLogComparison(eventLogId, mappedAt, choices);
  const pick = (patch: Partial<ComparisonChoices>) => setChoices((current) => ({ ...current, ...patch }));
  const result = query.data ?? null;

  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.comparisons")} aria-busy={query.isFetching || undefined}>
      <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
      {query.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)}
          action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(query.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {!result && !query.isError && <Skeleton className="h-24 w-full" />}
      {result && (
        <>
          <ConcludedCases result={result} choices={choices} onPick={pick} />
          <BetweenSteps result={result} choices={choices} onPick={pick} />
          <RepeatedSteps result={result} />
          <StepWeight result={result} choices={choices} onPick={pick} />
          <CaseGroups result={result} choices={choices} onPick={pick} />
        </>
      )}
      <div className="sim-eventlog-actions"><Button size="sm" onClick={onNext}>{t("simulation.eventLog.next")}</Button></div>
    </section>
  );
}

type PartProps = { result: ComparisonAnswer; choices: ComparisonChoices; onPick: (patch: Partial<ComparisonChoices>) => void };

function useLang(): "it" | "en" {
  return useTranslation("process").i18n.language?.startsWith("it") ? "it" : "en";
}

function Choice({ label, value, options, empty, onChange }: {
  label: string;
  value: string;
  options: string[];
  empty?: string;
  onChange: (value: string) => void;
}): React.JSX.Element {
  return (
    <label className="sim-field">
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {empty !== undefined && <option value="">{empty}</option>}
        {options.map((option) => <option key={option} value={option}>{option}</option>)}
      </select>
    </label>
  );
}

/** Che cosa vuol dire "concluso": un processo puo' finire in piu' modi, e lo sa il consulente. */
function ConcludedCases({ result, onPick }: PartProps): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [main, ...others] = result.closed_by;
  return (
    <div className="sim-comparison-part">
      <Choice label={t(`${KEY}.closedBy`)} value={main} options={result.steps} onChange={(step) => onPick({ closedBy: [step, ...others.filter((other) => other !== step)] })} />
      {others.length > 0 && (
        <ul className="sim-comparison-endings" aria-label={t(`${KEY}.alsoClosedBy`)}>
          {others.map((step) => (
            <li key={step}>
              <span>{t(`${KEY}.orStep`, { step })}</span>
              <Button size="icon" variant="ghost" aria-label={t(`${KEY}.dropEnding`, { step })} onClick={() => onPick({ closedBy: result.closed_by.filter((other) => other !== step) })}>
                <X aria-hidden className="size-4" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <p className="sim-eventlog-hint">
        {t(`${KEY}.concluded`, { concluded: formatCount(result.concluded, lang), total: formatCount(result.cases, lang) })}
      </p>
      {result.other_endings.length > 0 && (
        <>
          <p className="sim-eventlog-hint">{t(`${KEY}.otherEndings`)}</p>
          <ul className="sim-comparison-endings">
            {result.other_endings.map((ending) => (
              <li key={ending.activity}>
                <span>{ending.activity}<small>{t("simulation.eventLog.conformance.cases", { count: ending.cases, value: formatCount(ending.cases, lang) })}</small></span>
                <Button size="sm" variant="outline" aria-label={t(`${KEY}.addEndingLabel`, { step: ending.activity })} onClick={() => onPick({ closedBy: [...result.closed_by, ending.activity] })}>
                  {t(`${KEY}.addEnding`)}
                </Button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function BetweenSteps({ result, choices, onPick }: PartProps): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const spread = result.transition?.spread;
  return (
    <div className="sim-comparison-part">
      <h3 className="sim-eventlog-title">{t(`${KEY}.between.title`)}</h3>
      <div className="sim-comparison-choices">
        <Choice label={t(`${KEY}.between.from`)} value={choices.first} options={result.steps} empty={t(`${KEY}.chooseStep`)} onChange={(first) => onPick({ first })} />
        <Choice label={t(`${KEY}.between.to`)} value={choices.then} options={result.steps} empty={t(`${KEY}.chooseStep`)} onChange={(then) => onPick({ then })} />
      </div>
      {result.transition && (spread ? (
        <>
          <div className="sim-eventlog-tiles">
            <StatTile label={t(`${KEY}.typical`)} value={formatDuration(spread.typical, lang)} hint={t(`${KEY}.median`)} />
            <StatTile label={t(`${KEY}.average`)} value={formatDuration(spread.average, lang)} />
            <StatTile label={t(`${KEY}.nineInTen`)} value={formatDuration(spread.p90, lang)} hint="P90" />
            <StatTile label={t(`${KEY}.measuredCases`)} value={formatCount(spread.cases, lang)} />
          </div>
          <p className="sim-eventlog-hint">
            {t(`${KEY}.between.method`)}{" "}
            {result.transition.unfinished > 0 && t(`${KEY}.between.unfinished`, { count: result.transition.unfinished, value: formatCount(result.transition.unfinished, lang) })}{" "}
            {result.transition.overlapping > 0 && t(`${KEY}.between.overlapping`, { count: result.transition.overlapping, value: formatCount(result.transition.overlapping, lang) })}
          </p>
        </>
      ) : (
        <InlineNotice title={t(`${KEY}.between.none`)}>
          {result.transition.overlapping > 0 && t(`${KEY}.between.overlapping`, { count: result.transition.overlapping, value: formatCount(result.transition.overlapping, lang) })}
        </InlineNotice>
      ))}
    </div>
  );
}

function RepeatedSteps({ result }: { result: ComparisonAnswer }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  return (
    <div className="sim-comparison-part">
      <h3 className="sim-eventlog-title">{t(`${KEY}.repeats.title`)}</h3>
      {result.repeats.length === 0 ? <p className="sim-eventlog-hint">{t(`${KEY}.repeats.none`)}</p> : (
        <>
          <p className="sim-eventlog-hint">
            {t(`${KEY}.repeats.summary`, { count: result.repeated_cases, value: formatCount(result.repeated_cases, lang), total: formatCount(result.cases, lang), share: formatPercent(result.repeated_cases / result.cases) })}
          </p>
          <p className="sim-eventlog-hint">{t(`${KEY}.repeats.caution`)}</p>
          <table className="sim-gap-table">
            <thead>
              <tr>
                <th scope="col">{t(`${KEY}.step`)}</th>
                <th scope="col">{t(`${KEY}.repeats.cases`)}</th>
                <th scope="col">{t(`${KEY}.repeats.extra`)}</th>
              </tr>
            </thead>
            <tbody>
              {result.repeats.map((repeat) => (
                <tr key={repeat.activity}>
                  <th scope="row">{repeat.activity}</th>
                  <td>{formatCount(repeat.cases, lang)}</td>
                  <td>{formatCount(repeat.extra, lang)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}

function GroupChoice({ result, choices, onPick, label }: PartProps & { label: string }): React.JSX.Element {
  const { t } = useTranslation("process");
  return result.columns.length === 0
    ? <p className="sim-eventlog-hint">{t(`${KEY}.noColumns`)}</p>
    : <Choice label={label} value={choices.groupBy} options={result.columns} empty={t(`${KEY}.chooseColumn`)} onChange={(groupBy) => onPick({ groupBy })} />;
}

function StepWeight({ result, choices, onPick }: PartProps): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const { asked, effect, parity } = result;
  const difference = (seconds: number) => t(`${KEY}.weight.${seconds < 0 ? "less" : "more"}`, { value: formatDuration(Math.abs(seconds), lang) });
  const margin = (seconds: number) => `± ${formatDuration(seconds, lang)}`;
  const on = (sides: { cases_with: number; cases_without: number }) =>
    t(`${KEY}.weight.on`, { with: formatCount(sides.cases_with, lang), without: formatCount(sides.cases_without, lang) });
  return (
    <div className="sim-comparison-part">
      <h3 className="sim-eventlog-title">{t(`${KEY}.weight.title`)}</h3>
      <p className="sim-eventlog-hint">{t(`${KEY}.weight.hint`)}</p>
      <div className="sim-comparison-choices">
        <Choice label={t(`${KEY}.step`)} value={choices.step} options={result.steps} empty={t(`${KEY}.chooseStep`)} onChange={(step) => onPick({ step })} />
        <GroupChoice result={result} choices={choices} onPick={onPick} label={t(`${KEY}.weight.parityOf`)} />
      </div>
      {asked.step && !effect && <InlineNotice title={t(`${KEY}.weight.tooFew`)} />}
      {effect && (
        <>
          {asked.groupBy && (parity
            ? <InlineNotice title={t(`${KEY}.weight.reading.${parityReading(effect, parity)}`, { column: asked.groupBy })} />
            : <InlineNotice tone="warning" title={t(`${KEY}.weight.noParity`, { column: asked.groupBy })} />)}
          <table className="sim-gap-table">
            <thead>
              <tr>
                <th scope="col">{t(`${KEY}.weight.compared`)}</th>
                <th scope="col">{t(`${KEY}.typical`)}<small>{t(`${KEY}.median`)}</small></th>
                <th scope="col">{t(`${KEY}.average`)}<small>{t(`${KEY}.weight.margin`)}</small></th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">{t(`${KEY}.weight.all`)}<small>{on(effect)}</small></th>
                <td>{difference(effect.typical)}</td>
                <td>{difference(effect.average)}<small>{margin(effect.average_margin)}</small></td>
              </tr>
              {parity && (
                <tr>
                  <th scope="row">{t(`${KEY}.weight.parity`, { column: asked.groupBy })}<small>{on(parity)}</small></th>
                  <td>{difference(parity.typical)}</td>
                  <td>{difference(parity.average)}<small>{margin(parity.average_margin)}</small></td>
                </tr>
              )}
            </tbody>
          </table>
          <p className="sim-eventlog-hint">
            {t(`${KEY}.weight.${crossesZero(parity ?? effect) ? "chance" : "solid"}`)}{" "}
            {parity && `${t(`${KEY}.weight.method`, { count: parity.groups, value: formatCount(parity.groups, lang) })} `}
            {t("simulation.eventLog.conformance.impact.caution")}
          </p>
        </>
      )}
    </div>
  );
}

function CaseGroups({ result, choices, onPick }: PartProps): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const { asked } = result;
  const between = Boolean(result.transition);
  const withStep = Boolean(asked.step);
  return (
    <div className="sim-comparison-part">
      <h3 className="sim-eventlog-title">{t(`${KEY}.groups.title`)}</h3>
      <GroupChoice result={result} choices={choices} onPick={onPick} label={t(`${KEY}.groups.by`)} />
      {result.groups.length > 0 && (
        <>
          {(between || withStep) && (
            <p className="sim-eventlog-hint">
              {between && t(`${KEY}.groups.betweenHint`, { from: asked.first, to: asked.then })}{" "}
              {withStep && t(`${KEY}.groups.withStepHint`, { step: asked.step })}
            </p>
          )}
          <div className="sim-comparison-scroll" role="region" aria-label={t(`${KEY}.groups.title`)} tabIndex={0}>
            <table className="sim-gap-table">
              <thead>
                <tr>
                  <th scope="col">{asked.groupBy}</th>
                  <th scope="col">{t(`${KEY}.groups.duration`)}<small>{t(`${KEY}.median`)}</small></th>
                  {between && <th scope="col">{t(`${KEY}.groups.between`)}<small>{t(`${KEY}.median`)}</small></th>}
                  <th scope="col">{t(`${KEY}.groups.repeated`)}</th>
                  {withStep && <th scope="col">{t(`${KEY}.groups.withStep`)}</th>}
                </tr>
              </thead>
              <tbody>
                {result.groups.map((group) => (
                  <tr key={group.value}>
                    <th scope="row">{group.value}<small>{t("simulation.eventLog.conformance.cases", { count: group.duration.cases, value: formatCount(group.duration.cases, lang) })}</small></th>
                    <td>{formatDuration(group.duration.typical, lang)}<small>{t(`${KEY}.groups.average`, { value: formatDuration(group.duration.average, lang) })}</small></td>
                    {between && <td>{group.transition ? <>{formatDuration(group.transition.typical, lang)}<small>{t(`${KEY}.groups.average`, { value: formatDuration(group.transition.average, lang) })}</small></> : "—"}</td>}
                    <td>{formatPercent(group.repeated_share)}</td>
                    {withStep && <td>{group.step_share === null ? "—" : formatPercent(group.step_share)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {result.other_groups > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.groups.others`, { count: result.other_groups, value: formatCount(result.other_groups, lang) })}</p>}
        </>
      )}
    </div>
  );
}
