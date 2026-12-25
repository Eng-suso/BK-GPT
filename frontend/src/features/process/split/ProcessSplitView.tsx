import { useId, useMemo, useRef, useState } from "react";
import { ArrowRight, Combine, Layers, Loader2, Pencil, Scissors } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { ROUTES } from "@/app/routes";
import { ErrorState, InlineNotice } from "@/components/feedback";
import type { ProjectProcess } from "@/contracts/workspace";
import { useMacroProcessesQuery } from "@/features/projects/api";
import { HttpError, httpErrorMessage } from "@/lib/http";
import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Input } from "@/ui/input";
import { Label } from "@/ui/label";
import { Skeleton } from "@/ui/skeleton";
import { ReviewCanvas } from "../review/ReviewCanvas";
import { useDecideSplitMutation, useProcessSplitQuery, type SplitGroup, type SplitState } from "./api";
import { archivedBy, divideBefore, joinNext, problemOf, startingGroups } from "./splitPlan";
import "../review/review.css";
import "./split.css";

/** Uno o più processi: la proposta con le sue ragioni, la scelta del consulente, e poi la vista d'insieme. */
export function ProcessSplitView({ process, clientId }: { process: ProjectProcess; clientId: string }) {
  const { t } = useTranslation("process");
  const query = useProcessSplitQuery(process.id);
  const [editing, setEditing] = useState(false);
  if (query.isPending) return <div className="split-page" role="status" aria-label={t("split.title")}><Skeleton className="h-8 w-72" /><Skeleton className="h-40 w-full" /><Skeleton className="h-64 w-full" /></div>;
  if (query.isError) return <div className="split-page"><ErrorState title={t("split.loadError")} onRetry={() => void query.refetch()} /></div>;
  const state = query.data;
  if (state.phases.length < 2) return <div className="split-page"><h2>{t("split.title")}</h2><p className="text-sm text-muted-foreground">{t("split.reason.none")}</p></div>;
  if (state.decision && !editing) return <SplitResult process={process} clientId={clientId} state={state} decision={state.decision} onEdit={() => setEditing(true)} />;
  return <SplitForm key={state.plan_version} state={state} onReload={query.refetch} onDone={() => setEditing(false)} onCancel={state.decision ? () => setEditing(false) : undefined} />;
}

function Option({ name, value, checked, label, help, badge, onChange }: { name: string; value: string; checked: boolean; label: string; help: string; badge?: string; onChange: () => void }) {
  const id = useId();
  return <label className="split-option" htmlFor={id}>
    <input id={id} type="radio" name={name} value={value} checked={checked} onChange={onChange} aria-describedby={`${id}-help`} />
    <span><span className="split-option-title">{label}{badge ? <Badge variant="secondary">{badge}</Badge> : null}</span><span id={`${id}-help`} className="split-option-help">{help}</span></span>
  </label>;
}

