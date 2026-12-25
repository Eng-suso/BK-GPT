import { useTranslation } from "react-i18next";
import { ArrowLeft } from "lucide-react";

import { Button } from "@/ui/button";

import type { TableColumns } from "./eventLogTypes";

const KEY = "simulation.eventLog.sheets";
const SHOWN_COLUMNS = 6;

/** Un Excel con più fogli: se ne analizza uno, oppure si collegano come tabelle. */
export function SheetChoice({ file, sheets, busy, onChoose, onLink, onClose }: {
  file: string;
  sheets: TableColumns[];
  busy: boolean;
  onChoose: (sheet: string) => void;
  onLink: () => void;
  onClose: () => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <section className="sim-eventlog-form" aria-labelledby="eventlog-sheets">
      <div className="sim-eventlog-head">
        <Button size="sm" variant="outline" disabled={busy} onClick={onClose}><ArrowLeft aria-hidden className="size-4" />{t("simulation.eventLog.back")}</Button>
        <div className="sim-eventlog-file">
          <strong id="eventlog-sheets">{file}</strong>
          <span>{t(`${KEY}.count`, { count: sheets.length })}</span>
        </div>
      </div>
      <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
      <ul className="sim-eventlog-list" aria-labelledby="eventlog-sheets">
        {sheets.map(({ sheet, columns }) => (
          <li key={sheet}>
            <div className="sim-eventlog-item">
              <strong>{sheet}</strong>
              <span>{columns.slice(0, SHOWN_COLUMNS).join(" · ")}{columns.length > SHOWN_COLUMNS ? ` · ${t(`${KEY}.moreColumns`, { count: columns.length - SHOWN_COLUMNS })}` : ""}</span>
            </div>
            <Button size="sm" variant="outline" disabled={busy} aria-label={t(`${KEY}.analyseNamed`, { name: sheet })} onClick={() => onChoose(sheet ?? "")}>{t(`${KEY}.analyse`)}</Button>
          </li>
        ))}
      </ul>
      <div className="sim-eventlog-actions">
        <p className="sim-eventlog-hint">{t(`${KEY}.linkHint`)}</p>
        <Button size="sm" variant="outline" disabled={busy} onClick={onLink}>{t(`${KEY}.link`)}</Button>
      </div>
    </section>
  );
}
