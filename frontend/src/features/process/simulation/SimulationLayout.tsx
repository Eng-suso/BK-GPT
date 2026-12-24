import React from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, FolderTree } from "lucide-react";

import { WorkspaceContextBar } from "@/components/layout";
import { Link } from "react-router-dom";
import { Popover, PopoverTrigger, PopoverContent } from "@/ui/popover";
import { ErrorState } from "@/components/feedback";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/ui/select";
import { ROUTES } from "@/app/routes";
import { useProjectQuery } from "@/features/projects/api";

import "./dashboard/dashboard.css";
import { useBpmnModelQuery } from "../api";
import { SimulationStudio } from "./SimulationStudio";
import { SimulationActions } from "./SimulationActions";
import { ReplaySession } from "./replay/ReplaySession";
import { listProsimosSimulationRuns } from "./simulationApi";
import { fetchScenarioWorkspace, runDrawing } from "./scenarioWorkspace";
import { formatRunOption, SimulationSectionContext, type SimulationPanel, type AnalysisView } from "./useSimulationSection";
import { panelInPerspective, parsePerspective, PERSPECTIVE_PARAM, type Perspective } from "./perspective";
import { PerspectiveSwitch } from "./PerspectiveSwitch";

const PANELS = ["scenario", "scenarios", "overview", "compare", "heatmap", "insights", "eventLog", "widget", "activity"] as const;

/**
 * Renders the simulation workspace layout with process navigation, run selection, and nested route content.
 *
 * @returns The simulation workspace layout.
 */
