import type { AttributeColumn, AttributeType, ColumnMapping, LifecycleValue, ObjectColumn } from "./eventLogTypes";

/**
 * La bozza del mapping che il wizard modifica, e la sua traduzione nel
 * `ColumnMapping` del backend. Nessuna colonna viene indovinata dal nome: le
 * sceglie il consulente, o le porta un template salvato.
 */

export type TimeShape = "interval" | "transition";
export type Thousands = ColumnMapping["numbers"]["thousands"];

export type MappingDraft = {
  caseId: string[];
  activity: string[];
  timeShape: TimeShape;
  start: string;
  end: string;
  /** Abilitazione: quando l'attivita' e' diventata eseguibile (solo con inizio e fine). */
  enable: string;
  timestamp: string;
  lifecycle: string;
  /** I valori del ciclo di vita a cui il consulente ha dato un significato. */
  lifecycleValues: LifecycleValue[];
  resource: string;
  role: string;
  cost: string;
  caseAttributes: AttributeColumn[];
  eventAttributes: AttributeColumn[];
  /** Le altre cose a cui un evento si riferisce: fatture, fornitori, macchinari. */
  objects: ObjectColumn[];
  /** L'oggetto di cui ogni caso tiene distinti i percorsi; vuoto = un percorso solo. */
  separate: string;
  pattern: string;
  timezone: string;
  decimal: "." | ",";
  thousands: Thousands;
  /** Gli eventi uguali per caso, attivita', momento e risorsa sono copie: se ne tiene uno. */
  mergeRepeated: boolean;
  keepIdentical: boolean;
  /** I valori della risorsa che non sono una persona; `null` = quelli usuali, come "NONE". */
  nobody: string[] | null;
  /** Il periodo da analizzare (AAAA-MM-GG); vuoto = senza limite. */
  since: string;
  until: string;
  /** I casi tagliati ai bordi dell'estrazione restano fuori. */
  dropCutCases: boolean;
};

export type DraftIssue = "caseId" | "activity" | "end" | "timestamp" | "attributeName" | "attributeNameDuplicate" | "objectName" | "objectNameDuplicate";

export const DEFAULT_TIMEZONE = "Europe/Rome";

/** Il separatore con cui il backend unisce le colonne del caso (`ColumnMapping.joiner`). */
const CASE_JOINER = " · ";

export function emptyDraft(): MappingDraft {
  return {
    caseId: [],
    activity: [],
    timeShape: "interval",
    start: "",
    end: "",
    enable: "",
    timestamp: "",
    lifecycle: "",
    lifecycleValues: [],
    resource: "",
    role: "",
    cost: "",
    caseAttributes: [],
    eventAttributes: [],
    objects: [],
    separate: "",
    pattern: "",
    timezone: DEFAULT_TIMEZONE,
    decimal: ".",
    thousands: "",
    mergeRepeated: false,
    keepIdentical: true,
    nobody: null,
    since: "",
    until: "",
    dropCutCases: false,
  };
}

export function draftFromMapping(mapping: ColumnMapping): MappingDraft {
  const transition = Boolean(mapping.timestamp);
  return {
    caseId: [...mapping.case_id],
    activity: [...mapping.activity],
    timeShape: transition ? "transition" : "interval",
    start: mapping.start ?? "",
    end: mapping.end ?? "",
    enable: mapping.enable ?? "",
    timestamp: mapping.timestamp ?? "",
    lifecycle: mapping.lifecycle ?? "",
    lifecycleValues: (mapping.lifecycle_values ?? []).map((one) => ({ ...one })),
    resource: mapping.resource ?? "",
    role: mapping.role ?? "",
    cost: mapping.cost ?? "",
    caseAttributes: mapping.case_attributes.map((a) => ({ ...a })),
    eventAttributes: mapping.event_attributes.map((a) => ({ ...a })),
    objects: (mapping.objects ?? []).map((one) => ({ ...one })),
    separate: mapping.separate ?? "",
    pattern: mapping.timestamps.pattern ?? "",
    timezone: mapping.timestamps.timezone,
    decimal: mapping.numbers.decimal,
    thousands: mapping.numbers.thousands,
    mergeRepeated: mapping.merge_repeated ?? false,
    keepIdentical: mapping.keep_identical ?? true,
    nobody: mapping.nobody ?? null,
    since: mapping.period?.since ?? "",
    until: mapping.period?.until ?? "",
    dropCutCases: mapping.drop_cut_cases ?? false,
  };
}

const orNull = (value: string): string | null => (value.trim() ? value : null);

