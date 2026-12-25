import React from "react";
import { useTranslation } from "react-i18next";
import { ArrowLeft, ChevronRight, X } from "lucide-react";

import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { UploadTooHeavy } from "./eventLogApi";
import type { EventLog } from "./eventLogTypes";
import {
  dateColumns,
  dateFormat,
  linkedIssues,
  newDraft,
  objectNames,
  savedDraft,
  tableName,
  toLinkedTables,
  withoutTable,
  type EventDraft,
  type LinkedDraft,
  type TableDraft,
} from "./linkedTables";
import { ObjectColumns } from "./LogObjects";
import { AttributeList, ColumnSelect, DateFormatSelect, ZoneAndNumbers } from "./MappingFields";
import { Progress } from "./UploadProgress";
import { useLinkTables, useTableColumns } from "./useEventLogImport";

const KEY = "simulation.eventLog.linked";
const NAME_LENGTH = 64;
const ACTIVITY_LENGTH = 200;

/** I file appena scelti, o un log già caricato di cui si rivedono i collegamenti. */
export type LinkedSource = { files: File[] } | { log: EventLog };

export function LinkedTables({ processId, source, onSaved, onClose }: {
  processId: string;
  source: LinkedSource;
  onSaved: (log: EventLog) => void;
  onClose: () => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const tables = useTableColumns(source);
  const initial = React.useMemo(
    () => (tables.data ? (tables.data.choices ? savedDraft({ tables: tables.data.tables, choices: tables.data.choices }) : newDraft(tables.data.tables)) : null),
    [tables.data],
  );
  return (
    <div className="sim-eventlog">
      <div className="sim-eventlog-head">
        <Button size="sm" variant="outline" onClick={onClose}><ArrowLeft aria-hidden className="size-4" />{t("simulation.eventLog.back")}</Button>
        <h3 className="sim-eventlog-section-title">{t(`${KEY}.title`)}</h3>
      </div>
      <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
      {tables.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.unreadable`)} action={<Button size="sm" variant="outline" onClick={() => void tables.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(tables.error, t(`${KEY}.unreadable`))}
        </InlineNotice>
      )}
      {tables.isPending && <Skeleton className="h-28 w-full" aria-hidden />}
      {initial && <LinksForm initial={initial} processId={processId} source={source} onSaved={onSaved} />}
    </div>
  );
}

function LinksForm({ initial, processId, source, onSaved }: { initial: LinkedDraft; processId: string; source: LinkedSource; onSaved: (log: EventLog) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const [draft, setDraft] = React.useState(initial);
  const [sent, setSent] = React.useState(0);
  const save = useLinkTables(processId);
  const issues = linkedIssues(draft);
  const names = objectNames(draft);
  const codeOnly = withoutTable(draft);
  const patch = (index: number, change: Partial<TableDraft>) =>
    setDraft((current) => ({ ...current, tables: current.tables.map((table, at) => (at === index ? { ...table, ...change } : table)) }));
  return (
    <div className="sim-eventlog-form">
      {draft.tables.map((table, index) => (
        <TableCard key={tableName(table)} table={table} names={names} first={index === 0} onChange={(change) => patch(index, change)} />
      ))}
      {codeOnly.length > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.codeOnly`, { names: codeOnly.join(", ") })}</p>}
      <details className="sim-eventlog-advanced">
        <summary>{t("simulation.eventLog.advancedFormats")}</summary>
        <ZoneAndNumbers value={draft} onChange={(change) => setDraft((current) => ({ ...current, ...change }))} />
      </details>
      {save.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)}>{save.error instanceof UploadTooHeavy ? t("simulation.eventLog.tooHeavy") : httpErrorMessage(save.error, t(`${KEY}.failed`))}</InlineNotice>
      )}
      {save.isPending && "files" in source && (
        <Progress label={sent < 1 ? t(`${KEY}.sending`, { count: source.files.length }) : t("simulation.eventLog.received")} share={sent} />
      )}
      <div className="sim-eventlog-actions">
        <Button size="sm" disabled={issues.length > 0 || save.isPending}
          onClick={() => { setSent(0); save.mutate({ source, choices: toLinkedTables(draft), onProgress: setSent }, { onSuccess: onSaved }); }}>
          {save.isPending ? t(`${KEY}.saving`) : t(`${KEY}.save`)}
        </Button>
      </div>
      {issues.length > 0 && (
        <InlineNotice tone="info" title={t(`${KEY}.incomplete`)}>
          <ul>
            {issues.map((issue) => (
              <li key={`${issue.file}-${issue.missing}-${"column" in issue ? issue.column : ""}`}>
                {issue.file ? `${issue.file}: ` : ""}{t(`${KEY}.missing.${issue.missing}`, { column: "column" in issue ? issue.column : "" })}
              </li>
            ))}
          </ul>
        </InlineNotice>
      )}
    </div>
  );
}

