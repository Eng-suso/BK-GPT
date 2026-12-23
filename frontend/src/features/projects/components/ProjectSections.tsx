import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { CircleHelp, Package, Pencil, Pin, Sparkles } from "lucide-react";

import { BriefList, ProgressBar } from "@/components/data";
import { Field, ListField, VocabularySelect } from "@/components/form";
import { StatusIndicator } from "@/components/status";
import { PROJECT_PHASES, PROJECT_STATUSES, type Milestone, type ProjectTrackedField } from "@/contracts/workspace";
import { briefParts } from "@/lib/brief";
import { formatDateRange } from "@/lib/date";
import { httpErrorMessage } from "@/lib/http";
import { cn } from "@/lib/utils";
import { Button } from "@/ui/button";
import { Input } from "@/ui/input";
import { Textarea } from "@/ui/textarea";
import { useUpdateProjectFieldsMutation, type ProjectFields } from "../api";
import { projectStatusTone, type Project } from "../types";
import { blankMilestone, followTitles } from "../milestoneTitles";
import { MilestoneTracker } from "./MilestoneTracker";

/**
 * Una sezione del progetto che si modifica dove si legge.
 *
 * Il matita apre i campi al posto del testo; si salvano solo quelli di questa
 * sezione, quindi due sezioni aperte non si sovrascrivono.
 */
function EditableSection<Draft>({
  project,
  title,
  start,
  toFields,
  form,
  aside,
  className,
  children,
}: {
  project: Project;
  title: string;
  /** La bozza da cui si parte, letta quando si apre. */
  start: () => Draft;
  /** I campi da scrivere; `opened` e' la bozza com'era all'apertura. */
  toFields: (draft: Draft, opened: Draft) => ProjectFields;
  form: (draft: Draft, set: (draft: Draft) => void) => ReactNode;
  aside?: ReactNode;
  className?: string;
  children: ReactNode;
}): React.JSX.Element {
  const { t } = useTranslation("projects");
  const { t: tCommon } = useTranslation("common");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [opened, setOpened] = useState<Draft | null>(null);
  const update = useUpdateProjectFieldsMutation(project.id);
  const open = () => {
    const first = start();
    setOpened(first);
    setDraft(first);
  };
  const save = (current: Draft) =>
    update.mutate(toFields(current, opened ?? current), {
      onSuccess: () => setDraft(null),
      onError: (error) => toast.error(httpErrorMessage(error, t("form.error.save"))),
    });

  return (
    <section aria-label={title} className={cn("flex min-w-0 flex-col", className)}>
      <div className="flex min-h-8 items-center justify-between gap-2">
        <h3 className="eyebrow">{title}</h3>
        <div className="flex items-center gap-1">
          {aside}
          {draft === null ? (
            <Button variant="ghost" size="icon-sm" aria-label={t("detail.sections.edit", { section: title })} title={tCommon("lifecycle.actions.edit")} onClick={open}>
              <Pencil aria-hidden />
            </Button>
          ) : null}
        </div>
      </div>
      {draft === null ? (
        children
      ) : (
        <form
          className="flex flex-col gap-3 pt-1"
          onSubmit={(event) => {
            event.preventDefault();
            save(draft);
          }}
        >
          {form(draft, setDraft)}
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={update.isPending}>{tCommon("actions.save")}</Button>
            <Button type="button" size="sm" variant="ghost" disabled={update.isPending} onClick={() => setDraft(null)}>{tCommon("actions.cancel")}</Button>
          </div>
        </form>
      )}
    </section>
  );
}

/** Solo cio' che il consulente ha toccato: il resto puo' averlo aggiornato DeliR nel frattempo. */
function onlyChanged<Draft extends ProjectFields>(draft: Draft, opened: Draft): ProjectFields {
  return Object.fromEntries(Object.entries(draft).filter(([field, value]) => value !== opened[field as keyof Draft]));
}

const filled = (values: string[]) => values.map((value) => value.trim()).filter(Boolean);

function Entries({ label, values, onChange, empty }: { label: string; values: string[]; onChange: (values: string[]) => void; empty: string }) {
  const { t } = useTranslation("projects");
  return <ListField label={label} values={values} onChange={onChange} addLabel={t("form.list.add")} removeLabel={t("form.list.remove")} emptyLabel={empty} />;
}

