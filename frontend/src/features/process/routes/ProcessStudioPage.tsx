import { ConsultingPlan } from "../consulting/ConsultingPlan";
import { useCallback, useState } from "react";
import {
  Link,
  Navigate,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { useTranslation } from "react-i18next";
import { FlaskConical, ArrowLeft, Users, MessagesSquare, Workflow, Focus, GitPullRequest, Send, Ellipsis, Pencil, Split } from "lucide-react";

import { WorkspaceContextBar, WorkspaceDisclosure } from "@/components/layout/CanvasWorkspace";
import { ErrorState } from "@/components/feedback";
import { StatusIndicator } from "@/components/status";
import { Badge } from "@/ui/badge";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/ui/tabs";
import { Button } from "@/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/ui/dropdown-menu";
import { Skeleton } from "@/ui/skeleton";
import { ROUTES } from "@/app/routes";
import { useProjectQuery } from "@/features/projects/api";
import { ProcessFormDialog } from "@/features/projects/components/ProcessFormDialog";
import { MacroProcessBar } from "@/features/projects/components/MacroProcessBar";
import { useMacroTrail } from "@/features/projects/macroTrail";
import { processStatusTone } from "@/features/projects/types";
import { useProcessSplitQuery } from "../split/api";
import { SplitBar } from "../split/SplitBar";
import { familyOf } from "../split/splitPlan";
import { ProcessWorkspace, type ProcessView } from "../ProcessWorkspace";

// Discussion leads (chat-driven modelling), then the model. Simulation is its
// own section now, reached from the header button; `?view=simulation` redirects.
const VIEWS: ProcessView[] = ["chat", "canvas", "review", "tobe", "split"];
const VIEW_ICON = { chat: MessagesSquare, canvas: Workflow, review: Focus, tobe: GitPullRequest, split: Split };

function parseView(raw: string | null): ProcessView {
  // Back-compat: the old standalone "properties" view is now a canvas dock.
  if (raw === "properties") return "canvas";
  // Senza `?view` si apre la discussione, non il canvas: aprire un processo
  // significa riprendere il filo con l'agente, e il modello e' il risultato di
  // quella conversazione. Chi vuole il canvas ci arriva con un click, e il link
  // con `?view=canvas` continua ad aprirlo direttamente.
  return VIEWS.includes(raw as ProcessView) ? (raw as ProcessView) : "chat";
}

/**
 * Renders the process studio with chat and canvas views.
 *
 * @returns The process studio page element.
 */
export function ProcessStudioPage(): React.JSX.Element {
  const { projectId = "", processId = "" } = useParams();
  const { t } = useTranslation("process");
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [editing, setEditing] = useState(false);

  const projectQ = useProjectQuery(projectId);
  const splitQ = useProcessSplitQuery(processId);
  const trail = useMacroTrail(projectQ.data?.clientId ?? "", searchParams.get("macro"), processId);
  const rawView = searchParams.get("view");
  const view = parseView(rawView);
  // Simulation moved to its own section — keep old `?view=simulation` links working.
  const redirectToSimulation = rawView === "simulation";
  const propertiesOpen =
    view === "canvas" &&
    (searchParams.get("panel") === "properties" || rawView === "properties");

  const setView = useCallback(
    (next: string) => {
      setSearchParams(
        (prev) => {
          const sp = new URLSearchParams(prev);
          sp.set("view", next);
          return sp;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const togglePropertiesPanel = useCallback(() => {
    setSearchParams(
      (prev) => {
        const sp = new URLSearchParams(prev);
        sp.set("view", "canvas");
        if (sp.get("panel") === "properties") sp.delete("panel");
        else sp.set("panel", "properties");
        return sp;
      },
      { replace: true },
    );
  }, [setSearchParams]);

  const backToProject = useCallback(
    () => navigate(ROUTES.projects.detail(projectId)),
    [navigate, projectId],
  );

  if (redirectToSimulation) {
    return (
      <Navigate
        to={ROUTES.projects.simulation(projectId, processId)}
        replace
      />
    );
  }

  if (projectQ.isLoading) {
    return (
      <div className="flex flex-col gap-4 px-7 py-6">
        <Skeleton className="h-4 w-56" />
        <Skeleton className="h-7 w-72" />
        <Skeleton className="h-9 w-80" />
        <Skeleton className="h-[60vh] w-full" />
      </div>
    );
  }

  const project = projectQ.data;
  const process = project?.processItems.find((p) => p.id === processId);

  if (projectQ.isError || !project || !process) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <ErrorState
          description={
            projectQ.isError
              ? t("state.loadError")
              : t("state.processNotFound")
          }
          onRetry={projectQ.isError ? () => void projectQ.refetch() : undefined}
          action={
            <Button variant="ghost" size="sm" onClick={backToProject}>
              {t("actions.backToProject")}
            </Button>
          }
        />
      </div>
    );
  }

  const backLabel = trail.macro ? t("macroPage.backTo", { ns: "projects", name: trail.macro.name }) : t("actions.backToProject");
  // Un processo di una fase sola non ha niente da suddividere.
  const views = VIEWS.filter((v) => v !== "split" || view === "split" || (splitQ.data?.phases.length ?? 0) > 1);

  return (
    <Tabs value={view} onValueChange={setView} className="h-full min-h-0 gap-0">
      <WorkspaceContextBar className="process-studio-header" title={process.name} navigation={<div className="flex shrink-0 items-center gap-2"><Button variant="ghost" size="icon-sm" onClick={() => trail.macro ? navigate(trail.back) : backToProject()} aria-label={backLabel} title={backLabel}><ArrowLeft aria-hidden className="size-4" /></Button><Badge variant="secondary" className="process-stage-badge">{process.stage}</Badge></div>} primaryActions={<TabsList variant="navigation" aria-label={t("actions.views")}>
          {views.map((v) => { const Icon = VIEW_ICON[v]; const label = v === "canvas" && process.stage === "AS-IS" ? t("review.asIs") : t(`tabs.${v}`); return <TabsTrigger key={v} value={v} aria-label={label} title={label}><Icon aria-hidden /><span className="process-view-label">{label}</span></TabsTrigger>; })}
        </TabsList>} actions={<>

        <WorkspaceDisclosure label={t("canvas.documentDetails")} contentClassName="process-document-details">
          <nav aria-label="Breadcrumb" className="mb-3 flex flex-wrap gap-2 text-xs text-muted-foreground"><Link to={ROUTES.projects.list}>{t("breadcrumb.projects")}</Link><span aria-hidden>/</span><Link to={ROUTES.projects.detail(project.id)}>{project.name}</Link></nav>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <StatusIndicator tone={processStatusTone(process.status)} label={process.status} />
            <Badge variant="secondary">{process.stage}</Badge>
            <span className="inline-flex items-center gap-1.5"><Users aria-hidden className="size-3.5" />{process.owner}</span>
            <Badge variant="outline" className="tabular-nums">{t("side.summary.readiness")} {process.readiness}%</Badge>
          </div>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => setEditing(true)}><Pencil aria-hidden />{t("actions.editDetails")}</Button>
        </WorkspaceDisclosure>
        <ConsultingPlan key={process.id} process={process} compact />
        {/* Simulazione e consegna sono sezioni a parte. Su schermi stretti
            stanno in un menu: due pulsanti in piu' spingevano fuori i comandi. */}
        <Button variant="outline" size="sm" className="process-section-link" onClick={() => navigate(ROUTES.projects.simulation(project.id, process.id))} aria-label={t("simulation.section.title")} title={t("simulation.section.title")}><FlaskConical aria-hidden className="size-4" /><span className="process-view-label">{t("simulation.section.title")}</span></Button>
        <Button variant="outline" size="sm" className="process-section-link" onClick={() => navigate(ROUTES.projects.handover(project.id, process.id))} aria-label={t("handover.open")} title={t("handover.open")}><Send aria-hidden className="size-4" /><span className="process-view-label">{t("handover.title")}</span></Button>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline" size="icon-sm" className="process-section-menu" aria-label={t("actions.moreSections")} title={t("actions.moreSections")}><Ellipsis aria-hidden className="size-4" /></Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onSelect={() => navigate(ROUTES.projects.simulation(project.id, process.id))}><FlaskConical aria-hidden className="size-4" />{t("simulation.section.title")}</DropdownMenuItem>
            <DropdownMenuItem onSelect={() => navigate(ROUTES.projects.handover(project.id, process.id))}><Send aria-hidden className="size-4" />{t("handover.open")}</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </>} />

      {editing ? <ProcessFormDialog open onOpenChange={setEditing} projectId={project.id} process={process} /> : null}
      {trail.macro ? <MacroProcessBar macro={trail.macro} processes={trail.processes} back={trail.back} processId={process.id} view={view === "split" ? "canvas" : view} /> : null}
      {/* Le schede della suddivisione cedono il posto a quelle del macroprocesso; la proposta di dividere resta. */}
      {trail.pending || (trail.macro && familyOf(project.processItems, process.id)) ? null : <SplitBar project={project} process={process} view={view} split={splitQ.data} />}
      <TabsContent value={view} className="min-h-0 flex-1">
        <ProcessWorkspace
          project={project}
          process={process}
          view={view}
          propertiesOpen={propertiesOpen}
          onTogglePropertiesPanel={togglePropertiesPanel}
          onOpenDiscussion={() => setView("chat")}
          onReviewModeChange={setView}
          onOpenSimulation={() => navigate(ROUTES.projects.simulation(project.id, process.id))}
        />
      </TabsContent>
    </Tabs>
  );
}