export function toColumnMapping(draft: MappingDraft): ColumnMapping {
  const interval = draft.timeShape === "interval";
  return {
    case_id: draft.caseId,
    activity: draft.activity,
    start: interval ? orNull(draft.start) : null,
    end: interval ? orNull(draft.end) : null,
    enable: interval ? orNull(draft.enable) : null,
    timestamp: interval ? null : orNull(draft.timestamp),
    lifecycle: interval ? null : orNull(draft.lifecycle),
    resource: orNull(draft.resource),
    role: orNull(draft.role),
    cost: orNull(draft.cost),
    case_attributes: draft.caseAttributes,
    event_attributes: draft.eventAttributes,
    timestamps: { pattern: orNull(draft.pattern), timezone: draft.timezone || DEFAULT_TIMEZONE },
    numbers: { decimal: draft.decimal, thousands: draft.thousands },
    ...(!interval && draft.lifecycle && draft.lifecycleValues.length ? { lifecycle_values: draft.lifecycleValues } : {}),
    ...(draft.objects.length ? { objects: draft.objects } : {}),
    ...(draft.separate ? { separate: draft.separate } : {}),
    ...(draft.mergeRepeated ? { merge_repeated: true } : {}),
    ...(draft.keepIdentical ? {} : { keep_identical: false }),
    ...(draft.nobody ? { nobody: draft.nobody } : {}),
    ...(draft.since || draft.until ? { period: { since: orNull(draft.since), until: orNull(draft.until) } } : {}),
    ...(draft.dropCutCases ? { drop_cut_cases: true } : {}),
  };
}

/** Il caso scelto è già un oggetto: la sua colonna non resta anche fra quelli collegati. */
export function withCase(draft: MappingDraft, caseId: string[]): Partial<MappingDraft> {
  const objects = draft.objects.filter((one) => caseId.length !== 1 || one.column !== caseId[0]);
  return { caseId, objects, separate: objects.some((one) => one.name === draft.separate) ? draft.separate : "" };
}

/** Cio' che manca perche' il backend accetti il mapping, nell'ordine del wizard. */
export function draftIssues(draft: MappingDraft): DraftIssue[] {
  const issues: DraftIssue[] = [];
  if (draft.caseId.length === 0) issues.push("caseId");
  if (draft.activity.length === 0) issues.push("activity");
  if (draft.timeShape === "interval" && !draft.end) issues.push("end");
  if (draft.timeShape === "transition" && !draft.timestamp) issues.push("timestamp");
  const attributes = [...draft.caseAttributes, ...draft.eventAttributes];
  if (attributes.some((a) => !a.name.trim())) issues.push("attributeName");
  const names = attributes.map((a) => a.name.trim()).filter(Boolean);
  if (new Set(names).size !== names.length) issues.push("attributeNameDuplicate");
  if (draft.objects.some((one) => !one.name.trim())) issues.push("objectName");
  // Il caso è un oggetto anche lui, con il nome delle sue colonne.
  const objects = [draft.caseId.join(CASE_JOINER), ...draft.objects.map((one) => one.name.trim())].filter(Boolean);
  if (new Set(objects).size !== objects.length) issues.push("objectNameDuplicate");
  return issues;
}

/** Il mapping per i file futuri: il periodo e i casi da togliere valgono solo per questo file. */
export function toTemplateMapping(draft: MappingDraft): ColumnMapping {
  return toColumnMapping({ ...draft, since: "", until: "", dropCutCases: false });
}

/** Le colonne che il mapping usa: per segnalarle nell'anteprima. */
export function usedColumns(draft: MappingDraft): Set<string> {
  const mapping = toColumnMapping(draft);
  const single = [mapping.start, mapping.enable, mapping.end, mapping.timestamp, mapping.lifecycle, mapping.resource, mapping.role, mapping.cost];
  return new Set([
    ...mapping.case_id,
    ...mapping.activity,
    ...single.filter((value): value is string => Boolean(value)),
    ...mapping.case_attributes.map((a) => a.column),
    ...mapping.event_attributes.map((a) => a.column),
    ...(mapping.objects ?? []).map((one) => one.column),
  ]);
}

/** Le colonne di un template che il file non ha: il template non si applica. */
export function missingTemplateColumns(mapping: ColumnMapping, fileColumns: string[]): string[] {
  const used = usedColumns(draftFromMapping(mapping));
  const available = new Set(fileColumns);
  return [...used].filter((column) => !available.has(column)).sort();
}

export function addAttribute(list: AttributeColumn[], column: string, type: AttributeType = "text"): AttributeColumn[] {
  return [...list, { column, name: column, type }];
}

/** Abbinamento corrente (attivita' o risorsa -> elemento), dal report del backend. */
export function matchesFrom<T extends { element_id?: string | null; model_resource_id?: string | null }>(
  rows: T[],
  key: (row: T) => string,
): Record<string, string | null> {
  return Object.fromEntries(rows.map((row) => [key(row), row.element_id ?? row.model_resource_id ?? null]));
}
