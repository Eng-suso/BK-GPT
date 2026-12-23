import { useId, useState } from "react";
import { Plus, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Field, FormDialog, VocabularySelect } from "@/components/form";
import { Input } from "@/ui/input";
import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Meter } from "@/components/data";
import {
  PROCESS_STAGES,
  PROCESS_STATUSES,
  type ProcessDraft,
} from "@/contracts/workspace";
import { httpErrorMessage } from "@/lib/http";
import { useCreateProcessMutation, useUpdateProcessMutation } from "../api";
import type { ProjectProcess } from "../types";

const EMPTY: ProcessDraft = {
  name: "",
  stage: "AS-IS",
  status: "Bozza",
  owner: "",
  readiness: 0,
};

/**
 * Creates a process draft from an existing process or the default empty draft.
 *
 * @param process - The process to copy, or `null` to create an empty draft.
 * @returns A draft populated with the process values or default values.
 */
function draftFrom(process: ProjectProcess | null): ProcessDraft {
  if (!process) return EMPTY;
  return {
    name: process.name,
    stage: process.stage,
    status: process.status,
    owner: process.owner,
    readiness: process.readiness,
    processArea: process.processArea ?? "",
    macroProcesses: process.macroProcesses ?? [],
  };
}

type ProcessFormDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Progetto che ospita il processo: serve alla creazione. */
  projectId: string;
  /** `null` crea, un processo modifica quel record. */
  process: ProjectProcess | null;
  architectureOptions?: { areas: string[]; macroProcesses: string[] };
};

/**
 * Renders a dialog for creating or editing a project process.
 *
 * @param open - Whether the dialog is visible
 * @param onOpenChange - Called when the dialog visibility changes
 * @param projectId - Identifier of the project receiving a new process
 * @param process - Existing process to edit; omit to create a new process
 * @returns The process form dialog
 */
