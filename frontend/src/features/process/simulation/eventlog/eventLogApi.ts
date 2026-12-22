import { http } from "@/lib/http";

import {
  comparisonSchema,
  conformanceSchema,
  eventLogAnalysisSchema,
  eventLogListSchema,
  eventLogPreviewSchema,
  eventLogTemplateListSchema,
  eventLogTemplateSchema,
  uploadedEventLogSchema,
  type ApplyMappingInput,
  type ColumnMapping,
  type Comparison,
  type ComparisonChoices,
  type Conformance,
  type Delimiter,
  type EventLog,
  type EventLogAnalysis,
  type EventLogPreview,
  type EventLogTemplate,
  type UploadedEventLog,
} from "./eventLogTypes";

const BASE = "/v1/workspace";

export function eventLogUploadForm(file: File, delimiter?: Delimiter): FormData {
  const body = new FormData();
  body.append("file", file);
  if (delimiter) body.append("delimiter", delimiter);
  return body;
}

export async function uploadEventLog(processId: string, file: File, delimiter?: Delimiter): Promise<UploadedEventLog> {
  const raw = await http<unknown>(`${BASE}/processes/${encodeURIComponent(processId)}/event-logs`, {
    method: "POST",
    body: eventLogUploadForm(file, delimiter),
  });
  return uploadedEventLogSchema.parse(raw);
}

export async function fetchEventLogs(processId: string): Promise<EventLog[]> {
  const raw = await http<unknown>(`${BASE}/processes/${encodeURIComponent(processId)}/event-logs`);
  return eventLogListSchema.parse(raw);
}

export async function fetchEventLogPreview(eventLogId: string, delimiter?: Delimiter, offset = 0, limit = 20): Promise<EventLogPreview> {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  if (delimiter) query.set("delimiter", delimiter);
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/preview?${query}`);
  return eventLogPreviewSchema.parse(raw);
}

export async function applyEventLogMapping(eventLogId: string, input: ApplyMappingInput): Promise<EventLogAnalysis> {
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/mapping`, {
    method: "POST",
    body: {
      mapping: input.mapping,
      template_id: input.templateId,
      delimiter: input.delimiter,
      activity_matches: input.activityMatches,
      resource_matches: input.resourceMatches,
    },
  });
  return eventLogAnalysisSchema.parse(raw);
}

export async function fetchEventLogAnalysis(eventLogId: string): Promise<EventLogAnalysis> {
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/analysis`);
  return eventLogAnalysisSchema.parse(raw);
}

export async function fetchEventLogConformance(eventLogId: string): Promise<Conformance> {
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/conformance`);
  return conformanceSchema.parse(raw);
}

export async function fetchEventLogComparison(eventLogId: string, choices: ComparisonChoices): Promise<Comparison> {
  const query = new URLSearchParams();
  const wanted = { closed_by: choices.closedBy, group_by: choices.groupBy, first: choices.first, then: choices.then, step: choices.step };
  for (const [name, value] of Object.entries(wanted)) if (value) query.set(name, value);
  const raw = await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}/comparison?${query}`);
  return comparisonSchema.parse(raw);
}

export async function deleteEventLog(eventLogId: string): Promise<void> {
  await http<unknown>(`${BASE}/event-logs/${encodeURIComponent(eventLogId)}`, { method: "DELETE" });
}

export async function fetchEventLogTemplates(): Promise<EventLogTemplate[]> {
  const raw = await http<unknown>(`${BASE}/event-log-templates`);
  return eventLogTemplateListSchema.parse(raw);
}

export async function saveEventLogTemplate(input: {
  name: string;
  mapping: ColumnMapping;
  columns: string[];
  templateKey?: string;
}): Promise<EventLogTemplate> {
  const raw = await http<unknown>(`${BASE}/event-log-templates`, {
    method: "POST",
    body: { name: input.name, mapping: input.mapping, columns: input.columns, template_key: input.templateKey },
  });
  return eventLogTemplateSchema.parse(raw);
}
