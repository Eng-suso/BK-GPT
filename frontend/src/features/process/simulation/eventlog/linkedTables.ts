import type { AttributeColumn, LinkedTablesChoices, ObjectColumn, SavedLinkedTables, TableColumns, TableRelation, TableRelations } from "./eventLogTypes";
import { DEFAULT_TIMEZONE, type Thousands } from "./eventLogMapping";
import { detectDateFormat } from "./eventLogSuggestions";

/**
 * Piu' tabelle di un gestionale lette come un solo log: la bozza che il consulente modifica e la sua
 * traduzione nel `LinkedTables` del backend. Che cos'e' una riga, a che cosa si collega e quali date sono
 * eventi lo dice il consulente; dai valori si riconosce solo come sono scritte le date.
 */

export type EventDraft = { column: string; activity: string; /** Vuota = vale il nome scritto in `activity`. */ activityColumn: string };

export type LinkDraft = ObjectColumn & {
  /** Il numero di riga, se l'altra tabella si riconosce da due colonne. */
  line?: string;
  /** La posizione della tabella che descrive l'oggetto: se cambia nome, il collegamento lo segue. */
  target?: number;
};

export type TableDraft = TableColumns & {
  /** Un foglio che non serve resta fuori dal log. */
  used: boolean;
  type: string;
  id: string;
  line: string;
  links: LinkDraft[];
  events: EventDraft[];
  resource: string;
  attributes: AttributeColumn[];
  /** I formati scelti a mano, per colonna. */
  dates: Record<string, string>;
};

export type LinkedDraft = { tables: TableDraft[]; timezone: string; decimal: "." | ","; thousands: Thousands };

export type LinkedIssue = { file: string; missing: "type" | "id" | "about" | "linkType" | "linkLine" | "activity" | "dateFormat" | "attributeName" | "sameObject"; column?: string } | { file: null; missing: "events" };

export function newDraft(tables: TableColumns[]): LinkedDraft {
  return {
    tables: tables.map((table) => ({ ...table, used: true, type: "", id: "", line: "", links: [], events: [], resource: "", attributes: [], dates: {} })),
    timezone: DEFAULT_TIMEZONE, decimal: ".", thousands: "",
  };
}

/** Il nome di una tabella: un file CSV, o un foglio di un Excel. */
export function tableName(table: { file: string; sheet?: string | null }): string {
  return table.sheet ? `${table.file} · ${table.sheet}` : table.file;
}

export function savedDraft({ tables, choices }: SavedLinkedTables): LinkedDraft {
  const chosen = new Map(choices.tables.map((saved) => [tableName(saved), saved]));
  const described = (type: string) => position(tables.findIndex((table) => chosen.get(tableName(table))?.type === type));
  const blank = newDraft(tables).tables;
  return {
    tables: tables.map((table, index) => ({ table, blank: blank[index], saved: chosen.get(tableName(table)) })).map(({ table, blank, saved }) => (!saved ? { ...blank, used: false } : {
      ...table, used: true,
      type: saved.type ?? "", id: saved.id ?? "", line: saved.line ?? "", resource: saved.resource ?? "", attributes: saved.attributes,
      links: saved.links.map((link) => ({ column: link.column, name: link.type, line: link.line ?? "", target: described(link.type) })),
      events: saved.events.map((event) => ({ column: event.column, activity: event.activity ?? "", activityColumn: event.activity_column ?? "" })),
      dates: Object.fromEntries(Object.entries(saved.dates).map(([column, pattern]) => [column, pattern ?? ""])),
    })),
    timezone: choices.timezone, ...choices.numbers,
  };
}

const position = (index: number) => (index < 0 ? undefined : index);

/** Cambia una tabella: gli oggetti collegati a lei prendono il suo nuovo nome. */
export function changeTable(draft: LinkedDraft, index: number, change: Partial<TableDraft>): LinkedDraft {
  const called = (link: LinkDraft) => (table: TableDraft) => table.type.trim() === link.name.trim();
  // Due tabelle possono avere per un momento lo stesso nome: finché il nome non cambia, il collegamento resta alla sua.
  const links = change.links?.map((link) => (link.target !== undefined && called(link)(draft.tables[link.target]) ? link : {
    ...link, target: position(draft.tables.findIndex((table) => table.type.trim() !== "" && called(link)(table))),
  }));
  const { type } = change;
  return {
    ...draft,
    tables: draft.tables.map((table, at) => {
      const next = at === index ? { ...table, ...change, links: links ?? table.links } : table;
      return type === undefined ? next : { ...next, links: next.links.map((link) => (link.target === index ? { ...link, name: type } : link)) };
    }),
  };
}