export function ProcessFormDialog({
  open,
  onOpenChange,
  projectId,
  process,
  architectureOptions,
}: ProcessFormDialogProps): React.JSX.Element {
  const { t } = useTranslation("projects");
  const [draft, setDraft] = useState<ProcessDraft>(() => draftFrom(process));
  const [error, setError] = useState<string | null>(null);
  const [macroInput, setMacroInput] = useState("");
  const areaList = useId();
  const macroList = useId();

  const create = useCreateProcessMutation(projectId);
  const update = useUpdateProcessMutation();
  const isSubmitting = create.isPending || update.isPending;

  const set = <K extends keyof ProcessDraft>(key: K, value: ProcessDraft[K]) =>
    setDraft((current) => ({ ...current, [key]: value }));
  const macros = draft.macroProcesses ?? [];
  const mergedMacros = () => {
    const label = macroInput.trim().replace(/\s+/gu, " ");
    return label && !macros.some(existing => existing.toLowerCase() === label.toLowerCase()) ? [...macros, label] : macros;
  };
  const addMacro = () => {
    if (macros.length >= 30) return;
    set("macroProcesses", mergedMacros());
    setMacroInput("");
  };

  const submit = () => {
    if (!draft.name.trim()) {
      setError(t("process.form.error.nameRequired"));
      return;
    }
    setError(null);

    const onError = (cause: unknown) =>
      setError(httpErrorMessage(cause, t("process.form.error.save")));
    const onSuccess = (saved: ProjectProcess) => {
      toast.success(
        process
          ? t("process.form.toast.updated", { name: saved.name })
          : t("process.form.toast.created", { name: saved.name }),
      );
      onOpenChange(false);
    };

    const labels = mergedMacros();
    const next = {
      ...draft,
      processArea: draft.processArea === (process?.processArea ?? "") ? undefined : draft.processArea,
      macroProcesses: JSON.stringify(labels) === JSON.stringify(process?.macroProcesses ?? []) ? undefined : labels,
    };
    if (process) {
      update.mutate({ id: process.id, draft: next }, { onSuccess, onError });
    } else {
      create.mutate(next, { onSuccess, onError });
    }
  };

  return (
    <FormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={process ? t("process.form.editTitle") : t("process.form.createTitle")}
      description={
        process ? t("process.form.editDescription") : t("process.form.createDescription")
      }
      submitLabel={process ? t("form.save") : t("process.form.create")}
      isSubmitting={isSubmitting}
      error={error}
      onSubmit={submit}
    >
      <Field label={t("process.form.fields.name")} required>
        {(props) => (
          <Input
            {...props}
            value={draft.name}
            autoFocus
            placeholder={t("process.form.placeholder.name")}
            onChange={(event) => set("name", event.target.value)}
          />
        )}
      </Field>

      <div className="grid gap-5 sm:grid-cols-2">
        <Field
          label={t("process.form.fields.stage")}
          hint={t("process.form.hint.stage")}
        >
          {(props) => (
            <VocabularySelect
              {...props}
              value={draft.stage}
              onChange={(value) => set("stage", value as ProcessDraft["stage"])}
              options={PROCESS_STAGES.map((stage) => ({
                value: stage,
                label: stage,
                meaning: t(`vocab.processStage.${stage}`),
              }))}
            />
          )}
        </Field>

        <Field
          label={t("process.form.fields.status")}
          hint={t("process.form.hint.status")}
        >
          {(props) => (
            <VocabularySelect
              {...props}
              value={draft.status}
              onChange={(value) => set("status", value as ProcessDraft["status"])}
              options={PROCESS_STATUSES.map((status) => ({
                value: status,
                label: status,
                meaning: t(`vocab.processStatus.${status}`),
              }))}
            />
          )}
        </Field>
      </div>

      <Field label={t("process.form.fields.owner")} hint={t("process.form.hint.owner")}>
        {(props) => (
          <Input
            {...props}
            value={draft.owner}
            placeholder={t("process.form.placeholder.owner")}
            onChange={(event) => set("owner", event.target.value)}
          />
        )}
      </Field>

      <details className="rounded-lg border border-border p-3" open={architectureOptions ? true : undefined}>
        <summary className="cursor-pointer text-sm font-medium">{t("architecture.placement")}</summary>
        <div className="mt-3 grid gap-3">
          <Field label={t("architecture.area")} hint={t("architecture.areaHint")}>
            {props => <Input {...props} list={areaList} value={draft.processArea ?? ""} maxLength={120} onChange={event => set("processArea", event.target.value)} />}
          </Field>
          <datalist id={areaList}>{architectureOptions?.areas.map(label => <option key={label} value={label} />)}</datalist>
          <Field label={t("architecture.macros")} hint={t("architecture.macroHint")}>
            {props => <div className="flex items-center gap-2">
              <Input {...props} list={macroList} value={macroInput} maxLength={120} disabled={macros.length >= 30} onChange={event => setMacroInput(event.target.value)} onKeyDown={event => {
                if (event.key === "Enter") { event.preventDefault(); addMacro(); }
              }} />
              <Button type="button" variant="outline" size="icon" aria-label={t("architecture.addMacro")} onClick={addMacro} disabled={!macroInput.trim() || macros.length >= 30}><Plus aria-hidden /></Button>
            </div>}
          </Field>
          <datalist id={macroList}>{architectureOptions?.macroProcesses.map(label => <option key={label} value={label} />)}</datalist>
          {macros.length > 0 && <div className="flex flex-wrap gap-1">
            {macros.map(label => <Badge key={label} variant="secondary" className="max-w-full gap-1 whitespace-normal">
              <span className="break-all">{label}</span>
              <Button type="button" size="icon-sm" variant="ghost" aria-label={t("architecture.removeMacro", { name: label })} onClick={() => set("macroProcesses", macros.filter(item => item !== label))}><X aria-hidden /></Button>
            </Badge>)}
          </div>}
        </div>
      </details>

      <Field
        label={t("process.form.fields.readiness")}
        hint={t("process.form.hint.readiness")}
      >
        {(props) => (
          <div className="flex items-center gap-3">
            <Input
              {...props}
              type="number"
              min={0}
              max={100}
              step={5}
              inputMode="numeric"
              className="w-24 tabular-nums"
              value={String(draft.readiness)}
              onChange={(event) =>
                set(
                  "readiness",
                  Math.max(0, Math.min(100, Number(event.target.value) || 0)),
                )
              }
            />
            <Meter value={draft.readiness} showValue={false} className="flex-1" />
          </div>
        )}
      </Field>
    </FormDialog>
  );
}
