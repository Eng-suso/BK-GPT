import { useCallback, useMemo, useState } from "react";
import { ArrowRight, GitBranch, Layers, Workflow } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ROUTES } from "@/app/routes";
import type { Project, ProjectProcess } from "@/contracts/workspace";
import { EmptyState, ErrorState } from "@/components/feedback";
import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Surface } from "@/ui/surface";
import { SegmentedControl } from "@/ui/segmented-control";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/ui/tabs";
import { useClientProcessesQuery } from "../api";
import { matchProcessBoundaries, processHandoffs, useProcessBoundaries } from "../processHandoffs";
import { CompanyProcessLandscape } from "./CompanyProcessLandscape";
import { ProcessBoard } from "./ProcessBoard";
import "./ProjectProcessArchitecture.css";

type Scope = "project" | "company";
const NONE: ProjectProcess[] = [];

/** I processi del progetto o di tutta l'azienda, con i passaggi letti dai flussi. */
function useScopedProcesses(project: Project, scope: Scope) {
  const company = scope === "company";
  const query = useClientProcessesQuery(project.clientId, company);
  const processes = company ? (query.data ?? NONE) : project.processItems;
  const { boundaries, busy, failed } = useProcessBoundaries(processes);
  const handoffs = useMemo(() => processHandoffs(boundaries), [boundaries]);
  return {
    processes,
    boundaries,
    handoffs,
    failed,
    busy: busy || (company && query.isPending),
    missing: company && query.isError,
    retry: () => void query.refetch(),
  };
}

function ScopeSwitch({ value, onChange }: { value: Scope; onChange: (scope: Scope) => void }) {
  const { t } = useTranslation("projects");
  return (
    <SegmentedControl label={t("architecture.graphScope")} value={value} onValueChange={(next) => onChange(next as Scope)} options={[
      { value: "project", label: t("architecture.onlyProject") },
      { value: "company", label: t("architecture.wholeCompany") },
    ]} />
  );
}

function flowNote(state: { busy: boolean; failed: boolean; handoffs: unknown[] }) {
  if (state.busy) return "architecture.loading";
  if (state.failed) return "architecture.partial";
  return state.handoffs.length ? "architecture.suggestedLegend" : "architecture.emptyLinks";
}

export function ProjectProcessOverview({ project }: { project: Project }) {
  const { t } = useTranslation("projects");
  const [view, setView] = useState<"area" | "macro" | "dependencies">("area");
  return (
    <Surface asChild variant="panel"><section aria-labelledby="process-architecture-overview" className="architecture-overview overflow-hidden">
      <header className="architecture-header flex flex-wrap items-center justify-between gap-2 p-4">
        <div className="flex min-w-0 items-center gap-3">
          <span className="architecture-node-icon"><Layers aria-hidden /></span>
          <div className="min-w-0">
            <h2 id="process-architecture-overview" className="text-xl font-semibold tracking-tight">{t("architecture.landscape")}</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">{t("architecture.landscapeDescription")}</p>
          </div>
        </div>
      </header>
      <Tabs value={view} onValueChange={value => setView(value as typeof view)} className="gap-0">
        <TabsList variant="line" aria-label={t("architecture.landscape")} className="mx-4">
          <TabsTrigger value="area">{t("architecture.areas")}</TabsTrigger>
          <TabsTrigger value="macro">{t("architecture.macros")}</TabsTrigger>
          <TabsTrigger value="dependencies">{t("architecture.projectDependencies")}</TabsTrigger>
        </TabsList>
        {view !== "dependencies" && <TabsContent value={view}><CompanyProcessLandscape clientId={project.clientId} view={view} /></TabsContent>}
        <TabsContent value="dependencies"><ProjectDependencies project={project} /></TabsContent>
      </Tabs>
    </section></Surface>
  );
}

function ProjectDependencies({ project }: { project: Project }) {
  const { t } = useTranslation("projects");
  const [scope, setScope] = useState<Scope>("project");
  const state = useScopedProcesses(project, scope);
  const chainOf = useCallback(
    (process: ProjectProcess) =>
      `${ROUTES.projects.detail(process.projectId)}?${new URLSearchParams({ tab: "architecture", process: process.id, scope })}`,
    [scope],
  );
  if (state.missing) return <div className="p-4"><ErrorState description={t("architecture.landscapeError")} onRetry={state.retry} /></div>;
  if (!state.processes.length && !state.busy) return <div className="p-4"><EmptyState variant="inline" title={t("architecture.empty")} /></div>;
  return (
    <ProcessBoard
      clientId={project.clientId}
      view="dependencies"
      label={t("architecture.overview")}
      processes={state.processes}
      grouping={null}
      handoffs={state.handoffs}
      hrefOf={chainOf}
      toolbar={<ScopeSwitch value={scope} onChange={setScope} />}
      footer={
        <span className="flex flex-wrap items-center gap-2">
          <span role={state.busy ? "status" : undefined}>{t(flowNote(state))}</span>
          <Button size="sm" variant="outline" asChild><Link to={ROUTES.projects.detail(project.id) + "?tab=architecture"}>{t("architecture.tab")}<ArrowRight aria-hidden /></Link></Button>
        </span>
      }
    />
  );
}

