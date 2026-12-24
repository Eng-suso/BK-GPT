import React from "react";
import { X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { StatTile } from "@/components/data";
import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";

import { formatCount, formatDuration } from "../simulationResults";
import { Choice } from "./ConcludedCases";
import { POPULATIONS, type Population, type TimingChoices, type Timings } from "./eventLogTypes";
import { useEventLogTimings } from "./useEventLogImport";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.times";
/** Come il backend (`timings.MAX_PAIRS` e le colonne di `/timings`). */
const MAX_PAIRS = 8;
const MAX_COLUMNS = 3;

/**
 * Piu' tempi insieme, per segmento, su una popolazione dichiarata: casi conclusi, annullati o aperti.
 * Quali attivita' concludono un caso si sceglie una volta sola, in cima al passo.
 */
export function SegmentTimes({ eventLogId, mappedAt, closedBy }: { eventLogId: string; mappedAt: string | null; closedBy: string[] }): React.JSX.Element | null {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [choices, setChoices] = React.useState<Omit<TimingChoices, "closedBy">>({ pairs: [], population: "", cancelledBy: [], groupBy: [] });
  const [draft, setDraft] = React.useState({ first: "", then: "" });
  // Un'attivita' scelta in cima come conclusione non puo' anche annullare.
  const cancelledBy = choices.cancelledBy.filter((step) => !closedBy.includes(step));
  const query = useEventLogTimings(eventLogId, mappedAt, { ...choices, cancelledBy, closedBy });
  const pick = (patch: Partial<typeof choices>) => setChoices((current) => ({ ...current, ...patch }));
  const result = query.data;
  const known = choices.pairs.some((pair) => pair.first === draft.first && pair.then === draft.then);
  const count = (key: string, value: number) => t(`${KEY}.${key}`, { count: value, value: formatCount(value, lang) });

  return (
    <div className="sim-comparison-part sim-segment-times" role="group" aria-label={t(`${KEY}.title`)} aria-busy={query.isFetching || undefined}>
      <h3 className="sim-eventlog-title">{t(`${KEY}.title`)}</h3>
      <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
      {query.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)}
          action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(query.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {result && (
        <>
          <div className="sim-eventlog-tiles">
            {POPULATIONS.map((name) => <StatTile key={name} label={t(`${KEY}.populations.${name}`)} value={formatCount(result.populations[name], lang)} />)}
          </div>
          <p className="sim-eventlog-hint">{t(`${KEY}.closedBy`, { steps: result.closed_by.join(", ") })}</p>
          <div className="sim-comparison-choices">
            <Several names={cancelledBy} max={result.steps.length} options={result.steps.filter((step) => !closedBy.includes(step))}
              label={t(`${KEY}.cancelledBy`)} more={t(`${KEY}.cancelledByMore`)} onChange={(next) => pick({ cancelledBy: next })} />
            <label className="sim-field">
              <span>{t(`${KEY}.population`)}</span>
              <select value={choices.population} onChange={(event) => pick({ population: event.target.value as Population | "" })}>
                <option value="">{t(`${KEY}.all`)}</option>
                {POPULATIONS.map((name) => <option key={name} value={name}>{t(`${KEY}.populations.${name}`)}</option>)}
              </select>
            </label>
            {result.columns.length > 0 && (
              <Several names={choices.groupBy} max={MAX_COLUMNS} options={result.columns}
                label={t(`${KEY}.segment`)} more={t(`${KEY}.segmentMore`)} onChange={(next) => pick({ groupBy: next })} />
            )}
          </div>
          {choices.pairs.length < MAX_PAIRS && (
            <form className="sim-comparison-choices" onSubmit={(event) => {
              event.preventDefault();
              if (!draft.first || !draft.then || known) return;
              pick({ pairs: [...choices.pairs, draft] });
              // La catena continua: la fine di un intervallo e' di solito l'inizio del successivo.
              setDraft({ first: draft.then, then: "" });
            }}>
              <Choice label={t(`${KEY}.from`)} value={draft.first} options={result.steps} empty={t(`${KEY}.choose`)} onChange={(first) => setDraft({ ...draft, first })} />
              <Choice label={t(`${KEY}.to`)} value={draft.then} options={result.steps} empty={t(`${KEY}.choose`)} onChange={(then) => setDraft({ ...draft, then })} />
              <div><Button type="submit" size="sm" variant="outline" disabled={!draft.first || !draft.then || known}>{t(`${KEY}.add`)}</Button></div>
            </form>
          )}
          {result.pairs.map((pair, index) => {
            const name = t(`${KEY}.pair`, pair);
            return (
              <div key={name}>
                <div className="sim-segment-head">
                  <strong>{name}</strong>
                  <Button size="icon" variant="ghost" aria-label={t(`${KEY}.drop`, { name })} onClick={() => pick({ pairs: choices.pairs.filter((_, at) => at !== index) })}><X aria-hidden className="size-4" /></Button>
                </div>
                <TimesTable pair={pair} population={t(choices.population ? `${KEY}.populations.${choices.population}` : `${KEY}.all`)} />
                {(pair.unfinished > 0 || pair.overlapping > 0) && (
                  <p className="sim-eventlog-hint">{pair.unfinished > 0 && count("unfinished", pair.unfinished)} {pair.overlapping > 0 && count("overlapping", pair.overlapping)}</p>
                )}
              </div>
            );
          })}
          {result.pairs.length > 0 && (result.other_segments > 0 || result.unassigned > 0) && (
            <p className="sim-eventlog-hint">{result.other_segments > 0 && count("others", result.other_segments)} {result.unassigned > 0 && count("unassigned", result.unassigned)}</p>
          )}
        </>
      )}
    </div>
  );
}

function TimesTable({ pair, population }: { pair: Timings["pairs"][number]; population: string }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const rows = [{ value: population, spread: pair.spread, measured: pair.spread?.cases ?? 0 }, ...pair.segments];
  return (
    <div className="sim-comparison-scroll" role="region" aria-label={t(`${KEY}.pair`, pair)} tabIndex={0}>
      <table className="sim-gap-table">
        <thead>
          <tr>
            <th scope="col">{t(`${KEY}.group`)}</th>
            <th scope="col">{t(`${KEY}.average`)}</th>
            <th scope="col">{t(`${KEY}.median`)}</th>
            <th scope="col">{t(`${KEY}.p90`)}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.value}>
              <th scope="row">{row.value}<small>{t("simulation.eventLog.conformance.cases", { count: row.measured, value: formatCount(row.measured, lang) })}</small></th>
              {row.spread
                ? [row.spread.average, row.spread.typical, row.spread.p90].map((seconds, at) => <td key={at}>{formatDuration(seconds, lang)}</td>)
                : <td colSpan={3}><small>{t(`${KEY}.few`)}</small></td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Una lista che cresce una scelta alla volta: svuotare un campo toglie quella scelta. */
function Several({ names, options, max, label, more, onChange }: {
  names: string[];
  options: string[];
  max: number;
  label: string;
  more: string;
  onChange: (names: string[]) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <div className="sim-comparison-columns">
      {[...names, ""].slice(0, max).map((name, index) => {
        const left = options.filter((option) => option === name || !names.includes(option));
        if (index > 0 && left.length === 0) return null;
        return (
          <Choice key={index} label={index === 0 ? label : more} value={name} options={left} empty={t(`${KEY}.none`)}
            onChange={(next) => onChange([...names.slice(0, index), ...(next ? [next] : []), ...names.slice(index + 1)])} />
        );
      })}
    </div>
  );
}
