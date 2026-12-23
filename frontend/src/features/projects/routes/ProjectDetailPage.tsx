import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  Archive,
  ArrowRight,
  FileText,
  MessageSquare,
  MoreHorizontal,
  Package,
  Pencil,
  Plus,
  Target,
  Trash2,
} from "lucide-react";
import type { TFunction } from "i18next";

import { PageHeader } from "@/components/layout";
import { ProgressBar, NavRow, Meter } from "@/components/data";
import { EmptyState, ErrorState } from "@/components/feedback";
import { HttpError } from "@/lib/http";
import { StatusIndicator } from "@/components/status";
import {
  DetailPanel,
  DetailPanelKeyValue,
  DetailPanelSection,
} from "@/components/panel";
import { Button } from "@/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/ui/dropdown-menu";
import { Skeleton } from "@/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/ui/tabs";
import { ROUTES } from "@/app/routes";
import { cn } from "@/lib/utils";
import { useHorizontalOverflow } from "@/lib/hooks/useHorizontalOverflow";
import { formatDateRange } from "@/lib/date";
import { ChatExperience } from "@/features/chat/ChatExperience";
import {
  RecordLifecycleDialog,
  type LifecycleAction,
  type LifecycleTarget,
} from "@/features/archive/RecordLifecycleDialog";
import { SelectionActions } from "@/features/archive/SelectionActions";
import { Checkbox } from "@/ui/checkbox";
import type { ProjectDecision, ProjectSource } from "@/contracts/workspace";
import {
  useProjectQuery,
  useProjectSourcesQuery,
  useProjectDecisionsQuery,
} from "../api";
import { MilestoneTracker } from "../components/MilestoneTracker";
import { SourcesPanel } from "../components/SourcesPanel";
import { ProcessFormDialog } from "../components/ProcessFormDialog";
import { ProjectFormDialog } from "../components/ProjectFormDialog";
import { ProjectProcessArchitecture, ProjectProcessOverview } from "../components/ProjectProcessArchitecture";
import {
  PROJECT_TABS,
  PROJECT_TAB_IDS,
  projectStatusTone,
  type Project,
  type ProjectProcess,
} from "../types";

/**
 * Displays the project detail workspace with project information, tabbed content, actions, and summary details.
 */
