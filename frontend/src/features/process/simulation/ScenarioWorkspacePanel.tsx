import React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Dices, FileText, FlaskConical, Pencil, Play, Plus, ScanEye } from "lucide-react";

import { EmptyState } from "@/components/feedback";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";
import { Badge } from "@/ui/badge";
import { Surface } from "@/ui/surface";
import { ConsultingPlan } from "../consulting/ConsultingPlan";
import { cn } from "@/lib/utils";

import { formatCurrency, formatDuration } from "./simulationResults";
import { formatProbability, type ReplicationKpi } from "./replications";
import {
  MAX_ALTERNATIVES,
  WORKSPACE_KPIS,
  comparisonCount,
  scenarioDeltas,
  scenarioDisplayName,
  scenarioRuns,
  scenarioValue,
  workspaceScenarios,
  type ScenarioDelta,
  type ScenarioRuns,
  type WorkspaceScenario,
} from "./scenarioWorkspace";
import { useImpactReview } from "../review/api";
import { reviewProposalChanges } from "../review/reviewProposalChanges";
import { ProposalScenarioDialog } from "./ProposalScenarioDialog";
import { ScenarioEffects } from "./ScenarioEffects";
import { arrivalShift, byAttention, downstreamQuery, downstreamWords, ruleEffectsQuery, ruleWords, shiftNote, type RuleEffect } from "./scenarioEffects";
import { decisionRecordHtml, type DecisionRecordInput } from "./decisionRecord";
import { ScenarioOutcomes } from "./ScenarioOutcome";
import { interpret, interpretationLines } from "./interpretation";
import { ClientNarrative } from "./ClientNarrative";
import { narrativeRequest, narrativeRunsKey } from "./narrative";
import { buildTornado, studyMembers } from "./sensitivity";
import { buildInputConfidence } from "./simulationProvenance";
import { sourceConflicts } from "./sourceConflicts";
import { useScenarioChanges } from "./useScenarioChanges";
import type { ScenarioTemplate } from "./simulationTypes";
import { useScenarioLab } from "./useScenarioLab";
import { useRealProcessing } from "./useSourceConflicts";
import { useSimulationSection } from "./useSimulationSection";

const STATUS_TONE = {
  never: "text-muted-foreground",
  pending: "text-[var(--color-status-info)]",
  failed: "text-[var(--state-invalid-text)]",
  stale: "text-[var(--state-warning-text)]",
  current: "text-[var(--state-success-text)]",
} as const;

/**
 * SIM-14: il workspace degli scenari. Ogni riga e' uno scenario con il suo
 * ultimo run (o gruppo di ripetizioni); ogni alternativa dice la differenza
 * dall'AS-IS con l'intervallo al 95%, e "migliore" solo se l'intervallo esclude
 * lo zero.
 */