function SplitForm({ state, onReload, onDone, onCancel }: { state: SplitState; onReload: () => Promise<unknown>; onDone: () => void; onCancel?: () => void }) {
  const { t } = useTranslation("process");
  const [choice, setChoice] = useState(state.decision?.choice ?? state.recommended);
  const [detail, setDetail] = useState(state.decision?.detail ?? "phases");
  const [groups, setGroups] = useState<SplitGroup[]>(() => startingGroups(state));
  const save = useDecideSplitMutation(state.process_id);
  const list = useRef<HTMLOListElement>(null);
  const formId = useId();
  const phases = useMemo(() => new Map(state.phases.map(phase => [phase.id, phase])), [state.phases]);
  const separate = choice === "separate";
  const problem = separate ? problemOf(groups) : null;
  const archived = archivedBy(state.decision, separate ? groups : []);
  const redrawn = detail !== (state.decision?.detail ?? "phases") && (!separate || Boolean(state.decision));
  const units = [...new Set(state.proposal.map(one => one.unit).filter(Boolean))];
  const conflict = save.error instanceof HttpError && save.error.status === 409;
  const refused = save.error instanceof HttpError && save.error.status === 422;
  const change = (at: number, fields: Partial<SplitGroup>) => setGroups(now => now.map((group, index) => index === at ? { ...group, ...fields } : group));
  const reshape = (next: SplitGroup[], focus: number) => {
    setGroups(next);
    // Il pulsante premuto può non esserci più: il fuoco resta sul processo che è cambiato.
    requestAnimationFrame(() => list.current?.querySelectorAll<HTMLInputElement>("[data-split-name]")[focus]?.focus());
  };
  const submit = () => save.mutate({ choice, detail, plan_version: state.plan_version, processes: separate ? groups : [] }, { onSuccess: onDone });

  return <form className="split-page" onSubmit={event => { event.preventDefault(); if (!problem && !save.isPending) submit(); }}>
    <header><h2>{t("split.title")}</h2><p className="text-sm text-muted-foreground">{state.recommended === "separate" ? t("split.reason.separate", { count: units.length, units: units.join(", ") }) : t("split.reason.single")}</p></header>
    <div className="split-choices">
      <fieldset><legend>{t("split.structure")}</legend>
        {(["separate", "single"] as const).map(value => <Option key={value} name={`${formId}-choice`} value={value} checked={choice === value} onChange={() => setChoice(value)} label={t(`split.${value}`)} help={t(`split.${value}Help`, { name: state.name })} badge={state.recommended === value ? t("split.recommended") : undefined} />)}
      </fieldset>
      <fieldset><legend>{t("split.detail")}</legend>
        {(["phases", "steps"] as const).map(value => <Option key={value} name={`${formId}-detail`} value={value} checked={detail === value} onChange={() => setDetail(value)} label={t(`split.${value}`)} help={t(`split.${value}Help`)} />)}
      </fieldset>
    </div>
    {separate && <section aria-labelledby={`${formId}-list`}>
      <h3 id={`${formId}-list`}>{t("split.processes")} ({groups.length})</h3>
      <ol ref={list} className="split-cards">
        {groups.map((group, at) => <li key={group.phase_ids[0]} aria-label={t("split.position", { number: at + 1 })}>
          <span className="split-number" aria-hidden>{at + 1}</span>
          <div className="split-fields">
            <div><Label htmlFor={`${formId}-name-${at}`}>{t("split.name")}</Label><Input id={`${formId}-name-${at}`} data-split-name value={group.name} maxLength={120} required onChange={event => change(at, { name: event.target.value })} /></div>
            <div><Label htmlFor={`${formId}-unit-${at}`}>{t("split.unit")}</Label><Input id={`${formId}-unit-${at}`} value={group.unit} maxLength={120} onChange={event => change(at, { unit: event.target.value })} /></div>
          </div>
          <div className="split-phases"><p>{t("split.phasesOf")}</p>
            <ul>{group.phase_ids.map((id, index) => <li key={id}>
              <span>{phases.get(id)?.name} <small>{t("split.stepCount", { count: phases.get(id)?.steps ?? 0 })}</small></span>
              {index > 0 && <Button type="button" variant="ghost" size="sm" className="min-h-9" aria-label={t("split.divideNamed", { name: phases.get(id)?.name })} onClick={() => reshape(divideBefore(groups, at, id, state.phases), at + 1)}><Scissors aria-hidden />{t("split.divide")}</Button>}
            </li>)}</ul>
          </div>
          {at < groups.length - 1 && <Button type="button" variant="ghost" size="sm" className="split-join min-h-9" aria-label={t("split.joinNamed", { name: group.name })} onClick={() => reshape(joinNext(groups, at), at)}><Combine aria-hidden />{t("split.join")}</Button>}
        </li>)}
      </ol>
    </section>}
    <footer>
      {archived.length > 0 && <InlineNotice tone="warning" title={t("split.archives", { names: archived.join(", ") })}>{t("split.archivesHelp")}</InlineNotice>}
      {redrawn && <InlineNotice title={t("split.redraw")}>{t("split.redrawHelp")}</InlineNotice>}
      {save.isError && <InlineNotice tone="error" title={t(conflict ? "split.conflict" : "split.error")} action={conflict ? <Button type="button" size="sm" variant="outline" onClick={() => void onReload().then(save.reset)}>{t("split.reload")}</Button> : undefined}>{conflict ? t("split.conflictHelp") : refused ? httpErrorMessage(save.error, t("split.errorHelp")) : t("split.errorHelp")}</InlineNotice>}
      <div className="split-actions">
        <Button type="submit" className="min-h-11" disabled={Boolean(problem) || save.isPending || conflict} aria-describedby={problem ? `${formId}-problem` : undefined}>{save.isPending ? <><Loader2 aria-hidden className="animate-spin motion-reduce:animate-none" />{t("split.saving")}</> : t(state.decision ? "split.update" : separate ? "split.create" : "split.keep", { count: groups.length })}</Button>
        {onCancel && <Button type="button" variant="ghost" className="min-h-11" disabled={save.isPending} onClick={onCancel}>{t("split.cancel")}</Button>}
        {problem && <p id={`${formId}-problem`} role="status" className="text-sm text-muted-foreground">{t(`split.invalid.${problem}`)}</p>}
      </div>
    </footer>
  </form>;
}

