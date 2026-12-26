import React from "react";
import { X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/ui/button";

import { formatCount } from "../simulationResults";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.comparison";

export function Choice({ label, value, options, empty, disabled, onChange }: {
  label: string;
  value: string;
  options: string[];
  empty?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
}): React.JSX.Element {
  return (
    <label className="sim-field">
      <span>{label}</span>
      <select value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
        {empty !== undefined && <option value="">{empty}</option>}
        {options.map((option) => <option key={option} value={option}>{option}</option>)}
      </select>
    </label>
  );
}

/** Che cosa vuol dire "concluso": un processo puo' finire in piu' modi, e lo sa il consulente. */
export function ConcludedCases({ report, object, note, disabled, onChange }: {
  report: { steps: string[]; closed_by: string[]; other_endings: { activity: string; cases: number }[]; cases: number; concluded: number };
  /** Un tipo di oggetto diverso dal caso, se è di quello che si parla. */
  object?: string;
  /** Perche' conta: che cosa si calcola solo sui casi conclusi. */
  note: string;
  disabled?: boolean;
  onChange: (closedBy: string[]) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [main, ...others] = report.closed_by;
  return (
    <div className="sim-comparison-part">
      <Choice label={object ? t(`${KEY}.objectClosedBy`, { object }) : t(`${KEY}.closedBy`)} value={main} options={report.steps} disabled={disabled} onChange={(step) => onChange([step, ...others.filter((other) => other !== step)])} />
      {others.length > 0 && (
        <ul className="sim-comparison-endings" aria-label={t(`${KEY}.alsoClosedBy`)}>
          {others.map((step) => (
            <li key={step}>
              <span>{t(`${KEY}.orStep`, { step })}</span>
              <Button size="icon" variant="ghost" disabled={disabled} aria-label={t(`${KEY}.dropEnding`, { step })} onClick={() => onChange(report.closed_by.filter((other) => other !== step))}>
                <X aria-hidden className="size-4" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <p className="sim-eventlog-hint">
        {t(`${KEY}.${object ? "concludedObjects" : "concluded"}`, { object, concluded: formatCount(report.concluded, lang), total: formatCount(report.cases, lang) })}{" "}
        {note}
      </p>
      {report.other_endings.length > 0 && (
        <>
          <p className="sim-eventlog-hint">{t(`${KEY}.${object ? "objectOtherEndings" : "otherEndings"}`, { object })}</p>
          <ul className="sim-comparison-endings">
            {report.other_endings.map((ending) => (
              <li key={ending.activity}>
                <span>{ending.activity}<small>{t(object ? "simulation.eventLog.rules.objects" : "simulation.eventLog.conformance.cases", { count: ending.cases, value: formatCount(ending.cases, lang) })}</small></span>
                <Button size="sm" variant="outline" disabled={disabled} aria-label={t(`${KEY}.addEndingLabel`, { step: ending.activity })} onClick={() => onChange([...report.closed_by, ending.activity])}>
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
