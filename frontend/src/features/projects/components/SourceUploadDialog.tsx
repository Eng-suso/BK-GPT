import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { ProjectProcess, SourceRole } from "@/contracts/workspace";
import { ProgressBar } from "@/components/data";
import { HttpError, httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/ui/dialog";
import { EVENT_LOG_FILES, isOnlyEventLog, isWorkbook, UploadTooHeavy } from "@/features/process/simulation/eventlog/eventLogApi";
import { canBeEventLog, EventLogTooLarge, looksLikeEventLog, looksLikeEventLogColumns, type IntakeOutcome } from "@/features/process/simulation/eventlog/eventLogIntake";
import { useEventLogIntake, useEventLogLimits, useReadSheets } from "@/features/process/simulation/eventlog/useEventLogImport";
import { logName, type EventLogLimits } from "@/features/process/simulation/eventlog/eventLogTypes";
import { useUploadClientSourceMutation, useUploadProjectSourceMutation } from "../api";

/** Il caricamento di una fonte: lo stesso dalla scheda Fonti e dalla Panoramica. */
export function SourceUploadDialog({
  open,
  onOpenChange,
  projectId,
  client,
  processes,
  onOpenSimulation,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Il progetto, o `null` sulla pagina del cliente: li' il file va al cliente. */
  projectId: string | null;
  client: { id: string; name: string };
  processes: ProjectProcess[];
  /** Apre la simulazione del processo: la revisione dei parametri, o la preparazione di quel log. */
  onOpenSimulation?: (processId: string, eventLogId: string | null) => void;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("projects");
  const [file, setFile] = useState<File | null>(null);
  const [roles, setRoles] = useState<SourceRole[]>([]);
  // Sulla pagina del cliente non c'e' un progetto: un file va al cliente.
  const defaultScope = projectId ? `project:${projectId}` : `client:${client.id}`;
  const [scopeValue, setScopeValue] = useState(defaultScope);
  const upload = useUploadProjectSourceMutation(projectId ?? "");
  // P1.16: un file per tutto il cliente compare nelle Fonti di ogni suo progetto.
  const clientUpload = useUploadClientSourceMutation(client.id);
  const intake = useEventLogIntake();
  // Che cosa contiene il file: DeliR lo riconosce dalle colonne, il consulente può cambiarlo.
  const [content, setContent] = useState<"document" | "event_log">("document");
  const [processId, setProcessId] = useState("");
  // Di un Excel si leggono i fogli: con più di uno, il consulente dice quale contiene gli eventi.
  const sheets = useReadSheets();
  const [sheet, setSheet] = useState("");
  const limits = useEventLogLimits(open && projectId !== null);
  const [share, setShare] = useState(0);
  const [outcome, setOutcome] = useState<IntakeOutcome | null>(null);
  const chosenFile = useRef<File | null>(null);
  // Quello che dice il consulente vale più di quello che si riconosce dopo.
  const contentChosen = useRef(false);
  // Un event log descrive un processo: con uno solo è già scelto.
  const logProcess = processId || (processes.length === 1 ? processes[0].id : "");
  const offersLog = file !== null && canBeEventLog(file.name);
  const onlyLog = file !== null && isOnlyEventLog(file.name);
  const asLog = offersLog && (onlyLog || content === "event_log");
  const uploading = upload.isPending || clientUpload.isPending || intake.isPending;
  const uploadError = upload.error ?? clientUpload.error;

  const chooseFile = (next: File | null) => {
    setFile(next);
    setContent("document");
    intake.reset();
    chosenFile.current = next;
    contentChosen.current = false;
    sheets.reset();
    setSheet("");
    if (next && projectId && isWorkbook(next.name)) {
      sheets.mutate(next, {
        onSuccess: (found) => {
          const log = found.find((one) => looksLikeEventLogColumns(one.columns));
          setSheet((log ?? found[0])?.sheet ?? "");
          if (log && !contentChosen.current) setContent("event_log");
        },
      });
    } else if (next && projectId) {
      void looksLikeEventLog(next).then((yes) => {
        if (yes && chosenFile.current === next && !contentChosen.current) setContent("event_log");
      }, () => undefined);
    }
  };

  const addRole = (role: SourceRole, enabled: boolean) => {
    setRoles((current) =>
      enabled ? [...current.filter((item) => item !== role), role] : current.filter((item) => item !== role),
    );
  };

  const closeUpload = () => {
    onOpenChange(false);
    setFile(null);
    setRoles([]);
    setScopeValue(defaultScope);
    upload.reset();
    clientUpload.reset();
    intake.reset();
    sheets.reset();
    setSheet("");
    setContent("document");
    setProcessId("");
    setOutcome(null);
    chosenFile.current = null;
  };

  const submitUpload = () => {
    if (asLog) {
      if (!file || !logProcess) return;
      setShare(0);
      intake.mutate({ processId: logProcess, file, sheet, onProgress: setShare }, { onSuccess: setOutcome });
      return;
    }
    if (!file || roles.length === 0) return;
    const [scopeType, scopeId] = scopeValue.split(":", 2) as ["client" | "project" | "process", string];
    if (scopeType === "client") {
      clientUpload.mutate({ file, roles, retention: "persistent" }, { onSuccess: closeUpload });
      return;
    }
    upload.mutate(
      { file, roles, retention: "persistent", scopes: [{ type: scopeType, id: scopeId }] },
      { onSuccess: closeUpload },
    );
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && uploading) return;
        if (next) onOpenChange(true);
        else closeUpload();
      }}
    >
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{t("detail.sources.uploadTitle")}</DialogTitle>
          <DialogDescription>
            {t("detail.sources.uploadDescription")}
          </DialogDescription>
        </DialogHeader>

        {outcome ? (
          <EventLogOutcome
            outcome={outcome}
            onClose={closeUpload}
            onOpen={onOpenSimulation && ((eventLogId) => {
              closeUpload();
              onOpenSimulation(outcome.log.process_id, eventLogId);
            })}
          />
        ) : <form
          className="flex min-w-0 flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            submitUpload();
          }}
        >
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            {t("detail.sources.fileLabel")}
            <input
              type="file"
              required
              accept={projectId ? `.pdf,.docx,.pptx,.md,${EVENT_LOG_FILES}` : ".pdf,.docx,.xlsx,.csv,.pptx,.txt,.md"}
              onChange={(event) => chooseFile(event.target.files?.[0] ?? null)}
              className="w-full min-w-0 rounded-md border border-border p-2 text-sm"
            />
            <span className="text-xs font-normal text-muted-foreground">
              {t("detail.sources.fileHint")}
              {projectId && limits.data ? ` ${t("detail.sources.fileHintLog", logLimits(limits.data, i18n.language))}` : ""}
            </span>
          </label>

          {projectId && offersLog ? (
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-2 text-sm font-medium">{t("detail.sources.eventLog.content")}</legend>
              {(["document", "event_log"] as const).map((value) => (
                <label key={value} className="flex items-start gap-2 text-sm">
                  <input
                    type="radio"
                    name="source-content"
                    className="mt-0.5"
                    checked={(asLog ? "event_log" : "document") === value}
                    disabled={onlyLog && value === "document"}
                    onChange={() => { contentChosen.current = true; setContent(value); }}
                  />
                  <span>
                    {t(`detail.sources.eventLog.kind.${value}`)}
                    <span className="block text-xs text-muted-foreground">{t(`detail.sources.eventLog.kindHint.${value}`)}</span>
                  </span>
                </label>
              ))}
            </fieldset>
          ) : null}

          {asLog && sheets.isPending ? <p role="status" className="text-sm text-muted-foreground">{t("detail.sources.eventLog.readingSheets")}</p> : null}
          {asLog && (sheets.data?.length ?? 0) > 1 ? (
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              {t("detail.sources.eventLog.sheet")}
              <select
                required
                value={sheet}
                onChange={(event) => setSheet(event.target.value)}
                className="h-9 w-full min-w-0 rounded-md border border-border bg-background px-3 text-sm"
              >
                {sheets.data?.map((one) => <option key={one.sheet} value={one.sheet ?? ""}>{one.sheet}</option>)}
              </select>
            </label>
          ) : null}
          {asLog ? (
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              {t("detail.sources.eventLog.process")}
              <select
                required
                value={logProcess}
                onChange={(event) => setProcessId(event.target.value)}
                className="h-9 w-full min-w-0 rounded-md border border-border bg-background px-3 text-sm"
              >
                <option value="" disabled>{t("detail.sources.eventLog.chooseProcess")}</option>
                {processes.map((process) => <option key={process.id} value={process.id}>{process.name}</option>)}
              </select>
              {processes.length === 0 ? (
                <span className="text-xs font-normal text-muted-foreground">{t("detail.sources.eventLog.noProcess")}</span>
              ) : null}
            </label>
          ) : <>
          <fieldset className="flex flex-col gap-2">
            <legend className="text-sm font-medium">{t("detail.sources.useQuestion")}</legend>
            {([
              ["context", t("detail.sources.roles.contextChoice")],
              ["process_evidence", t("detail.sources.roles.processChoice")],
              ["policy", t("detail.sources.roles.policyChoice")],
              ["operational_data", t("detail.sources.roles.dataChoice")],
            ] as const).map(([value, label]) => (
              <label key={value} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={roles.includes(value)}
                  onChange={(event) => addRole(value, event.target.checked)}
                />
                {label}
              </label>
            ))}
            {roles.length === 0 ? (
              <p id="source-role-help" className="text-xs text-muted-foreground">
                {t("detail.sources.useRequired")}
              </p>
            ) : null}
          </fieldset>

          {projectId ? (
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              {t("detail.sources.scope")}
              <select
                value={scopeValue}
                onChange={(event) => setScopeValue(event.target.value)}
                className="h-9 w-full min-w-0 rounded-md border border-border bg-background px-3 text-sm"
              >
                <option value={`client:${client.id}`}>
                  {t("detail.sources.wholeClient", { name: client.name })}
                </option>
                <option value={`project:${projectId}`}>{t("detail.sources.wholeProject")}</option>
                {processes.map((process) => (
                  <option key={process.id} value={`process:${process.id}`}>{process.name}</option>
                ))}
              </select>
            </label>
          ) : (
            <p className="text-sm">
              <span className="font-medium">{t("detail.sources.scope")}</span>
              {": "}
              {t("detail.sources.wholeClient", { name: client.name })}
            </p>
          )}
          </>}

          {intake.isPending ? (
            <div className="flex flex-col gap-1.5">
              <p role="status" className="text-sm">{t(share < 1 ? "detail.sources.eventLog.sending" : "detail.sources.eventLog.analysing")}</p>
              <ProgressBar value={Math.round(share * 100)} label={t("detail.sources.eventLog.sending")} width={220} />
            </div>
          ) : null}
          {intake.error ? (
            <p role="alert" className="text-sm text-destructive">
              {intake.error instanceof EventLogTooLarge
                ? t("detail.sources.eventLog.tooLarge", { limit: intake.error.limit })
                : intake.error instanceof UploadTooHeavy ? t("detail.sources.eventLog.tooHeavy")
                : httpErrorMessage(intake.error, t("detail.sources.eventLog.failed"))}
            </p>
          ) : null}

          {asLog && sheets.error ? (
            <p role="alert" className="text-sm text-destructive">{httpErrorMessage(sheets.error, t("detail.sources.eventLog.failed"))}</p>
          ) : null}

          {uploadError ? (
            <p role="alert" className="text-sm text-destructive">
              {uploadError instanceof HttpError
                ? httpErrorMessage(uploadError, t("detail.sources.uploadError"))
                : t("detail.sources.uploadError")}
            </p>
          ) : null}

          <DialogFooter>
            <Button type="button" variant="ghost" onClick={closeUpload} disabled={uploading}>
              {t("detail.sources.cancel")}
            </Button>
            <Button
              type="button"
              onClick={submitUpload}
              disabled={!file || uploading || (asLog ? !logProcess || sheets.isPending || sheets.isError : roles.length === 0)}
            >
              {uploading ? t("detail.sources.uploading") : t("detail.sources.upload")}
            </Button>
          </DialogFooter>
        </form>}
      </DialogContent>
    </Dialog>
  );
}

