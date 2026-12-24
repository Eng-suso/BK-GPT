import React from "react";
import { useTranslation } from "react-i18next";
import { PanelLeftClose, Plus, X } from "lucide-react";

import { EditorWorkspace, EditorBody, EditorActions } from "@/components/form/EditorWorkspace";
import { DetailPanelSection } from "@/components/panel";
import { StatusIndicator, type StatusTone } from "@/components/status";
import { EmptyState } from "@/components/feedback";
import { Button } from "@/ui/button";
import { Checkbox } from "@/ui/checkbox";
import { Input } from "@/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/ui/select";
import { cn } from "@/lib/utils";

import type { ScenarioTemplate, SimulationClaims, SimulationParameters, SimulationRun } from "./simulationTypes";
import {
  newResourceId,
  resourceParametersValid,
  arrivalDuration,
  draftArrivalsRunFaster,
  scenarioParameterIssues,
  roleLabel,
  scenarioResourceIssues,
  taskResourceIds,
  warmupIssue,
  withArrival,
  withValidOtherAssignments,
  type ScenarioDraft,
} from "./simulationScenario";
import type { InputConfidence } from "./simulationProvenance";
import { ProvenanceChip } from "./ProvenanceChip";
import { TaskDurationFields } from "./TaskDurationFields";
import { OtherAssignments } from "./OtherAssignments";
import { ActivitySources } from "./ActivitySources";
import type { MeasuredParameters } from "./eventlog/eventLogTypes";
import { ParameterReview } from "./ParameterReview";
import { ServiceLevelFields } from "./ServiceLevel";
import { RunLength } from "./RunLength";
import { ArrivalBands } from "./ArrivalBandsPanel";
import { ArrivalMonths } from "./ArrivalMonthsPanel";
import { withBandAttribute } from "./arrivalBands";
import { DurationByCategory } from "./DurationByCategory";
import { DurationWindows } from "./DurationWindowsPanel";
import { TaskBatch } from "./TaskBatch";
import { TaskInstances } from "./TaskInstances";
import { WaitsSection } from "./WaitsSection";
import { FlowRules } from "./FlowRulesPanel";
import { TaskOutcome } from "./TaskOutcomePanel";
import { outcomeAttributes } from "./taskOutcome";
import { ResourceShifts } from "./ResourceShifts";
import { formatAfter } from "./escalation";
import { flowRuleAttributeIds } from "./flowRules";
import { CalendarsSection } from "./CalendarsSection";
import { CaseAttributesSection } from "./CaseAttributesSection";
import { GatewayModeToggle, GatewayRulesEditor } from "./GatewayRulesEditor";
import { attributeUsage, caseRuleIssues, type GatewayRulesDraft } from "./caseRules";
import { CasePrioritiesSection } from "./CasePrioritiesSection";

const RUN_TONE: Record<SimulationRun["status"], StatusTone> = {
  pending: "pending",
  completed: "ok",
  failed: "danger",
};

type SimulationConfigRailProps = {
  template: ScenarioTemplate | null;
  templateLoading: boolean;
  /** SIM-07: proposte di fonti per attivita'; assenti, il pannello non le mostra. */
  claims?: SimulationClaims | null;
  /** I valori letti in interviste e documenti; assente, la «Revisione parametri» non si mostra. */
  review?: { parameters: SimulationParameters | null; loading: boolean; measured: MeasuredParameters | null };
  draft: ScenarioDraft;
  onDraftChange: (next: ScenarioDraft) => void;
  isRunning: boolean;
  /** Cosa dice il pulsante mentre il run aspetta: in coda o in corso (P0.3). */
  runningLabel?: string;
  error: string | null;
  onRun: () => void;
  focusElementId: string | null;
  /** Past-runs picker in the footer — hidden when the section has its own switcher. */
  runs?: SimulationRun[];
  activeRunId?: number | null;
  onSelectRun?: (run: SimulationRun) => void;
  /** Collapse affordance — only shown in the resizable-rail layout. */
  onCollapse?: () => void;
  /** Drop the card border / internal scroll when the parent page already scrolls. */
  embedded?: boolean;
  workspace?: boolean;
  intro?: React.ReactNode;
  navigationActions?: React.ReactNode;
  /** Per-field input-confidence badges (phase 5). */
  provenance?: InputConfidence | null;
};

/**
 * Renders an editable simulation configuration panel for scenario settings, resources, activities, and gateways.
 *
 * @param template - The scenario template that defines available activities and gateways.
 * @param templateLoading - Whether the scenario template is still loading.
 * @param draft - The current editable simulation configuration.
 * @param onDraftChange - Called when the configuration changes.
 * @param isRunning - Whether a simulation run is in progress.
 * @param error - An error message to display.
 * @param runs - Previously completed or attempted simulation runs.
 * @param activeRunId - The identifier of the selected previous run.
 * @param onRun - Called to start a simulation run.
 * @param onSelectRun - Called when a previous run is selected.
 * @param focusElementId - The identifier of an activity or gateway to scroll into view and highlight.
 * @param onCollapse - Called when the panel collapse control is activated.
 * @param embedded - Whether to render the panel in an embedded layout.
 * @param workspace - Whether to render workspace navigation and layout.
 * @param provenance - Optional metadata describing the source of configuration values.
 * @returns The simulation configuration panel.
 */