/** Chi ha scelto il valore: DeliR, con il suo perche', o il consulente. */
function DecisionNote({ project, field }: { project: Project; field: ProjectTrackedField }): React.JSX.Element | null {
  const { t } = useTranslation("projects");
  const update = useUpdateProjectFieldsMutation(project.id);
  const decision = project.tracking[field];
  if (!decision) return null;
  if (decision.by === "delir") {
    return (
      <p className="mt-1 flex items-start gap-1.5 text-xs leading-snug text-muted-foreground">
        <Sparkles aria-hidden className="mt-0.5 size-3 flex-none text-primary" />
        <span>{decision.reason ? t("detail.tracking.delirReason", { reason: decision.reason }) : t("detail.tracking.delir")}</span>
      </p>
    );
  }
  return (
    <p className="mt-1 flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
      <Pin aria-hidden className="size-3 flex-none" />
      {t("detail.tracking.consultant")}
      <button type="button" disabled={update.isPending} className="rounded-sm font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring" onClick={() => update.mutate({ release: [field] }, { onError: () => toast.error(t("form.error.save")) })}>
        {t("detail.tracking.release")}
      </button>
    </p>
  );
}

/** A che punto e' l'incarico: fase, stato, avanzamento. */
export function ProjectStanding({ project, className }: { project: Project; className?: string }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const rows: { field: ProjectTrackedField; label: string; value: ReactNode }[] = [
    { field: "phase", label: t("list.columns.phase"), value: project.phase },
    { field: "status", label: t("list.columns.status"), value: <StatusIndicator tone={projectStatusTone(project.status)} label={project.status} /> },
    { field: "progress", label: t("list.columns.progress"), value: <ProgressBar value={project.progress} label={t("list.columns.progress")} width={96} /> },
  ];
  return (
    <EditableSection
      project={project}
      title={t("detail.sections.standing")}
      className={className}
      start={() => ({ phase: project.phase, status: project.status as string, progress: project.progress })}
      toFields={onlyChanged}
      form={(draft, set) => (
        <>
          <Field label={t("form.fields.phase")}>
            {(props) => <VocabularySelect {...props} value={draft.phase} onChange={(phase) => set({ ...draft, phase })} options={PROJECT_PHASES.map((phase) => ({ value: phase, label: phase, meaning: t(`vocab.phase.${phase}`) }))} />}
          </Field>
          <Field label={t("form.fields.status")}>
            {(props) => <VocabularySelect {...props} value={draft.status} onChange={(status) => set({ ...draft, status })} options={PROJECT_STATUSES.map((status) => ({ value: status, label: status, meaning: t(`vocab.status.${status}`) }))} />}
          </Field>
          <Field label={t("form.fields.progress")} hint={t("detail.tracking.editHint")}>
            {(props) => <Input {...props} type="number" min={0} max={100} step={5} inputMode="numeric" className="w-24 tabular-nums" value={String(draft.progress)} onChange={(event) => set({ ...draft, progress: Math.max(0, Math.min(100, Number(event.target.value) || 0)) })} />}
          </Field>
        </>
      )}
    >
      <dl className="flex flex-col">
        {rows.map((row) => (
          <div key={row.field} className="border-b border-border/60 py-2 last:border-b-0">
            <div className="flex items-center justify-between gap-3 text-body-sm">
              <dt className="text-muted-foreground">{row.label}</dt>
              <dd className="m-0 font-medium text-foreground">{row.value}</dd>
            </div>
            <DecisionNote project={project} field={row.field} />
          </div>
        ))}
      </dl>
    </EditableSection>
  );
}

/** Referente e periodo: chi e quando, nient'altro. */
export function ProjectFrame({ project, className }: { project: Project; className?: string }): React.JSX.Element {
  const { t, i18n } = useTranslation("projects");
  return (
    <EditableSection
      project={project}
      title={t("detail.sections.frame")}
      className={className}
      start={() => ({ lead: project.lead ?? "", start_date: project.startDate ?? "", end_date: project.endDate ?? "" })}
      toFields={(draft, opened) => onlyChanged({ ...draft, lead: draft.lead.trim() }, opened)}
      form={(draft, set) => (
        <>
          <Field label={t("form.fields.lead")}>
            {(props) => <Input {...props} value={draft.lead} placeholder={t("form.placeholder.lead")} onChange={(event) => set({ ...draft, lead: event.target.value })} />}
          </Field>
          <Field label={t("form.fields.startDate")}>
            {(props) => <Input {...props} type="date" value={draft.start_date} max={draft.end_date || undefined} onChange={(event) => set({ ...draft, start_date: event.target.value })} />}
          </Field>
          <Field label={t("form.fields.endDate")}>
            {(props) => <Input {...props} type="date" value={draft.end_date} min={draft.start_date || undefined} onChange={(event) => set({ ...draft, end_date: event.target.value })} />}
          </Field>
        </>
      )}
    >
      <dl className="flex flex-col text-body-sm">
        <div className="flex justify-between gap-3 border-b border-border/60 py-2">
          <dt className="text-muted-foreground">{t("detail.panel.lead")}</dt>
          <dd className="m-0 text-right font-medium">{project.lead || t("list.owner.unassignedLead")}</dd>
        </div>
        <div className="flex justify-between gap-3 py-2">
          <dt className="text-muted-foreground">{t("detail.panel.dates")}</dt>
          <dd className="m-0 text-right font-medium">{formatDateRange(project.startDate, project.endDate, i18n.language) || t("detail.panel.noDates")}</dd>
        </div>
      </dl>
    </EditableSection>
  );
}

