import React from "react";
import { useTranslation } from "react-i18next";
import { Download } from "lucide-react";

import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";

import { formatCount } from "../simulationResults";
import { downloadOcel, OCEL_DOWNLOADS, type OcelDownload } from "./eventLogApi";
import type { EventLog, ObjectTypeChoice } from "./eventLogTypes";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.objectLog";
const FORMAT_NAME: Record<OcelDownload, string> = { json: "JSON", xml: "XML", sqlite: "SQLite" };

/** In un log a oggetti il caso non è una colonna: è uno dei tipi di oggetto che il file elenca. */
export function AnalysedObject({ types, value, onChange }: {
  types: ObjectTypeChoice[];
  value: string;
  onChange: (name: string) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const group = React.useId();
  return (
    <section className="sim-log-objects" aria-labelledby={group}>
      <h3 id={group} className="sim-eventlog-title">{t(`${KEY}.title`)}</h3>
      <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
      <div className="sim-comparison-scroll" role="radiogroup" aria-labelledby={group}>
        <table className="sim-gap-table">
          <thead>
            <tr>{(["object", "count", "events"] as const).map((name) => <th key={name} scope="col">{t(`simulation.eventLog.objects.column.${name}`)}</th>)}</tr>
          </thead>
          <tbody>
            {types.map((type) => (
              <tr key={type.name}>
                <th scope="row">
                  <label className="sim-object-choice">
                    {/* Un tipo che nessun evento riguarda non ha un percorso da analizzare. */}
                    <input type="radio" name={group} checked={value === type.name} disabled={type.events === 0} onChange={() => onChange(type.name)} />
                    {type.name}
                  </label>
                </th>
                <td>{formatCount(type.objects, lang)}</td>
                <td>{formatCount(type.events, lang)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Il log nello standard OCEL 2.0, per aprirlo in un altro strumento. */
export function OcelExport({ log }: { log: Pick<EventLog, "id" | "name"> }): React.JSX.Element {
  const { t } = useTranslation("process");
  const [busy, setBusy] = React.useState<OcelDownload | null>(null);
  const [error, setError] = React.useState<unknown>(null);
  const download = async (format: OcelDownload) => {
    setBusy(format);
    setError(null);
    try {
      await downloadOcel(log, format);
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(null);
    }
  };
  return (
    <details className="sim-eventlog-advanced">
      <summary>{t(`${KEY}.export`)}</summary>
      <p className="sim-eventlog-hint">{t(`${KEY}.exportHint`)}</p>
      <div className="sim-eventlog-actions">
        {OCEL_DOWNLOADS.map((format) => (
          <Button key={format} size="sm" variant="outline" disabled={busy !== null} aria-label={t(`${KEY}.exportAs`, { format: FORMAT_NAME[format] })} onClick={() => void download(format)}>
            <Download aria-hidden className="size-4" />
            {busy === format ? t(`${KEY}.exporting`) : FORMAT_NAME[format]}
          </Button>
        ))}
      </div>
      {error !== null && <InlineNotice tone="error" title={t(`${KEY}.exportFailed`)}>{httpErrorMessage(error, t(`${KEY}.exportFailed`))}</InlineNotice>}
    </details>
  );
}
