import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { Checkbox } from "@/ui/checkbox";

import { formatCount } from "../simulationResults";
import { Choice } from "./ConcludedCases";
import { useLang } from "./useLang";
import type { DocumentChoices, Documents } from "./documentsApi";

const KEY = "simulation.eventLog.amounts";

/** La colonna con importo o quantita' di ogni documento, e lo scostamento che il cliente accetta. */
export function DocumentAmounts({ result, onChange }: { result: Documents & { asked: DocumentChoices }; onChange: (choices: Partial<DocumentChoices>) => void }): React.JSX.Element | null {
  const { t } = useTranslation("process");
  const lang = useLang();
  const copiesId = React.useId();
  const { amount, tolerance, once } = result.asked;
  if (result.kinds.length === 0) return null;
  const columns = [...result.amounts, ...result.flat_amounts];
  const number = (key: "percent" | "value") => (
    <label className="sim-field">
      <span>{t(`${KEY}.${key}`)}</span>
      {/* Si applica uscendo dal campo o con Invio: a ogni cifra il log si rileggerebbe da capo. */}
      <input type="number" min="0" max={key === "percent" ? 100 : undefined} step="any" defaultValue={tolerance[key] || ""} placeholder="0"
        onBlur={(event) => {
          const next = Math.max(0, Number(event.target.value) || 0);
          if (event.target.validity.valid && next !== tolerance[key]) onChange({ tolerance: { ...tolerance, [key]: next } });
        }}
        onKeyDown={(event) => { if (event.key === "Enter") event.currentTarget.blur(); }} />
    </label>
  );
  return (
    <div className="sim-comparison-part" role="group" aria-label={t(`${KEY}.title`)}>
      <h3 className="sim-eventlog-title">{t(`${KEY}.title`)}</h3>
      {columns.length > 0 ? (
        <>
          <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
          <div className="sim-comparison-choices">
            <Choice label={t(`${KEY}.column`)} value={amount} options={columns} empty={t(`${KEY}.none`)} onChange={(next) => onChange({ amount: next })} />
            {amount && number("percent")}
            {amount && number("value")}
          </div>
          {result.copies > 0 && (
            <>
              <label className="flex items-center gap-2 text-sm font-medium text-foreground">
                <Checkbox checked={once} aria-describedby={copiesId} onCheckedChange={(checked) => onChange({ once: checked === true })} />
                {t(`${KEY}.once`)}
              </label>
              <p id={copiesId} className="sim-eventlog-hint">{t(`${KEY}.copies`, { count: result.copies, value: formatCount(result.copies, lang) })}</p>
            </>
          )}
        </>
      ) : <p className="sim-eventlog-hint">{t(`${KEY}.missing`)}</p>}
      {result.flat_amounts.includes(amount) && !once && <InlineNotice tone="warning" title={t(`${KEY}.flat`, { column: amount })}>{t(`${KEY}.flatHint`)}</InlineNotice>}
    </div>
  );
}