export function SimulationConfigRail({
  template,
  templateLoading,
  claims,
  review,
  draft,
  onDraftChange,
  isRunning,
  runningLabel,
  error,
  runs,
  activeRunId,
  onRun,
  onSelectRun,
  focusElementId,
  onCollapse,
  embedded = false,
  workspace = false,
  intro,
  navigationActions,
  provenance,
}: SimulationConfigRailProps): React.JSX.Element {
  const { t } = useTranslation("process");
  const scrollRef = React.useRef<HTMLDivElement | null>(null);
  const focusedSectionRef = React.useRef<string | null>(null);
  const sectionId = React.useId();
  const [chosenSection, setSectionTarget] = React.useState<string | null>(null);
  // Con dei valori già letti si parte dalla revisione; altrimenti dalle impostazioni generali, come sempre.
  // La revisione si apre per prima quando ha qualcosa da mostrare: valori letti o misurati.
  const reviewReady = Boolean(review?.parameters?.proposals.length || review?.measured?.parameters.length);
  const sectionTarget = chosenSection ?? (reviewReady ? "review" : "globals");
  const sectionKeys = [...(review ? ["review"] : []), "globals", "resources", "calendars", "activities", "attributes", "priorities", ...(template?.waits?.length ? ["waits.title"] : []), ...(template?.gateways.length ? ["gateways"] : [])];

  React.useEffect(() => {
    if (!focusElementId || !scrollRef.current) {
      focusedSectionRef.current = null;
      return;
    }
    if (workspace) {
      const section = template?.gateways.some((gateway) => gateway.element_id === focusElementId)
        ? "gateways" : template?.waits?.some((wait) => wait.element_id === focusElementId) ? "waits.title" : "activities";
      if (focusedSectionRef.current !== focusElementId && sectionTarget !== section) {
        focusedSectionRef.current = focusElementId;
        const frame = window.requestAnimationFrame(() => setSectionTarget(section));
        return () => window.cancelAnimationFrame(frame);
      }
      if (sectionTarget !== section) return;
    }
    focusedSectionRef.current = focusElementId;
    const node = scrollRef.current.querySelector<HTMLElement>(
      `[data-sim-el="${CSS.escape(focusElementId)}"]`,
    );
    node?.scrollIntoView({ block: "center", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
    node?.classList.add("sim-el-flash");
    const timer = window.setTimeout(() => node?.classList.remove("sim-el-flash"), 1200);
    return () => window.clearTimeout(timer);
  }, [focusElementId, sectionTarget, template, workspace]);

  const patch = (partial: Partial<ScenarioDraft>) =>
    onDraftChange({ ...draft, ...partial });
  const num = (raw: string) => (raw === "" ? 0 : Number(raw));
  const resourceIssues = scenarioResourceIssues(draft);
  const parameterIssues = scenarioParameterIssues(draft);
  const calendars = draft.calendars ?? [];
  const attributes = draft.caseAttributes ?? [];
  const gatewayRules = draft.gatewayRules ?? {};
  const priorities = draft.casePriorities ?? [];
  // SIM-31b: decisioni, salti e rilavorazioni leggono anche gli esiti delle attività.
  const outcomes = outcomeAttributes(draft.tasks);
  const ruleAttributes = [...attributes, ...outcomes];
  const ruleIssues = caseRuleIssues(attributes, gatewayRules, priorities, ruleAttributes);
  const attributeUse = attributeUsage(attributes, gatewayRules, priorities,
    [...Object.values(draft.tasks).flatMap((task) => (task.durationBy ? [task.durationBy.attributeId] : [])),
      ...flowRuleAttributeIds(Object.values(draft.tasks))]);
  const canRun = Boolean(template) && !templateLoading && resourceIssues.ready && parameterIssues.ready && ruleIssues.ready;
  let nextStep: { section: string; label: string } | null = null;
  if (resourceIssues.missingResources) nextStep = { section: "resources", label: t("simulation.scenario.nextStep.addResource") };
  else if (resourceIssues.pending > 0) nextStep = { section: reviewReady ? "review" : "resources", label: t("simulation.scenario.nextStep.confirmResources", { count: resourceIssues.pending }) };
  else if (resourceIssues.unassigned > 0) nextStep = { section: "activities", label: t("simulation.scenario.nextStep.assignActivities", { count: resourceIssues.unassigned }) };
  else if (parameterIssues.arrival) nextStep = { section: "globals", label: t("simulation.config.invalidArrival") };
  else if (parameterIssues.durations > 0) nextStep = { section: "activities", label: t("simulation.config.invalidDurations", { count: parameterIssues.durations }) };
  else if (parameterIssues.calendars > 0) nextStep = { section: "calendars", label: t("simulation.config.invalidCalendars", { count: parameterIssues.calendars }) };
  else if (parameterIssues.shifts > 0) nextStep = { section: "resources", label: t("simulation.config.invalidShifts", { count: parameterIssues.shifts }) };
  else if (parameterIssues.flowRules > 0) nextStep = { section: "activities", label: t("simulation.config.invalidFlowRules", { count: parameterIssues.flowRules }) };
  else if (parameterIssues.outcomes > 0) nextStep = { section: "activities", label: t("simulation.config.invalidOutcomes", { count: parameterIssues.outcomes }) };
  else if (parameterIssues.sla) nextStep = { section: "globals", label: t("simulation.config.invalidSla") };
  else if (parameterIssues.costs) nextStep = { section: "globals", label: t("simulation.config.invalidCosts") };
  else if (parameterIssues.warmup) nextStep = { section: "globals", label: t("simulation.config.invalidWarmup") };
  else if (parameterIssues.replications) nextStep = { section: "globals", label: t("simulation.config.invalidReplications") };
  else if (parameterIssues.horizon) nextStep = { section: "globals", label: t("simulation.config.invalidHorizon") };
  else if (ruleIssues.attributes > 0) nextStep = { section: "attributes", label: t("simulation.config.invalidAttributes", { count: ruleIssues.attributes }) };
  else if (ruleIssues.gateways > 0) nextStep = { section: "gateways", label: t("simulation.config.invalidRules", { count: ruleIssues.gateways }) };
  else if (ruleIssues.priorities > 0) nextStep = { section: "priorities", label: t("simulation.config.invalidPriorities", { count: ruleIssues.priorities }) };
  const updateResource = (id: string, fields: Partial<ScenarioDraft["resources"][number]>) =>
    patch({ resources: draft.resources.map((r) => r.id === id ? { ...r, ...fields } : r) });

  const goToSection = (key: string) => {
    setSectionTarget(key);
    if (workspace) {
      scrollRef.current?.scrollTo({ top: 0 });
      return;
    }
    const target = document.getElementById(`${sectionId}-${key}`);
    const body = scrollRef.current;
    if (target && body?.contains(target)) body.scrollTo({ top: target.getBoundingClientRect().top - body.getBoundingClientRect().top + body.scrollTop, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };
  const Root = workspace ? EditorWorkspace : "div";
  const Body = workspace ? EditorBody : "div";
  return (
    <Root
      className={cn(
        workspace ? "sim-config-workspace" : "flex min-h-0 flex-col ui-surface ui-surface-panel",
        embedded ? "" : "overflow-hidden shadow-sm",
      )}
    >
      {workspace ? <div className="ui-editor-navigation">
        <span className="shrink-0 text-sm font-medium">{t("simulation.scenario.sectionProgress", { current: sectionKeys.indexOf(sectionTarget) + 1, total: sectionKeys.length })}</span>
        <Select value={sectionKeys.includes(sectionTarget) ? sectionTarget : "globals"} onValueChange={goToSection}><SelectTrigger className="h-11 min-w-0 flex-1" aria-label={t("simulation.workspace.sections")}><SelectValue /></SelectTrigger><SelectContent>{sectionKeys.map(key => <SelectItem key={key} value={key}>{t(`simulation.config.${key}`)}</SelectItem>)}</SelectContent></Select>
        {navigationActions}
      </div> : <header className="flex min-h-[52px] items-center justify-between gap-3 border-b border-border bg-card px-4 py-3">
        <div className="min-w-0"><p className="eyebrow">{t("simulation.scenario.eyebrow")}</p><h3 className="mt-0.5 truncate text-sm font-semibold text-foreground">{t("simulation.scenario.title")}</h3></div>
        {embedded ? <Button type="button" size="sm" disabled={isRunning || !canRun} onClick={onRun}>{isRunning ? runningLabel ?? t("simulation.running") : t("simulation.run")}</Button> : onCollapse && <Button type="button" size="sm" variant="ghost" className="size-8 shrink-0 p-0 text-muted-foreground" onClick={onCollapse} title={t("simulation.config.collapse")}><PanelLeftClose className="size-4" /></Button>}
      </header>}

      <Body
        ref={scrollRef}
        className={workspace ? "sim-config-body" : cn("px-4", embedded ? "" : "min-h-0 flex-1 overflow-auto")}
      >
        {intro && <div className="ui-editor-intro">{intro}</div>}
        {review && (
          <DetailPanelSection id={workspace ? `${sectionId}-review` : undefined} hidden={workspace && sectionTarget !== "review"} title={t("simulation.config.review")}>
            <ParameterReview template={template} draft={draft} parameters={review.parameters} loading={review.loading} measured={review.measured} onChange={onDraftChange} />
          </DetailPanelSection>
        )}
        <DetailPanelSection id={workspace ? `${sectionId}-globals` : undefined} hidden={workspace && sectionTarget !== "globals"} title={t("simulation.config.globals")}>
          <div className="sim-general-fields grid gap-2.5">
            <label className="grid gap-1.5">
              <span className="text-xs text-muted-foreground">
                {t("simulation.fields.scenarioName")}
              </span>
              <Input
                value={draft.scenarioName}
                onChange={(e) => patch({ scenarioName: e.target.value })}
              />
            </label>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <RunLength draft={draft} onChange={(fields) => patch(fields)} />
              <NumberField
                label={t("simulation.config.defaultDurationMin")}
                value={draft.defaultTaskMinutes}
                min={1}
                onChange={(v) => patch({ defaultTaskMinutes: v })}
              />
              <FieldLabel label={t("simulation.config.replications")}>
                <Input className="h-8" type="number" min={1} max={20} step={1} value={draft.replications ?? 1}
                  aria-describedby="sim-replications-hint"
                  onChange={(e) => patch({ replications: e.target.value === "" ? undefined : Number(e.target.value) })} />
              </FieldLabel>
              <FieldLabel label={t("simulation.config.warmupCases")}>
                <Input className="h-8" type="number" min={0} step={1} value={draft.warmupCases ?? ""}
                  aria-invalid={warmupIssue(draft) ? true : undefined}
                  aria-describedby="sim-warmup-hint"
                  onChange={(e) => patch({ warmupCases: e.target.value === "" ? undefined : Number(e.target.value) })} />
              </FieldLabel>
              <FieldLabel label={t("simulation.config.caseFixedCost")}>
                <Input className="h-8" type="number" min={0} step="any" value={draft.caseFixedCost ?? ""}
                  onChange={(e) => patch({ caseFixedCost: e.target.value === "" ? undefined : Number(e.target.value) })} />
              </FieldLabel>
            </div>
            <p id="sim-replications-hint" className="text-xs text-muted-foreground">{t("simulation.config.replicationsHint")}</p>
            {warmupIssue(draft)
              ? <p id="sim-warmup-hint" role="alert" className="text-xs font-medium text-destructive">{t(`simulation.config.warmupIssue.${warmupIssue(draft)}`)}</p>
              : <p id="sim-warmup-hint" className="text-xs text-muted-foreground">{t("simulation.config.warmupHint")}</p>}
            <fieldset className="sim-arrivals mt-1 grid gap-2 rounded-md border border-border p-2.5" data-sim-arrivals>
              <legend className="px-1 text-xs font-medium text-foreground">{t("simulation.config.arrivals")}</legend>
              {provenance && <div className="flex items-center gap-2"><span className="text-xs text-muted-foreground">{t("simulation.config.durationGuide.source")}</span><ProvenanceChip field={provenance.globals.arrival} /></div>}
              {!draft.arrival?.bands && <>
              <p className="text-xs text-muted-foreground">{t("simulation.config.arrivalsHint")}</p>
              <TaskDurationFields
                elementId="arrivals"
                taskName={t("simulation.config.arrivals")}
                kind="arrival"
                task={arrivalDuration(draft)}
                faster={draftArrivalsRunFaster(draft)}
                onChange={(next) => onDraftChange(withArrival(draft, next))}
              />
              <label className="grid gap-1">
                <span className="text-xs font-medium text-muted-foreground">{t("simulation.config.arrivalCalendar")}</span>
                <select
                  className="h-8 w-full min-w-0 ui-field rounded-xl px-2 text-sm"
                  value={calendars.some((c) => c.id === draft.arrival?.calendarId) ? draft.arrival?.calendarId : ""}
                  onChange={(e) => onDraftChange(withArrival(draft, arrivalDuration(draft), e.target.value || undefined))}
                >
                  <option value="">{t("simulation.config.standardCalendar")}</option>
                  {calendars.map((c) => <option key={c.id} value={c.id}>{c.name || c.id}</option>)}
                </select>
              </label>
              </>}
              <ArrivalBands
                bands={draft.arrival?.bands}
                asAttribute={draft.arrival?.bandAttribute === true}
                onChange={(bands) => onDraftChange(withArrivalBands(draft, { bands }))}
                onAsAttributeChange={(bandAttribute) => onDraftChange(withArrivalBands(draft, { bandAttribute }))}
              />
              <ArrivalMonths
                months={draft.arrival?.months}
                hasBands={Boolean(draft.arrival?.bands?.length)}
                distribution={arrivalDuration(draft).distribution}
                onChange={(months) => onDraftChange(withArrivalBands(draft, { months }))}
              />
            </fieldset>
            <ServiceLevelFields sla={draft.sla} attributes={draft.caseAttributes ?? []} onChange={(next) => patch({ sla: next })} />
            {provenance && (
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-0.5">
                <ChipRow
                  label={t("simulation.fields.cases")}
                  field={provenance.globals.cases}
                />
              </div>
            )}
          </div>
        </DetailPanelSection>

        <DetailPanelSection
          hidden={workspace && sectionTarget !== "resources"}
          id={workspace ? `${sectionId}-resources` : undefined} title={t("simulation.config.resources")}
          action={
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-7 gap-1 px-2 text-xs"
              onClick={() =>
                patch({
                  resources: [
                    ...draft.resources,
                    {
                      id: newResourceId(draft.resources),
                      name: `${t("simulation.fields.resourcePool")} ${draft.resources.length + 1}`,
                      costPerHour: 0,
                      parametersConfirmed: false,
                      amount: 1,
                    },
                  ],
                })
              }
            >
              <Plus className="size-3.5" />
              {t("simulation.config.addResource")}
            </Button>
          }
        >
          <div className="mb-3 grid gap-2">
            <p className="text-sm leading-relaxed text-muted-foreground">{t("simulation.config.resourceOriginHint")}</p>
            {provenance && <ProvenanceChip field={provenance.resources} />}
          </div>
          {draft.resources.length === 0 && (
            <EmptyState variant="inline" title={t(templateLoading ? "simulation.loading" : "simulation.config.noResources")} description={template ? t("simulation.config.noResourcesHint") : undefined} />
          )}
          <ul className="grid gap-3">
            {draft.resources.map((resource) => {
              const assigned = Object.values(draft.tasks).filter((task) => taskResourceIds(task).includes(resource.id)).length;
              const confirmed = resource.parametersConfirmed !== false && resourceParametersValid(resource);
              const context = [resource.source?.pool_name, resource.source?.parent_name].filter(Boolean).join(" / ");
              return (
                <li key={resource.id} data-resource-id={resource.id} className="min-w-0 rounded-lg border border-border bg-card p-3">
                  <div className="mb-3 flex items-start justify-between gap-2">
                    <div className="min-w-0 grid gap-1">
                      <p className="text-xs font-medium text-muted-foreground">{t(`simulation.config.resourceSource.${resource.source?.kind ?? "manual"}`)}</p>
                      {context && <p className="break-words text-xs text-muted-foreground">{context}</p>}
                      <StatusIndicator tone={confirmed ? "ok" : "pending"} label={t(confirmed ? "simulation.config.resourceConfirmed" : "simulation.config.resourcePending")} />
                    </div>
                    <Button type="button" size="icon" variant="ghost" aria-label={`${t("simulation.config.removeResource")} ${resource.name}`} onClick={() => {
                      const remaining = draft.resources.filter((r) => r.id !== resource.id);
                      const remainingIds = new Set(remaining.map((r) => r.id));
                      patch({
                        resources: remaining,
                        excludedResourceIds: resource.source ? [...(draft.excludedResourceIds ?? []), resource.id] : draft.excludedResourceIds,
                        // Il ruolo tolto sparisce anche dagli altri ruoli delle attività.
                        tasks: Object.fromEntries(Object.entries(draft.tasks).map(([id, task]) => [id, withValidOtherAssignments(
                          task.resourceId === resource.id ? { ...task, resourceId: "", assignmentSource: "manual" as const } : task, remainingIds)])),
                      });
                    }}><X aria-hidden className="size-4" /></Button>
                  </div>
                  <FieldLabel label={t("simulation.config.role")}>
                    <Input value={resource.name} onChange={(e) => updateResource(resource.id, { name: e.target.value, parametersConfirmed: false })} />
                  </FieldLabel>
                  {/* SIM-09b: un sistema o una macchina lavora senza turni, sempre se non ha un calendario. */}
                  <div role="group" aria-label={`${t("simulation.config.resourceKind")} · ${resource.name}`} className="mt-3 inline-flex flex-wrap rounded-lg border border-border p-0.5">
                    {(["person", "system", "agent"] as const).map((kind) => {
                      const active = (resource.kind ?? "person") === kind;
                      return (
                        <Button key={kind} type="button" size="sm" variant={active ? "secondary" : "ghost"} aria-pressed={active} className="h-7 px-2.5 text-xs"
                          onClick={() => !active && updateResource(resource.id, kind !== "person"
                            ? { kind, shifts: undefined, parametersConfirmed: false }
                            : { kind: undefined, parametersConfirmed: false })}>
                          {t(`simulation.config.resourceKindName.${kind}`)}
                        </Button>
                      );
                    })}
                  </div>
                  {resource.kind === "agent" && (
                    <div className="mt-2 grid gap-2 text-xs leading-relaxed text-muted-foreground">
                      <p>{t("simulation.config.agentHint")}</p>
                      <Button type="button" size="sm" variant="outline" className="justify-self-start" onClick={() => goToSection("activities")}>
                        {t("simulation.config.agentTasks")}
                      </Button>
                    </div>
                  )}
                  {resource.kind === "system" && <p className="mt-2 text-xs text-muted-foreground">{t("simulation.config.systemHint")}</p>}
                  <div className="mt-3 grid grid-cols-2 gap-3">
                    <NumberField label={`${t("simulation.fields.costPerHour")} (€/h)`} value={resource.costPerHour} min={0} onChange={(value) => updateResource(resource.id, { costPerHour: value, parametersConfirmed: false })} />
                    <NumberField label={t(resource.kind ? "simulation.config.systemCapacity" : "simulation.config.capacity")} value={resource.amount} min={1} max={1000} onChange={(value) => updateResource(resource.id, { amount: value, parametersConfirmed: false })} />
                  </div>
                  <label className="mt-3 grid gap-1">
                    <span className="text-xs font-medium text-muted-foreground">{t("simulation.config.resourceCalendar")}</span>
                    <select
                      className="h-8 w-full min-w-0 ui-field rounded-xl px-2 text-sm"
                      aria-label={`${t("simulation.config.resourceCalendar")} · ${resource.name}`}
                      value={calendars.some((c) => c.id === resource.calendarId) ? resource.calendarId : ""}
                      onChange={(e) => updateResource(resource.id, { calendarId: e.target.value || undefined })}
                    >
                      <option value="">{t(resource.kind ? "simulation.config.alwaysCalendar" : "simulation.config.standardCalendar")}</option>
                      {calendars.map((c) => <option key={c.id} value={c.id}>{c.name || c.id}</option>)}
                    </select>
                  </label>
                  {!resource.kind && <ResourceShifts resource={resource} calendars={calendars} onChange={(shifts) => updateResource(resource.id, { shifts })} />}
                  <p className="mt-3 text-xs text-muted-foreground">{t("simulation.config.assignedActivities", { count: assigned })}</p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {!confirmed && <Button type="button" size="sm" variant="outline" disabled={!resourceParametersValid(resource)} onClick={() => updateResource(resource.id, { parametersConfirmed: true })}>{t("simulation.config.confirmResource")}</Button>}
                    {resourceIssues.unassigned > 0 && <Button type="button" size="sm" variant="ghost" className="h-auto min-h-9 max-w-full whitespace-normal text-left" onClick={() => patch({ tasks: assignUnassignedTasks(draft, resource.id) })}>{t("simulation.config.assignUnassigned", { count: resourceIssues.unassigned })}</Button>}
                  </div>
                </li>
              );
            })}
          </ul>
          {!canRun && <div role="status" className="mt-3 grid gap-1 text-sm text-muted-foreground">
            <p>{t("simulation.config.resourceSetupRequired")}</p>
            {resourceIssues.pending > 0 && <p>{t("simulation.config.pendingResources", { count: resourceIssues.pending })}</p>}
            {resourceIssues.unassigned > 0 && <p>{t("simulation.config.unassignedActivities", { count: resourceIssues.unassigned })}</p>}
            {parameterIssues.durations > 0 && <p>{t("simulation.config.invalidDurations", { count: parameterIssues.durations })}</p>}
            {parameterIssues.calendars > 0 && <p>{t("simulation.config.invalidCalendars", { count: parameterIssues.calendars })}</p>}
            {parameterIssues.arrival && <p>{t("simulation.config.invalidArrival")}</p>}
            {parameterIssues.sla && <p>{t("simulation.config.invalidSla")}</p>}
            {parameterIssues.costs && <p>{t("simulation.config.invalidCosts")}</p>}
            {parameterIssues.shifts > 0 && <p>{t("simulation.config.invalidShifts", { count: parameterIssues.shifts })}</p>}
            {parameterIssues.flowRules > 0 && <p>{t("simulation.config.invalidFlowRules", { count: parameterIssues.flowRules })}</p>}
            {parameterIssues.outcomes > 0 && <p>{t("simulation.config.invalidOutcomes", { count: parameterIssues.outcomes })}</p>}
            {parameterIssues.warmup && <p>{t("simulation.config.invalidWarmup")}</p>}
            {parameterIssues.replications && <p>{t("simulation.config.invalidReplications")}</p>}
            {parameterIssues.horizon && <p>{t("simulation.config.invalidHorizon")}</p>}
            {ruleIssues.attributes > 0 && <p>{t("simulation.config.invalidAttributes", { count: ruleIssues.attributes })}</p>}
            {ruleIssues.gateways > 0 && <p>{t("simulation.config.invalidRules", { count: ruleIssues.gateways })}</p>}
            {ruleIssues.priorities > 0 && <p>{t("simulation.config.invalidPriorities", { count: ruleIssues.priorities })}</p>}
          </div>}
        </DetailPanelSection>

        <DetailPanelSection id={workspace ? `${sectionId}-calendars` : undefined} hidden={workspace && sectionTarget !== "calendars"} title={t("simulation.config.calendars")}>
          <CalendarsSection
            standard={template?.standard_calendar}
            calendars={calendars}
            onChange={(next) => patch({
              calendars: next,
              // Una risorsa, o gli arrivi, sul calendario rimosso tornano su quello standard.
              resources: draft.resources.map((r) => r.calendarId && !next.some((c) => c.id === r.calendarId) ? { ...r, calendarId: undefined } : r),
              arrival: draft.arrival?.calendarId && !next.some((c) => c.id === draft.arrival?.calendarId) ? { ...draft.arrival, calendarId: undefined } : draft.arrival,
            })}
          />
        </DetailPanelSection>

        <DetailPanelSection
          hidden={workspace && sectionTarget !== "activities"}
          id={workspace ? `${sectionId}-activities` : undefined}
          title={`${t("simulation.config.activities")}${
            template ? ` · ${template.tasks.length}` : ""
          }`}
        >
          {templateLoading ? (
            <EmptyState variant="inline" title={t("simulation.loading")} />
          ) : !template || template.tasks.length === 0 ? (
            <EmptyState variant="inline" title={t("simulation.config.noElements")} />
          ) : (
            <ul className="grid gap-2">
              {template.tasks.map((task) => {
                const cfg = draft.tasks[task.element_id];
                if (!cfg) return null;
                const hasAdvanced = Boolean(cfg.durationBy || cfg.durationWindows?.length || cfg.batch || cfg.instances || cfg.removable || cfg.outcome || cfg.skip || cfg.rework || cfg.fixedCost !== undefined || cfg.otherAssignments?.length || cfg.claims?.length);
                return (
                  <li
                    key={task.element_id}
                    data-sim-el={task.element_id}
                    className="sim-task-row rounded-md border border-border bg-muted/30 p-2.5"
                  >
                    <div className="sim-task-name mb-2 flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
                      <p
                        className="break-words text-sm font-medium text-foreground"
                        title={task.name}
                      >
                        {task.name}
                      </p>
                      {provenance?.activities[task.element_id] && (
                        <ProvenanceChip field={provenance.activities[task.element_id]} />
                      )}
                    </div>
                    <TaskDurationFields
                      elementId={task.element_id}
                      taskName={task.name}
                      task={cfg}
                      onChange={(next) => patch({ tasks: { ...draft.tasks, [task.element_id]: next } })}
                    />
                    <div className="sim-task-role mt-1.5">
                      <FieldLabel label={t("simulation.config.role")}>
                        <Select
                          value={cfg.resourceId}
                          onValueChange={(value) =>
                            patch({
                              tasks: {
                                ...draft.tasks,
                                // Se il nuovo principale era fra gli altri ruoli, lì non serve più.
                                [task.element_id]: withValidOtherAssignments(
                                  { ...cfg, resourceId: value, assignmentSource: "manual" },
                                  new Set(draft.resources.map((r) => r.id)),
                                ),
                              },
                            })
                          }
                        >
                          <SelectTrigger size="sm" className="w-full">
                            <SelectValue placeholder={t("simulation.config.selectResource")} />
                          </SelectTrigger>
                          <SelectContent>
                            {draft.resources.map((r) => (
                              <SelectItem key={r.id} value={r.id}>
                                {roleLabel(r)}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </FieldLabel>
                    </div>
                    <ActivityAdvanced initiallyOpen={!workspace || hasAdvanced} configured={hasAdvanced}>
                    <DurationByCategory
                      elementId={task.element_id}
                      taskName={task.name}
                      task={cfg}
                      attributes={attributes}
                      onChange={(next) => patch({ tasks: { ...draft.tasks, [task.element_id]: next } })}
                    />
                    <DurationWindows
                      elementId={task.element_id}
                      taskName={task.name}
                      task={cfg}
                      onChange={(next) => patch({ tasks: { ...draft.tasks, [task.element_id]: next } })}
                    />
                    <TaskBatch
                      elementId={task.element_id}
                      taskName={task.name}
                      task={cfg}
                      onChange={(next) => patch({ tasks: { ...draft.tasks, [task.element_id]: next } })}
                    />
                    <TaskInstances
                      task={task}
                      cfg={cfg}
                      onChange={(next) => patch({ tasks: { ...draft.tasks, [task.element_id]: next } })}
                    />
                    <label className="sim-task-removable mt-3 flex items-start gap-2 border-t border-border pt-3 text-xs font-medium text-foreground">
                      <Checkbox
                        className="mt-0.5"
                        checked={cfg.removable === true}
                        aria-label={`${t("simulation.config.removable")} · ${task.name}`}
                        onCheckedChange={(checked) => {
                          const next = { ...cfg };
                          if (checked === true) next.removable = true;
                          else delete next.removable;
                          patch({ tasks: { ...draft.tasks, [task.element_id]: next } });
                        }}
                      />
                      <span className="grid gap-0.5">
                        {t("simulation.config.removable")}
                        <span className="font-normal text-muted-foreground">{t("simulation.config.removableHint")}</span>
                      </span>
                    </label>
                    <TaskOutcome
                      elementId={task.element_id}
                      taskName={task.name}
                      task={cfg}
                      attributes={attributes}
                      outcomes={outcomes}
                      onChange={(next) => patch({ tasks: { ...draft.tasks, [task.element_id]: next } })}
                    />
                    <FlowRules
                      elementId={task.element_id}
                      taskName={task.name}
                      task={cfg}
                      activities={template?.tasks ?? []}
                      attributes={ruleAttributes}
                      onChange={(next) => patch({ tasks: { ...draft.tasks, [task.element_id]: next } })}
                    />
                    <label className="sim-task-cost mt-1.5 grid gap-1">
                      <span className="text-xs font-medium text-muted-foreground">{t("simulation.config.fixedCost")}</span>
                      <Input className="h-8" type="number" min={0} step="any"
                        aria-label={`${t("simulation.config.fixedCost")} · ${task.name}`}
                        value={cfg.fixedCost ?? ""}
                        onChange={(e) => patch({ tasks: { ...draft.tasks, [task.element_id]: { ...cfg, fixedCost: e.target.value === "" ? undefined : Number(e.target.value) } } })} />
                    </label>
                    <OtherAssignments
                      elementId={task.element_id}
                      taskName={task.name}
                      task={cfg}
                      resources={draft.resources}
                      onChange={(next) => patch({ tasks: { ...draft.tasks, [task.element_id]: next } })}
                    />
                    <ActivitySources
                      elementId={task.element_id}
                      taskName={task.name}
                      task={cfg}
                      proposals={claims?.activities.find((a) => a.element_id === task.element_id)?.proposals ?? []}
                      dismissed={draft.dismissedClaims?.[task.element_id] ?? []}
                      onChange={(next) => patch({ tasks: { ...draft.tasks, [task.element_id]: next } })}
                      onDismiss={(claimId) => patch({ dismissedClaims: {
                        ...draft.dismissedClaims,
                        [task.element_id]: [...(draft.dismissedClaims?.[task.element_id] ?? []), claimId],
                      } })}
                    />
                    </ActivityAdvanced>
                  </li>
                );
              })}
            </ul>
          )}
        </DetailPanelSection>

        <DetailPanelSection id={workspace ? `${sectionId}-attributes` : undefined} hidden={workspace && sectionTarget !== "attributes"} title={t("simulation.config.attributes")}>
          <CaseAttributesSection attributes={attributes} usedBy={attributeUse} onChange={(next) => patch({ caseAttributes: next })} />
        </DetailPanelSection>

        <DetailPanelSection id={workspace ? `${sectionId}-priorities` : undefined} hidden={workspace && sectionTarget !== "priorities"} title={t("simulation.config.priorities")}>
          <CasePrioritiesSection priorities={priorities} attributes={attributes} onChange={(next) => patch({ casePriorities: next })} />
        </DetailPanelSection>

        {template?.waits && template.waits.length > 0 && (
          <DetailPanelSection id={workspace ? `${sectionId}-waits.title` : undefined} hidden={workspace && sectionTarget !== "waits.title"} title={t("simulation.config.waits.title")}>
            <WaitsSection waits={template.waits} values={draft.waits ?? {}} onChange={(next) => patch({ waits: next })} />
          </DetailPanelSection>
        )}

        {template && template.gateways.length > 0 && (
          <DetailPanelSection id={workspace ? `${sectionId}-gateways` : undefined} hidden={workspace && sectionTarget !== "gateways"} title={t("simulation.config.gateways")}>
            <ul className="grid gap-2">
              {template.gateways.map((gateway) => {
                const cfg = draft.gateways[gateway.element_id] ?? {};
                const rules = gatewayRules[gateway.element_id];
                const setRules = (next: GatewayRulesDraft | undefined) => {
                  const others = Object.fromEntries(Object.entries(gatewayRules).filter(([id]) => id !== gateway.element_id));
                  patch({ gatewayRules: next ? { ...others, [gateway.element_id]: next } : others });
                };
                const sum = Object.values(cfg).reduce((a, b) => a + b, 0);
                const balanced = Math.abs(sum - 100) < 0.5;
                return (
                  <li
                    key={gateway.element_id}
                    data-sim-el={gateway.element_id}
                    className="rounded-md border border-border bg-muted/30 p-2.5"
                  >
                    <div className="mb-2 flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <span
                          className="block truncate text-xs font-medium text-foreground"
                          title={gateway.name}
                        >
                          {gateway.name}
                        </span>
                        {provenance?.gateways[gateway.element_id] && (
                          <ProvenanceChip
                            className="mt-1"
                            field={provenance.gateways[gateway.element_id]}
                          />
                        )}
                      </div>
                      {gateway.escalation || rules ? null : balanced ? (
                        <StatusIndicator tone="ok" label="100%" />
                      ) : (
                        <button
                          type="button"
                          className="inline-flex items-center gap-1.5 text-micro font-medium text-[var(--state-warning-text)] hover:underline"
                          onClick={() => {
                            const flows = gateway.branches.map((b) => b.flow_id);
                            const total = flows.reduce((acc, f) => acc + (cfg[f] ?? 0), 0);
                            const next =
                              total > 0
                                ? Object.fromEntries(
                                    flows.map((f) => [
                                      f,
                                      Math.round(((cfg[f] ?? 0) / total) * 1000) / 10,
                                    ]),
                                  )
                                : Object.fromEntries(
                                    flows.map((f) => [f, Math.round(1000 / flows.length) / 10]),
                                  );
                            patch({
                              gateways: { ...draft.gateways, [gateway.element_id]: next },
                            });
                          }}
                        >
                          {Math.round(sum)}% · {t("simulation.config.normalize")}
                        </button>
                      )}
                    </div>
                    {gateway.escalation ? (
                      <p className="text-xs text-muted-foreground" data-escalation={gateway.element_id}>
                        {t(gateway.escalation.interrupting === false ? "simulation.config.escalationParallel" : "simulation.config.escalation", {
                          after: formatAfter(gateway.escalation.after_seconds, t),
                          activity: template?.tasks.find((task) => task.element_id === gateway.escalation?.activity_id)?.name
                            ?? gateway.escalation.activity_id,
                        })}
                      </p>
                    ) : <>
                    <div className="mb-2">
                      <GatewayModeToggle gateway={gateway} rules={rules} attributes={ruleAttributes} onChange={setRules} />
                    </div>
                    {rules ? <GatewayRulesEditor gateway={gateway} rules={rules} attributes={ruleAttributes} onChange={setRules} /> : <div className="grid gap-1">
                      {gateway.branches.map((branch) => (
                        <div
                          key={branch.flow_id}
                          className="grid grid-cols-[minmax(0,1fr)_72px] items-center gap-1.5"
                        >
                          <span
                            className="truncate text-micro text-muted-foreground"
                            title={branch.target_name || branch.flow_name}
                          >
                            {branch.target_name || branch.flow_name || branch.flow_id}
                          </span>
                          <div className="relative">
                            <Input
                              aria-label={branch.target_name || branch.flow_id}
                              className="h-8 pr-6"
                              type="number"
                              min={0}
                              max={100}
                              value={cfg[branch.flow_id] ?? 0}
                              onChange={(e) =>
                                patch({
                                  gateways: {
                                    ...draft.gateways,
                                    [gateway.element_id]: {
                                      ...cfg,
                                      [branch.flow_id]: num(e.target.value),
                                    },
                                  },
                                })
                              }
                            />
                            <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-micro text-muted-foreground">
                              %
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>}
                    </>}
                  </li>
                );
              })}
            </ul>
          </DetailPanelSection>
        )}
      </Body>

      {workspace && <EditorActions>
        {error && <p role="alert" className="basis-full text-destructive">{error}</p>}
        <div className="min-w-0 flex-1 text-xs text-muted-foreground">
          <p role="status">{canRun ? t("simulation.scenario.readyHint") : nextStep?.label ?? t("simulation.scenario.incompleteHint")}</p>
          {!canRun && nextStep && <button type="button" className="mt-1 font-medium text-foreground underline-offset-2 hover:underline focus-visible:underline" onClick={() => goToSection(nextStep.section)}>{t("simulation.scenario.nextStep.review", { section: t(`simulation.config.${nextStep.section}`) })}</button>}
        </div>
        <Button type="button" className="min-h-11" disabled={isRunning || !canRun} onClick={onRun}>{isRunning ? runningLabel ?? t("simulation.running") : t("simulation.run")}</Button>
      </EditorActions>}

      {(!embedded || (error && !workspace)) && (
      <div className="border-t border-border p-3">
        {!embedded && (
          <Button type="button" className="w-full" disabled={isRunning || !canRun} onClick={onRun}>
            {isRunning ? runningLabel ?? t("simulation.running") : t("simulation.run")}
          </Button>
        )}
        {!embedded && runs && runs.length > 0 && onSelectRun && (
          <Select
            value={activeRunId ? String(activeRunId) : undefined}
            onValueChange={(value) => {
              const run = runs.find((r) => r.id === Number(value));
              if (run) onSelectRun(run);
            }}
          >
            <SelectTrigger className="mt-2 w-full">
              <SelectValue placeholder={t("simulation.output.title")} />
            </SelectTrigger>
            <SelectContent>
              {runs.map((run) => (
                <SelectItem key={run.id} value={String(run.id)}>
                  <span className="flex items-center gap-2">
                    <StatusIndicator
                      tone={RUN_TONE[run.status]}
                      label={run.scenario_name}
                    />
                    <span className="text-micro text-muted-foreground">
                      {formatDate(run.created_at)}
                    </span>
                  </span>
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        {error && (
          <p
            role="alert"
            className={cn(
              "rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs font-medium leading-relaxed text-destructive",
              !embedded && "mt-2",
            )}
          >
            {error}
          </p>
        )}
      </div>
      )}
    </Root>
  );
}

function ActivityAdvanced({ initiallyOpen, configured, children }: { initiallyOpen: boolean; configured: boolean; children: React.ReactNode }) {
  const { t } = useTranslation("process");
  const [open, setOpen] = React.useState(initiallyOpen);
  return <details className="sim-task-advanced mt-3 rounded-md border border-border bg-card px-3 py-2" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer text-xs font-medium text-foreground">{t("simulation.scenario.activityDetails")}{configured ? ` · ${t("simulation.scenario.configured")}` : ""}</summary>
    <div className="mt-3 grid gap-3">{children}</div>
  </details>;
}

/** Le attività senza un ruolo valido passano a ``resourceId``, che sparisce dai loro altri ruoli. */
function assignUnassignedTasks(draft: ScenarioDraft, resourceId: string): ScenarioDraft["tasks"] {
  const ids = new Set(draft.resources.map((r) => r.id));
  return Object.fromEntries(Object.entries(draft.tasks).map(([id, task]) => [id, ids.has(task.resourceId)
    ? task
    : withValidOtherAssignments({ ...task, resourceId, assignmentSource: "manual" as const }, ids)]));
}

function NumberField({
  label,
  value,
  min,
  max,
  onChange,
}: {
  label: string;
  value: number;
  min?: number;
  max?: number;
  onChange: (value: number) => void;
}) {
  return (
    <FieldLabel label={label}>
      <Input
        className="h-8"
        type="number"
        min={min}
        max={max}
        value={value}
        onChange={(e) => onChange(e.target.value === "" ? 0 : Number(e.target.value))}
      />
    </FieldLabel>
  );
}

/**
 * Renders a label with its associated input-confidence provenance chip.
 *
 * @param label - The text displayed alongside the provenance chip
 * @param field - The global input-confidence data represented by the chip
 */
function ChipRow({
  label,
  field,
}: {
  label: string;
  field: InputConfidence["globals"]["cases"];
}) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="text-xs font-medium text-muted-foreground">
        {label}
      </span>
      <ProvenanceChip field={field} hideNote />
    </span>
  );
}

/**
 * Wraps a form control with a styled label.
 *
 * @param label - The text displayed above the control
 * @param children - The form control or content associated with the label
 */
function FieldLabel({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="grid gap-1">
      <span className="text-xs font-medium text-muted-foreground">
        {label}
      </span>
      {children}
    </label>
  );
}

function formatDate(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("it-IT", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Gli arrivi cambiati, con l'attributo della fascia (SIM-33) allineato alle fasce. */
function withArrivalBands(draft: ScenarioDraft, change: Partial<NonNullable<ScenarioDraft["arrival"]>>): ScenarioDraft {
  const arrival = { ...(draft.arrival ?? { distribution: arrivalDuration(draft).distribution }), ...change };
  if (!arrival.bands) delete arrival.bandAttribute;
  const caseAttributes = withBandAttribute(draft.caseAttributes ?? [], arrival.bands, arrival.bandAttribute === true);
  return { ...draft, arrival, caseAttributes };
}