const TYPE_LENGTH = 64;

/** «ordini_2026.csv» diventa «Ordini 2026»: un nome da cui partire, che il consulente cambia. */
function objectName(table: TableColumns, draft: LinkedDraft): string {
  const plain = (text: string, room: number) => Array.from(text.replace(/_+/g, " ").trim()).slice(0, room).join("");
  const stem = table.file.replace(/\.[^.]*$/, "");
  const name = plain(table.sheet || stem, TYPE_LENGTH);
  const first = name.charAt(0).toUpperCase() + name.slice(1);
  const taken = objectNames(draft);
  if (!taken.includes(first)) return first;
  // Lo stesso foglio in due Excel: li distingue il nome del file, e se non basta un numero.
  const half = TYPE_LENGTH / 2 - 4;
  const names = [`${plain(first, half)} (${plain(stem, half)})`, ...draft.tables.map((_, index) => `${plain(first, TYPE_LENGTH - 4)} ${index + 2}`)];
  return names.find((one) => !taken.includes(one)) ?? "";
}

function identified(draft: LinkedDraft, index: number, key: TableRelations["key"]): LinkedDraft {
  const table = draft.tables[index];
  if (table.id || !key) return draft;
  return changeTable(draft, index, { id: key.columns[0], line: key.columns[1] ?? "", type: table.type || objectName(table, draft) });
}

const joins = (link: LinkDraft, relation: TableRelation) => link.column === relation.columns[0] && (link.line ?? "") === (relation.columns[1] ?? "");

/** Collega una colonna alla tabella indicata; se di quella manca il codice, lo prende da dove le righe si riconoscono. */
export function acceptRelation(draft: LinkedDraft, index: number, relation: TableRelation, found: TableRelations[]): LinkedDraft {
  if (draft.tables[index].links.some((link) => joins(link, relation))) return draft;
  const known = identified(draft, relation.target, found[relation.target].key);
  const target = known.tables[relation.target];
  const type = target.type || objectName(target, known);
  const named = target.type ? known : changeTable(known, relation.target, { type });
  return changeTable(named, index, { links: [...named.tables[index].links, { column: relation.columns[0], line: relation.columns[1] ?? "", name: type, target: relation.target }] });
}

/** Mette nella bozza solo quello che i valori dimostrano, dove il consulente non ha ancora scelto. */
export function withProven(draft: LinkedDraft, found: TableRelations[]): LinkedDraft {
  const keyed = found.reduce((current, { key }, index) => (key?.certain ? identified(current, index, key) : current), draft);
  return found.reduce(
    (current, { relations }, index) => relations.filter((relation) => relation.doubt === null).reduce((next, relation) => acceptRelation(next, index, relation, found), current),
    keyed,
  );
}

/** La prova di un collegamento della bozza, se porta proprio alla tabella a cui la prova si riferisce. */
export function evidenceOf(link: LinkDraft, found: TableRelations | undefined): TableRelation | undefined {
  return found?.relations.find((relation) => joins(link, relation) && relation.target === link.target);
}

/** I collegamenti possibili che la bozza non ha, uno per colonna con tutte le tabelle a cui puo' portare. */
export function openRelations(table: TableDraft, found: TableRelations | undefined): TableRelation[][] {
  const byColumns = new Map<string, TableRelation[]>();
  for (const relation of found?.relations ?? []) {
    if (table.links.some((link) => joins(link, relation))) continue;
    const key = relation.columns.join("\n");
    byColumns.set(key, [...(byColumns.get(key) ?? []), relation]);
  }
  return [...byColumns.values()];
}

/** Se una riga dell'altra tabella si riconosce da due colonne, ne servono due anche qui. */
const halfCode = (link: LinkDraft, draft: LinkedDraft) => link.target !== undefined && draft.tables[link.target].used && Boolean(link.line) !== Boolean(draft.tables[link.target].line);

export function needsLine(link: LinkDraft, draft: LinkedDraft): boolean {
  return Boolean(link.line) || halfCode(link, draft);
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
      ...table.links.filter((link) => halfCode(link, draft)).map((link) => say("linkLine", link.column)),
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
      line: (table.id && table.line) || null,
      links: table.links.map((link) => ({ column: link.column, line: link.line || null, type: link.name.trim() })),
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
