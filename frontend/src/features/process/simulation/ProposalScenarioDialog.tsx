import React from "react";
import { useQuery } from "@tanstack/react-query";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback/InlineNotice";
import { Button } from "@/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogTitle } from "@/ui/dialog";
import { Input } from "@/ui/input";
import { Label } from "@/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/ui/select";
import { Skeleton } from "@/ui/skeleton";

import type { ReviewAction } from "../review/reviewModel";
import { emptyAnswers, hasThousands, newElements, proposalPatch, seedOnDrawing, sharesTotal, withShare, type ProposalAnswers } from "./proposalScenario";
import type { WorkspaceScenario } from "./scenarioWorkspace";
import { fetchScenarioTemplate } from "./simulationApi";
import type { ScenarioTemplate } from "./simulationTypes";
import type { ScenarioDraft } from "./simulationScenario";
import { readError, type ScenarioLab } from "./useScenarioLab";

const KEY = "simulation.scenarios.proposal";

/** M7: chiede solo cio' che oggi non esiste, poi crea lo scenario e lo simula. */
export function ProposalScenarioDialog({ lab, proposal, onClose, onCreated }: {
  lab: ScenarioLab;
  proposal: ReviewAction | null;
  onClose: () => void;
  onCreated: (scenario: WorkspaceScenario) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const today = lab.templateOf(null);
  const drawing = useQuery<ScenarioTemplate>({
    queryKey: ["workspace", "simulation-template", lab.bpmnModelId, "proposal", proposal?.id],
    queryFn: () => fetchScenarioTemplate(lab.bpmnModelId, proposal!.proposal_xml!),
    enabled: Boolean(proposal?.proposal_xml),
    staleTime: Infinity,
  });
  return (
    <Dialog open={proposal !== null} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="sm:max-w-lg">
        <DialogTitle className="pr-10 leading-snug">{t(`${KEY}.title`, { name: proposal?.title ?? "" })}</DialogTitle>
        {proposal && drawing.data && today && lab.baselineDraft ? (
          <ProposalForm key={proposal.id} lab={lab} proposal={proposal} today={today} drawing={drawing.data} asIs={lab.baselineDraft} onClose={onClose} onCreated={onCreated} />
        ) : (
          <>
            <DialogDescription>{t(`${KEY}.intro`)}</DialogDescription>
            {drawing.isError || lab.workspaceError
              ? <InlineNotice tone="error" title={lab.workspaceError ?? readError(drawing.error)} action={<Button size="sm" variant="outline" onClick={() => void drawing.refetch()}>{t("simulation.scenarios.effects.retry")}</Button>} />
              : <Skeleton className="h-32 w-full" />}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

function ProposalForm({ lab, proposal, today, drawing, asIs, onClose, onCreated }: {
  lab: ScenarioLab; proposal: ReviewAction; today: ScenarioTemplate; drawing: ScenarioTemplate; asIs: ScenarioDraft;
  onClose: () => void; onCreated: (scenario: WorkspaceScenario) => void;
}) {
  const { t } = useTranslation("process");
  const added = React.useMemo(() => newElements(today, drawing, asIs), [today, drawing, asIs]);
  const roles = React.useMemo(() => seedOnDrawing(asIs, drawing).resources, [asIs, drawing]);
  const [answers, setAnswers] = React.useState<ProposalAnswers>(() => emptyAnswers(added, drawing));
  const [busy, setBusy] = React.useState(false);
  const patch = proposalPatch(asIs, today, drawing, answers);
  const nothingNew = !added.tasks.length && !added.gateways.length && !added.resources.length && !added.waits.length;

  // Il modulo arriva dopo il disegno: il cursore va alla prima domanda, non resta sulla X.
  const form = React.useRef<HTMLFormElement>(null);
  React.useEffect(() => form.current?.querySelector<HTMLElement>("input, button")?.focus(), []);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!patch || busy) return;
    setBusy(true);
    try {
      const created = await lab.createFromProposal(proposal.title.slice(0, 120), proposal.id, patch);
      if (created) onCreated(created);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form ref={form} onSubmit={submit} className="grid min-h-0 gap-4">
      <DialogDescription>{t(nothingNew ? `${KEY}.nothingNew` : `${KEY}.intro`)}</DialogDescription>
      {!nothingNew && <div className="ui-scrollbar grid -mx-1 max-h-[55vh] gap-4 overflow-y-auto p-1">
        {added.resources.map((role) => {
          const answer = answers.resources[role.id]!;
          const change = (next: Partial<typeof answer>) => setAnswers((all) => ({ ...all, resources: { ...all.resources, [role.id]: { ...answer, ...next } } }));
          return (
            <Question key={role.id} title={t(`${KEY}.role`, { name: role.name })}>
              <Field label={t(`${KEY}.amount`)}><Input inputMode="numeric" value={answer.amount} onChange={(e) => change({ amount: e.target.value })} /></Field>
              <Field label={t(`${KEY}.cost`)}><Input inputMode="decimal" value={answer.costPerHour} onChange={(e) => change({ costPerHour: e.target.value })} /></Field>
            </Question>
          );
        })}
        {added.tasks.map((task) => {
          const answer = answers.tasks[task.element_id]!;
          const change = (next: Partial<typeof answer>) => setAnswers((all) => ({ ...all, tasks: { ...all.tasks, [task.element_id]: { ...answer, ...next } } }));
          return (
            <Question key={task.element_id} title={t(`${KEY}.task`, { name: task.name || task.element_id })}>
              <Field label={t(`${KEY}.minutes`)}><Input inputMode="decimal" value={answer.minutes} onChange={(e) => change({ minutes: e.target.value })} /></Field>
              <RoleField value={answer.resourceId} roles={roles} onChange={(resourceId) => change({ resourceId })} />
            </Question>
          );
        })}
        {added.waits.map((wait) => (
          <Question key={wait.element_id} title={t(`${KEY}.wait`, { name: wait.name })}>
            <Field label={t(`${KEY}.hours`)}><Input inputMode="decimal" value={answers.waits[wait.element_id] ?? ""}
              onChange={(e) => setAnswers((all) => ({ ...all, waits: { ...all.waits, [wait.element_id]: e.target.value } }))} /></Field>
          </Question>
        ))}
        {added.gateways.map((gateway) => {
          const shares = answers.gateways[gateway.element_id]!;
          const total = sharesTotal(shares);
          return (
            <Question key={gateway.element_id} title={t(`${KEY}.gateway`, { name: gateway.name || gateway.element_id })}>
              {gateway.branches.map((branch, index) => (
                <Field key={branch.flow_id} label={shareLabel(t, branch, index)}>
                  <Input inputMode="decimal" value={shares[branch.flow_id] ?? ""}
                    onChange={(e) => setAnswers((all) => ({ ...all, gateways: { ...all.gateways, [gateway.element_id]: withShare(shares, branch.flow_id, e.target.value) } }))} />
                </Field>
              ))}
              {total !== null && total !== 100 && <p role="status" className="text-xs text-[var(--state-warning-text)] sm:col-span-2">{t(`${KEY}.total`, { total })}</p>}
            </Question>
          );
        })}
      </div>}
      {lab.workspaceError && <p role="alert" className="sim-scenario-error">{lab.workspaceError}</p>}
      <DialogFooter className="items-center">
        {!patch && <p className="mr-auto text-xs text-muted-foreground">{t(`${KEY}.incomplete`)}</p>}
        <Button type="button" variant="ghost" onClick={onClose}>{t("simulation.scenarios.cancel")}</Button>
        <Button type="submit" disabled={!patch || busy}>{t(`${KEY}.submit`)}</Button>
      </DialogFooter>
    </form>
  );
}

/** La strada col nome che si legge sul disegno; mai un codice interno. */
function shareLabel(t: TFunction<"process">, branch: ScenarioTemplate["gateways"][number]["branches"][number], index: number): string {
  const [name, target] = [branch.flow_name, branch.target_name];
  if (name) return t(target ? `${KEY}.shareNamed` : `${KEY}.shareOnly`, { name, target });
  return target ? t(`${KEY}.share`, { target }) : t(`${KEY}.shareNumber`, { number: index + 1 });
}

function Question({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <fieldset className="ui-surface ui-surface-inset grid min-w-0 gap-3 p-3 sm:grid-cols-2">
      <legend className="float-left mb-2 w-full text-sm font-semibold sm:col-span-2">{title}</legend>
      {children}
    </fieldset>
  );
}

function Field({ label, children }: { label: string; children: React.ReactElement<React.ComponentProps<typeof Input>> }) {
  const { t } = useTranslation("process");
  const id = React.useId();
  const ambiguous = hasThousands(String(children.props.value ?? ""));
  return (
    <div className="grid min-w-0 content-start gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {React.cloneElement(children, { id, "aria-invalid": ambiguous || undefined, "aria-describedby": ambiguous ? `${id}-hint` : undefined })}
      {ambiguous && <p id={`${id}-hint`} role="alert" className="sim-scenario-error">{t(`${KEY}.thousands`)}</p>}
    </div>
  );
}

function RoleField({ value, roles, onChange }: { value: string; roles: ScenarioDraft["resources"]; onChange: (id: string) => void }) {
  const { t } = useTranslation("process");
  const id = React.useId();
  return (
    <div className="grid min-w-0 content-start gap-1.5">
      <Label id={id}>{t(`${KEY}.who`)}</Label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger className="w-full" aria-labelledby={id}><SelectValue placeholder={t(`${KEY}.whoPlaceholder`)} /></SelectTrigger>
        <SelectContent>{roles.map((role) => <SelectItem key={role.id} value={role.id}>{role.name}</SelectItem>)}</SelectContent>
      </Select>
    </div>
  );
}