export function SimulationLayout(): React.JSX.Element {
  const { projectId = "", processId = "" } = useParams();
  const { t, i18n } = useTranslation("process");
  const lang = i18n.language?.startsWith("it") ? "it" : "en";
  const navigate = useNavigate();
  const location = useLocation();

  const projectQ = useProjectQuery(projectId);
  const project = projectQ.data;
  const process = project?.processItems.find((p) => p.id === processId);

  const modelQ = useBpmnModelQuery(process?.bpmnModelId ?? "", {
    enabled: Boolean(process?.bpmnModelId),
  });

  const runsQ = useQuery({
    queryKey: ["workspace", "simulation-runs", process?.bpmnModelId],
    queryFn: () => listProsimosSimulationRuns(process!.bpmnModelId),
    enabled: Boolean(process?.bpmnModelId),
    refetchInterval: (query) => query.state.data?.some((run) => run.status === "pending") ? 2000 : false,
  });
  const runs = React.useMemo(() => runsQ.data ?? [], [runsQ.data]);

  const scenariosQ = useQuery({
    queryKey: ["workspace", "simulation-scenarios", process?.bpmnModelId],
    queryFn: () => fetchScenarioWorkspace(process!.bpmnModelId),
    enabled: Boolean(process?.bpmnModelId && modelQ.data?.xml),
    staleTime: 30_000,
  });

  const parts = location.pathname.split("/").filter(Boolean);
  const index = parts.indexOf("simulation");
  const section = parts[index + 1] ?? "workspace";
  const params = new URLSearchParams(location.search);
  const requestedId = Number(parts[index + 2] ?? params.get("run"));
  const activeRunId = Number.isFinite(requestedId) && requestedId > 0
    ? requestedId : runs.find((run) => run.status === "completed")?.id ?? runs[0]?.id ?? null;
  const requestedPanel = params.get("panel") ?? (params.get("view") === "compare" ? "compare" : section === "workspace" || section === "replay" || section === "dashboard" ? null : section);
  // SIM-21: la prospettiva sceglie cosa mostrare, non cosa c'e' nell'URL.
  const perspective = parsePerspective(params.get(PERSPECTIVE_PARAM));
  const panel = panelInPerspective(PANELS.includes(requestedPanel as SimulationPanel) ? requestedPanel as SimulationPanel : null, perspective);
  const requestedView = params.get("view");
  const analysisView: AnalysisView = ["replay", "final", "compare", "heatmap"].includes(requestedView ?? "") ? requestedView as AnalysisView
    : panel === "compare" ? "compare" : panel === "heatmap" ? "heatmap" : panel === "overview" || panel === "insights" ? "final" : "replay";
  const analysisViewRef = React.useRef(analysisView);
  React.useEffect(() => { analysisViewRef.current = analysisView; }, [analysisView]);
  const panelRef = React.useRef(panel);
  React.useEffect(() => { panelRef.current = panel; }, [panel]);
  const selectionScope = `${projectId}:${processId}:${activeRunId}`;
  const [selection, setSelection] = React.useState<{ scope: string; id: string | null }>({ scope: "", id: null });
  const selectedElementId = selection.scope === selectionScope ? selection.id : null;
  const selectElement = React.useCallback((id: string | null) => setSelection({ scope: selectionScope, id }), [selectionScope]);
  const navigateWorkspace = React.useCallback((nextPanel: SimulationPanel | null, id: number | null = activeRunId) => {
    const query = new URLSearchParams(location.search);
    query.delete("run");
    // Il log con cui si è arrivati dalle Fonti: riaprendo il pannello si riparte dall'elenco.
    query.delete("log");
    query.set("view", nextPanel === "compare" ? "compare" : analysisViewRef.current);
    if (nextPanel) query.set("panel", nextPanel); else query.set("panel", "none");
    const search = query.toString();
    navigate(ROUTES.projects.simulation(projectId, processId, `workspace${id != null ? `/${id}` : ""}`) + (search ? `?${search}` : ""));
  }, [activeRunId, location.search, navigate, processId, projectId]);
  const openPanel = React.useCallback((next: SimulationPanel | null) => { panelRef.current = next; navigateWorkspace(next); }, [navigateWorkspace]);
  const selectRun = React.useCallback((id: number) => { setSelection({ scope: "", id: null }); navigateWorkspace(panelRef.current === "widget" || panelRef.current === "activity" ? null : panelRef.current, id); }, [navigateWorkspace]);
  const [inspectedWidgetId, setInspectedWidgetId] = React.useState<string | null>(null);
  const inspectWidget = (id: string | null) => { setInspectedWidgetId(id); openPanel(id ? "widget" : null); };
  const setAnalysisView = (view: AnalysisView) => {
    analysisViewRef.current = view;
    // Il pannello viene dal ref, non dall'URL dell'ultimo render: React Router
    // rende la navigazione come transizione, e un clic subito dopo "Risultati"
    // leggeva ancora l'URL di prima e chiudeva il pannello appena aperto.
    const query = new URLSearchParams(location.search); query.set("view", view);
    const current = panelRef.current;
    if (current === "compare" && view !== "compare") { query.delete("panel"); panelRef.current = null; }
    else if (current) query.set("panel", current);
    // Stesso motivo al contrario: un pannello appena chiuso non torna dall'URL di prima.
    else if (query.has("panel")) query.set("panel", "none");
    navigate(ROUTES.projects.simulation(projectId, processId, `workspace${activeRunId != null ? `/${activeRunId}` : ""}`) + `?${query}`);
  };
  const switchRun = (value: string) => selectRun(Number(value));
  // Cambiare prospettiva non tocca scenario, run ne' selezione: solo il parametro.
  const setPerspective = (next: Perspective, nextPanel?: SimulationPanel | null) => {
    const query = new URLSearchParams(location.search);
    if (next === "operations") query.set(PERSPECTIVE_PARAM, next); else query.delete(PERSPECTIVE_PARAM);
    if (nextPanel !== undefined) { query.set("panel", nextPanel ?? "none"); panelRef.current = nextPanel; }
    navigate({ pathname: location.pathname, search: `?${query}` });
  };

  if (projectQ.isLoading) {
    return (
      <div className="flex flex-col gap-4 px-7 py-6">
        <Skeleton className="h-4 w-56" />
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-9 w-96" />
        <Skeleton className="h-[60vh] w-full" />
      </div>
    );
  }

  if (projectQ.isError || !project || !process) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <ErrorState
          description={
            projectQ.isError ? t("state.loadError") : t("state.processNotFound")
          }
          onRetry={projectQ.isError ? () => void projectQ.refetch() : undefined}
          action={
            <Button
              variant="ghost"
              size="sm"
              onClick={() => navigate(ROUTES.projects.detail(projectId))}
            >
              {t("actions.backToProject")}
            </Button>
          }
        />
      </div>
    );
  }

  // M7: una proposta To-Be ha il suo disegno. Si vede quello dello scenario che si modifica, o del run che si guarda.
  const shownRun = analysisView === "compare" ? params.get(params.get("compareMode") === "a" ? "a" : "b") ?? activeRunId : activeRunId;
  const edited = panel === "scenario" ? scenariosQ.data?.alternatives.find((scenario) => String(scenario.id) === params.get("scenario")) : undefined;
  const toBeXml = panel === "scenario" ? edited?.drawing?.bpmn_xml : runDrawing(scenariosQ.data, runs.find((run) => String(run.id) === String(shownRun)));

  const contextValue = {
    projectId,
    processId,
    project,
    process,
    bpmnXml: toBeXml ?? modelQ.data?.xml ?? null,
    runs,
    runsLoading: runsQ.isLoading,
    refetchRuns: () => void runsQ.refetch(),
    activeRunId, selectRun, selectedElementId, selectElement, analysisView, setAnalysisView, panel, openPanel, inspectedWidgetId, inspectWidget,
    perspective, setPerspective,
  };

  return (
    <SimulationSectionContext.Provider value={contextValue}>
      <div className="sim-studio-shell flex h-full min-h-0 flex-col">
        <WorkspaceContextBar className="sim-studio-page-header" title={process.name}
          navigation={<Popover><PopoverTrigger asChild><Button size="icon" variant="ghost" aria-label={t("simulation.workspaceHierarchy.path")}><FolderTree aria-hidden className="size-4" /></Button></PopoverTrigger><PopoverContent align="start"><nav aria-label="Breadcrumb"><ol className="space-y-2 text-sm"><li><Link to={ROUTES.projects.list}>{t("breadcrumb.projects")}</Link></li><li><Link to={ROUTES.projects.detail(project.id)}>{project.name}</Link></li><li><Link to={ROUTES.projects.process(project.id, process.id)}>{process.name}</Link></li><li aria-current="page" className="text-muted-foreground">{t("simulation.section.title")}</li></ol></nav></PopoverContent></Popover>}
          actions={
              <div className="sim-studio-run-actions flex max-w-full flex-wrap items-center gap-2">
                <PerspectiveSwitch value={perspective} onChange={(next) => setPerspective(next)} />
                {runs.length > 0 && (
                  <Select
                    value={activeRunId != null ? String(activeRunId) : undefined}
                    onValueChange={switchRun}
                  >
                    <SelectTrigger size="sm" className="w-auto min-w-[280px] max-w-[min(100%,440px)]" aria-label={t("simulation.section.runSwitcher")}>
                      <SelectValue
                        placeholder={t("simulation.section.runSwitcher")}
                      />
                    </SelectTrigger>
                    <SelectContent>
                      {runs.map((run) => (
                        <SelectItem key={run.id} value={String(run.id)}>
                          {formatRunOption(run, lang)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
                <SimulationActions />
                <Button
                  variant="ghost"
                  size="sm"
                  className="sim-studio-return"
                  aria-label={t("simulation.section.back")}
                  onClick={() =>
                    navigate(ROUTES.projects.process(project.id, process.id))
                  }
                >
                  <ArrowLeft aria-hidden className="size-4" />
                  <span>{t("simulation.section.back")}</span>
                </Button>
              </div>
          }
        />

        <div className="min-h-0 flex-1 p-[var(--layout-workspace-padding)]">
          <ReplaySession
            runId={runs.find((run) => run.id === activeRunId)?.status === "completed" ? activeRunId : null}
            enabled={true}
          >
            <SimulationStudio />
          </ReplaySession>
        </div>
      </div>
    </SimulationSectionContext.Provider>
  );
}