export function ProjectDetailPage(): React.JSX.Element {
  const { projectId = "" } = useParams();
  const { t, i18n } = useTranslation("projects");
  // Il vocabolario del ciclo di vita vive in `common`: e' lo stesso per cliente,
  // progetto e processo, e va detto con le stesse parole ovunque si agisca.
  const { t: tCommon } = useTranslation("common");
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [formOpen, setFormOpen] = useState(false);
  // Nuova `key` a ogni apertura: il form riparte dal progetto appena caricato.
  const [formSession, setFormSession] = useState(0);
  const openForm = useCallback(() => {
    setFormSession((session) => session + 1);
    setFormOpen(true);
  }, []);
  // Il form processo: `null` crea, un processo modifica quel record.
  const [processOpen, setProcessOpen] = useState(false);
  const [editingProcess, setEditingProcess] = useState<ProjectProcess | null>(null);
  const [processSession, setProcessSession] = useState(0);
  const openProcessForm = useCallback((process: ProjectProcess | null) => {
    setEditingProcess(process);
    setProcessSession((session) => session + 1);
    setProcessOpen(true);
  }, []);
  // Chiudere ed eliminare un processo erano gia' capacita' del backend e
  // dell'Archivio, ma senza una porta qui l'unico modo di archiviarne uno era
  // archiviare il progetto che lo contiene.
  const [lifecycle, setLifecycle] = useState<{
    targets: LifecycleTarget[];
    action: LifecycleAction;
  } | null>(null);
  const openProcessLifecycle = useCallback(
    (picked: ProjectProcess[], action: LifecycleAction) =>
      setLifecycle({
        targets: picked.map((process) => ({
          kind: "process",
          id: process.id,
          name: process.name,
        })),
        action,
      }),
    [],
  );

  const projectQ = useProjectQuery(projectId);
  const sourcesQ = useProjectSourcesQuery(projectId);
  const decisionsQ = useProjectDecisionsQuery(projectId);

  const tabParam = searchParams.get("tab") ?? "";
  const tab = PROJECT_TAB_IDS.includes(tabParam) ? tabParam : "overview";
  const setTab = useCallback(
    (next: string) => {
      setSearchParams(
        (prev) => {
          const params = new URLSearchParams(prev);
          if (next === "overview") params.delete("tab");
          else params.set("tab", next);
          return params;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const goList = useCallback(
    () => navigate(ROUTES.projects.list),
    [navigate],
  );

  const openProcess = useCallback(
    (p: ProjectProcess) =>
      navigate(ROUTES.projects.process(projectId, p.id)),
    [navigate, projectId],
  );

  if (projectQ.isLoading) {
    return (
      <div className="flex flex-col gap-4 px-7 py-6">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-7 w-80" />
        <Skeleton className="h-9 w-full max-w-lg" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (projectQ.isError || !projectQ.data) {
    // Un incarico che non c'e' non e' un caricamento andato storto: riprovare
    // non lo fara' comparire mai, e offrire "Riprova" manda qualcuno a
    // premerlo. Un indirizzo vecchio o un incarico eliminato lo dicono.
    const missing =
      projectQ.error instanceof HttpError && projectQ.error.status === 404;

    return (
      <div className="flex flex-1 items-center justify-center">
        <ErrorState
          title={missing ? t("detail.missing.title") : undefined}
          description={missing ? t("detail.missing.body") : t("state.loadError")}
          onRetry={missing ? undefined : () => void projectQ.refetch()}
          action={
            <Button variant="ghost" size="sm" onClick={goList}>
              {t("detail.backToList")}
            </Button>
          }
        />
      </div>
    );
  }

  const project = projectQ.data;
  const [onlyProcess] = project.processItems;
  const decisions = decisionsQ.isError ? (
    <ErrorState onRetry={() => void decisionsQ.refetch()} />
  ) : decisionsQ.isLoading ? (
    <Skeleton className="h-16 w-full" />
  ) : (
    <DecisionList
      items={decisionsQ.data ?? []}
      processes={project.processItems}
      onProcess={openProcess}
      onChat={() => setTab("chat")}
      preview={tab === "overview"}
    />
  );

  return (
    <div className={cn("grid h-full min-h-0 grid-cols-1", tab !== "chat" && "panel:grid-cols-[minmax(0,1fr)_var(--workspace-detail-panel)]")}>
      <div className={cn("flex min-h-0 min-w-0 flex-col bg-card", tab === "chat" ? "gap-2 overflow-hidden px-4 py-3" : "gap-4 overflow-auto px-4 py-4 sm:px-7 sm:py-6")}>
        <PageHeader
          compact={tab === "chat"}
          breadcrumbs={[
            { label: t("breadcrumb.projects"), to: ROUTES.projects.list },
            { label: project.name },
          ]}
          title={project.name}
          meta={
            <>
              <span>{project.client}</span>
              <span aria-hidden>·</span>
              <StatusIndicator
                tone={projectStatusTone(project.status)}
                label={project.status}
              />
              <span aria-hidden>·</span>
              <span>
                {t("detail.phaseLabel")} {project.phase}
              </span>
            </>
          }
          actions={
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={openForm}
                aria-label={t("detail.actions.edit")}
              >
                <Pencil aria-hidden /><span className="hidden sm:inline">{t("detail.actions.edit")}</span>
              </Button>
              {tab !== "chat" && <Button
                variant="outline"
                size="sm"
                onClick={() => setTab("chat")}
                aria-label={t("detail.actions.openChat")}
              >
                <MessageSquare aria-hidden /><span className="hidden sm:inline">{t("detail.actions.openChat")}</span>
              </Button>}
              {project.processItems.length > 1 ? (
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button size="sm"><ArrowRight /> {t("detail.actions.choose")}</Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" className="max-w-[85vw]">
                    {project.processItems.map((process) => (
                      <DropdownMenuItem key={process.id} onSelect={() => openProcess(process)}>
                        {process.name}
                      </DropdownMenuItem>
                    ))}
                  </DropdownMenuContent>
                </DropdownMenu>
              ) : onlyProcess ? (
                <Button size="sm" onClick={() => openProcess(onlyProcess)}>
                  <ArrowRight /> {t("detail.actions.openProcess")}
                </Button>
              ) : tab !== "processes" && (
                <Button size="sm" onClick={() => openProcessForm(null)}>
                  <Plus /> {t("process.actions.new")}
                </Button>
              )}
            </>
          }
        />

        <Tabs
          value={tab}
          onValueChange={setTab}
          className={cn("flex min-w-0 flex-col gap-4", tab === "chat" && "min-h-0 flex-1")}
        >
          <ProjectTabStrip tab={tab} flush={tab !== "chat"}>
            <TabsList variant="line" className="w-max shrink-0 flex-nowrap justify-start">
              {PROJECT_TABS.map((tabDef) => (
                <TabsTrigger key={tabDef.id} value={tabDef.id} className="h-8 max-sm:px-1 max-sm:text-xs">
                  {tabDef.id === "chat" ? (
                    <>
                      <span className="sm:hidden">{t("detail.tabs.shortChat")}</span>
                      <span className="hidden sm:inline">{t(tabDef.labelKey)}</span>
                    </>
                  ) : t(tabDef.labelKey)}
                </TabsTrigger>
              ))}
            </TabsList>
          </ProjectTabStrip>

          <TabsContent value="overview">
            <OverviewTab
              project={project}
              decisions={decisions}
              onDecisions={() => setTab("decisions")}
              sources={sourcesQ.data ?? []}
              onOpenProcess={openProcess}
              onOpenSources={() => setTab("sources")}
              onEdit={openForm}
            />
          </TabsContent>
          <TabsContent value="chat" className="min-h-0 flex-1">
            <ProjectChatTab project={project} />
          </TabsContent>
          <TabsContent value="processes">
            <ProcessesTab
              processes={project.processItems}
              onOpenProcess={openProcess}
              onCreate={() => openProcessForm(null)}
              onEdit={openProcessForm}
              onLifecycle={openProcessLifecycle}
              tCommon={tCommon}
            />
          </TabsContent>
          <TabsContent value="architecture">
            <ProjectProcessArchitecture key={project.id} project={project} />
          </TabsContent>
          <TabsContent value="sources">
            <SourcesPanel
              projectId={project.id}
              client={{ id: project.clientId, name: project.client }}
              sources={sourcesQ.data ?? []}
              processes={project.processItems}
              onOpenProcess={openProcess}
            />
          </TabsContent>
          <TabsContent value="decisions">
            {decisions}
          </TabsContent>
        </Tabs>
      </div>

      <DetailPanel
        className={cn(
          "hidden bg-card",
          tab !== "chat" && "panel:flex panel:overflow-y-auto",
        )}
      >
        {/* Riepilogo: solo cio' che il record dice davvero. Le milestone si
            contano, non si colorano a caso: segnarle sta nella panoramica, dove
            c'e' spazio per la riga intera e per la data. */}
        <DetailPanelSection title={t("detail.panel.summary")}>
          <DetailPanelKeyValue
            rows={[
              {
                label: t("detail.panel.lead"),
                value: project.lead || t("list.owner.unassignedLead"),
              },
              {
                label: t("detail.panel.dates"),
                value:
                  formatDateRange(
                    project.startDate,
                    project.endDate,
                    i18n.language,
                  ) || t("detail.panel.noDates"),
              },
              { label: t("list.columns.phase"), value: project.phase },
              {
                label: t("list.columns.status"),
                value: (
                  <StatusIndicator
                    tone={projectStatusTone(project.status)}
                    label={project.status}
                  />
                ),
              },
              {
                label: t("detail.actions.estimate"),
                value: <ProgressBar value={project.progress} label={t("detail.actions.estimate")} width={72} />,
              },
              {
                label: t("detail.panel.milestones"),
                value:
                  project.milestones.length === 0
                    ? "—"
                    : t("detail.milestones.reached", {
                        done: project.milestones.filter(
                          (milestone) => milestone.status === "done",
                        ).length,
                        total: project.milestones.length,
                      }),
              },
              {
                label: t("list.columns.processes"),
                value: String(
                  project.processes || project.processItems.length,
                ),
              },
              {
                label: t("detail.tabs.sources"),
                value: String(sourcesQ.data?.length ?? 0),
              },
            ]}
          />
        </DetailPanelSection>

        {tab !== "overview" && project.nextStep && (
          <DetailPanelSection title={t("detail.panel.nextStep")}>
            <p className="text-xs leading-relaxed text-foreground">{project.nextStep}</p>
          </DetailPanelSection>
        )}

        {tab !== "overview" && project.openIssues.length > 0 && (
          <DetailPanelSection title={t("detail.panel.openIssues")}>
            <BulletList
              items={project.openIssues}
              icon={AlertTriangle}
              iconClassName="text-[var(--color-status-warning)]"
            />
          </DetailPanelSection>
        )}

        {tab !== "overview" && project.deliverables.length > 0 && (
          <DetailPanelSection title={t("detail.panel.deliverables")}>
            <BulletList items={project.deliverables} icon={Package} />
          </DetailPanelSection>
        )}
      </DetailPanel>

      <ProjectFormDialog
        key={formSession}
        open={formOpen}
        onOpenChange={setFormOpen}
        project={project}
      />

      <ProcessFormDialog
        key={`process-${processSession}`}
        open={processOpen}
        onOpenChange={setProcessOpen}
        projectId={project.id}
        process={editingProcess}
      />

      <RecordLifecycleDialog
        targets={lifecycle?.targets ?? []}
        action={lifecycle?.action ?? "archive"}
        onOpenChange={(open) => {
          if (!open) setLifecycle(null);
        }}
      />
    </div>
  );
}

/**
 * Displays the project's objective, recent processes, and recent decisions.
 *
 * @param project - The project whose overview content is displayed
 * @param decisions - Decisions associated with the project
 * @param onOpenProcess - Handles selection of a process
 * @param onEdit - Opens the project objective editor
 */

function OverviewTab({
  project,
  decisions,
  onDecisions,
  sources,
  onOpenProcess,
  onOpenSources,
  onEdit,
}: {
  project: Project;
  decisions: React.ReactNode;
  onDecisions: () => void;
  sources: ProjectSource[];
  onOpenProcess: (p: ProjectProcess) => void;
  onOpenSources: () => void;
  onEdit: () => void;
}): React.JSX.Element {
  const { t } = useTranslation("projects");
  return (
    <div className="flex flex-col gap-6">
      <ProjectProcessOverview project={project} />
      <section className="ui-surface ui-surface-panel flex flex-col gap-3 p-4 [overflow-wrap:anywhere]">
        <div>
          <h2 className="eyebrow">{t("detail.panel.nextStep")}</h2>
          {project.nextStep.trim() ? (
            <p className="mt-1 text-base font-semibold">{project.nextStep}</p>
          ) : (
            <Button variant="outline" size="sm" onClick={onEdit}>{t("detail.actions.setNext")}</Button>
          )}
        </div>
        {project.openIssues.length > 0 && (
          <div>
            <h3 className="eyebrow">{t("detail.panel.openIssues")}</h3>
            <BulletList items={project.openIssues} icon={AlertTriangle} />
          </div>
        )}
      </section>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Block title={t("detail.overview.decisions")} action={
          <Button variant="ghost" size="sm" onClick={onDecisions}>
            {t("detail.decisions.all")} <ArrowRight />
          </Button>
        }>
          {decisions}
        </Block>
        <Block title={t("detail.overview.processes")}>
          {project.processItems.length === 0 ? (
            <EmptyState variant="inline" title={t("detail.processes.empty")} />
          ) : (
            project.processItems.slice(0, 5).map((p) => (
              <NavRow
                key={p.id}
                onClick={() => onOpenProcess(p)}
                className="px-0"
                title={p.name}
                meta={`${p.stage} · ${p.owner}`}
                trailing={
                  <>
                    <Meter
                      label={t("detail.actions.coverage", { name: p.name })}
                      value={p.readiness}
                      showValue={false}
                      height={4}
                      className="w-16"
                    />
                    <b className="text-xs tabular-nums text-foreground">
                      {Math.round(p.readiness / 10)}/10
                    </b>
                  </>
                }
              />
            ))
          )}
        </Block>

      </div>

      <ObjectiveBlock objective={project.objective} onEdit={onEdit} />

      <Block title={t("detail.overview.milestones")}>
        <MilestoneTracker
          projectId={project.id}
          milestones={project.milestones}
        />
      </Block>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Le fonti si vedevano solo nella loro scheda. Su cosa poggia il
            lavoro e' contesto di panoramica, non un archivio separato. */}
        <Block
          title={t("detail.overview.sources")}
          action={
            sources.length > 0 && (
              <Button
                variant="ghost"
                size="sm"
                className="-mt-1 h-7 px-2 text-xs"
                onClick={onOpenSources}
              >
                {t("detail.sources.seeAll", { count: sources.length })}
              </Button>
            )
          }
        >
          {sources.length === 0 ? (
            <EmptyState
              variant="inline"
              title={t("detail.sources.empty")}
              description={t("detail.sources.emptyDescription")}
            />
          ) : (
            sources.slice(0, 5).map((source) => (
              <div
                key={source.id}
                className="flex items-center gap-2 border-b border-border/60 py-2 text-xs last:border-b-0"
              >
                <FileText
                  aria-hidden
                  className="size-3.5 flex-none text-muted-foreground"
                />
                <span className="min-w-0 truncate text-foreground">
                  {source.name}
                </span>
                <span className="ml-auto flex-none text-micro text-muted-foreground">
                  {source.type}
                </span>
              </div>
            ))
          )}
        </Block>

        <Block title={t("detail.overview.deliverables")}>
          {project.deliverables.length === 0 ? (
            <EmptyState
              variant="inline"
              title={t("detail.deliverables.empty")}
            />
          ) : (
            <BulletList items={project.deliverables} icon={Package} />
          )}
        </Block>
      </div>
    </div>
  );
}

/**
 * Renders a short list of record entries, one line each.
 *
 * @param items - The entries to list
 * @param icon - The icon standing for this kind of entry
 * @param iconClassName - Extra classes for the icon, to tone it
 * @returns The list element
 */
function BulletList({
  items,
  icon: Icon,
  iconClassName,
}: {
  items: string[];
  icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  iconClassName?: string;
}): React.JSX.Element {
  return (
    <ul className="flex flex-col">
      {items.map((item, index) => (
        <li
          key={`${item}-${index}`}
          className="flex items-start gap-2 border-b border-border/60 py-2 text-xs leading-relaxed text-foreground last:border-b-0"
        >
          <Icon
            aria-hidden
            className={cn(
              "mt-0.5 size-3.5 flex-none text-muted-foreground",
              iconClassName,
            )}
          />
          {item}
        </li>
      ))}
    </ul>
  );
}

/**
 * Displays the project objective and provides an action to edit or add it.
 *
 * @param objective - The current project objective, if available
 * @param onEdit - Called when the edit or add action is selected
 */
function ObjectiveBlock({
  objective,
  onEdit,
}: {
  objective: string;
  onEdit: () => void;
}): React.JSX.Element {
  const { t } = useTranslation("projects");
  return (
    <section className="flex flex-col ui-surface ui-surface-panel p-4">
      <div className="flex items-start justify-between gap-3">
        <h3 className="eyebrow flex items-center gap-1.5">
          <Target className="size-3.5" />
          {t("detail.overview.objective")}
        </h3>
        <Button
          variant="ghost"
          size="sm"
          className="-mt-1 h-7 px-2 text-xs"
          onClick={onEdit}
        >
          <Pencil /> {objective ? t("detail.actions.edit") : t("detail.objective.add")}
        </Button>
      </div>
      {objective ? (
        <p className="mt-2 max-w-[70ch] text-body-sm leading-relaxed text-foreground">
          {objective}
        </p>
      ) : (
        <p className="mt-2 max-w-[70ch] text-xs leading-relaxed text-muted-foreground">
          {t("detail.objective.empty")}
        </p>
      )}
    </section>
  );
}

/**
 * Renders the embedded chat experience for a project.
 *
 * @param project - Project whose chat context is displayed
 * @returns The project chat panel
 */
function ProjectChatTab({
  project,
}: {
  project: Project;
}): React.JSX.Element {
  return (
    // Chat surface. Fills the viewport below the app chrome (top bar + page
    // header + tab bar). A quiet slate hairline bounds it — the bare `<Card>`
    // `border` utility resolved to currentColor (near-black) under Tailwind v4
    // preflight; `border-border` pins it back to the subtle token.
    <div className="flex h-full min-h-0 w-full min-w-0 flex-col overflow-hidden ui-surface ui-surface-panel">
      <ChatExperience
        chrome="panel"
        layout="embedded"
        scope={{
          type: "project",
          projectId: project.id,
          projectName: project.name,
        }}
      />
    </div>
  );
}

/**
 * I processi del progetto: aprirli, modificarne il record, chiuderli, eliminarli.
 *
 * @param processes - I processi ancora aperti del progetto
 * @param onOpenProcess - Apre il processo
 * @param onCreate - Registra un nuovo processo
 * @param onEdit - Modifica il record del processo
 * @param onLifecycle - Archivia o elimina uno o piu' processi
 * @param tCommon - Etichette dal namespace `common`, dove vive il ciclo di vita
 */
function ProcessesTab({
  processes,
  onOpenProcess,
  onCreate,
  onEdit,
  onLifecycle,
  tCommon,
}: {
  processes: ProjectProcess[];
  onOpenProcess: (p: ProjectProcess) => void;
  onCreate: () => void;
  onEdit: (p: ProjectProcess) => void;
  onLifecycle: (picked: ProjectProcess[], action: LifecycleAction) => void;
  tCommon: TFunction;
}): React.JSX.Element {
  const { t } = useTranslation("projects");
  // La spunta vale per l'elenco che il consulente ha davanti: quando un processo
  // esce (eliminato, archiviato) o rientra (ripristinato), la selezione riparte
  // vuota invece di riportare spuntato qualcosa che nessuno ha appena scelto.
  const listScope = processes.map((p) => p.id).join(",");
  const [selection, setSelection] = useState<{ scope: string; ids: ReadonlySet<string> }>(
    () => ({ scope: listScope, ids: new Set() }),
  );
  const checked = selection.scope === listScope ? selection.ids : new Set<string>();
  const setChecked = (ids: ReadonlySet<string>) => setSelection({ scope: listScope, ids });
  const picked = processes.filter((p) => checked.has(p.id));
  const toggle = (id: string, on: boolean) => {
    const next = new Set(checked);
    if (on) next.add(id);
    else next.delete(id);
    setChecked(next);
  };

  const newProcessButton = (
    <Button size="sm" variant="outline" onClick={onCreate}>
      <Plus /> {t("process.actions.new")}
    </Button>
  );

  if (processes.length === 0) {
    return (
      <EmptyState
        variant="inline"
        title={t("detail.processes.empty")}
        description={t("process.empty.description")}
        action={newProcessButton}
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <SelectionActions
        count={picked.length}
        onArchive={() => onLifecycle(picked, "archive")}
        onDelete={() => onLifecycle(picked, "delete")}
        onClear={() => setChecked(new Set())}
      />
      {/* Righe costruite a mano invece che con `NavRow`: aprire il processo e
          modificarne il record sono due intenzioni diverse, e servono due
          controlli fratelli — un bottone dentro un bottone non e' HTML valido
          e non riceverebbe il click. */}
      <ul className="flex flex-col ui-surface ui-surface-panel">
        <li className="flex items-center gap-2 border-b border-border/60 px-4 py-2">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-muted-foreground">
            <Checkbox
              checked={
                picked.length === 0
                  ? false
                  : picked.length === processes.length
                    ? true
                    : "indeterminate"
              }
              onCheckedChange={(value) =>
                setChecked(value === true ? new Set(processes.map((p) => p.id)) : new Set())
              }
            />
            {tCommon("lifecycle.bulk.selectAllProcesses")}
          </label>
        </li>
        {processes.map((p) => (
          <li
            key={p.id}
            className="flex items-center gap-2 border-b border-border/60 px-4 py-2.5 last:border-b-0"
          >
            <Checkbox
              aria-label={tCommon("lifecycle.bulk.selectRow", { name: p.name })}
              checked={checked.has(p.id)}
              onCheckedChange={(value) => toggle(p.id, value === true)}
            />
            <button
              type="button"
              onClick={() => onOpenProcess(p)}
              className="flex min-w-0 flex-1 flex-col items-start rounded-md text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <span className="truncate text-body-sm font-medium text-primary">
                {p.name}
              </span>
              <span className="truncate text-micro text-muted-foreground">
                {p.stage} · {p.status} · {p.owner}
              </span>
            </button>
            <Meter
              label={t("detail.actions.coverage", { name: p.name })}
              value={p.readiness}
              showValue={false}
              height={4}
              className="hidden w-16 flex-none sm:block"
            />
            {/* Le tre azioni sul record stanno nello stesso menu che le righe
                di cliente e progetto usano gia': stesso gesto, stesse parole,
                stesso peso. Modifica resta la prima perche' e' quella che il
                consulente cerca ogni giorno. */}
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  className="flex-none"
                  aria-label={`${tCommon("lifecycle.actions.more")}: ${p.name}`}
                >
                  <MoreHorizontal />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onSelect={() => onEdit(p)}>
                  <Pencil />
                  {tCommon("lifecycle.actions.edit")}
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => onLifecycle([p], "archive")}>
                  <Archive />
                  {tCommon("lifecycle.actions.archive")}
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  variant="destructive"
                  onSelect={() => onLifecycle([p], "delete")}
                >
                  <Trash2 />
                  {tCommon("lifecycle.actions.delete")}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <ArrowRight
              aria-hidden
              className="size-4 flex-none text-muted-foreground"
            />
          </li>
        ))}
      </ul>
      <div>{newProcessButton}</div>
    </div>
  );
}

function isOpenDecision(decision: ProjectDecision) {
  return /^(aperta|da decidere|open|pending|to decide)$/i.test(decision.status.trim());
}

function DecisionList({
  items, processes, onProcess, onChat, preview,
}: {
  items: ProjectDecision[];
  processes: ProjectProcess[];
  onProcess: (process: ProjectProcess) => void;
  onChat: () => void;
  preview: boolean;
}) {
  const { t } = useTranslation("projects");
  if (!items.length) return <EmptyState variant="inline" title={t("detail.decisions.empty")} />;
  const ordered = [...items].sort((a, b) => Number(isOpenDecision(b)) - Number(isOpenDecision(a)));
  return (
    <ul className="divide-y divide-border">
      {(preview ? ordered.slice(0, 3) : ordered).map((item) => {
        const process = processes.find((p) => p.id === item.processId);
        return (
          <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
            <div className="min-w-0 flex-[1_1_12rem] [overflow-wrap:anywhere]">
              <p className="text-sm font-medium">{item.title}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {[item.status, item.owner, process?.name].filter(Boolean).join(" · ")}
              </p>
            </div>
            {(!preview || isOpenDecision(item)) && (
              <Button size="sm" variant="outline" onClick={() => process ? onProcess(process) : onChat()}>
                {process ? t("detail.actions.discuss") : t("detail.actions.openChat")}
              </Button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Block({
  title,
  action,
  children,
}: {
  title: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}): React.JSX.Element {
  return (
    <section className="flex flex-col">
      <div className="flex items-center justify-between gap-3 border-b border-border pb-2">
        <h3 className="eyebrow">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}

/**
 * On a phone the project tabs scroll: a fade on the hidden edge says so, and
 * the open tab is brought into view instead of sitting past the edge.
 */
function ProjectTabStrip({ tab, flush, children }: { tab: string; flush: boolean; children: ReactNode }): React.JSX.Element {
  const strip = useRef<HTMLDivElement>(null);
  const overflow = useHorizontalOverflow(strip);
  // Also when the strip starts to scroll: a window narrowed after opening.
  useEffect(() => {
    const element = strip.current;
    const active = element?.querySelector<HTMLElement>('[data-state="active"]');
    if (!element || !active || element.scrollWidth <= element.clientWidth) return;
    const box = element.getBoundingClientRect(), target = active.getBoundingClientRect();
    element.scrollTo({ left: element.scrollLeft + target.left - box.left - (box.width - target.width) / 2 });
  }, [tab, overflow.scrolls]);
  return (
    <div className={cn("relative min-w-0 shrink-0", flush && "-mx-4 sm:-mx-7")}>
      <div ref={strip} className={cn("overflow-x-auto pb-1", flush && "px-4 sm:px-7")}>{children}</div>
      <span aria-hidden className={cn("pointer-events-none absolute inset-y-0 left-0 w-10 bg-gradient-to-r from-background to-transparent transition-opacity", overflow.before ? "opacity-100" : "opacity-0")} />
      <span aria-hidden className={cn("pointer-events-none absolute inset-y-0 right-0 w-10 bg-gradient-to-l from-background to-transparent transition-opacity", overflow.after ? "opacity-100" : "opacity-0")} />
    </div>
  );
}