export function ProjectProcessArchitecture({ project }: { project: Project }) {
  const { t } = useTranslation("projects");
  const [params] = useSearchParams();
  const [picked, setPicked] = useState<string | null>(() => params.get("process"));
  const [view, setView] = useState<"map" | "chain">(() => (params.get("process") ? "chain" : "map"));
  const [scope, setScope] = useState<Scope>(() => (params.get("scope") === "company" ? "company" : "project"));
  const state = useScopedProcesses(project, scope);
  const flowOf = useCallback((process: ProjectProcess) => ROUTES.projects.process(process.projectId, process.id) + "?view=canvas", []);
  const processes = state.processes.length ? state.processes : project.processItems;
  const process = processes.find((item) => item.id === picked) ?? processes[0];
  const chain = useMemo(() => {
    const handoffs = state.handoffs.filter((link) => link.from === process?.id || link.to === process?.id);
    const around = new Set([process?.id, ...handoffs.flatMap((link) => [link.from, link.to])]);
    return { handoffs, processes: processes.filter((item) => around.has(item.id)) };
  }, [state.handoffs, processes, process?.id]);
  if (!process) return <EmptyState variant="inline" title={t("architecture.empty")} />;

  const ports = state.boundaries.find((item) => item.process.id === process.id)?.ports ?? [];
  const neighborsOf = matchProcessBoundaries(state.boundaries);
  const common = {
    clientId: project.clientId,
    hrefOf: flowOf,
    selectedId: process.id,
    onSelect: (item: ProjectProcess) => setPicked(item.id),
    toolbar: <ScopeSwitch value={scope} onChange={setScope} />,
  };
  return (
    <div className="architecture-workspace grid min-w-0 items-start gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(15rem,1fr)]">
      <Surface variant="panel" className="min-w-0 overflow-hidden">
        <div className="p-4 pb-2">
          <h2 className="text-lg font-semibold">{t("architecture.title")}</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">{t("architecture.description")}</p>
          {state.missing ? <p role="alert" className="mt-1 text-xs text-muted-foreground">{t("architecture.partialCompany")}</p> : null}
        </div>
        <Tabs value={view} onValueChange={(next) => setView(next as typeof view)} className="gap-0">
          <TabsList variant="line" aria-label={t("architecture.title")} className="mx-4">
            <TabsTrigger value="map"><Layers aria-hidden />{t("architecture.map")}</TabsTrigger>
            <TabsTrigger value="chain"><GitBranch aria-hidden />{t("architecture.chain")}</TabsTrigger>
          </TabsList>
          <TabsContent value="map">
            <ProcessBoard {...common} view="map" label={t("architecture.map")} processes={processes} grouping="area" handoffs={state.handoffs} footer={<span role={state.busy ? "status" : undefined}>{t(flowNote(state))}</span>} />
          </TabsContent>
          <TabsContent value="chain">
            <h3 className="px-4 py-2 text-sm font-semibold">{t("architecture.chainFocus", { process: process.name })}</h3>
            <ProcessBoard {...common} view="chain" focusId={process.id} label={t("architecture.chain")} processes={chain.processes} grouping={null} handoffs={chain.handoffs} footer={<span role={state.busy ? "status" : undefined}>{t(state.busy ? "architecture.loading" : chain.handoffs.length ? "architecture.chainHint" : "architecture.noNeighbors")}</span>} />
          </TabsContent>
        </Tabs>
      </Surface>
      <Surface variant="panel" className="architecture-inspector grid min-w-0 gap-4 overflow-hidden p-4">
        <div>
          <Badge variant="secondary">{process.stage}</Badge>
          <h3 className="mt-2 break-words text-lg font-semibold">{process.name}</h3>
          <p className="text-sm text-muted-foreground">{process.owner || t("architecture.noOwner")}</p>
        </div>
        <dl className="grid gap-3 text-sm">
          {(["input", "output"] as const).map((direction) => {
            const rows = ports.filter((port) => port.direction === direction);
            return (
              <div key={direction} className="border-t border-border pt-3">
                <dt className="text-xs text-muted-foreground">{t(`architecture.${direction}`)}</dt>
                {rows.length ? rows.map((port) => {
                  const others = neighborsOf(process.id, port);
                  return (
                    <dd key={port.id} className="mt-1 break-words">
                      <span className="block">{port.label}</span>
                      {others.length ? <span className="block text-xs text-muted-foreground">{others.map((item) => item.name).join(" · ")} · {t("architecture.suggested").toLowerCase()}</span> : null}
                    </dd>
                  );
                }) : <dd className="mt-1">—</dd>}
              </div>
            );
          })}
        </dl>
        <div className="flex flex-wrap gap-2">
          {view === "map" ? <Button variant="outline" size="sm" onClick={() => setView("chain")}>{t("architecture.openChain")}</Button> : null}
          <Button size="sm" asChild><Link to={flowOf(process)}><Workflow aria-hidden />{t("architecture.openFlow")}</Link></Button>
          <Button variant="outline" size="sm" asChild><Link to={ROUTES.projects.process(process.projectId, process.id) + "?view=tobe"}>{t("architecture.design")}</Link></Button>
        </div>
      </Surface>
    </div>
  );
}
