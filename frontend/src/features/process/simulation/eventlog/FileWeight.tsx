import { useTranslation } from "react-i18next";

import type { EventLog } from "./eventLogTypes";
import { useLang } from "./useLang";

const UNITS = ["kilobyte", "megabyte", "gigabyte"] as const;

/** «14,4 MB»: con un decimale finché serve a capire. */
function weight(bytes: number, lang: string): string {
  const step = Math.min(UNITS.length - 1, Math.max(0, Math.floor(Math.log(Math.max(bytes, 1)) / Math.log(1024)) - 1));
  const value = Math.max(bytes / 1024 ** (step + 1), 0.1);
  return new Intl.NumberFormat(lang, { style: "unit", unit: UNITS[step], unitDisplay: "short", maximumFractionDigits: value < 100 ? 1 : 0 }).format(value);
}

/** Quanto pesa il file del consulente e quanto occupa conservato, senza perdere niente. */
export function FileWeight({ log }: { log: Pick<EventLog, "byte_size" | "stored_size"> }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const compressed = log.stored_size < log.byte_size;
  return (
    <p className="sim-eventlog-hint">
      {t(`simulation.eventLog.weight.${compressed ? "compressed" : "plain"}`, { original: weight(log.byte_size, lang), stored: weight(log.stored_size, lang) })}
    </p>
  );
}