function SplitResult({ process, clientId, state, decision, onEdit }: { process: ProjectProcess; clientId: string; state: SplitState; decision: NonNullable<SplitState["decision"]>; onEdit: () => void }) {
  const { t } = useTranslation("process");
  const navigate = useNavigate();
  const macros = useMacroProcessesQuery(clientId, decision.choice === "separate");
  // Il piu' interno fra quelli che li contengono tutti: l'elenco mette ogni padre prima dei figli.
  const macro = macros.data?.filter(one => decision.processes.every(part => one.process_ids.includes(part.process_id))).at(-1);
  const hrefOf = (id: string) => `${ROUTES.projects.process(process.projectId, id)}?view=canvas`;
  const nodes = useMemo(() => decision.processes.map(one => ({ id: one.node_id, name: one.name, type: "callActivity", owner: one.unit, refs: [], notes: "" })), [decision.processes]);
  const open = (nodeId: string) => { const one = decision.processes.find(item => item.node_id === nodeId); if (one) navigate(hrefOf(one.process_id)); };
  const edit = <Button variant="outline" className="min-h-11" onClick={onEdit}><Pencil aria-hidden />{t("split.edit")}</Button>;
  if (decision.choice === "single" || !state.overview_xml) return <div className="split-page">
    <header className="split-heading"><div><h2>{t("split.singleChosen")}</h2><p className="text-sm text-muted-foreground">{t("split.singleChosenHelp", { detail: t(`split.${decision.detail}`).toLocaleLowerCase() })}</p></div>{edit}</header>
    <Button asChild className="min-h-11 w-fit"><Link to={hrefOf(process.id)}>{t("split.openCanvas")}<ArrowRight aria-hidden /></Link></Button>
  </div>;
  return <div className="split-page split-page--wide">
    <header className="split-heading"><div><h2>{t("split.overview")}</h2><p className="text-sm text-muted-foreground">{t("split.overviewHelp")}</p></div><div className="flex flex-wrap gap-2">{macro && <Button variant="outline" className="min-h-11" asChild><Link to={ROUTES.clients.macroProcess(clientId, macro.id)}><Layers aria-hidden />{t("macroPage.open", { ns: "projects" })}</Link></Button>}{edit}</div></header>
    {decision.outdated && <InlineNotice tone="warning" title={t("split.outdated")}>{t("split.outdatedHelp")}</InlineNotice>}
    <div className="split-overview"><ReviewCanvas xml={state.overview_xml} nodes={nodes} selected={null} upstream={[]} downstream={[]} documents={[]} focusImpact={false} onSelect={open} /></div>
    <ol className="split-list" aria-label={t("split.processes")}>
      {decision.processes.map((one, index) => <li key={one.process_id}><Link to={hrefOf(one.process_id)} aria-label={t("split.open", { name: one.name })}>
        <span className="split-number" aria-hidden>{index + 1}</span><span><strong>{one.name}</strong><small>{[one.unit, t("split.phaseCount", { count: one.phase_ids.length })].filter(Boolean).join(" · ")}</small></span><ArrowRight aria-hidden className="size-4" />
      </Link></li>)}
    </ol>
  </div>;
}
