import React from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/ui/button";

import { formatCount, formatDuration, formatPercent } from "../simulationResults";
import type { Performance } from "./performanceApi";
import type { WorkingHours } from "./rulesApi";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.performance.resources";
const DAYS = [0, 1, 2, 3, 4, 5, 6];
const OFFICE: WorkingHours = { days: [0, 1, 2, 3, 4], opens: 540, closes: 1080 };
/** Mezzanotte di fine giornata in un campo orario è 00:00. */
const clock = (minutes: number) => [Math.floor(minutes / 60) % 24, minutes % 60].map((part) => String(part).padStart(2, "0")).join(":");
const minutes = (text: string) => { const [hour, minute] = text.split(":").map(Number); return hour * 60 + minute; };

/** Ore occupate di ogni risorsa, senza contare due volte i lavori sovrapposti; l'utilizzo solo con un orario dichiarato. */
export function ResourceUse({ result, pending, onSave }: { result: Performance; pending: boolean; onSave: (hours: WorkingHours) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const { resources } = result;
  const timed = resources.some((one) => one.busy !== null);
  const missing = <span className="sim-gap-missing">{t("simulation.eventLog.performance.basis.none")}</span>;
  return (
    <div className="sim-comparison-part">
      <h4 id="performance-resources" className="sim-eventlog-title">{t(`${KEY}.title`)}</h4>
      {resources.length === 0 ? <p className="sim-eventlog-hint">{t(`${KEY}.none`)}</p> : (
        <>
          <p className="sim-eventlog-hint">{t(`${KEY}.${timed ? "hint" : "noStart"}`)}</p>
          {timed && <HoursForm key={JSON.stringify(result.hours)} hours={result.hours} pending={pending} onSave={onSave} />}
          <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="performance-resources">
            <table className="sim-gap-table">
              <thead>
                <tr>
                  {(["name", "events", "days"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}</th>)}
                  {timed && (["busy", "utilization", "outside"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}</th>)}
                </tr>
              </thead>
              <tbody>
                {resources.map((one) => (
                  <tr key={one.name}>
                    <th scope="row">{one.name}</th>
                    <td>{formatCount(one.events, lang)}</td>
                    <td>{formatCount(one.days, lang)}</td>
                    {timed && (
                      <>
                        <td>{one.busy === null ? missing : formatDuration(one.busy, lang)}{Boolean(one.overlapping) && <small>{t(`${KEY}.overlapping`, { value: formatDuration(one.overlapping ?? 0, lang) })}</small>}</td>
                        <td>{one.utilization === null ? missing : formatPercent(one.utilization)}</td>
                        <td>{one.outside === null ? missing : formatDuration(one.outside, lang)}</td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {result.other_resources > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.others`, { count: result.other_resources, value: formatCount(result.other_resources, lang) })}</p>}
        </>
      )}
      {resources.length > 0 && result.nobody > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.nobody`, { count: result.nobody, value: formatCount(result.nobody, lang) })}</p>}
    </div>
  );
}

function HoursForm({ hours, pending, onSave }: { hours: WorkingHours | null; pending: boolean; onSave: (hours: WorkingHours) => void }): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const [draft, setDraft] = React.useState(hours ?? OFFICE);
  const weekday = new Intl.DateTimeFormat(i18n.language, { weekday: "short", timeZone: "UTC" });
  const valid = draft.days.length > 0 && draft.closes > draft.opens;
  const time = (name: "opens" | "closes") => (
    <label className="sim-field"><span>{t(`${KEY}.${name}`)}</span>
      <input type="time" value={clock(draft[name])} onChange={(event) => {
        if (!event.target.value) return;
        const value = minutes(event.target.value);
        setDraft({ ...draft, [name]: name === "closes" && value === 0 ? 1440 : value });
      }} />
    </label>
  );
  return (
    <form className="sim-rule-form" onSubmit={(event) => { event.preventDefault(); if (valid && !pending) onSave(draft); }}>
      <p className="sim-eventlog-hint">{t(`${KEY}.${hours ? "declared" : "undeclared"}`)}</p>
      <div className="sim-performance-objects" role="group" aria-label={t(`${KEY}.workingDays`)}>
        {DAYS.map((day) => (
          <label key={day}>
            <input type="checkbox" checked={draft.days.includes(day)} onChange={(event) => setDraft({ ...draft, days: event.target.checked ? [...draft.days, day].sort() : draft.days.filter((one) => one !== day) })} />
            {/* Il 5 gennaio 2026 è un lunedì. */}
            {weekday.format(new Date(Date.UTC(2026, 0, 5 + day)))}
          </label>
        ))}
      </div>
      <div className="sim-comparison-choices">{time("opens")}{time("closes")}</div>
      <div className="sim-eventlog-actions">
        {hours && <Button type="button" size="sm" variant="ghost" disabled={pending} onClick={() => onSave({ ...hours, days: [] })}>{t(`${KEY}.remove`)}</Button>}
        <Button type="submit" size="sm" variant="outline" disabled={!valid || pending}>{t(`${KEY}.save`)}</Button>
      </div>
    </form>
  );
}
