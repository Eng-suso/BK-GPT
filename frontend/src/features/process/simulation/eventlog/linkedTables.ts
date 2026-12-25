import type { AttributeColumn, LinkedTablesChoices, ObjectColumn, SavedLinkedTables, TableColumns } from "./eventLogTypes";
import { DEFAULT_TIMEZONE, type Thousands } from "./eventLogMapping";
import { detectDateFormat } from "./eventLogSuggestions";

/**
 * Piu' tabelle di un gestionale lette come un solo log: la bozza che il consulente modifica e la sua
 * traduzione nel `LinkedTables` del backend. Che cos'e' una riga, a che cosa si collega e quali date sono
 * eventi lo dice il consulente; dai valori si riconosce solo come sono scritte le date.
 */

export type EventDraft = { column: string; activity: string; /** Vuota = vale il nome scritto in `activity`. */ activityColumn: string };

export type TableDraft = TableColumns & {
  /** Un foglio che non serve resta fuori dal log. */
  used: boolean;
  type: string;
  id: string;
  links: ObjectColumn[];
  events: EventDraft[];
  resource: string;
  attributes: AttributeColumn[];
  /** I formati scelti a mano, per colonna. */
  dates: Record<string, string>;
};

export type LinkedDraft = { tables: TableDraft[]; timezone: string; decimal: "." | ","; thousands: Thousands };

export type LinkedIssue = { file: string; missing: "type" | "id" | "about" | "linkType" | "activity" | "dateFormat" | "attributeName" | "sameObject"; column?: string } | { file: null; missing: "events" };

export function newDraft(tables: TableColumns[]): LinkedDraft {
  return {
    tables: tables.map((table) => ({ ...table, used: true, type: "", id: "", links: [], events: [], resource: "", attributes: [], dates: {} })),
    timezone: DEFAULT_TIMEZONE, decimal: ".", thousands: "",
  };
}

/** Il nome di una tabella: un file CSV, o un foglio di un Excel. */
export function tableName(table: { file: string; sheet?: string | null }): string {
  return table.sheet ? `${table.file} · ${table.sheet}` : table.file;
}

export function savedDraft({ tables, choices }: SavedLinkedTables): LinkedDraft {
  const chosen = new Map(choices.tables.map((saved) => [tableName(saved), saved]));
  const blank = newDraft(tables).tables;
  return {
    tables: tables.map((table, index) => ({ table, blank: blank[index], saved: chosen.get(tableName(table)) })).map(({ table, blank, saved }) => (!saved ? { ...blank, used: false } : {
      ...table, used: true,
      type: saved.type ?? "", id: saved.id ?? "", resource: saved.resource ?? "", attributes: saved.attributes,
      links: saved.links.map((link) => ({ column: link.column, name: link.type })),
      events: saved.events.map((event) => ({ column: event.column, activity: event.activity ?? "", activityColumn: event.activity_column ?? "" })),
      dates: Object.fromEntries(Object.entries(saved.dates).map(([column, pattern]) => [column, pattern ?? ""])),
    })),
    timezone: choices.timezone, ...choices.numbers,
  };
}

/** Come si leggono le date di una colonna; `null` se dagli esempi non si capisce. */
export function dateFormat(table: TableDraft, column: string): string | null {
  if (table.dates[column] !== undefined) return table.dates[column];
  const at = table.columns.indexOf(column);
  const { pattern, ambiguous } = detectDateFormat(table.sample_rows.map((row) => row[at] ?? ""));
  return ambiguous ? null : pattern;
}

export function dateColumns(table: TableDraft): string[] {
  return [...new Set([...table.events.map((event) => event.column), ...table.attributes.filter((one) => one.type === "date").map((one) => one.column)])];
}

/** I nomi degli oggetti gia' indicati, da riusare: due nomi diversi sono due oggetti diversi. */
export function objectNames(draft: LinkedDraft): string[] {
  return [...new Set(draft.tables.filter((table) => table.used).flatMap((table) => [table.type, ...table.links.map((link) => link.name)]).map((name) => name.trim()).filter(Boolean))];
}

/** Gli oggetti di cui si conosce solo il codice, perche' nessuna tabella li descrive. */
export function withoutTable(draft: LinkedDraft): string[] {
  const described = new Set(draft.tables.filter((table) => table.used).map((table) => table.type.trim()));
  return objectNames(draft).filter((name) => !described.has(name));
}

export function linkedIssues(draft: LinkedDraft): LinkedIssue[] {
  const tables = draft.tables.filter((table) => table.used);
  const issues: LinkedIssue[] = tables.flatMap((table, index): LinkedIssue[] => {
    const type = table.type.trim();
    const say = (missing: Exclude<LinkedIssue["missing"], "events">, column?: string): LinkedIssue => ({ file: tableName(table), missing, column });
    return [
      ...(table.id && !type ? [say("type")] : []),
      ...(type && !table.id ? [say("id")] : []),
      ...(!type && !table.id && table.links.length === 0 ? [say("about")] : []),
      ...(type && tables.findIndex((other) => other.type.trim() === type) < index ? [say("sameObject")] : []),
      ...table.links.filter((link) => !link.name.trim()).map((link) => say("linkType", link.column)),
      ...table.events.filter((event) => !event.activityColumn && !event.activity.trim()).map((event) => say("activity", event.column)),
      ...dateColumns(table).filter((column) => dateFormat(table, column) === null).map((column) => say("dateFormat", column)),
      ...table.attributes.filter((one) => !one.name.trim()).map((one) => say("attributeName", one.column)),
    ];
  });
  return tables.some((table) => table.events.length > 0) ? issues : [...issues, { file: null, missing: "events" }];
}

export function toLinkedTables(draft: LinkedDraft): LinkedTablesChoices {
  return {
    tables: draft.tables.filter((table) => table.used).map((table) => ({
      file: table.file,
      sheet: table.sheet ?? null,
      type: table.type.trim() || null,
      id: table.id || null,
      links: table.links.map((link) => ({ column: link.column, type: link.name.trim() })),
      events: table.events.map((event) => ({
        column: event.column, activity: event.activityColumn ? null : event.activity.trim(), activity_column: event.activityColumn || null,
      })),
      resource: table.resource || null,
      attributes: table.attributes.map((one) => ({ ...one, name: one.name.trim() })),
      dates: Object.fromEntries(dateColumns(table).map((column) => [column, dateFormat(table, column) || null])),
    })),
    timezone: draft.timezone,
    numbers: { decimal: draft.decimal, thousands: draft.thousands },
  };
}
