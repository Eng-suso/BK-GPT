import React from "react";
import { useSearchParams } from "react-router-dom";
import { runWaitHint, runWaitTitle } from "./runQueue";
import { useReplayEngine } from "./replay/useReplay";
import { useTranslation } from "react-i18next";
import { SlidersHorizontal, ListChecks, GitCompareArrows, Layers, Lightbulb, FileSpreadsheet, Columns3, ChevronDown, Maximize2, PanelLeft } from "lucide-react";
import { CanvasWorkspaceShell, WorkspaceCommandBar, WorkspaceInspector } from "@/components/layout";
import { Button } from "@/ui/button";
import { SegmentedControl } from "@/ui/segmented-control";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/ui/dropdown-menu";
import { EmptyState } from "@/components/feedback";
import { DashboardWorkspace } from "./dashboard/DashboardWorkspace";
import { ReplayInsightRail } from "./replay/ReplayInsightRail";
import { TransportBar } from "./replay/TransportBar";
import { useReplaySession } from "./replay/useReplaySession";
import { useSimulationSection, resolveActiveRun, type SimulationPanel } from "./useSimulationSection";
import { ScenarioBuilderPage } from "./pages/ScenarioBuilderPage";
import { SimulationWorkspace } from "./SimulationWorkspace";
import { ComparePage } from "./pages/ComparePage";
import { HeatmapPage, type HeatLens } from "./pages/HeatmapPage";
import { InsightsPage } from "./pages/InsightsPage";
import { EventLogPanel } from "./eventlog/EventLogPanel";
import type { LogOverlay } from "./eventlog/logOverlay";
import { ScenarioWorkspacePanel } from "./ScenarioWorkspacePanel";
import { ProcessSurface } from "./studio/ProcessSurface";
import { ActivityDetails } from "./studio/ActivityDetails";
import { SimulationCanvas, type NodeDecoration } from "./canvas/SimulationCanvas";
import { isPanelVisible } from "./perspective";
import "./studio/studio.css";

// Un titolo per ogni pannello, scritto per intero: il compilatore segnala un
// pannello nuovo senza titolo, e senza pannello non si compone `tool.null`.
const PANEL_TITLE: Record<SimulationPanel, string> = {
  scenario: "simulation.unified.tool.scenario",
  scenarios: "simulation.unified.tool.scenarios",
  overview: "simulation.unified.tool.overview",
  compare: "simulation.unified.tool.compare",
  heatmap: "simulation.unified.tool.heatmap",
  insights: "simulation.unified.tool.insights",
  eventLog: "simulation.unified.tool.eventLog",
  widget: "simulation.studio.inspector",
  activity: "simulation.replay.nodeInspector",
};

const TOOLS = [["scenario", SlidersHorizontal], ["scenarios", Columns3], ["overview", ListChecks], ["heatmap", Layers], ["compare", GitCompareArrows], ["insights", Lightbulb], ["eventLog", FileSpreadsheet]] as const;

