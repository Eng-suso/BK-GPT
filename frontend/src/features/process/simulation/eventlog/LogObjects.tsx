import { useTranslation } from "react-i18next";
import { X } from "lucide-react";

import { InlineNotice } from "@/components/feedback";
import { Button } from "@/ui/button";

import { formatCount } from "../simulationResults";
import type { LogObject, ObjectColumn } from "./eventLogTypes";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.objects";
/** Il limite del backend (`ObjectColumn.name`): anche un'intestazione lunga deve dare un nome valido. */
const MAX_NAME = 64;

/** Le colonne che indicano un altro oggetto oltre al caso, ognuna con il nome che avrà nelle analisi. */
export function ObjectColumns<Item extends ObjectColumn & { line?: string }>({ items, columns, names, hint, details, onChange }: {
  items: Item[];
  columns: string[];
  /** L'elenco (`datalist`) dei nomi già usati, da proporre mentre si scrive. */
  names?: string;
  hint?: string;
  /** Che cosa si sa del collegamento, sotto il suo nome. */
  details?: (item: Item, change: (patch: Partial<Item>) => void) => React.ReactNode;
  onChange: (items: (Item | ObjectColumn)[]) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const free = columns.filter((column) => !items.some((item) => item.column === column && !item.line));
  const patch = (item: Item, change: Partial<Item>) => onChange(items.map((one) => (one === item ? { ...one, ...change } : one)));
  return (
    <fieldset className="sim-eventlog-attributes">
      <legend>{t(`${KEY}.title`)}</legend>
      <p className="sim-eventlog-hint">{hint ?? t(`${KEY}.hint`)}</p>
      {items.map((item) => (
        <div key={`${item.column}\n${item.line ?? ""}`} className="sim-eventlog-attribute" data-object>
          <span className="sim-eventlog-attribute-column">{item.line ? `${item.column} + ${item.line}` : item.column}</span>
          <label className="sim-field">
            <span>{t(`${KEY}.name`)}</span>
            <input value={item.name} list={names} maxLength={MAX_NAME} onChange={(event) => patch(item, { name: event.target.value } as Partial<Item>)} />
          </label>
          <Button size="icon" variant="ghost" aria-label={t("simulation.eventLog.removeColumn", { column: item.column })} onClick={() => onChange(items.filter((one) => one !== item))}>
            <X aria-hidden className="size-3" />
          </Button>
          {details?.(item, (change) => patch(item, change))}
        </div>
      ))}
      <label className="sim-field">
        <span className="sr-only">{t(`${KEY}.add`)}</span>
        <select value="" onChange={(event) => event.target.value && onChange([...items, { column: event.target.value, name: event.target.value.slice(0, MAX_NAME) }])}>
          <option value="">{t(`${KEY}.add`)}</option>
          {free.map((column) => <option key={column} value={column}>{column}</option>)}
        </select>
      </label>
    </fieldset>
  );
}

/** Gli oggetti riconosciuti nel file, e i casi in cui guardare solo il caso mescola percorsi distinti. */
export function LogObjects({ objects, separate, pending, onSeparate }: {
  objects: LogObject[];
  /** L'oggetto di cui i percorsi sono già distinti; vuoto = nessuno. */
  separate: string;
  pending: boolean;
  onSeparate: (name: string) => void;
}): React.JSX.Element | null {
  const { t } = useTranslation("process");
  const lang = useLang();
  if (objects.length === 0) return null;
  const mixed = Object.entries(objects.find((one) => one.is_case)?.mixed_cases ?? {});
  return (
    <section className="sim-log-objects" aria-labelledby="eventlog-objects">
      <h3 id="eventlog-objects" className="sim-eventlog-title">{t(`${KEY}.title`)}</h3>
      <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="eventlog-objects">
        <table className="sim-gap-table">
          <thead>
            <tr>{(["object", "count", "events", "leftOut"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}</th>)}</tr>
          </thead>
          <tbody>
            {objects.map((one) => (
              <tr key={one.name}>
                <th scope="row">{one.name}{one.is_case && <small>{t(`${KEY}.case`)}</small>}</th>
                <td>{formatCount(one.objects, lang)}</td>
                <td>{formatCount(one.events, lang)}</td>
                <td>{formatCount(one.left_out, lang)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {separate && (
        <InlineNotice tone="info" title={t(`${KEY}.separated`, { name: separate })}>
          <p>{t(`${KEY}.separatedHint`, { name: separate })}</p>
          <Button size="sm" variant="outline" disabled={pending} onClick={() => onSeparate("")}>{t(`${KEY}.join`)}</Button>
        </InlineNotice>
      )}
      {mixed.filter(([name]) => name !== separate).map(([name, count]) => (
        <InlineNotice key={name} tone="warning" title={t(`${KEY}.mixed`, { count, name })}>
          <p>{t(`${KEY}.mixedHint`)}</p>
          <Button size="sm" variant="outline" disabled={pending} onClick={() => onSeparate(name)}>{t(`${KEY}.separate`, { name })}</Button>
        </InlineNotice>
      ))}
    </section>
  );
}
