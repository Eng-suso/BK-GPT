import { useCallback, useMemo, useState } from "react";
import { ArrowRight, GitBranch, Layers, Workflow } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ROUTES } from "@/app/routes";
import type { Project, ProjectProcess } from "@/contracts/workspace";
import { EmptyState, ErrorState, InlineNotice } from "@/components/feedback";
import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Surface } from "@/ui/surface";
import { SegmentedControl } from "@/ui/segmented-control";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/ui/tabs";
import { useClientProcessesQuery } from "../api";
import { boundaryKey } from "@/features/process/bpmn/processBoundaries";
import { withoutDivided } from "@/features/process/split/splitPlan";
import { useProcessBoundaries } from "../processHandoffs";
import { usePassages } from "../processLinks";
import { CompanyProcessLandscape } from "./CompanyProcessLandscape";
import { PassageLegend, PassageList } from "./ProcessPassages";
import { ProcessBoard } from "./ProcessBoard";
import "./ProjectProcessArchitecture.css";

type Scope = "project" | "company";
const NONE: ProjectProcess[] = [];

/** I processi del progetto o di tutta l'azienda, con i passaggi letti dai flussi. */
function useScopedProcesses(project: Project, scope: Scope) {
  const company = scope === "company";
  const query = useClientProcessesQuery(project.clientId, company);
  const found = company ? (query.data ?? NONE) : project.processItems;
  const processes = useMemo(() => withoutDivided(found), [found]);
  const { boundaries, busy, failed } = useProcessBoundaries(processes);
  const { passages, indirect, setAside, rejected, logs, query: links, handoffs } = usePassages(project.clientId, processes, boundaries);
  return {
    processes,
    boundaries,
    passages,
    indirect,
    setAside,
    rejected,
    logs,
    links,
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

type ScopedProcesses = ReturnType<typeof useScopedProcesses>;

/** Sotto la lavagna: che cosa vogliono dire le frecce che si vedono. */
function FlowNote({ state, empty, hint }: { state: ScopedProcesses; empty: string; hint?: string }) {
  const { t } = useTranslation("projects");
  if (state.busy) return <span role="status">{t("architecture.loading")}</span>;
  return (
    <>
      {state.failed ? <span>{t("architecture.partial")}</span> : null}
      {state.passages.length ? <PassageLegend passages={state.passages} /> : <span>{t(empty)}</span>}
      {hint && state.passages.length ? <span>{t(hint)}</span> : null}
    </>
  );
}

/** Freccia per freccia: che cosa ne dicono i dati e che cosa ha deciso il consulente. */
function PassageProof({ clientId, state, scoped = state, focusId }: { clientId: string; state: ScopedProcesses; /** Tutti i processi in vista, quando `state` ne mostra una parte. */ scoped?: ScopedProcesses; focusId?: string }) {
  const { t } = useTranslation("projects");
  const { links, handoffs, passages, setAside, rejected } = state;
  const some = passages.length + setAside.length + rejected.length > 0;
  // Senza le decisioni salvate una freccia rifiutata tornerebbe da sola: prima si dice che mancano.
  if (handoffs.isError) return <InlineNotice tone="error" className="m-3" title={t("passages.savedFailed")} action={<Button size="sm" variant="outline" onClick={() => void handoffs.refetch()}>{t("passages.retry")}</Button>} />;
  if (handoffs.isPending) return null;
  return (
    <>
      {links.isPending && some ? <p role="status" className="px-4 py-3 text-xs text-muted-foreground">{t("passages.checking")}</p> : null}
      {links.isError ? <InlineNotice tone="error" className="m-3" title={t("passages.failed")} action={<Button size="sm" variant="outline" onClick={() => void links.refetch()}>{t("passages.retry")}</Button>} /> : null}
      {some || scoped.processes.length > 1 ? <PassageList clientId={clientId} passages={passages} indirect={state.indirect} setAside={setAside} rejected={rejected} logs={state.logs} processes={scoped.processes} drawn={scoped.passages} focusId={focusId} /> : null}
    </>
  );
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
        <TabsList variant="line" aria-label={t("architecture.landscape")} className="mx-4 max-sm:mx-2 max-sm:[&_button]:px-2 max-sm:[&_button]:text-xs">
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
    <>
      <ProcessBoard
        clientId={project.clientId}
        view="dependencies"
        label={t("architecture.overview")}
        processes={state.processes}
        grouping={null}
        passages={state.passages}
        hrefOf={chainOf}
        toolbar={<ScopeSwitch value={scope} onChange={setScope} />}
        footer={
          <span className="flex flex-wrap items-center gap-2">
            <FlowNote state={state} empty="architecture.emptyLinks" />
            <Button size="sm" variant="outline" asChild><Link to={ROUTES.projects.detail(project.id) + "?tab=architecture"}>{t("architecture.tab")}<ArrowRight aria-hidden /></Link></Button>
          </span>
        }
      />
      <PassageProof clientId={project.clientId} state={state} />
    </>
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
    const passages = state.passages.filter(({ from, to }) => from.id === process?.id || to.id === process?.id);
    const around = new Set([process?.id, ...passages.flatMap(({ from, to }) => [from.id, to.id])]);
    const [setAside, rejected] = [state.setAside, state.rejected].map((pairs) => pairs.filter((pair) => pair.some(({ id }) => id === process?.id)));
    return { ...state, passages, setAside, rejected, indirect: 0, processes: processes.filter((item) => around.has(item.id)) };
  }, [state, processes, process?.id]);
  if (!process) return <EmptyState variant="inline" title={t("architecture.empty")} />;

  const ports = state.boundaries.find((item) => item.process.id === process.id)?.ports ?? [];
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
            <ProcessBoard {...common} view="map" label={t("architecture.map")} processes={processes} grouping="area" passages={state.passages} footer={<span className="flex flex-wrap items-center gap-2"><FlowNote state={state} empty="architecture.emptyLinks" /></span>} />
          </TabsContent>
          <TabsContent value="chain">
            <h3 className="px-4 py-2 text-sm font-semibold">{t("architecture.chainFocus", { process: process.name })}</h3>
            <ProcessBoard {...common} view="chain" focusId={process.id} label={t("architecture.chain")} processes={chain.processes} grouping={null} passages={chain.passages} footer={<span className="flex flex-wrap items-center gap-2"><FlowNote state={chain} empty="architecture.noNeighbors" hint="architecture.chainHint" /></span>} />
            <PassageProof clientId={project.clientId} state={chain} scoped={state} focusId={process.id} />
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
            // Collegati senza un evento con lo stesso nome: dalla suddivisione, dai dati o dal consulente.
            const unnamed = chain.passages.filter((passage) => (direction === "input" ? passage.to : passage.from).id === process.id && !passage.events.length);
            return (
              <div key={direction} className="border-t border-border pt-3">
                <dt className="text-xs text-muted-foreground">{t(`architecture.${direction}`)}</dt>
                {rows.length ? rows.map((port) => {
                  const others = chain.passages.filter((passage) => (direction === "input" ? passage.to : passage.from).id === process.id && passage.events.some((event) => boundaryKey(event) === boundaryKey(port.label)));
                  return (
                    <dd key={port.id} className="mt-1 break-words">
                      <span className="block">{port.label}</span>
                      {others.map((passage) => {
                        const other = direction === "input" ? passage.from : passage.to;
                        return <span key={other.id} className="block text-xs text-muted-foreground">{other.name} · {t(`passages.state.${passage.state}`).toLowerCase()}</span>;
                      })}
                    </dd>
                  );
                }) : null}
                {unnamed.map((passage) => (
                  <dd key={passage.from.id + ">" + passage.to.id} className="mt-1 break-words">
                    <span className="block">{(direction === "input" ? passage.from : passage.to).name}</span>
                    <span className="block text-xs text-muted-foreground">{t(`passages.state.${passage.state}`)}</span>
                  </dd>
                ))}
                {rows.length + unnamed.length ? null : <dd className="mt-1">—</dd>}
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
