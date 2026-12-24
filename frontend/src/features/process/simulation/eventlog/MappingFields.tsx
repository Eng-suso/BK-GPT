import React from "react";
import { useTranslation } from "react-i18next";
import { X } from "lucide-react";

import { Button } from "@/ui/button";

import { addAttribute, type MappingDraft, type Thousands } from "./eventLogMapping";
import { DATE_FORMATS } from "./eventLogSuggestions";
import { ATTRIBUTE_TYPES, type AttributeColumn, type AttributeType } from "./eventLogTypes";

/** I campi con cui si dice come leggere un file: gli stessi per un log solo e per piu' tabelle collegate. */

export function ColumnSelect({ label, hint, value, columns, optional, empty, onChange }: {
  label: string;
  hint?: string;
  value: string;
  columns: string[];
  optional?: boolean;
  /** Che cosa vuol dire non scegliere una colonna, quando non vuol dire «nessuna». */
  empty?: string;
  onChange: (value: string) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const hintId = React.useId();
  return (
    <label className="sim-field">
      <span>{label}</span>
      <select value={value} aria-describedby={hint ? hintId : undefined} onChange={(event) => onChange(event.target.value)}>
        <option value="">{empty ?? (optional ? t("simulation.eventLog.notMapped") : t("simulation.eventLog.choose"))}</option>
        {columns.map((column) => <option key={column} value={column}>{column}</option>)}
      </select>
      {hint && <small id={hintId}>{hint}</small>}
    </label>
  );
}

export function AttributeList({ level, items, columns, onChange }: {
  level: "case" | "event" | "object";
  items: AttributeColumn[];
  columns: string[];
  onChange: (items: AttributeColumn[]) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const patch = (index: number, value: Partial<AttributeColumn>) => onChange(items.map((item, i) => (i === index ? { ...item, ...value } : item)));
  return (
    <fieldset className="sim-eventlog-attributes">
      <legend>{t(`simulation.eventLog.attributes.${level}`)}</legend>
      {items.map((item, index) => (
        <div key={`${item.column}-${index}`} className="sim-eventlog-attribute">
          <span className="sim-eventlog-attribute-column">{item.column}</span>
          <label className="sim-field">
            <span>{t("simulation.eventLog.attributes.name")}</span>
            <input value={item.name} maxLength={64} onChange={(event) => patch(index, { name: event.target.value })} />
          </label>
          <label className="sim-field">
            <span>{t("simulation.eventLog.attributes.type")}</span>
            <select value={item.type} onChange={(event) => patch(index, { type: event.target.value as AttributeType })}>
              {ATTRIBUTE_TYPES.map((type) => <option key={type} value={type}>{t(`simulation.eventLog.attributes.typeName.${type}`)}</option>)}
            </select>
          </label>
          <Button size="icon" variant="ghost" aria-label={t("simulation.eventLog.removeColumn", { column: item.column })} onClick={() => onChange(items.filter((_, i) => i !== index))}>
            <X aria-hidden className="size-3" />
          </Button>
        </div>
      ))}
      <label className="sim-field">
        <span className="sr-only">{t(`simulation.eventLog.attributes.add.${level}`)}</span>
        <select value="" onChange={(event) => event.target.value && onChange(addAttribute(items, event.target.value))}>
          <option value="">{t(`simulation.eventLog.attributes.add.${level}`)}</option>
          {columns.map((column) => <option key={column} value={column}>{column}</option>)}
        </select>
      </label>
    </fieldset>
  );
}

/** `null` = nel file la data non e' chiara, e il formato va scelto. */
export function DateFormatSelect({ value, onChange }: { value: string | null; onChange: (pattern: string) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <select value={value ?? "__choose__"} onChange={(event) => onChange(event.target.value)}>
      {value === null && <option value="__choose__">{t("simulation.eventLog.chooseDateFormat")}</option>}
      {value !== null && !DATE_FORMATS.some((format) => format.value === value) && <option value={value}>{value}</option>}
      {DATE_FORMATS.map((format) => <option key={format.value} value={format.value}>{format.sample}</option>)}
    </select>
  );
}

type Formats = Pick<MappingDraft, "timezone" | "decimal" | "thousands">;

export function ZoneAndNumbers({ value, onChange }: { value: Formats; onChange: (patch: Partial<Formats>) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <>
        <label className="sim-field">
          <span>{t("simulation.eventLog.field.timezone")}</span>
          <select value={value.timezone} onChange={(event) => onChange({ timezone: event.target.value })}>
            {(["Europe/Rome", "UTC", "Europe/London", "America/New_York", "America/Los_Angeles", "Asia/Dubai"] as const).map((zone) => <option key={zone} value={zone}>{zone}</option>)}
            {!(["Europe/Rome", "UTC", "Europe/London", "America/New_York", "America/Los_Angeles", "Asia/Dubai"] as string[]).includes(value.timezone) && <option value={value.timezone}>{value.timezone}</option>}
          </select>
        </label>
        <label className="sim-field">
          <span>{t("simulation.eventLog.field.decimal")}</span>
          <select value={value.decimal} onChange={(event) => onChange({ decimal: event.target.value as "." | "," })}>
            <option value=".">{t("simulation.eventLog.separator.dot")}</option>
            <option value=",">{t("simulation.eventLog.separator.comma")}</option>
          </select>
        </label>
        <label className="sim-field">
          <span>{t("simulation.eventLog.field.thousands")}</span>
          <select value={value.thousands} onChange={(event) => onChange({ thousands: event.target.value as Thousands })}>
            <option value="">{t("simulation.eventLog.separator.none")}</option>
            <option value=".">{t("simulation.eventLog.separator.dot")}</option>
            <option value=",">{t("simulation.eventLog.separator.comma")}</option>
            <option value=" ">{t("simulation.eventLog.separator.space")}</option>
            <option value="'">{t("simulation.eventLog.separator.apostrophe")}</option>
          </select>
        </label>
    </>
  );
}