export function SimulationStudio(): React.JSX.Element {
  const { t } = useTranslation("process");
  const { runs, activeRunId, bpmnXml, panel, openPanel, selectedElementId, selectElement, inspectedWidgetId, analysisView, setAnalysisView, perspective = "consultant", setPerspective } = useSimulationSection();
  const tools = TOOLS.filter(([name]) => isPanelVisible(name, perspective));
  const { engine, isLoading, noArtifact, error } = useReplaySession();
  const run = resolveActiveRun(runs, activeRunId != null ? String(activeRunId) : undefined);
  const ready = engine && run?.status === "completed";
  const [heatMetric, setHeatMetric] = React.useState<HeatLens>("wait");
  const [decorations, setDecorations] = React.useState<NodeDecoration[]>([]);
  // Scarti reale contro simulato dal pannello del log: valgono solo con il pannello aperto.
  const [logOverlay, setLogOverlay] = React.useState<LogOverlay | null>(null);
  const [eventLogLayout, setEventLogLayout] = React.useState<"auto" | "split" | "full">("auto");
  const showLogOverlay = React.useCallback((next: LogOverlay | null) => {
    setLogOverlay(next);
    if (next) setEventLogLayout(current => current === "full" ? "auto" : current);
  }, [setEventLogLayout]);
  // SIM-14: con il pannello Scenario aperto su un'alternativa, cio' che cambia rispetto all'AS-IS.
  const [scenarioDecorations, setScenarioDecorations] = React.useState<NodeDecoration[] | null>(null);
  const scenarioOverlay = panel === "scenario" && scenarioDecorations ? scenarioDecorations : null;
  const [actionsHost, setActionsHost] = React.useState<HTMLDivElement | null>(null);
  const [commandsHost, setCommandsHost] = React.useState<HTMLDivElement | null>(null);
  const [host, setHost] = React.useState<HTMLDivElement | null>(null);
  const triggerRef = React.useRef<HTMLElement | null>(null);
  const analysisTrigger = React.useRef<HTMLButtonElement>(null);
  const focusAfterClose = React.useRef<"opener" | "analysis" | null>(null);
  const focusAnalysis = React.useRef(false);
  const dockRef = React.useRef<HTMLElement>(null);
  const view = analysisView ?? (panel === "compare" ? "compare" : panel === "heatmap" ? "heatmap" : panel === "overview" || panel === "insights" ? "final" : "replay");
  const aggregate = view !== "replay";
  const [query] = useSearchParams();
  const completed = runs.filter(item => item.status === "completed" && item.summary);
  const comparedRun = completed.find(item => String(item.id) === query.get("b")) ?? completed.find(item => item.id === activeRunId) ?? completed[0];
  const comparedA = completed.find(item => String(item.id) === query.get("a") && item.id !== comparedRun?.id) ?? completed.find(item => item.id !== comparedRun?.id);
  const analysisRun = view === "compare" && completed.length >= 2 ? query.get("compareMode") === "a" ? comparedA : comparedRun : run;
  const finalReplay = useReplayEngine(aggregate ? analysisRun?.id ?? null : null, aggregate, true);
  const displayedEngine = aggregate ? finalReplay.engine ?? engine : engine;
  const unavailable = aggregate && !finalReplay.engine;
  const eventLogOpen = panel === "eventLog";
  const eventLogFocused = eventLogOpen && eventLogLayout !== "split" && (eventLogLayout === "full" || !logOverlay);
  const dockOpen = Boolean(panel);
  const scope = aggregate ? `${t("simulation.scene.finalScope")} · #${analysisRun?.id ?? "—"}` : t("simulation.studio.currentTime");
  React.useEffect(() => { if (aggregate || eventLogFocused) engine?.pause(); }, [aggregate, engine, eventLogFocused]);
  React.useEffect(() => {
    if (panel && !dockRef.current?.contains(document.activeElement)) {
      if (panel === "widget" && inspectedWidgetId) triggerRef.current = document.getElementById(inspectedWidgetId.startsWith("pin:") ? `configure-pin-${inspectedWidgetId.slice(4)}` : `configure-${inspectedWidgetId}`);
      else if (panel === "activity") triggerRef.current = document.activeElement as HTMLElement;
      if (panel !== "widget") dockRef.current?.querySelector<HTMLElement>("[data-dock-title]")?.focus({ preventScroll: true });

    }
  }, [panel, inspectedWidgetId]);
  const show = (next: SimulationPanel | null, opener?: HTMLElement) => {
    if (next) triggerRef.current = opener ?? document.activeElement as HTMLElement;
    openPanel?.(next);
  };
  const close = () => {
    focusAfterClose.current = panel === "activity" || panel === "widget" ? "opener" : "analysis";
    openPanel?.(null);
  };
  React.useLayoutEffect(() => {
    if (panel || !focusAfterClose.current) return;
    const preferred = focusAfterClose.current;
    focusAfterClose.current = null;
    requestAnimationFrame(() => {
      const opener = triggerRef.current;
      const target = preferred === "opener" && opener?.isConnected && opener.getClientRects().length ? opener : analysisTrigger.current;
      target?.focus({ preventScroll: true });
    });
  }, [panel]);
  const title = panel ? t(PANEL_TITLE[panel]) : null;
  return <CanvasWorkspaceShell label={t("simulation.unified.title")} className="sim-studio" resizeLabel={eventLogOpen ? undefined : t("simulation.workspaceHierarchy.resizeCanvas")} resizeHint={t("simulation.scene.keyboardHint")} bodyClassName={`sim-studio-body ${dockOpen ? "has-dock" : ""} ${eventLogFocused ? "is-event-log-focused" : eventLogOpen ? "is-event-log-split" : ""}`} stageClassName="sim-studio-board"
    commands={<WorkspaceCommandBar className="sim-studio-tools" label={t("simulation.unified.tools")}>
      <div className="sim-studio-tool-actions items-center gap-3">
        {!eventLogFocused && <SegmentedControl label={t("simulation.workspaceHierarchy.displayMode")} value={aggregate ? "final" : "replay"} onValueChange={value => setAnalysisView?.(value as "replay" | "final")} options={[{value:"replay",label:t("simulation.scene.replay")},{value:"final",label:t("simulation.workspaceHierarchy.final")}]} />}
        <DropdownMenu><DropdownMenuTrigger asChild><Button ref={analysisTrigger} size="sm" variant="outline">{title ?? t("simulation.workspaceHierarchy.analysis")}<ChevronDown aria-hidden className="size-4" /></Button></DropdownMenuTrigger><DropdownMenuContent align="start" onCloseAutoFocus={event => { if (focusAnalysis.current) { event.preventDefault(); focusAnalysis.current = false; requestAnimationFrame(() => dockRef.current?.querySelector<HTMLElement>("[data-dock-title]")?.focus({ preventScroll: true })); } }}>
          <DropdownMenuItem onSelect={() => show(null)}><Maximize2 aria-hidden />{t("simulation.workspaceHierarchy.canvasOnly")}</DropdownMenuItem>
          <DropdownMenuSeparator />
          {tools.map(([name, Icon]) => <DropdownMenuItem key={name} onSelect={() => { focusAnalysis.current = true; show(name, analysisTrigger.current ?? undefined); }}><Icon aria-hidden />{t(PANEL_TITLE[name])}</DropdownMenuItem>)}
        </DropdownMenuContent></DropdownMenu>
      </div>
      <div className="sim-studio-dashboard-commands" ref={setCommandsHost} />
    </WorkspaceCommandBar>}
    inspector={<WorkspaceInspector key={panel === "scenario" ? "scenario-editor" : "analysis"} purpose={panel === "scenario" ? "edit" : "inspect"} minimumWidth={panel === "scenario" ? 560 : 320} resizeLabel={eventLogFocused ? undefined : t("simulation.workspaceHierarchy.resizeInspector")} minimumStageWidth={eventLogOpen ? 400 : panel === "scenario" ? 520 : 640} maximumWidth={eventLogOpen ? 820 : panel === "scenario" ? 1200 : 480} initialWidth={panel === "scenario" ? 1050 : eventLogOpen ? 640 : panel === "compare" || panel === "scenarios" ? 400 : 320} bodyClassName={panel === "scenario" ? "sim-studio-dock-body sim-studio-editor-body" : "sim-studio-dock-body"} ref={dockRef} className={`sim-studio-dock ${panel === "compare" ? "is-comparison" : eventLogOpen ? "is-event-log" : ""}`} hidden={!dockOpen} label={t("simulation.unified.details")} title={panel === "scenario" ? t("simulation.scenario.editorTitle") : title ?? ""} scope={eventLogOpen ? undefined : panel === "scenario" ? t("simulation.scenario.editorScope") : t(aggregate || panel === "overview" || panel === "insights" || panel === "compare" || panel === "scenarios" ? "simulation.unified.aggregateScope" : "simulation.unified.context")} closeLabel={t("simulation.unified.closePanel")} onClose={close}
      headerActions={eventLogOpen && (
        <Button size="sm" variant={eventLogFocused ? "outline" : "secondary"} aria-pressed={!eventLogFocused} onClick={() => setEventLogLayout(eventLogFocused ? "split" : "full")}>
          <PanelLeft aria-hidden className="size-4" />{t("simulation.eventLog.showCanvas")}
        </Button>
      )}>
      {panel === "compare" && <ComparePage compact embedded onDecorations={setDecorations} />}
      {panel === "scenario" && <ScenarioBuilderPage embedded onDecorations={setScenarioDecorations} />}
      {panel === "scenarios" && <ScenarioWorkspacePanel />}
      {panel === "overview" && <SimulationWorkspace embedded />}
      {panel === "heatmap" && <>{!aggregate && <Button size="sm" variant="outline" onClick={() => setAnalysisView?.("final")}>{t("simulation.workspaceHierarchy.applyFinalHeatmap")}</Button>}<HeatmapPage embedded onDecorations={setDecorations} onMetric={setHeatMetric} /></>}
      {panel === "insights" && <div>{ready && <details className="sim-current-insights"><summary>{t("simulation.unified.currentDetails")}</summary><ReplayInsightRail engine={engine} run={run} embedded /></details>}<InsightsPage embedded /></div>}
      {panel === "eventLog" && <EventLogPanel onDecorations={showLogOverlay} />}
      {panel === "activity" && ready && <ActivityDetails engine={displayedEngine ?? engine} run={analysisRun ?? run} unavailable={unavailable} />}
      <div ref={setHost} className="sim-studio-widget-host" />
    </WorkspaceInspector>}
    playback={!eventLogFocused && ready && <div className="sim-studio-transport">{aggregate ? <div className="sim-final-transport"><strong>{t(view === "compare" ? "simulation.scene.comparisonScope" : "simulation.scene.finalScope")}</strong><Button variant="outline" size="sm" onClick={() => setAnalysisView?.("replay")}>{t("simulation.scene.resume")}</Button></div> : <TransportBar engine={engine} />}</div>}
  >
      <section className="contents" aria-label={t("simulation.unified.canvas")}>
        {ready && displayedEngine && analysisRun ? <DashboardWorkspace engine={displayedEngine} run={analysisRun} final={aggregate} unavailable={unavailable} artifactLoading={finalReplay.isLoading} integrated commandsHost={commandsHost} inspectorHost={host} onProcessActionsHost={setActionsHost}
          process={<ProcessSurface engine={displayedEngine} aggregate={aggregate} unavailable={unavailable} summary={aggregate ? analysisRun.summary : undefined} legend={scenarioOverlay ? { label: t("simulation.scenarios.legend", { label: scenarioOverlay[0]?.badge ?? "" }), scenario: true } : panel === "eventLog" && logOverlay ? { label: t(logOverlay.legend.label), fidelity: true, levels: logOverlay.legend.levels } : view === "compare" ? { label: t("simulation.diagram.legendWait"), delta: !["a", "b"].includes(query.get("compareMode") ?? "") } : (view === "heatmap" || (aggregate && panel === "heatmap")) ? heatMetric === "trust" ? { label: t("simulation.trust.legend"), trust: true } : { label: t(`simulation.heatmap.metric.${heatMetric}`) } : undefined} inspectorHost={host} actionsHost={actionsHost} decorations={scenarioOverlay ?? (panel === "eventLog" && logOverlay ? logOverlay.items : view === "compare" || view === "heatmap" || (aggregate && panel === "heatmap") ? decorations : aggregate ? [] : undefined)} />}
          processScope={scope} />
          : <div className="sim-studio-start"><div className="sim-studio-empty-process"><SimulationCanvas bpmnXml={bpmnXml} selectedElementId={selectedElementId} onSelectElement={selectElement} decorations={scenarioOverlay ?? (eventLogOpen ? logOverlay?.items : undefined)} /></div>
            {panel !== "scenario" && !eventLogOpen && <EmptyState title={!isLoading && !noArtifact && run?.status === "pending" ? runWaitTitle(run?.queue?.state, run?.queue?.position, t) : t(isLoading ? "simulation.loading" : noArtifact ? "simulation.replay.noArtifact" : run?.status === "failed" ? "simulation.status.failed" : "simulation.replay.noRun")} description={error ?? run?.error ?? (run?.status === "pending" ? runWaitHint(run?.queue?.state, t) : undefined) ?? t("simulation.unified.startHint")}
              action={perspective === "operations" ? <Button variant="outline" onClick={() => setPerspective?.("consultant", "scenario")}>{t("simulation.perspective.configureAsConsultant")}</Button> : <Button onClick={() => show("scenario")}>{t("simulation.unified.tool.scenario")}</Button>} />
            }
          </div>}
      </section>
  </CanvasWorkspaceShell>;
}