export function ScenarioWorkspacePanel(): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const lang = i18n.language?.startsWith("it") ? "it" : "en";
  const lab = useScenarioLab();
  const { runs, process, processId } = useSimulationSection();
  // I nomi di tutti i disegni, quello di oggi per ultimo: dove un passo c'e' gia', vince il suo nome di oggi.
  const { templateOf, workspace } = lab;
  const names = React.useMemo(() => mergedTemplate([...(workspace?.alternatives ?? []).map(templateOf), templateOf(null)]), [templateOf, workspace]);
  const changes = useScenarioChanges(lab.baselineDraft, names);
  const real = useRealProcessing();
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [starting, setStarting] = React.useState<Set<number>>(new Set());
  // SIM-24b: il testo per il cliente di ogni alternativa, per id dello scenario; finisce anche nel decision record.
  // Vale per i run da cui e' nato: rieseguito l'AS-IS o l'alternativa, i suoi numeri non sono piu' quelli.
  const [narratives, setNarratives] = React.useState<Record<number, { text: string; runs: string }>>({});

  // M7: le proposte To-Be disegnate, ancora da misurare.
  const review = useImpactReview(processId, process.bpmnModelId);
  const asIsXml = review.data?.xml ?? null;
  const proposals = (review.data?.actions ?? []).filter((action) => action.kind === "candidate" && action.proposal_xml);
  const measured = new Map((workspace?.alternatives ?? []).flatMap((scenario) => scenario.drawing ? [[scenario.drawing.proposal_id, scenario] as const] : []));
  const toMeasure = proposals.filter((action) => !measured.has(action.id) && action.base_revision === review.data?.base_revision);
  const askedId = params.get("proposal");
  const asked = toMeasure.find((action) => action.id === askedId) ?? null;
  const askProposal = (id: string | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set("proposal", id); else next.delete("proposal");
    setParams(next, { replace: true });
  };
  // Lo scenario appena nato parte da solo, appena arriva il suo disegno.
  const [born, setBorn] = React.useState<number | null>(null);

  const rows = React.useMemo(() => {
    if (!workspace) return [];
    return workspaceScenarios(workspace).map((scenario) => ({ scenario, results: scenarioRuns(workspace, scenario, runs) }));
  }, [workspace, runs]);
  const asIs = rows[0]?.results ?? null;
  const runsKey = (results: ScenarioRuns) => narrativeRunsKey(asIs, results);
  const narrativeOf = (scenarioId: number, results: ScenarioRuns) => {
    const stored = narratives[scenarioId];
    return stored && stored.runs === runsKey(results) ? stored.text : null;
  };
  const openScenario = (id: number | null) => {
    const next = new URLSearchParams(params);
    if (id == null) next.delete("scenario"); else next.set("scenario", String(id));
    next.set("panel", "scenario");
    setParams(next);
  };

  if (!workspace) {
    if (lab.workspaceError) return <p role="alert" className="sim-scenario-error">{lab.workspaceError}</p>;
    return <div className="grid gap-2" aria-label={t("simulation.scenarios.workspace.loading")}><Skeleton className="h-6 w-2/3" /><Skeleton className="h-40 w-full" /></div>;
  }
  if (!workspace.baseline) {
    return <EmptyState variant="inline" title={t("simulation.scenarios.workspace.empty")} action={<Button size="sm" onClick={() => openScenario(null)}>{t("simulation.scenarios.workspace.openScenario")}</Button>} />;
  }

  const showOnProcess = (scenarioResults: ScenarioRuns) => {
    const reference = asIs?.completed[0];
    const alternative = scenarioResults.completed[0];
    if (!reference || !alternative) return;
    const next = new URLSearchParams(params);
    next.set("a", String(reference.id));
    next.set("b", String(alternative.id));
    next.set("compareMode", "delta");
    next.set("view", "compare");
    next.set("panel", "compare");
    setParams(next);
  };
  const run = async (scenarios: WorkspaceScenario[]) => {
    setStarting((current) => new Set([...current, ...scenarios.map((s) => s.id)]));
    // Uno dopo l'altro: ogni run entra in coda con il suo gruppo intero.
    try {
      for (const scenario of scenarios) await lab.runScenario(scenario);
    } finally {
      setStarting((current) => new Set([...current].filter((id) => !scenarios.some((s) => s.id === id))));
    }
  };
  /** Il disegno di partenza non e' piu' quello di oggi: rilanciare non basterebbe mai. */
  const isOutdated = (scenario: WorkspaceScenario) =>
    Boolean(scenario.drawing && workspace.bpmn_fingerprint && scenario.drawing.base_fingerprint !== workspace.bpmn_fingerprint);
  /** Le modifiche al disegno di una proposta, in parole. */
  const drawnChanges = (scenario: WorkspaceScenario): string[] => (scenario.drawing ? reviewProposalChanges(asIsXml, scenario.drawing.bpmn_xml) ?? [] : [])
    .map((change) => `${t(`review.proposalCompare.${change.kind}`)}: ${change.before && change.after && change.before !== change.after ? `${change.before} → ${change.after}` : change.label}`);
  const isComparable = (results: ScenarioRuns, comparison: (typeof comparisons)[number] | undefined) =>
    asIs?.status === "current" && results.status === "current" && Boolean(comparison && !comparison.mismatch);
  /** M7: regole e valle per il documento; ``null`` se non si possono verificare, e il documento lo dice. */
  const effectsInWords = async (scenario: WorkspaceScenario, results: ScenarioRuns, comparison: (typeof comparisons)[number] | undefined): Promise<DecisionRecordInput["effects"]> => {
    const [today, proposed] = [asIs?.completed[0], results.completed[0]];
    if (!today || !proposed || !comparison || !isComparable(results, comparison)) return null;
    try {
      const [rules, downstream] = await Promise.all([
        queryClient.fetchQuery(ruleEffectsQuery({ bpmnModelId: lab.bpmnModelId, scenarioId: scenario.id, todayRunId: today.id, runId: proposed.id })),
        queryClient.fetchQuery(downstreamQuery(lab.bpmnModelId)),
      ]);
      const cycle = comparison.kpis.cycle;
      const shift = arrivalShift(cycle);
      const line = (rule: RuleEffect) => {
        const words = ruleWords(t, rule, lang);
        return `${words.sentence} ${words.status}. ${words.detail}`;
      };
      const after = downstream.map((process) => {
        const words = downstreamWords(t, process, shift, lang);
        return [`${process.name}${words.via ? ` (${words.via})` : ""}:`, words.shift, words.detail].filter(Boolean).join(" ");
      });
      return {
        rules: byAttention(rules).map(line),
        broken: rules.filter((rule) => rule.status === "broken").map(line),
        downstream: after.length && shift !== null ? [...after, shiftNote(t, cycle)] : after,
      };
    } catch {
      // Il documento esce comunque, ma dice che regole e valle non sono verificate.
      return null;
    }
  };
  /** SIM-27: il decision record dell'alternativa, scaricato come pagina HTML da stampare o inoltrare. */
  const downloadRecord = async (scenario: WorkspaceScenario, results: ScenarioRuns, index: number) => {
    if (!asIs || !rows[0]) return;
    const effects = await effectsInWords(scenario, results, comparisons[index - 1]);
    const draft = lab.draftOf(scenario);
    const template = lab.templateOf(scenario);
    const confidence = buildInputConfidence(draft, template, lab.provenance);
    const names = new Map([...(template?.tasks ?? []), ...(template?.gateways ?? [])].map((el) => [el.element_id, el.name || el.element_id]));
    const uncertain = [
      ...Object.entries(confidence.activities),
      ...Object.entries(confidence.gateways),
      [t("simulation.readiness.row.arrivals"), confidence.globals.arrival] as const,
      [t("simulation.readiness.row.resources"), confidence.resources] as const,
    ].filter(([, field]) => field.confidence !== "high")
      .map(([id, field]) => ({ name: names.get(id) ?? id, confidence: field.confidence, origin: field.origin }));
    const members = studyMembers(results.latest, runs);
    const html = decisionRecordHtml({
      processName: process.name,
      generatedAt: new Date(),
      seed: workspace.seed ?? null,
      asIs: { name: scenarioDisplayName(rows[0].scenario), results: asIs },
      alternative: { name: scenarioDisplayName(scenario), results, changes: [...drawnChanges(scenario), ...changes.read(scenario).map(changes.text)] },
      deltas: comparisons[index - 1] ?? { kpis: { cycle: null, waiting: null, costPerCase: null, throughput: null }, paired: null, mismatch: false },
      comparisons: comparisonsCount,
      readiness: confidence.readiness,
      uncertain,
      conflicts: sourceConflicts({ template, draft, claims: lab.claims, realProcessing: real.byElement, logName: real.logName, panelLabel: t("simulation.sourceConflicts.panel") }),
      tornado: members.length ? buildTornado(members, "cycle") : null,
      reading: comparisons[index - 1]
        ? interpretationLines(interpret(asIs, results, comparisons[index - 1]!), t, { duration: (v) => formatDuration(v, lang), currency: (v) => formatCurrency(v, lang) })
        : [],
      narrative: narrativeOf(scenario.id, results),
      effects,
    }, t, lang);
    const url = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `decision-record-${scenario.label}-${new Date().toISOString().slice(0, 10)}.html`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const wantsRun = ({ results }: (typeof rows)[number]) => results.status !== "current" && results.status !== "pending";
  const toRun = rows.filter(wantsRun).map(({ scenario }) => scenario);

  const newborn = rows.find(({ scenario }) => scenario.id === born);
  const firstRun = () => {
    if (!newborn) return;
    setBorn(null);
    // Senza un AS-IS aggiornato non ci sarebbe con che cosa confrontarlo.
    void run([rows[0]!, newborn].filter(wantsRun).map(({ scenario }) => scenario));
  };

  const number = (v: number) => v.toLocaleString(lang === "it" ? "it-IT" : "en-US", { maximumFractionDigits: 2 });
  const format: Record<ReplicationKpi, (v: number) => string> = {
    cycle: (v) => formatDuration(v, lang),
    waiting: (v) => formatDuration(v, lang),
    costPerCase: (v) => formatCurrency(v, lang),
    throughput: (v) => t("simulation.results.replicationPerHour", { value: number(v) }),
  };
  const signed = (kpi: ReplicationKpi, v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${format[kpi](Math.abs(v))}`;

  const comparisonsCount = comparisonCount(asIs, rows.slice(1).map(({ results }) => results));
  const comparisons = rows.slice(1).map(({ results }) => (asIs ? scenarioDeltas(asIs, results, runs, comparisonsCount) : null));
  const kinds = new Set(comparisons.flatMap((c) => (c ? Object.values(c.kpis).filter(Boolean).map((d) => (d as ScenarioDelta).kind === "single" ? "single" : c.paired ? "paired" : "independent") : [])));

  return (
    <section className="sim-workspace grid gap-3" data-sim-scenario-workspace aria-labelledby="sim-workspace-title">
      <div className="grid gap-1">
        <h3 id="sim-workspace-title" className="text-sm font-semibold text-foreground">{t("simulation.scenarios.workspace.title")}</h3>
        <p className="text-xs text-muted-foreground">{t("review.proposalCompare.simulationHint")}</p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary">{scenarioDisplayName(rows[0]!.scenario)}</Badge>
        <Button size="sm" variant="outline" onClick={() => openScenario(null)}><Plus aria-hidden />{t("review.proposalCompare.fromBaseline")}</Button>
      </div>
      {newborn && lab.templateOf(newborn.scenario) && <RunOnce key={newborn.scenario.id} run={firstRun} />}
      <ProposalScenarioDialog lab={lab} proposal={asked} onClose={() => askProposal(null)}
        onCreated={(created) => {
          setBorn(created.id);
          const next = new URLSearchParams(params);
          next.delete("proposal");
          next.delete("scenario");
          setParams(next, { replace: true });
        }} />
      {toMeasure.length > 0 && <section className="grid gap-2" aria-label={t("simulation.scenarios.proposal.list")}>
        <h4 className="text-xs font-semibold text-foreground">{t("simulation.scenarios.proposal.list")}</h4>
        <ul className="grid gap-2">
          {toMeasure.map((action) => <li key={action.id}><Surface variant="inset" className="flex flex-wrap items-center justify-between gap-2 p-3 text-xs">
            <span className="min-w-0 flex-1 break-words font-medium text-foreground">{action.title}</span>
            <Button size="sm" disabled={workspace.alternatives.length >= MAX_ALTERNATIVES} aria-label={t("simulation.scenarios.proposal.measureFor", { name: action.title })} onClick={() => askProposal(action.id)}><FlaskConical aria-hidden />{t("simulation.scenarios.proposal.measure")}</Button>
          </Surface></li>)}
        </ul>
        {workspace.alternatives.length >= MAX_ALTERNATIVES && <p className="text-xs text-muted-foreground">{t("simulation.scenarios.full", { count: MAX_ALTERNATIVES })}</p>}
      </section>}
      {review.isError && <p role="alert" className="sim-scenario-error">{t("simulation.scenarios.proposal.listFailed")}</p>}
      {askedId && proposals.some((action) => action.id === askedId) && !asked && !measured.has(askedId) && <p role="alert" className="sim-scenario-error">{t("simulation.scenarios.proposal.stale")}</p>}
      {rows.slice(1).map(({ scenario, results }, index) => {
        const modifications = changes.read(scenario);
        const comparison = comparisons[index];
        const baseline = asIs?.completed[0];
        const alternative = results.completed[0];
        const comparable = isComparable(results, comparison);
        const metrics = comparable && asIs ? (["cycle", "costPerCase"] as const).flatMap(kpi => {
          const prior = scenarioValue(asIs, kpi);
          const next = scenarioValue(results, kpi);
          return prior && next ? [{
            label: t(`simulation.results.replicationKpi.${kpi}`),
            before: format[kpi](prior.mean),
            after: format[kpi](next.mean),
          }] : [];
        }) : [];
        const drawn = drawnChanges(scenario);
        return <Surface key={scenario.id} variant="panel" className="grid min-w-0 gap-2 p-3" data-sim-scenario-card={scenario.label}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h4 className="min-w-0 break-words text-sm font-semibold">{scenarioDisplayName(scenario)}</h4>
            <Badge variant="outline">{t(`simulation.scenarios.workspace.status.${results.status}`)}</Badge>
          </div>
          {isOutdated(scenario) && <p className="text-xs text-[var(--state-warning-text)]">{t("simulation.scenarios.proposal.outdated")}</p>}
          {drawn.length > 0 && <details open={drawn.length <= 4} className="text-xs">
            <summary className="cursor-pointer font-medium">{t("review.proposalCompare.diagramChanges")}</summary>
            <ul className="mt-1 grid list-disc gap-1 pl-4 text-muted-foreground">
              {drawn.map((change, position) => <li key={position} className="break-words">{change}</li>)}
            </ul>
          </details>}
          {modifications.length > 0 && <details open={modifications.length <= 3} className="text-xs">
            <summary className="cursor-pointer font-medium">{t(scenario.drawing ? "simulation.scenarios.proposal.assumptions" : "review.proposalCompare.changes")}</summary>
            <ul className="mt-1 grid list-disc gap-1 pl-4 text-muted-foreground">
              {modifications.map(change => <li key={change.index} className="break-words">{changes.text(change)}</li>)}
            </ul>
          </details>}
          {metrics.length > 0 && <div className="grid grid-cols-2 gap-2">
            {metrics.map(metric => <Surface key={metric.label} variant="inset" className="min-w-0 p-2 text-xs">
              <p className="text-muted-foreground">{metric.label}</p>
              <p className="mt-1 break-words font-semibold tabular-nums">{metric.before} <span aria-hidden>→</span> {metric.after}</p>
            </Surface>)}
          </div>}
          {comparable && baseline && alternative && <ScenarioEffects bpmnModelId={lab.bpmnModelId} scenarioId={scenario.id} todayRunId={baseline.id} runId={alternative.id} cycle={comparison?.kpis.cycle ?? null} />}
          <div className="flex flex-wrap items-center gap-1.5">
            <Button size="sm" variant="outline" onClick={() => openScenario(scenario.id)}>{t("review.proposalCompare.editAlternative")}</Button>
            {baseline && alternative && <Button size="sm" variant="outline" onClick={() => showOnProcess(results)}>{t("review.proposalCompare.visualResult")}</Button>}
            {baseline && alternative && comparable && <ConsultingPlan process={process} start="actions" pilot={{ name: scenario.name, baseline: baseline.id, alternative: alternative.id, metrics }} />}
          </div>
        </Surface>;
      })}

      <div className="sim-workspace-seed ui-surface ui-surface-inset">
        <div className="min-w-0">
          <p className="text-xs font-medium text-foreground" data-sim-workspace-seed>{t("simulation.scenarios.workspace.seed", { seed: workspace.seed ?? "—" })}</p>
          <p className="text-xs text-muted-foreground">{t("simulation.scenarios.workspace.seedHint")}</p>
        </div>
        <Button size="sm" variant="outline" onClick={() => void lab.newSeed()}>
          <Dices aria-hidden className="size-4" />
          {t("simulation.scenarios.workspace.newSeed")}
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={toRun.length === 0 || starting.size > 0} onClick={() => void run(toRun)}>
          <Play aria-hidden className="size-4" />
          {t("simulation.scenarios.workspace.runAll")}
        </Button>
        {toRun.length === 0 && <span className="text-xs text-muted-foreground">{t("simulation.scenarios.workspace.runAllDone")}</span>}
      </div>
      {lab.workspaceError && <p role="alert" className="sim-scenario-error">{lab.workspaceError}</p>}

      <div className="sim-workspace-table" role="region" tabIndex={0} aria-label={t("simulation.scenarios.workspace.table")}>
        <table>
          <caption>{t("simulation.scenarios.workspace.caption")}</caption>
          <thead>
            <tr>
              <th scope="col">{t("simulation.scenarios.workspace.scenario")}</th>
              {WORKSPACE_KPIS.map((kpi) => <th key={kpi} scope="col">{t(`simulation.results.replicationKpi.${kpi}`)}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ scenario, results }, index) => {
              const name = scenarioDisplayName(scenario);
              const comparison = index === 0 ? null : comparisons[index - 1];
              const outdated = isOutdated(scenario);
              const busy = starting.has(scenario.id) || results.status === "pending";
              return (
                <tr key={scenario.id} data-sim-workspace-row={scenario.label}>
                  <th scope="row">
                    <span className="sim-workspace-name"><span className="sim-scenario-label">{scenario.label}</span>{scenario.kind === "alternative" && <><span className="sr-only"> · </span><span>{scenario.name}</span></>}</span>
                    <span className={cn("block text-xs", STATUS_TONE[results.status])}>{t(`simulation.scenarios.workspace.status.${results.status}`)}</span>
                    {results.members.length > 0 && <span className="block text-xs text-muted-foreground">{t("simulation.scenarios.workspace.reps", { count: results.completed.length })}</span>}
                    {results.bpmnChanged && <span className="block text-xs text-muted-foreground" data-sim-workspace-bpmn-changed>{t("simulation.scenarios.workspace.bpmnChanged")}</span>}
                    {/* Sempre montata: quando un run finisce e i due non sono piu' confrontabili, lo screen reader lo annuncia. */}
                    {index > 0 && (
                      <span role="status" className="block text-xs text-[var(--state-warning-text)]" data-sim-workspace-mismatch={outdated || comparison?.mismatch ? "" : undefined}>
                        {outdated ? t("simulation.scenarios.proposal.outdated") : comparison?.mismatch ? t("simulation.scenarios.workspace.deltaMismatch") : null}
                      </span>
                    )}
                    <span className="sim-workspace-actions">
                      <Button size="sm" variant="ghost" disabled={busy} aria-label={t(results.status === "never" ? "simulation.scenarios.workspace.runScenario" : "simulation.scenarios.workspace.rerunScenario", { name })} onClick={() => void run([scenario])}>
                        <Play aria-hidden className="size-3.5" />
                        {t(results.status === "never" ? "simulation.scenarios.workspace.run" : "simulation.scenarios.workspace.rerun")}
                      </Button>
                      <Button size="sm" variant="ghost" aria-label={t("simulation.scenarios.workspace.editScenario", { name })} onClick={() => openScenario(scenario.kind === "baseline" ? null : scenario.id)}>
                        <Pencil aria-hidden className="size-3.5" />
                        {t("simulation.scenarios.workspace.edit")}
                      </Button>
                      {index > 0 && asIs?.completed.length && results.completed.length ? (
                        <>
                          <Button size="sm" variant="ghost" aria-label={t("simulation.scenarios.workspace.showOnProcessFor", { name })} onClick={() => showOnProcess(results)}>
                            <ScanEye aria-hidden className="size-3.5" />
                            {t("simulation.scenarios.workspace.showOnProcess")}
                          </Button>
                          <Button size="sm" variant="ghost" aria-label={t("simulation.decisionRecord.downloadFor", { name })} onClick={() => void downloadRecord(scenario, results, index)} data-sim-decision-record>
                            <FileText aria-hidden className="size-3.5" />
                            {t("simulation.decisionRecord.download")}
                          </Button>
                        </>
                      ) : null}
                    </span>
                  </th>
                  {WORKSPACE_KPIS.map((kpi) => {
                    const value = scenarioValue(results, kpi);
                    const delta = comparison?.kpis[kpi] ?? null;
                    return (
                      <td key={kpi}>
                        <span className="block tabular-nums text-foreground">
                          {!value ? t("simulation.scenarios.workspace.notRun") : value.interval ? t("simulation.results.replicationValue", { mean: format[kpi](value.interval.mean), half: format[kpi](value.interval.half) }) : format[kpi](value.mean)}
                        </span>
                        {delta && <DeltaLine delta={delta} text={delta.kind === "interval"
                          ? t("simulation.scenarios.workspace.deltaInterval", { delta: signed(kpi, delta.value.delta), half: format[kpi](delta.value.half) })
                          : t("simulation.scenarios.workspace.deltaSingle", { delta: signed(kpi, delta.delta) })} />}
                        {delta?.kind === "interval" && <span className="block text-xs tabular-nums text-muted-foreground" data-sim-workspace-prob>{t("simulation.scenarios.workspace.probBetter", { value: formatProbability(delta.value.probBetter, lang) })}</span>}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {asIs && rows.length > 1 && (
        <div className="grid gap-1.5" data-sim-workspace-reading>
          <p className="text-xs font-medium text-foreground">{t("simulation.interpretation.title")}</p>
          <ul className="grid gap-1.5">
            {rows.slice(1).map(({ scenario, results }, i) => {
              const comparison = comparisons[i];
              if (!comparison || !results.completed.length || !asIs.completed.length) return null;
              const lines = interpretationLines(interpret(asIs, results, comparison), t, { duration: (v) => formatDuration(v, lang), currency: (v) => formatCurrency(v, lang) });
              if (!lines.length) return null;
              const request = narrativeRequest({
                language: lang,
                asIsName: scenarioDisplayName(rows[0]!.scenario),
                scenarioName: scenarioDisplayName(scenario),
                kpis: [...WORKSPACE_KPIS],
                deltas: comparison.kpis,
                label: (kpi) => t(`simulation.results.replicationKpi.${kpi}`),
                value: (kpi, delta) => delta.kind === "interval"
                  ? t("simulation.scenarios.workspace.deltaInterval", { delta: signed(kpi, delta.value.delta), half: format[kpi](delta.value.half) })
                  : t("simulation.scenarios.workspace.deltaSingle", { delta: signed(kpi, delta.delta) }),
                reading: lines,
                names: [
                  ...names.tasks.map((task) => task.name),
                  ...names.gateways.map((gateway) => gateway.name),
                  ...(lab.baselineDraft?.resources ?? []).map((resource) => resource.name),
                ],
              });
              return (
                <li key={scenario.id} className="text-xs leading-snug text-muted-foreground" data-sim-workspace-reading-row={scenario.label}>
                  <span className="font-medium text-foreground">{scenarioDisplayName(scenario)}</span>
                  {" · "}{lines.join(" ")}
                  {request && !comparison.mismatch && (
                    <ClientNarrative
                      bpmnModelId={lab.bpmnModelId}
                      name={scenarioDisplayName(scenario)}
                      request={request}
                      text={narrativeOf(scenario.id, results)}
                      onWritten={(text) => setNarratives((current) => ({ ...current, [scenario.id]: { text, runs: runsKey(results) } }))}
                    />
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      <ScenarioOutcomes
        processId={processId}
        asIs={asIs}
        alternatives={rows.slice(1).map(({ scenario, results }, i) => ({ scenario, results, comparison: comparisons[i] ?? null }))}
        onRecord={lab.recordOutcome}
        lang={lang}
      />
      {[...kinds].map((kind) => <p key={kind} className="text-xs text-muted-foreground" data-sim-workspace-method={kind}>{t(`simulation.scenarios.workspace.method.${kind}`)}</p>)}
      {comparisonsCount > 1 && (kinds.has("paired") || kinds.has("independent")) && <p className="text-xs text-muted-foreground" data-sim-workspace-method="bonferroni">{t("simulation.scenarios.workspace.method.bonferroni", { count: comparisonsCount })}</p>}
    </section>
  );
}

/** Fa partire i run una volta sola, quando il disegno dello scenario appena nato e' arrivato. */
function RunOnce({ run }: { run: () => void }) {
  const started = React.useRef(false);
  React.useEffect(() => {
    if (started.current) return;
    started.current = true;
    run();
  }, [run]);
  return null;
}

function mergedTemplate(templates: (ScenarioTemplate | null)[]): ScenarioTemplate {
  const known = templates.filter((template): template is ScenarioTemplate => template !== null);
  return { ...known[0], tasks: known.flatMap((template) => template.tasks), gateways: known.flatMap((template) => template.gateways), waits: known.flatMap((template) => template.waits ?? []), resources: known.flatMap((template) => template.resources ?? []) };
}

function DeltaLine({ delta, text }: { delta: ScenarioDelta; text: string }) {
  const { t } = useTranslation("process");
  const verdict = delta.kind === "interval" ? delta.value.verdict : delta.direction;
  return (
    <span className={cn(
      "block text-xs tabular-nums",
      delta.kind === "interval" && verdict === "better" && "text-[var(--state-success-text)]",
      delta.kind === "interval" && verdict === "worse" && "text-[var(--state-invalid-text)]",
      (delta.kind === "single" || verdict === "unclear" || verdict === "same") && "text-muted-foreground",
    )}>
      {text}
      {delta.kind === "interval" && <> · <strong className="font-medium">{t(`simulation.scenarios.workspace.verdict.${verdict}`)}</strong></>}
    </span>
  );
}