/** I limiti di questa installazione, in MB. */
function logLimits({ table, xes, ocel, xlsx, xlsx_rows: rows }: EventLogLimits, lang: string): Record<"table" | "xes" | "ocel" | "xlsx" | "rows", string> {
  const mb = (bytes: number) => new Intl.NumberFormat(lang).format(Math.floor(bytes / 1024 / 1024));
  return { table: mb(table), xes: mb(xes), ocel: mb(ocel), xlsx: mb(xlsx), rows: new Intl.NumberFormat(lang).format(rows) };
}

/** Che cosa ha trovato DeliR nell'event log, e il passo successivo. */
function EventLogOutcome({ outcome: { log, analysis }, onOpen, onClose }: {
  outcome: IntakeOutcome;
  onOpen?: (eventLogId: string | null) => void;
  onClose: () => void;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("projects");
  const number = (value: number) => new Intl.NumberFormat(i18n.language).format(value);
  // Analizzato (adesso o in passato), in analisi, o in attesa che si scelgano le colonne.
  const state = analysis || (log.status === "mapped" && !log.job) ? "ready" : log.job?.status === "running" ? "running" : "columns";
  const matched = analysis?.activities.matches.filter((match) => match.element_id).length ?? 0;
  const incomplete = analysis !== null && matched < analysis.activities.matches.length;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div role="status" className="flex flex-col gap-1">
        <p className="text-sm font-medium break-words">{logName(log)}</p>
        <p className="text-sm text-muted-foreground">{t(`detail.sources.eventLog.outcome.${state}`)}</p>
      </div>
      {analysis ? (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
          {([
            ["cases", number(analysis.quality.cases)],
            ["events", number(analysis.quality.events)],
            ["matched", t("detail.sources.eventLog.matchedOf", { matched: number(matched), total: number(analysis.activities.matches.length) })],
            ["excluded", number(analysis.quality.rows_excluded)],
          ] as const).map(([key, value]) => (
            <div key={key}>
              <dt className="text-xs text-muted-foreground">{t(`detail.sources.eventLog.figure.${key}`)}</dt>
              <dd className="m-0 font-medium tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {incomplete ? <p className="text-sm text-muted-foreground">{t("detail.sources.eventLog.matchHint")}</p> : null}
      <DialogFooter>
        <Button type="button" variant="ghost" onClick={onClose}>{t("detail.sources.eventLog.close")}</Button>
        {onOpen && incomplete ? (
          <Button type="button" variant="outline" onClick={() => onOpen(log.id)}>{t("detail.sources.eventLog.openMatches")}</Button>
        ) : null}
        {onOpen && state !== "running" ? (
          <Button type="button" onClick={() => onOpen(state === "ready" ? null : log.id)}>
            {t(state === "ready" ? "detail.sources.eventLog.openReview" : "detail.sources.eventLog.openColumns")}
          </Button>
        ) : null}
      </DialogFooter>
    </div>
  );
}
