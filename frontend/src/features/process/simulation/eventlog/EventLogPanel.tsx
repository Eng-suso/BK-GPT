import React from "react";
import { useQuery } from "@tanstack/react-query";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Trash2, Upload, X } from "lucide-react";

import { ConfirmDialog, EmptyState, InlineNotice } from "@/components/feedback";
import { StatTile } from "@/components/data";
import { HttpError, httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";
import { Surface } from "@/ui/surface";

import { fetchScenarioTemplate } from "../simulationApi";
import { formatCount, formatDuration } from "../simulationResults";
import { useSimulationSection } from "../useSimulationSection";
import {
  draftFromMapping,
  draftIssues,
  matchesFrom,
  missingTemplateColumns,
  toColumnMapping,
  toTemplateMapping,
  usedColumns,
  withCase,
  type DraftIssue,
  type MappingDraft,
} from "./eventLogMapping";
import {
  DELIMITERS,
  type ColumnMapping,
  type Delimiter,
  type EventLog,
  type EventLogAnalysis,
  type EventLogJob,
  type EventLogTemplate,
  isObjectLog,
  logName,
} from "./eventLogTypes";
import { EVENT_LOG_FILES, exceededLimit, isWorkbook, tablesProblem, UploadTooHeavy } from "./eventLogApi";
import {
  isAnalysing,
  useApplyEventLogMapping,
  useDeleteEventLog,
  useEventLogAnalysis,
  useEventLogPreview,
  useEventLogs,
  useEventLogTemplates,
  useSaveEventLogTemplate,
  useEventLogLimits,
  useReadSheets,
  useUploadEventLog,
} from "./useEventLogImport";
import { ComparisonStep } from "./ComparisonStep";
import { ConformanceStep } from "./ConformanceStep";
import { CoverageForm } from "./CoverageForm";
import { DocumentsStep } from "./DocumentsStep";
import { DrawingStep } from "./DrawingStep";
import { LinkedTables, type LinkedSource } from "./LinkedTables";
import { AttributeList, ColumnSelect, DateFormatSelect, ZoneAndNumbers } from "./MappingFields";
import { AnomaliesStep } from "./AnomaliesStep";
import { ChangesStep } from "./ChangesStep";
import { PerformersStep } from "./PerformersStep";
import { PerformanceStep } from "./PerformanceStep";
import { ProjectLogs } from "./ProjectLogs";
import { LifecyclesStep } from "./LifecyclesStep";
import { LifecycleStates } from "./LifecycleStates";
import { LogObjects, ObjectColumns } from "./LogObjects";
import { SheetChoice } from "./SheetChoice";
import { FileWeight } from "./FileWeight";
import { Progress } from "./UploadProgress";
import { AnalysedObject, OcelExport } from "./ObjectLog";
import { RulesStep } from "./RulesStep";
import { RealVsSimulatedStep } from "./RealVsSimulatedStep";
import { measuredTimes } from "./realVsSimulated";
import type { OnLogOverlay } from "./logOverlay";
import { detectDateFormat, detectNumberFormat, suggestColumns, suggestObjectLog } from "./eventLogSuggestions";
import "./eventLog.css";

const STEP_GROUPS = [
  ["preparation", ["columns", "formats", "activities", "resources"]],
  ["analysis", ["results", "drawings", "lifecycles", "performance", "changes", "performers", "anomalies", "comparisons"]],
  ["conformity", ["conformance", "rules", "documents"]],
  ["validation", ["compare"]],
] as const;
type Step = (typeof STEP_GROUPS)[number][1][number];
// Un caso puo' essere tagliato da tutte e due le parti: la scelta e' una sola.
const CUT_ISSUES = new Set(["cut_at_start", "cut_at_end", "dropped_cut"]);
const PREVIEW_ROWS = 20;

/**
 * Import di un event log reale sul processo: file, mapping, qualita', KPI,
 * abbinamenti al modello e confronto con un run simulato. `onDecorations`
 * porta gli scarti del confronto sul disegno (null = nessun overlay).
 */
export function EventLogPanel({ onDecorations }: { onDecorations?: OnLogOverlay } = {}): React.JSX.Element {
  const { t } = useTranslation("process");
  const { processId } = useSimulationSection();
  const logs = useEventLogs(processId);
  const upload = useUploadEventLog(processId);
  const remove = useDeleteEventLog(processId);
  // Dalle Fonti si arriva su un log preciso: lo dice l'indirizzo.
  const [selectedId, setSelectedId] = React.useState<string | null>(() => new URLSearchParams(window.location.search).get("log"));
  // Il log da eliminare: si chiede prima, il file e l'analisi non si recuperano.
  const [deleting, setDeleting] = React.useState<EventLog | null>(null);
  const [sending, setSending] = React.useState<{ name: string; share: number } | null>(null);
  const [tooLarge, setTooLarge] = React.useState<{ name: string; limit: number } | null>(null);
  const [linking, setLinking] = React.useState<LinkedSource | null>(null);
  const [notLinkable, setNotLinkable] = React.useState<ReturnType<typeof tablesProblem>>(null);
  // Un Excel si apre per vedere i suoi fogli: con uno solo si carica subito.
  const [workbook, setWorkbook] = React.useState<File | null>(null);
  const limits = useEventLogLimits();
  const sheets = useReadSheets();
  const fileRef = React.useRef<HTMLInputElement>(null);
  const selected = logs.data?.find((log) => log.id === selectedId) ?? null;

  const send = (file: File, sheet?: string) => {
    setSending({ name: file.name, share: 0 });
    upload.mutate(
      { file, sheet, onProgress: (share) => setSending({ name: file.name, share }) },
      { onSuccess: (log) => { setWorkbook(null); setSelectedId(log.id); }, onSettled: () => setSending(null) },
    );
  };

  const onFile = (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (files.length === 0) return;
    upload.reset();
    sheets.reset();
    setWorkbook(null);
    setTooLarge(null);
    const problem = files.length > 1 ? tablesProblem(files, limits.data) : null;
    setNotLinkable(problem);
    if (files.length > 1) {
      if (problem === null) setLinking({ files });
      return;
    }
    const file = files[0];
    const limit = exceededLimit(file, limits.data);
    setTooLarge(limit === null ? null : { name: file.name, limit });
    if (limit !== null) return;
    if (!isWorkbook(file.name)) return send(file);
    sheets.mutate(file, { onSuccess: (found) => (found.length > 1 ? setWorkbook(file) : send(file)) });
  };

  if (linking) {
    return (
      <LinkedTables processId={processId} source={linking} onClose={() => setLinking(null)}
        onSaved={(log) => { setLinking(null); setSelectedId(log.id); }} />
    );
  }
  if (selected) {
    return <EventLogWizard key={selected.id} log={selected} onRelink={() => setLinking({ log: selected })} onClose={() => setSelectedId(null)} onDecorations={onDecorations} />;
  }

  return (
    <div className="sim-eventlog">
      <p className="sim-eventlog-hint">{t("simulation.eventLog.intro")}</p>
      <div className="sim-eventlog-upload">
        <span className="sim-eventlog-hint">{t("simulation.eventLog.autoRead")}</span>
        <input ref={fileRef} type="file" multiple accept={EVENT_LOG_FILES} className="sr-only" aria-label={t("simulation.eventLog.file")} onChange={onFile} />
        <Button size="sm" onClick={() => fileRef.current?.click()} disabled={upload.isPending || sheets.isPending}>
          <Upload aria-hidden className="size-4" />
          {upload.isPending || sheets.isPending ? t("simulation.eventLog.uploading") : t("simulation.eventLog.upload")}
        </Button>
      </div>
      {sending && (
        <Progress
          label={sending.share < 1 ? t("simulation.eventLog.sending", { name: sending.name }) : t("simulation.eventLog.received")}
          share={sending.share}
          note={sending.share < 1 ? t("simulation.eventLog.sendingHint") : undefined}
        />
      )}
      {tooLarge && (
        <InlineNotice tone="error" title={t("simulation.eventLog.tooLarge", tooLarge)}>
          {t("simulation.eventLog.tooLargeHint")}
        </InlineNotice>
      )}
      {notLinkable && <InlineNotice tone="error" title={t(`simulation.eventLog.linked.${notLinkable}`)} />}
      {(upload.error ?? sheets.error) && (
        <InlineNotice tone="error" title={t("simulation.eventLog.uploadFailed")}>
          {upload.error instanceof UploadTooHeavy
            ? t("simulation.eventLog.tooHeavy")
            : httpErrorMessage(upload.error ?? sheets.error, t("simulation.eventLog.uploadFailed"))}
        </InlineNotice>
      )}
      {sheets.isPending && <p role="status" className="sim-eventlog-hint">{t("simulation.eventLog.sheets.reading")}</p>}
      {workbook && sheets.data && (
        <SheetChoice file={workbook.name} sheets={sheets.data} busy={upload.isPending} onChoose={(sheet) => send(workbook, sheet)}
          onLink={() => { setLinking({ files: [workbook] }); setWorkbook(null); }} onClose={() => setWorkbook(null)} />
      )}
      {logs.isError && (
        <InlineNotice
          tone="error"
          title={t("simulation.eventLog.loadFailed")}
          action={<Button size="sm" variant="outline" onClick={() => void logs.refetch()}>{t("simulation.eventLog.retry")}</Button>}
        />
      )}
      {logs.isPending && (
        <div className="sim-eventlog-list" aria-hidden>
          <Skeleton className="h-11 w-full" />
          <Skeleton className="h-11 w-full" />
        </div>
      )}
      {logs.data?.length === 0 && !workbook && <EmptyState title={t("simulation.eventLog.empty")} description={t("simulation.eventLog.emptyHint")} />}
      {logs.data && logs.data.length > 0 && (
        <ul className="sim-eventlog-list" aria-label={t("simulation.eventLog.list")}>
          {logs.data.map((log) => (
            <li key={log.id}>
              <button type="button" className="sim-eventlog-item" onClick={() => setSelectedId(log.id)}>
                <strong>{logName(log)}</strong>
                <span>
                  {t(isObjectLog(log) ? "simulation.eventLog.objectLog.rows" : "simulation.eventLog.rows", { count: log.row_count })} · {logState(log, t)}
                  {log.template ? ` · ${log.template.name} v${log.template.version}` : ""}
                </span>
              </button>
              <Button size="icon" variant="ghost" aria-label={t("simulation.eventLog.delete", { name: logName(log) })} disabled={remove.isPending} onClick={() => setDeleting(log)}>
                <Trash2 aria-hidden className="size-4" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      {logs.data && <ProjectLogs own={logs.data} onUsed={(log) => setSelectedId(log.id)} />}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("simulation.eventLog.deleteTitle", { name: deleting ? logName(deleting) : "" })}
        description={t("simulation.eventLog.deleteDescription")}
        confirmLabel={t("simulation.eventLog.deleteConfirm")}
        destructive
        onConfirm={async () => {
          if (deleting) await remove.mutateAsync(deleting.id);
        }}
      />
    </div>
  );
}

function logState(log: EventLog, t: TFunction<"process">): string {
  if (isAnalysing(log)) return t("simulation.eventLog.status.analysing", { percent: Math.round((log.job?.share ?? 0) * 100) });
  if (log.job) return t("simulation.eventLog.status.stopped");
  return t(`simulation.eventLog.status.${log.status}`);
}

function AnalysisProgress({ job, rows }: { job: EventLogJob; rows: number }): React.JSX.Element {
  const { t } = useTranslation("process");
  // Il passo dei formati e' lungo e sparisce: su uno schermo piccolo l'avanzamento resterebbe fuori vista.
  const boxRef = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    boxRef.current?.scrollIntoView?.({ block: "nearest" });
  }, []);
  return <div ref={boxRef}><Progress label={t(`simulation.eventLog.analysing.${job.stage}`, { count: rows })} share={job.share} note={t("simulation.eventLog.analysingHint")} /></div>;
}

function delimiterKey(value: string): string {
  return { ",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe" }[value] ?? "comma";
}

function EventLogWizard({ log, onRelink, onClose, onDecorations }: {
  log: EventLog;
  /** Rivede i collegamenti fra le tabelle da cui viene il log. */
  onRelink: () => void;
  onClose: () => void;
  onDecorations?: OnLogOverlay;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const { processId, process } = useSimulationSection();
  // Lo standard fissa date, numeri e nomi: di un log a oggetti si sceglie solo che cosa analizzare.
  const objectLog = isObjectLog(log);
  const [step, setStep] = React.useState<Step>(log.status === "mapped" || isAnalysing(log) ? "results" : "columns");
  const [delimiter, setDelimiter] = React.useState<Delimiter | null>(null);
  // Finche' non si tocca nulla vale il mapping salvato: arriva anche dopo, da un'analisi in sottofondo.
  const [edited, setDraft] = React.useState<MappingDraft | null>(null);
  // Il salvataggio da cui parte la modifica: la lista si rilegge da sola, e quello di un collega non deve passare per visto.
  const [seen, setSeen] = React.useState<{ mappedAt: string | null } | null>(null);
  const seenMappedAt = seen ? seen.mappedAt : log.mapped_at;
  const draftInput = React.useMemo(
    () => edited ?? (log.mapping ? draftFromMapping(log.mapping) : objectLog ? suggestObjectLog(log.columns) : suggestColumns(log.columns)),
    [edited, log.mapping, log.columns, objectLog],
  );
  const [showAllRows, setShowAllRows] = React.useState(false);
  const [page, setPage] = React.useState(0);
  const saved = edited === null && log.mapping !== null;
  const [dateChosen, setDateConfirmed] = React.useState(false);
  const [dateFormatChosen, setManualDateFormat] = React.useState(Boolean(log.mapping));
  const [numberFormatChosen, setManualNumberFormat] = React.useState(Boolean(log.mapping));
  const dateConfirmed = dateChosen || saved;
  const manualDateFormat = dateFormatChosen || saved;
  const manualNumberFormat = numberFormatChosen || saved;
  const [chosenTemplateId, setTemplateId] = React.useState<number | null>(null);
  const templateId = edited === null ? (log.template?.id ?? null) : chosenTemplateId;
  const pageSize = showAllRows ? 50 : PREVIEW_ROWS;
  const sample = useEventLogPreview(log.id, delimiter);
  const preview = useEventLogPreview(log.id, delimiter, page * pageSize, pageSize);
  const stored = useEventLogAnalysis(log);
  const apply = useApplyEventLogMapping(processId, log.id);
  const logs = useEventLogs(processId);
  const templates = useEventLogTemplates();
  const model = useQuery({
    queryKey: ["workspace", "simulation-template", process.bpmnModelId],
    queryFn: () => fetchScenarioTemplate(process.bpmnModelId, null),
    staleTime: 60_000,
    retry: false,
  });
  const applied = apply.data && "event_log" in apply.data ? apply.data : null;
  const analysis: EventLogAnalysis | null = applied ?? stored.data ?? null;
  const running = isAnalysing(log);
  const busy = apply.isPending || running;
  // Un'analisi che si ferma senza risultati riporta dove la si puo' correggere e rilanciare.
  const result = running ? null : analysis;
  const shown: Step = !running && !analysis && log.status !== "mapped" && step !== "columns" ? (objectLog ? "columns" : "formats") : step;
  const columns = sample.data?.columns ?? log.columns;
  const dateColumn = draftInput.timeShape === "interval" ? draftInput.end : draftInput.timestamp;
  const dateValues = objectLog ? [] : sample.data?.sample_rows.map((row) => row[columns.indexOf(dateColumn)] ?? "") ?? [];
  const detectedDate = detectDateFormat(dateValues);
  const costColumn = draftInput.cost || draftInput.caseAttributes.find((item) => item.type === "number")?.column || draftInput.eventAttributes.find((item) => item.type === "number")?.column;
  const numberFormat = sample.data && costColumn && !objectLog
    ? detectNumberFormat(sample.data.sample_rows.map((row) => row[columns.indexOf(costColumn)] ?? ""))
    : null;
  const draft: MappingDraft = {
    ...draftInput,
    ...(!manualDateFormat && dateColumn && sample.data && !detectedDate.ambiguous ? { pattern: detectedDate.pattern } : {}),
    ...(!manualNumberFormat && numberFormat ? numberFormat : {}),
  };
  const issues = draftIssues(draft);
  const needsDateChoice = Boolean(dateColumn && dateValues.some(Boolean) && detectedDate.ambiguous && !dateConfirmed);
  const update = (patch: Partial<MappingDraft>) => {
    if (patch.timestamp !== undefined || patch.end !== undefined || patch.timeShape !== undefined) {
      setManualDateFormat(false);
      setDateConfirmed(false);
    }
    if (patch.cost !== undefined || patch.caseAttributes !== undefined || patch.eventAttributes !== undefined) setManualNumberFormat(false);
    if (patch.pattern !== undefined) setManualDateFormat(true);
    if (patch.decimal !== undefined || patch.thousands !== undefined) setManualNumberFormat(true);
    setDraft((current) => ({ ...(current ?? draftInput), ...patch }));
    setSeen((current) => current ?? { mappedAt: log.mapped_at });
    setTemplateId(null);
  };
  // Di un'analisi in sottofondo l'ora del salvataggio arriva dopo, con il log.
  const keepSaved = (done: EventLogAnalysis | EventLog) => setSeen("event_log" in done ? { mappedAt: done.event_log.mapped_at } : null);
  const reload = () => {
    apply.reset();
    setDraft(null);
    setSeen(null);
    setTemplateId(null);
    void logs.refetch();
  };

  const run = (matches?: { activityMatches?: Record<string, string | null>; resourceMatches?: Record<string, string | null> }, mapping?: ColumnMapping) =>
    apply.mutate(
      {
        // Il template applicato e non modificato resta il riferimento del log.
        ...(mapping ? { mapping } : templateId !== null ? { templateId } : { mapping: toColumnMapping(draft) }),
        delimiter: delimiter ?? undefined,
        activityMatches: matches?.activityMatches ?? (analysis?.activities.confirmed ? matchesFrom(analysis.activities.matches, (m) => m.activity) : undefined),
        resourceMatches: matches?.resourceMatches ?? (analysis?.resources.confirmed ? matchesFrom(analysis.resources.matches, (m) => m.resource) : undefined),
        seenMappedAt,
      },
      {
        onSuccess: (done) => {
          keepSaved(done);
          setStep((current) => (current === "formats" || current === "columns" ? "results" : current));
        },
      },
    );
  // La scelta vale per questo file: con un template si passa al mapping modificato.
  const chooseData = (choice: Partial<MappingDraft>) => {
    const next = { ...draft, ...choice };
    setDraft(next);
    setTemplateId(null);
    run(undefined, toColumnMapping(next));
  };
  const applyTemplate = (template: EventLogTemplate) => {
    setManualDateFormat(true);
    setManualNumberFormat(true);
    setDraft(draftFromMapping(template.mapping));
    setTemplateId(template.id);
    apply.mutate({ templateId: template.id, delimiter: delimiter ?? undefined, seenMappedAt }, {
      onSuccess: (done) => {
        keepSaved(done);
        setStep("results");
      },
    });
  };

  // Con un oggetto solo il suo ciclo di vita è già il processo rilevato.
  const manyObjects = (result?.objects.length ?? 0) > 1;
  const groups = STEP_GROUPS.map(([group, steps]) => [group, steps.filter((name) => (!objectLog || name !== "formats") && (name !== "lifecycles" || manyObjects))] as const);
  const stepName = (name: Step) => t(`simulation.eventLog.${objectLog && name === "columns" ? "objectLog.step" : `step.${name}`}`);
  const available = (name: Step) => name === "columns" || name === "formats" || Boolean(result);
  return (
    <div className="sim-eventlog">
      <div className="sim-eventlog-head">
        <Button size="sm" variant="outline" onClick={onClose}><ArrowLeft aria-hidden className="size-4" />{t("simulation.eventLog.back")}</Button>
        <div className="sim-eventlog-file">
          <strong title={logName(log)}>{logName(log)}</strong>
          <span>{t(objectLog ? "simulation.eventLog.objectLog.rows" : "simulation.eventLog.rows", { count: log.row_count })} · {logState(log, t)}</span>
        </div>
      </div>
      {log.origin && (
        <p className="sim-eventlog-hint">
          {log.origin.object_type ? t("simulation.eventLog.lifecycles.origin", { name: log.origin.object_type })
            : log.origin.column ? t("simulation.eventLog.drawing.origin", { column: log.origin.column, value: log.origin.value }) : t("simulation.eventLog.drawing.originAll")}
        </p>
      )}
      <div className="sim-eventlog-layout">
        <nav className="sim-eventlog-navigation" aria-label={t("simulation.eventLog.steps")}>
          <label className="sim-field sim-eventlog-section-picker">
            <span>{t("simulation.eventLog.chooseSection")}</span>
            <select value={shown} onChange={(event) => setStep(event.target.value as Step)}>
              {groups.map(([group, steps]) => (
                <optgroup key={group} label={t(`simulation.eventLog.group.${group}`)}>
                  {steps.map((name) => <option key={name} value={name} disabled={!available(name)}>{stepName(name)}</option>)}
                </optgroup>
              ))}
            </select>
          </label>
          <ul className="sim-eventlog-groups">
            {groups.map(([group, steps]) => (
              <li key={group}>
                <span id={`eventlog-group-${group}`} className="sim-eventlog-group">{t(`simulation.eventLog.group.${group}`)}</span>
                <ul className="sim-eventlog-steps" aria-labelledby={`eventlog-group-${group}`}>
                  {steps.map((name) => (
                    <li key={name}>
                      {/* Colonne e formati si correggono sempre; il resto si legge sull'analisi. */}
                      <button type="button" aria-current={shown === name ? "step" : undefined} disabled={!available(name)} onClick={() => setStep(name)}>
                        {stepName(name)}
                      </button>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </nav>
        <div className="sim-eventlog-content">
          <h3 className="sim-eventlog-section-title">{stepName(shown)}</h3>

          {apply.isError && (
            <InlineNotice tone="error" title={t("simulation.eventLog.applyFailed")}
              action={apply.error instanceof HttpError && apply.error.status === 409
                ? <Button size="sm" variant="outline" onClick={reload}>{t("simulation.eventLog.reload")}</Button>
                : undefined}>
              {httpErrorMessage(apply.error, t("simulation.eventLog.applyFailed"))}
            </InlineNotice>
          )}

          {!running && log.job?.error && (
            <InlineNotice tone="error" title={t("simulation.eventLog.analysisStopped")}>{log.job.error}</InlineNotice>
          )}
          {running && log.job && <AnalysisProgress job={log.job} rows={log.row_count} />}

          {shown === "columns" && (
            <section className="sim-eventlog-step" aria-label={stepName("columns")}>
              {log.format === "linked-tables" && !log.origin && (
                <div className="sim-eventlog-actions">
                  <p className="sim-eventlog-hint">{t("simulation.eventLog.linked.relinkHint")}</p>
                  <Button size="sm" variant="outline" disabled={busy} onClick={onRelink}>{t("simulation.eventLog.linked.relink")}</Button>
                </div>
              )}
              {objectLog && sample.data && <AnalysedObject types={sample.data.object_types} value={draft.caseId[0] ?? ""} onChange={(name) => update({ caseId: [name], separate: draft.separate === name ? "" : draft.separate })} />}
              <FileWeight log={log} />
              <TemplatePicker templates={templates.data ?? []} columns={columns} disabled={busy} onApply={applyTemplate} />
              {log.format === "csv" && <p className="sim-eventlog-hint">{t("simulation.eventLog.detectedSeparator", { separator: t(`simulation.eventLog.delimiterName.${delimiterKey(delimiter ?? log.delimiter ?? ",")}`) })}</p>}
              {log.format === "csv" && <details className="sim-eventlog-advanced" open={preview.isError}>
                <summary>{t("simulation.eventLog.correctSeparator")}</summary>
                <label className="sim-field">
                  <span>{t("simulation.eventLog.delimiter")}</span>
                  <select value={delimiter ?? log.delimiter ?? ""} onChange={(event) => { setDelimiter(event.target.value as Delimiter); setPage(0); }}>
                    {DELIMITERS.map((value) => <option key={value} value={value}>{t(`simulation.eventLog.delimiterName.${delimiterKey(value)}`)}</option>)}
                  </select>
                </label>
              </details>}
              {preview.isError && <InlineNotice tone="warning" title={httpErrorMessage(preview.error, t("simulation.eventLog.previewFailed"))} />}
              {preview.isPending && <Skeleton className="h-28 w-full" aria-hidden />}
              {preview.data && <>
                <div className="sim-eventlog-preview-head">
                  <strong>{t(objectLog ? "simulation.eventLog.objectLog.fileRows" : "simulation.eventLog.fileRows", { count: preview.data.row_count })}</strong>
                  {!showAllRows && preview.data.row_count > PREVIEW_ROWS && <Button size="sm" variant="outline" onClick={() => { setShowAllRows(true); setPage(0); }}>{t("simulation.eventLog.viewAll")}</Button>}
                </div>
                <PreviewTable columns={preview.data.columns} rows={preview.data.sample_rows} used={usedColumns(draft)} start={page * pageSize} />
                {showAllRows && preview.data.row_count > pageSize && <div className="sim-eventlog-pagination">
                  <span>{t(objectLog ? "simulation.eventLog.objectLog.rowRange" : "simulation.eventLog.rowRange", { from: page * pageSize + 1, to: Math.min((page + 1) * pageSize, preview.data.row_count), total: preview.data.row_count })}</span>
                  <Button size="sm" variant="outline" disabled={page === 0 || preview.isFetching} onClick={() => setPage((value) => value - 1)}>{t("simulation.eventLog.previousPage")}</Button>
                  <Button size="sm" variant="outline" disabled={(page + 1) * pageSize >= preview.data.row_count || preview.isFetching} onClick={() => setPage((value) => value + 1)}>{t("simulation.eventLog.nextPage")}</Button>
                </div>}
              </>}
              {objectLog
                ? <OptionalColumns draft={draft} columns={columns} objectTypes={sample.data?.object_types.map((type) => type.name) ?? []} onChange={update} />
                : <ColumnsForm draft={draft} columns={columns} onChange={update} />}
              <div className="sim-eventlog-actions">
                {objectLog
                  ? <Button size="sm" disabled={issues.length > 0 || busy} onClick={() => run()}>{busy ? t("simulation.eventLog.applying") : t("simulation.eventLog.objectLog.apply")}</Button>
                  : <Button size="sm" onClick={() => setStep("formats")}>{t("simulation.eventLog.next")}</Button>}
              </div>
              {objectLog && issues.length > 0 && !preview.isPending && <IncompleteNotice issues={issues} objectLog />}
            </section>
          )}

          {shown === "formats" && (
            <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.formats")}>
              <FormatsForm draft={draft} dateValues={dateValues} needsDateChoice={needsDateChoice} onDateConfirmed={() => setDateConfirmed(true)} onChange={update} />
              {issues.length > 0 && <IncompleteNotice issues={issues} />}
              <div className="sim-eventlog-actions">
                <Button size="sm" variant="ghost" onClick={() => setStep("columns")}>{t("simulation.eventLog.previous")}</Button>
                <Button size="sm" disabled={issues.length > 0 || needsDateChoice || busy} onClick={() => run()}>
                  {busy ? t("simulation.eventLog.applying") : t("simulation.eventLog.apply")}
                </Button>
              </div>
            </section>
          )}

          {/* Un log gia' mappato si apre sui risultati: finche' il report non c'e' lo si dice. */}
          {shown !== "columns" && shown !== "formats" && !analysis && !running && (
            stored.isError ? (
              <InlineNotice
                tone="error"
                title={t("simulation.eventLog.analysisFailed")}
                action={<Button size="sm" variant="outline" onClick={() => setStep("columns")}>{t("simulation.eventLog.remap")}</Button>}
              >
                {httpErrorMessage(stored.error, t("simulation.eventLog.analysisFailed"))}
              </InlineNotice>
            ) : (
              <p className="sim-eventlog-hint" role="status">{t("simulation.eventLog.analysisLoading")}</p>
            )
          )}

          {shown === "results" && result && (
            <ResultsStep analysis={result} draft={draft} templateId={templateId} columns={columns} pending={busy} onChoice={chooseData} onNext={() => setStep("drawings")} />
          )}

          {shown === "drawings" && result && (
            <DrawingStep
              key={`drawings-${result.event_log.mapped_at}`}
              log={result.event_log}
              onNext={() => setStep(manyObjects ? "lifecycles" : "performance")}
            />
          )}

          {shown === "lifecycles" && result && (
            <LifecyclesStep key={`lifecycles-${result.event_log.mapped_at}`} log={result.event_log} objects={result.objects} onNext={() => setStep("performance")} />
          )}

          {shown === "performance" && result && (
            <PerformanceStep key={`performance-${result.event_log.mapped_at}`} log={result.event_log} onNext={() => setStep("changes")} />
          )}
          {shown === "changes" && result && (
            <ChangesStep key={`changes-${result.event_log.mapped_at}`} log={result.event_log} onNext={() => setStep("performers")} />
          )}
          {shown === "performers" && result && (
            <PerformersStep key={`performers-${result.event_log.mapped_at}`} log={result.event_log} onNext={() => setStep("anomalies")} />
          )}
          {shown === "anomalies" && result && (
            <AnomaliesStep key={`anomalies-${result.event_log.mapped_at}`} log={result.event_log} onNext={() => setStep("comparisons")} />
          )}

          {shown === "activities" && result && (
            <MatchStep
              key={`activities-${result.event_log.mapped_at}`}
              kind="activities"
              rows={result.activities.matches.map((m) => ({ key: m.activity, events: m.events, target: m.element_id, reason: m.reason }))}
              options={(model.data?.tasks ?? []).map((task) => ({ id: task.element_id, name: task.name }))}
              unobserved={result.activities.unobserved_elements.map((e) => e.name)}
              confirmed={result.activities.confirmed}
              noModel={result.activities.bpmn_version_id === null}
              pending={busy}
              onConfirm={(activityMatches) => run({ activityMatches })}
              onNext={() => setStep("resources")}
            />
          )}

          {shown === "resources" && result && (
            <MatchStep
              key={`resources-${result.event_log.mapped_at}`}
              kind="resources"
              rows={result.resources.matches.map((m) => ({ key: m.resource, events: m.events, target: m.model_resource_id, reason: m.reason }))}
              options={(model.data?.resources ?? []).map((resource) => ({ id: resource.id, name: resource.name }))}
              unobserved={result.resources.unobserved_model_resources.map((r) => r.name)}
              confirmed={result.resources.confirmed}
              noModel={(model.data?.resources ?? []).length === 0}
              pending={busy}
              withoutResource={result.resources.events_without_resource}
              onConfirm={(resourceMatches) => run({ resourceMatches })}
              onNext={() => setStep("conformance")}
            />
          )}

          {shown === "conformance" && result && (
            <ConformanceStep
              eventLogId={result.event_log.id}
              mappedAt={result.event_log.mapped_at}
              onDecorations={onDecorations}
              onReviewActivities={() => setStep("activities")}
              onNext={() => setStep("rules")}
            />
          )}

          {shown === "rules" && result && (
            <RulesStep
              key={`rules-${result.event_log.mapped_at}`}
              log={result.event_log}
              onNext={() => setStep("documents")}
            />
          )}

          {shown === "documents" && result && (
            <DocumentsStep
              key={`documents-${result.event_log.mapped_at}`}
              log={result.event_log}
              onNext={() => setStep("comparisons")}
            />
          )}

          {shown === "comparisons" && result && (
            <ComparisonStep
              key={`comparisons-${result.event_log.mapped_at}`}
              eventLogId={result.event_log.id}
              mappedAt={result.event_log.mapped_at}
              onNext={() => setStep("compare")}
            />
          )}

          {shown === "compare" && result && (
            result.summary
              ? <RealVsSimulatedStep eventLogId={result.event_log.id} summary={result.summary} realCases={result.quality.cases} onDecorations={onDecorations} />
              : <InlineNotice tone="warning" title={t("simulation.eventLog.noKpis")} />
          )}
        </div>
      </div>
    </div>
  );
}

function TemplatePicker({ templates, columns, disabled, onApply }: {
  templates: EventLogTemplate[];
  columns: string[];
  disabled: boolean;
  onApply: (template: EventLogTemplate) => void;
}): React.JSX.Element | null {
  const { t } = useTranslation("process");
  const [chosen, setChosen] = React.useState("");
  if (templates.length === 0) return null;
  const template = templates.find((item) => String(item.id) === chosen) ?? null;
  const missing = template ? missingTemplateColumns(template.mapping, columns) : [];
  return (
    <div className="sim-eventlog-template">
      <label className="sim-field">
        <span>{t("simulation.eventLog.template")}</span>
        <select value={chosen} onChange={(event) => setChosen(event.target.value)}>
          <option value="">{t("simulation.eventLog.templateNone")}</option>
          {templates.map((item) => <option key={item.id} value={item.id}>{`${item.name} · v${item.version}`}</option>)}
        </select>
      </label>
      {missing.length > 0 && (
        <InlineNotice tone="warning" title={t("simulation.eventLog.templateMissing", { columns: missing.join(", ") })} />
      )}
      <Button size="sm" variant="outline" disabled={!template || missing.length > 0 || disabled} onClick={() => template && onApply(template)}>
        {t("simulation.eventLog.templateApply")}
      </Button>
    </div>
  );
}

/** Lo standard OCEL chiama a modo suo le due colonne che ogni evento ha. */
function standardName(column: string, t: TFunction<"process">): string {
  if (column === "ocel:activity") return t("simulation.eventLog.objectLog.activity");
  return column === "ocel:timestamp" ? t("simulation.eventLog.objectLog.timestamp") : column;
}

function PreviewTable({ columns, rows, used, start }: { columns: string[]; rows: string[][]; used: Set<string>; start: number }): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <div className="sim-eventlog-preview" role="region" aria-label={t("simulation.eventLog.preview")} tabIndex={0}>
      <table>
        <thead>
          <tr><th scope="col">#</th>{columns.map((column) => <th key={column} scope="col" data-used={used.has(column) || undefined}>{standardName(column, t)}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, index) => <tr key={start + index}><th scope="row">{start + index + 2}</th>{columns.map((column, cellIndex) => <td key={column}>{row[cellIndex] ?? ""}</td>)}</tr>)}
        </tbody>
      </table>
    </div>
  );
}

/** Una o piu' colonne unite (es. ordine + riga): si aggiungono una alla volta. */
function MultiColumn({ label, values, columns, onChange }: {
  label: string;
  values: string[];
  columns: string[];
  onChange: (values: string[]) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <fieldset className="sim-eventlog-multi">
      <legend>{label}</legend>
      {values.length > 0 && (
        <ul>
          {values.map((value) => (
            <li key={value}>
              {value}
              <Button size="icon" variant="ghost" aria-label={t("simulation.eventLog.removeColumn", { column: value })} onClick={() => onChange(values.filter((item) => item !== value))}>
                <X aria-hidden className="size-3" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <label className="sim-field">
        <span className="sr-only">{t("simulation.eventLog.addColumnTo", { field: label })}</span>
        <select value="" onChange={(event) => event.target.value && onChange([...values, event.target.value])}>
          <option value="">{values.length ? t("simulation.eventLog.addColumn") : t("simulation.eventLog.choose")}</option>
          {columns.filter((column) => !values.includes(column)).map((column) => <option key={column} value={column}>{column}</option>)}
        </select>
      </label>
    </fieldset>
  );
}

function ColumnsForm({ draft, columns, onChange }: {
  draft: MappingDraft;
  columns: string[];
  onChange: (patch: Partial<MappingDraft>) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <div className="sim-eventlog-form">
      <p className="sim-eventlog-hint">{t("simulation.eventLog.mappingHelp")}</p>
      <h3 className="sim-eventlog-title">{t("simulation.eventLog.requiredColumns")}</h3>
      <MultiColumn label={t("simulation.eventLog.field.caseId")} values={draft.caseId} columns={columns} onChange={(caseId) => onChange(withCase(draft, caseId))} />
      <p className="sim-eventlog-hint">{t("simulation.eventLog.caseHelp")}</p>
      <MultiColumn label={t("simulation.eventLog.field.activity")} values={draft.activity} columns={columns} onChange={(activity) => onChange({ activity })} />
      <p className="sim-eventlog-hint">{t("simulation.eventLog.activityHelp")}</p>
      <fieldset className="sim-eventlog-shape">
        <legend>{t("simulation.eventLog.field.timeShape")}</legend>
        {(["interval", "transition"] as const).map((shape) => (
          <label key={shape}>
            <input type="radio" name="time-shape" checked={draft.timeShape === shape} onChange={() => onChange({ timeShape: shape })} />
            {t(`simulation.eventLog.shape.${shape}`)}
          </label>
        ))}
      </fieldset>
      {draft.timeShape === "interval" ? (
        <>
          <ColumnSelect label={t("simulation.eventLog.field.end")} value={draft.end} columns={columns} onChange={(end) => onChange({ end })} />
          <ColumnSelect label={t("simulation.eventLog.field.start")} value={draft.start} columns={columns} optional onChange={(start) => onChange({ start })} />
          <ColumnSelect label={t("simulation.eventLog.field.enable")} hint={t("simulation.eventLog.field.enableHint")} value={draft.enable} columns={columns} optional onChange={(enable) => onChange({ enable })} />
        </>
      ) : (
        <>
          <ColumnSelect label={t("simulation.eventLog.field.timestamp")} value={draft.timestamp} columns={columns} onChange={(timestamp) => onChange({ timestamp })} />
          <ColumnSelect label={t("simulation.eventLog.field.lifecycle")} value={draft.lifecycle} columns={columns} optional onChange={(lifecycle) => onChange({ lifecycle, lifecycleValues: [] })} />
        </>
      )}
      <OptionalColumns draft={draft} columns={columns} onChange={onChange} />
    </div>
  );
}

function IncompleteNotice({ issues, objectLog = false }: { issues: DraftIssue[]; objectLog?: boolean }): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <InlineNotice tone="warning" title={t("simulation.eventLog.incomplete")}>
      <ul>{issues.map((issue) => <li key={issue}>{t(`simulation.eventLog.${objectLog && issue === "caseId" ? "objectLog.missing" : `issue.${issue}`}`)}</li>)}</ul>
    </InlineNotice>
  );
}

/** `objectTypes`: i tipi che un log a oggetti elenca già da solo, e che quindi non si aggiungono. */
function OptionalColumns({ draft, columns, objectTypes, onChange }: {
  draft: MappingDraft;
  columns: string[];
  objectTypes?: string[];
  onChange: (patch: Partial<MappingDraft>) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const used = new Set(objectTypes ?? [draft.caseId.join()]);
  return (
      <details className="sim-eventlog-advanced">
        <summary>{t("simulation.eventLog.optionalColumns")}</summary>
        {objectTypes && <ColumnSelect label={t("simulation.eventLog.field.lifecycle")} value={draft.lifecycle} columns={columns} optional onChange={(lifecycle) => onChange({ lifecycle, lifecycleValues: [] })} />}
        <ColumnSelect label={t("simulation.eventLog.field.resource")} value={draft.resource} columns={columns} optional onChange={(resource) => onChange({ resource })} />
        <ColumnSelect label={t("simulation.eventLog.field.role")} value={draft.role} columns={columns} optional onChange={(role) => onChange({ role })} />
        <ColumnSelect label={t("simulation.eventLog.field.cost")} value={draft.cost} columns={columns} optional onChange={(cost) => onChange({ cost })} />
        <AttributeList level="case" items={draft.caseAttributes} columns={columns} onChange={(caseAttributes) => onChange({ caseAttributes })} />
        <AttributeList level="event" items={draft.eventAttributes} columns={columns} onChange={(eventAttributes) => onChange({ eventAttributes })} />
        <ObjectColumns items={draft.objects} columns={columns.filter((column) => !used.has(column))} onChange={(objects) => onChange({ objects, separate: [...(objectTypes ?? []), ...objects.map((one) => one.name)].includes(draft.separate) ? draft.separate : "" })} />
      </details>
  );
}

function FormatsForm({ draft, dateValues, needsDateChoice, onDateConfirmed, onChange }: { draft: MappingDraft; dateValues: string[]; needsDateChoice: boolean; onDateConfirmed: () => void; onChange: (patch: Partial<MappingDraft>) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <div className="sim-eventlog-form">
      <p className="sim-eventlog-hint">{t("simulation.eventLog.formatsHelp")}</p>
      <label className="sim-field">
        <span>{t("simulation.eventLog.field.pattern")}</span>
        <DateFormatSelect value={needsDateChoice ? null : draft.pattern} onChange={(pattern) => { onChange({ pattern }); onDateConfirmed(); }} />
        <small>{dateValues.find(Boolean) ? t("simulation.eventLog.dateExample", { value: dateValues.find(Boolean) }) : t("simulation.eventLog.noDateExample")}</small>
      </label>
      <details className="sim-eventlog-advanced">
        <summary>{t("simulation.eventLog.advancedFormats")}</summary>
        <ZoneAndNumbers value={draft} onChange={onChange} />
      </details>
    </div>
  );
}

function ResultsStep({ analysis, draft, templateId, columns, pending, onChoice, onNext }: {
  analysis: EventLogAnalysis;
  draft: MappingDraft;
  templateId: number | null;
  columns: string[];
  pending: boolean;
  onChoice: (choice: Partial<MappingDraft>) => void;
  onNext: () => void;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const lang = i18n.language?.startsWith("it") ? "it" : "en";
  const { quality, summary } = analysis;
  const save = useSaveEventLogTemplate();
  const qualityHeading = React.useRef<HTMLHeadingElement>(null);
  const [name, setName] = React.useState(analysis.event_log.template?.name ?? "");
  const baseTemplate = analysis.event_log.template;
  const measured = summary ? measuredTimes(summary) : null;
  const measuredOn = summary?.timing === "mixed" && summary.timedCases
    ? t("simulation.eventLog.kpi.timedCases", { count: summary.timedCases, total: summary.casesCompleted })
    : undefined;
  const timeValue = (section: { avg: number } | undefined) =>
    section ? formatDuration(section.avg, lang) : t("simulation.eventLog.kpi.notMeasurable");
  const saveAs = (templateKey?: string) =>
    save.mutate({ name: name.trim(), mapping: toTemplateMapping(draft), columns, templateKey });
  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.results")}>
      <div className="sim-eventlog-tiles">
        <StatTile label={t("simulation.eventLog.kpi.events")} value={formatCount(quality.events, lang)} hint={t("simulation.eventLog.kpi.rowsRead", { count: quality.rows_read })} />
        <StatTile label={t("simulation.eventLog.kpi.cases")} value={formatCount(quality.cases, lang)} />
        <StatTile label={t("simulation.eventLog.kpi.activities")} value={formatCount(quality.activities, lang)} />
      </div>
      {quality.rows_excluded > 0 && (
        <InlineNotice
          className="sim-eventlog-exclusions"
          tone="warning"
          title={t("simulation.eventLog.qualityNeedsReview", { count: quality.rows_excluded })}
          action={<Button size="sm" variant="outline" onClick={() => qualityHeading.current?.focus()}>{t("simulation.eventLog.reviewExclusions")}</Button>}
        />
      )}
      <Surface variant="framed" className="sim-eventlog-outcomes">
        <h3 className="sim-eventlog-section-title">{t("simulation.eventLog.kpis")}</h3>
        {summary ? (
          <>
            <div className="sim-eventlog-tiles">
              <StatTile className="sim-eventlog-primary-metric" label={t("simulation.eventLog.kpi.cycle")} value={formatDuration(summary.cycle.avg, lang)} hint={t("simulation.eventLog.kpi.cycleRange", { duration: formatDuration(summary.cycle.p90, lang) })} />
              <StatTile label={t("simulation.eventLog.kpi.waiting")} value={timeValue(measured?.waiting)} hint={[measured && summary.paused && t("simulation.eventLog.kpi.paused", { duration: formatDuration(summary.paused.avg, lang) }), measuredOn].filter(Boolean).join(" · ") || undefined} />
              <StatTile label={t("simulation.eventLog.kpi.processing")} value={timeValue(measured?.processing)} hint={measuredOn} />
              <StatTile label={t("simulation.eventLog.kpi.cost")} value={summary.cost ? summary.cost.total.toLocaleString(lang === "it" ? "it-IT" : "en-US", { maximumFractionDigits: 2 }) : t("simulation.eventLog.kpi.notInLog")} />
            </div>
            {!measured && (
              <InlineNotice tone="warning" title={t("simulation.eventLog.timingUnavailable")} />
            )}
          </>
        ) : (
          <InlineNotice tone="warning" title={t("simulation.eventLog.noKpis")} />
        )}

      </Surface>

      <h3 ref={qualityHeading} tabIndex={-1} className="sim-eventlog-title">{t("simulation.eventLog.quality")}</h3>
      {quality.period_start && quality.period_end && (
        <p className="sim-eventlog-hint">{t("simulation.eventLog.period", { from: formatDate(quality.period_start, lang), to: formatDate(quality.period_end, lang) })}</p>
      )}
      {/* Anche se il periodo scelto non lascia casi: da qui si torna indietro. */}
      {(quality.period_start || draft.since || draft.until) && (
        <CoverageForm
          key={`coverage-${analysis.event_log.mapped_at}`}
          since={draft.since}
          until={draft.until}
          usualStart={isoDay(quality.usual_start ?? quality.period_start, draft.timezone)}
          usualEnd={isoDay(quality.usual_end ?? quality.period_end, draft.timezone)}
          suggested={quality.issues.some((issue) => issue.code === "date_outside_period")}
          pending={pending}
          onApply={onChoice}
        />
      )}
      {quality.lifecycle.length > 0 && (
        <LifecycleStates key={`lifecycle-${analysis.event_log.mapped_at}`} states={quality.lifecycle} chosen={draft.lifecycleValues} pending={pending} onApply={(lifecycleValues) => onChoice({ lifecycleValues })} />
      )}
      <LogObjects objects={analysis.objects} separate={draft.separate} pending={pending} onSeparate={(separate) => onChoice({ separate })} />
      {quality.issues.length > 0 ? (
        <ul className="sim-eventlog-issues" aria-label={t("simulation.eventLog.issues")}>
          {quality.issues.map((issue) => (
            <li key={issue.code} data-excludes={issue.excludes_rows || undefined}>
              <p><strong>{formatCount(issue.count, lang)}</strong> {t(`simulation.eventLog.qualityIssue.${issue.code}`, { defaultValue: issue.message })}</p>
              {issue.rows.length > 0 && (
                <details>
                  <summary>{t("simulation.eventLog.showIssueRows")}</summary>
                  <p>{t("simulation.eventLog.issueRows", { rows: issue.rows.join(", ") })}</p>
                </details>
              )}
              {(issue.code === "possible_duplicate" || issue.code === "merged_duplicate") && (
                <Button size="sm" variant="outline" className="justify-self-start" disabled={pending} onClick={() => onChoice({ mergeRepeated: issue.code === "possible_duplicate" })}>
                  {pending ? t("simulation.eventLog.applying") : t(`simulation.eventLog.repeated.${issue.code === "possible_duplicate" ? "merge" : "keep"}`)}
                </Button>
              )}
              {(issue.code === "duplicate_event" || issue.code === "kept_identical") && (
                <Button size="sm" variant="outline" className="justify-self-start" disabled={pending} onClick={() => onChoice(issue.code === "duplicate_event" ? { keepIdentical: true, mergeRepeated: false } : { keepIdentical: false })}>
                  {pending ? t("simulation.eventLog.applying") : t(`simulation.eventLog.identical.${issue.code === "duplicate_event" ? "keep" : "drop"}`)}
                </Button>
              )}
              {(issue.code === "nobody" || issue.code === "nobody_kept") && (
                <Button size="sm" variant="outline" className="justify-self-start" disabled={pending} onClick={() => onChoice({ nobody: issue.code === "nobody" ? [] : null })}>
                  {pending ? t("simulation.eventLog.applying") : t(`simulation.eventLog.nobody.${issue.code === "nobody" ? "keep" : "drop"}`)}
                </Button>
              )}
              {CUT_ISSUES.has(issue.code) && (
                <Button size="sm" variant="outline" className="justify-self-start" disabled={pending} onClick={() => onChoice({ dropCutCases: issue.code !== "dropped_cut" })}>
                  {pending ? t("simulation.eventLog.applying") : t(`simulation.eventLog.cutCases.${issue.code === "dropped_cut" ? "keep" : "drop"}`)}
                </Button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <InlineNotice title={t("simulation.eventLog.noIssues")} />
      )}

      <details className="sim-eventlog-advanced sim-eventlog-template-settings">
        <summary>{t("simulation.eventLog.saveTemplate")}</summary>
        <label className="sim-field">
          <span>{t("simulation.eventLog.templateName")}</span>
          <input value={name} maxLength={120} onChange={(event) => setName(event.target.value)} />
        </label>
        <div className="sim-eventlog-actions">
          {baseTemplate && templateId === baseTemplate.id && (
            <Button size="sm" variant="outline" disabled={!name.trim() || save.isPending} onClick={() => saveAs(baseTemplate.template_key)}>
              {t("simulation.eventLog.saveVersion", { version: baseTemplate.version + 1 })}
            </Button>
          )}
          <Button size="sm" variant="outline" disabled={!name.trim() || save.isPending} onClick={() => saveAs()}>
            {t("simulation.eventLog.saveNew")}
          </Button>
        </div>
        {save.isSuccess && <InlineNotice title={t("simulation.eventLog.saved", { name: save.data.name, version: save.data.version })} />}
        {save.isError && <InlineNotice tone="error" title={httpErrorMessage(save.error, t("simulation.eventLog.saveFailed"))} />}
      </details>

      <OcelExport log={analysis.event_log} />

      <div className="sim-eventlog-actions">
        <Button size="sm" onClick={onNext}>{t("simulation.eventLog.openDiscoveredProcess")}</Button>
      </div>
    </section>
  );
}

/** Il giorno (AAAA-MM-GG) nel fuso del log: lo stesso con cui il backend taglia il periodo. */
function isoDay(value: string | null, timeZone: string): string {
  if (!value) return "";
  return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(value));
}

function formatDate(value: string, lang: "it" | "en"): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(lang === "it" ? "it-IT" : "en-US", { day: "2-digit", month: "short", year: "numeric" });
}

type MatchRow = { key: string; events: number; target: string | null; reason: "same_name" | "ambiguous" | "none" };

/** Attivita' o risorse del log abbinate al modello: suggerite per nome identico, decise dal consulente. */
function MatchStep({ kind, rows, options, unobserved, confirmed, noModel, pending, withoutResource, onConfirm, onNext }: {
  kind: "activities" | "resources";
  rows: MatchRow[];
  options: { id: string; name: string }[];
  unobserved: string[];
  confirmed: boolean;
  noModel: boolean;
  pending: boolean;
  withoutResource?: number;
  onConfirm: (matches: Record<string, string | null>) => void;
  onNext?: () => void;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const lang = i18n.language?.startsWith("it") ? "it" : "en";
  // Il genitore rimonta il passo a ogni esito nuovo (`key`): la scelta riparte dal report.
  const [choice, setChoice] = React.useState<Record<string, string | null>>(() =>
    Object.fromEntries(rows.map((row) => [row.key, row.target])),
  );
  const label = (key: string) => t(`simulation.eventLog.match.${kind}.choose`, { name: key });
  return (
    <section className="sim-eventlog-step" aria-label={t(`simulation.eventLog.step.${kind}`)}>
      <p className="sim-eventlog-hint">{t(`simulation.eventLog.match.${kind}.hint`)}</p>
      {noModel && <InlineNotice tone="warning" title={t(`simulation.eventLog.match.${kind}.noModel`)} />}
      {withoutResource ? <InlineNotice title={t("simulation.eventLog.match.resources.without", { count: withoutResource })} /> : null}
      {confirmed && <InlineNotice title={t("simulation.eventLog.match.confirmed")} />}
      <table className="sim-eventlog-matches">
        <thead>
          <tr>
            <th scope="col">{t(`simulation.eventLog.match.${kind}.log`)}</th>
            <th scope="col">{t("simulation.eventLog.match.events")}</th>
            <th scope="col">{t(`simulation.eventLog.match.${kind}.model`)}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <th scope="row">
                {row.key}
                {row.reason === "ambiguous" && <small>{t("simulation.eventLog.match.ambiguous")}</small>}
              </th>
              <td>{formatCount(row.events, lang)}</td>
              <td>
                <select aria-label={label(row.key)} value={choice[row.key] ?? ""} onChange={(event) => setChoice({ ...choice, [row.key]: event.target.value || null })}>
                  <option value="">{t("simulation.eventLog.match.ignore")}</option>
                  {options.map((option) => <option key={option.id} value={option.id}>{option.name}</option>)}
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {unobserved.length > 0 && (
        <InlineNotice tone="warning" title={t(`simulation.eventLog.match.${kind}.unobserved`, { count: unobserved.length })}>
          {unobserved.join(", ")}
        </InlineNotice>
      )}
      <div className="sim-eventlog-actions">
        <Button size="sm" disabled={pending || noModel} onClick={() => onConfirm(choice)}>
          {pending ? t("simulation.eventLog.applying") : t("simulation.eventLog.match.confirm")}
        </Button>
        {onNext && <Button size="sm" variant="ghost" onClick={onNext}>{t("simulation.eventLog.next")}</Button>}
      </div>
    </section>
  );
}