function TableCard({ table, names, first, onChange }: { table: TableDraft; names: string[]; first: boolean; onChange: (change: Partial<TableDraft>) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const listId = React.useId();
  const [opened] = React.useState(first);
  const described = [table.type.trim(), t(`${KEY}.links`, { count: table.links.length }), t(`${KEY}.events`, { count: table.events.length })].filter(Boolean);
  return (
    <details className="sim-linked-table" open={opened}>
      <summary><ChevronRight aria-hidden className="size-4" /><strong>{tableName(table)}</strong><span>{table.used ? described.join(" · ") : t(`${KEY}.excluded`)}</span></summary>
      <datalist id={listId}>{names.map((name) => <option key={name} value={name} />)}</datalist>
      <div className="sim-eventlog-form">
        <label className="sim-eventlog-check"><input type="checkbox" checked={table.used} onChange={(event) => onChange({ used: event.target.checked })} />{t(`${KEY}.used`)}</label>
        <div className="sim-eventlog-preview" tabIndex={0} role="group" aria-label={t(`${KEY}.sample`, { file: tableName(table) })}>
          <table>
            <thead><tr>{table.columns.map((column) => <th key={column} scope="col">{column}</th>)}</tr></thead>
            <tbody>{table.sample_rows.slice(0, 3).map((row, at) => <tr key={at}>{row.map((cell, column) => <td key={column}>{cell}</td>)}</tr>)}</tbody>
          </table>
        </div>
        {table.used && <>
        <div className="sim-linked-pair">
          <label className="sim-field">
            <span>{t(`${KEY}.type`)}</span>
            <input value={table.type} list={listId} maxLength={NAME_LENGTH} placeholder={t(`${KEY}.typeExample`)} onChange={(event) => onChange({ type: event.target.value })} />
          </label>
          <ColumnSelect label={t(`${KEY}.id`)} value={table.id} columns={table.columns} empty={t(`${KEY}.noColumn`)} onChange={(id) => onChange({ id })} />
        </div>
        <ObjectColumns items={table.links} columns={table.columns.filter((column) => column !== table.id)} names={listId} hint={t(`${KEY}.linksHint`)} onChange={(links) => onChange({ links })} />
        <TableEvents table={table} onChange={(events) => onChange({ events })} />
        {dateColumns(table).map((column) => (
          <label key={column} className="sim-field">
            <span>{t(`${KEY}.dateFormat`, { column })}</span>
            <DateFormatSelect value={dateFormat(table, column)} onChange={(pattern) => onChange({ dates: { ...table.dates, [column]: pattern } })} />
          </label>
        ))}
        <details className="sim-eventlog-advanced">
          <summary>{t("simulation.eventLog.optionalColumns")}</summary>
          <ColumnSelect label={t("simulation.eventLog.field.resource")} value={table.resource} columns={table.columns} optional onChange={(resource) => onChange({ resource })} />
          <AttributeList level={table.type.trim() ? "object" : "event"} items={table.attributes} columns={table.columns} onChange={(attributes) => onChange({ attributes })} />
        </details>
        </>}
      </div>
    </details>
  );
}

function TableEvents({ table, onChange }: { table: TableDraft; onChange: (events: EventDraft[]) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const patch = (index: number, change: Partial<EventDraft>) => onChange(table.events.map((event, at) => (at === index ? { ...event, ...change } : event)));
  return (
    <fieldset className="sim-eventlog-attributes">
      <legend>{t(`${KEY}.eventDates`)}</legend>
      <p className="sim-eventlog-hint">{t(`${KEY}.eventDatesHint`)}</p>
      {table.events.map((event, index) => (
        <div key={event.column} className="sim-eventlog-attribute" data-event>
          <span className="sim-eventlog-attribute-column">{event.column}</span>
          <ColumnSelect label={t(`${KEY}.activityFrom`)} value={event.activityColumn} columns={table.columns.filter((column) => column !== event.column)} empty={t(`${KEY}.activityFixed`)}
            onChange={(activityColumn) => patch(index, { activityColumn })} />
          {!event.activityColumn && (
            <label className="sim-field">
              <span>{t(`${KEY}.activity`)}</span>
              <input value={event.activity} maxLength={ACTIVITY_LENGTH} placeholder={t(`${KEY}.activityExample`)} onChange={(change) => patch(index, { activity: change.target.value })} />
            </label>
          )}
          <Button size="icon" variant="ghost" aria-label={t("simulation.eventLog.removeColumn", { column: event.column })} onClick={() => onChange(table.events.filter((_, at) => at !== index))}>
            <X aria-hidden className="size-3" />
          </Button>
        </div>
      ))}
      <label className="sim-field">
        <span className="sr-only">{t(`${KEY}.addEvent`)}</span>
        <select value="" onChange={(event) => event.target.value && onChange([...table.events, { column: event.target.value, activity: "", activityColumn: "" }])}>
          <option value="">{t(`${KEY}.addEvent`)}</option>
          {table.columns.filter((column) => !table.events.some((event) => event.column === column)).map((column) => <option key={column} value={column}>{column}</option>)}
        </select>
      </label>
    </fieldset>
  );
}
