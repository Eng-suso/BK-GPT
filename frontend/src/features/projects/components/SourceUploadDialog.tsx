import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { ProjectProcess, SourceRole } from "@/contracts/workspace";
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
import { useUploadClientSourceMutation, useUploadProjectSourceMutation } from "../api";

/** Il caricamento di una fonte: lo stesso dalla scheda Fonti e dalla Panoramica. */
export function SourceUploadDialog({
  open,
  onOpenChange,
  projectId,
  client,
  processes,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Il progetto, o `null` sulla pagina del cliente: li' il file va al cliente. */
  projectId: string | null;
  client: { id: string; name: string };
  processes: ProjectProcess[];
}): React.JSX.Element {
  const { t } = useTranslation("projects");
  const [file, setFile] = useState<File | null>(null);
  const [roles, setRoles] = useState<SourceRole[]>([]);
  // Sulla pagina del cliente non c'e' un progetto: un file va al cliente.
  const defaultScope = projectId ? `project:${projectId}` : `client:${client.id}`;
  const [scopeValue, setScopeValue] = useState(defaultScope);
  const upload = useUploadProjectSourceMutation(projectId ?? "");
  // P1.16: un file per tutto il cliente compare nelle Fonti di ogni suo progetto.
  const clientUpload = useUploadClientSourceMutation(client.id);
  const uploading = upload.isPending || clientUpload.isPending;
  const uploadError = upload.error ?? clientUpload.error;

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
  };

  const submitUpload = () => {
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

        <form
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
              accept=".pdf,.docx,.xlsx,.csv,.pptx,.txt,.md"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              className="w-full min-w-0 rounded-md border border-border p-2 text-sm"
            />
            <span className="text-xs font-normal text-muted-foreground">
              {t("detail.sources.fileHint")}
            </span>
          </label>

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
              disabled={!file || roles.length === 0 || uploading}
            >
              {uploading ? t("detail.sources.uploading") : t("detail.sources.upload")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