export function NextSteps({ project, className }: { project: Project; className?: string }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const steps = briefParts(project.nextStep);
  return (
    <EditableSection
      project={project}
      title={t("detail.panel.nextStep")}
      className={className}
      start={() => (steps.length ? steps : [""])}
      toFields={(draft) => ({ next_step: filled(draft).join("\n") })}
      form={(draft, set) => <Entries label={t("detail.sections.steps")} values={draft} onChange={set} empty={t("detail.sections.noSteps")} />}
    >
      {steps.length ? <BriefList items={steps} ordered /> : <p className="py-2 text-xs text-muted-foreground">{t("detail.sections.noSteps")}</p>}
      <DecisionNote project={project} field="next_step" />
    </EditableSection>
  );
}

export function OpenIssues({ project, className }: { project: Project; className?: string }): React.JSX.Element {
  const { t } = useTranslation("projects");
  return (
    <EditableSection
      project={project}
      title={t("detail.panel.openIssues")}
      className={className}
      start={() => (project.openIssues.length ? project.openIssues : [""])}
      toFields={(draft) => ({ open_issues: filled(draft) })}
      form={(draft, set) => <Entries label={t("detail.sections.questions")} values={draft} onChange={set} empty={t("form.list.emptyOpenIssues")} />}
    >
      {project.openIssues.length ? <BriefList items={project.openIssues} icon={CircleHelp} iconClassName="text-[var(--color-status-warning)]" /> : <p className="py-2 text-xs text-muted-foreground">{t("detail.sections.noIssues")}</p>}
    </EditableSection>
  );
}

export function Deliverables({ project, className }: { project: Project; className?: string }): React.JSX.Element {
  const { t } = useTranslation("projects");
  return (
    <EditableSection
      project={project}
      title={t("detail.overview.deliverables")}
      className={className}
      start={() => (project.deliverables.length ? project.deliverables : [""])}
      toFields={(draft) => ({ deliverables: filled(draft) })}
      form={(draft, set) => <Entries label={t("form.fields.deliverables")} values={draft} onChange={set} empty={t("form.list.emptyDeliverables")} />}
    >
      {project.deliverables.length ? <BriefList items={project.deliverables} limit={5} icon={Package} /> : <p className="py-2 text-xs text-muted-foreground">{t("detail.deliverables.empty")}</p>}
    </EditableSection>
  );
}

export function Objective({ project, className }: { project: Project; className?: string }): React.JSX.Element {
  const { t } = useTranslation("projects");
  return (
    <EditableSection
      project={project}
      title={t("detail.overview.objective")}
      className={className}
      start={() => project.objective}
      toFields={(draft) => ({ objective: draft.trim() })}
      form={(draft, set) => (
        <Textarea aria-label={t("form.fields.objective")} value={draft} rows={4} placeholder={t("form.placeholder.objective")} onChange={(event) => set(event.target.value)} />
      )}
    >
      <p className={cn("max-w-[70ch] py-2 leading-relaxed", project.objective ? "text-body-sm text-foreground" : "text-xs text-muted-foreground")}>
        {project.objective || t("detail.objective.empty")}
      </p>
    </EditableSection>
  );
}

/** Le tappe: spuntarle resta un clic, il matita ne cambia nomi e ordine. */
export function Milestones({ project, className }: { project: Project; className?: string }): React.JSX.Element {
  const { t } = useTranslation("projects");
  return (
    <EditableSection
      project={project}
      title={t("detail.overview.milestones")}
      className={className}
      start={(): Milestone[] => (project.milestones.length ? project.milestones : [blankMilestone("")])}
      toFields={(draft) => ({
        milestones: draft
          .filter((milestone) => milestone.title.trim())
          .map((milestone) => ({ title: milestone.title.trim(), status: milestone.status, completed_at: milestone.completedAt })),
      })}
      form={(draft, set) => (
        <Entries
          label={t("form.fields.milestones")}
          values={draft.map((milestone) => milestone.title)}
          onChange={(titles) => set(followTitles(draft, titles))}
          empty={t("form.list.emptyMilestones")}
        />
      )}
    >
      <MilestoneTracker projectId={project.id} milestones={project.milestones} />
    </EditableSection>
  );
}
