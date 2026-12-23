import { useState } from "react";
import { ArrowDown, ArrowLeftRight, ArrowRight, Box, GitBranch, Layers, Workflow } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ROUTES } from "@/app/routes";
import type { Project } from "@/contracts/workspace";
import FlowVisual from "@/features/chat/components/visuals/FlowVisual";
import type { FlowVisual as FlowSpec } from "@/features/chat/lib/visualSpec";
import { EmptyState, InlineNotice } from "@/components/feedback";
import { useLang } from "@/features/process/simulation/eventlog/useLang";
import { formatDuration } from "@/features/process/simulation/simulationResults";
import { useElementWidth } from "@/lib/useElementWidth";
import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Surface } from "@/ui/surface";
import { SegmentedControl } from "@/ui/segmented-control";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/ui/tabs";
import { useClientProcessesQuery } from "../api";
import { processAreaTones } from "../processPlacement";
import { boundaryKey } from "@/features/process/bpmn/processBoundaries";
import { matchProcessBoundaries, useProcessBoundaries } from "../processHandoffs";
import { PASSAGE_TONES, usePassages, type Passage } from "../processLinks";
import { CompanyProcessLandscape } from "./CompanyProcessLandscape";
import { PassageBadge, PassageEvidence, PassageList } from "./ProcessPassages";
import "./ProjectProcessArchitecture.css";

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
        <TabsList variant="line" aria-label={t("architecture.landscape")} className="mx-1 gap-0 sm:mx-4 sm:gap-1">
          <TabsTrigger value="area" className="max-sm:px-2 max-sm:text-xs">{t("architecture.areas")}</TabsTrigger>
          <TabsTrigger value="macro" className="max-sm:px-2 max-sm:text-xs">{t("architecture.macros")}</TabsTrigger>
          <TabsTrigger value="dependencies" className="max-sm:px-2 max-sm:text-xs">{t("architecture.projectDependencies")}</TabsTrigger>
        </TabsList>
        {view !== "dependencies" && <TabsContent value={view}><CompanyProcessLandscape clientId={project.clientId} clientName={project.client} view={view} /></TabsContent>}
        <TabsContent value="dependencies"><ProjectDependencies project={project} /></TabsContent>
      </Tabs>
    </section></Surface>
  );
}

function ProjectDependencies({ project }: { project: Project }) {
  const { t } = useTranslation("projects");
  const navigate = useNavigate();
  const [scope, setScope] = useState("project");
  const company = scope === "company";
  const companyQuery = useClientProcessesQuery(project.clientId, company);
  const processes = company ? companyQuery.data ?? [] : project.processItems;
  const areaTone = processAreaTones(companyQuery.data ?? processes);
  const { boundaries, busy, failed } = useProcessBoundaries(processes);
  const { ref, width } = useElementWidth<HTMLDivElement>();
  const focusPath = (id: string) => ROUTES.projects.detail(processes.find(process => process.id === id)?.projectId ?? project.id)
    + "?" + new URLSearchParams({ tab: "architecture", process: id, scope });
  const lang = useLang();
  const { passages: unique, indirect, setAside, logs, query: links } = usePassages(project.clientId, processes, boundaries);
  const has = (...states: Passage["state"][]) => unique.some(passage => states.includes(passage.state));
  const spec: FlowSpec = {
    type: "flow", direction: width >= 580 ? "right" : "down",
    nodes: processes.map(process => ({
      id: process.id, label: process.name, detail: process.processArea || process.owner || t("architecture.noOwner"), kind: "step", tone: areaTone(process.processArea),
    })),
    edges: unique.map(({ from, to, events, state, link }) => ({
      from: from.id, to: to.id, tone: PASSAGE_TONES[state],
      // Vista nei dati: l'attesa. Il nome del passaggio sta nell'elenco sotto, insieme non ci starebbero.
      label: PASSAGE_TONES[state] === "green" && link?.wait ? formatDuration(link.wait.typical, lang) : events.join(" · ") || undefined,
    })),
  };
  return (
    <section aria-labelledby="process-overview-graph" className="architecture-overview overflow-hidden">
      <header className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-3">
        <div className="flex items-start gap-3">
          <span className="architecture-node-icon"><GitBranch aria-hidden /></span>
          <div className="min-w-0">
            <h3 id="process-overview-graph" className="text-base font-semibold">{t("architecture.overview")}</h3>
            <p className="text-xs text-muted-foreground">{t("architecture.overviewDescription")}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <SegmentedControl label={t("architecture.graphScope")} value={scope} onValueChange={setScope} options={[
            { value: "project", label: t("architecture.onlyProject") },
            { value: "company", label: t("architecture.wholeCompany") },
          ]} />
          <Button size="sm" variant="outline" asChild><Link to={ROUTES.projects.detail(project.id) + "?tab=architecture"}>{t("architecture.tab")}<ArrowRight aria-hidden /></Link></Button>
        </div>
      </header>
      <div ref={ref} className="architecture-board architecture-overview-board p-4 sm:p-6">
        {(busy || (company && companyQuery.isPending)) && <p role="status" className="text-xs text-muted-foreground">{t("architecture.loading")}</p>}
        {company && companyQuery.isError ? <Button variant="outline" onClick={() => void companyQuery.refetch()}>{t("architecture.landscapeError")}</Button>
        : unique.length ? <FlowVisual spec={spec} edgeGutter={spec.direction === "right" ? 144 : undefined} onNodeSelect={id => navigate(focusPath(id))} /> : (
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {processes.map(item => (
              <Button key={item.id} variant="outline" className="architecture-map-node h-auto min-h-14 justify-start whitespace-normal text-left" asChild>
                <Link to={focusPath(item.id)}><Workflow aria-hidden /><span>{item.name}</span></Link>
              </Button>
            ))}
          </div>
        )}
      </div>
      <div className="architecture-overview-footer flex flex-wrap items-center justify-between gap-2 p-3 sm:px-5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {has("confirmed", "found") && <span className="flex items-center gap-2"><span className="architecture-legend-line" data-tone="green" aria-hidden="true" />{t("passages.legend.seen")}</span>}
          {has("contradicted") && <span className="flex items-center gap-2"><span className="architecture-legend-line" data-tone="red" aria-hidden="true" />{t("passages.legend.contradicted")}</span>}
          {(failed || !unique.length || has("unverified")) && <span className="flex items-center gap-2"><span className="architecture-legend-line" aria-hidden="true" />{t(failed ? "architecture.partial" : unique.length ? "architecture.suggestedLegend" : "architecture.emptyLinks")}</span>}
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Badge variant="outline">{t("architecture.processCount", { count: processes.length })}</Badge>
          {unique.length > 0 && <Badge variant="outline">{t("architecture.linkCount", { count: unique.length })}</Badge>}
        </div>
      </div>
      {links.isPending && <p role="status" className="px-4 pb-3 text-xs text-muted-foreground sm:px-5">{t("passages.checking")}</p>}
      {links.isError && <LinksError retry={() => void links.refetch()} />}
      {links.data && unique.length + setAside.length > 0 && <PassageList clientId={project.clientId} passages={unique} indirect={indirect} setAside={setAside} logs={logs} />}
    </section>
  );
}

function LinksError({ retry }: { retry: () => void }) {
  const { t } = useTranslation("projects");
  return <InlineNotice tone="error" className="m-3" title={t("passages.failed")} action={<Button size="sm" variant="outline" onClick={retry}>{t("passages.retry")}</Button>} />;
}

function PassageTrack({ passage, current, pick }: { passage: Passage; current: string; pick: (id: string) => void }) {
  return (
    <div className="architecture-track grid items-stretch gap-1.5 sm:grid-cols-[minmax(0,1fr)_minmax(2.2rem,.28fr)_minmax(0,1fr)]">
      {[passage.from, passage.to].map((item, index) => <div key={item.id} className="contents">
        {index === 1 && <span className="architecture-connector" data-state={passage.state} aria-hidden="true"><i /><ArrowRight className="hidden size-3.5 sm:block" /><ArrowDown className="size-3.5 sm:hidden" /></span>}
        <Button variant={item.id === current ? "secondary" : "outline"} className="architecture-track-node h-auto min-h-12 justify-start whitespace-normal text-left" aria-label={item.name} aria-pressed={item.id === current} onClick={() => pick(item.id)}>
          <span className="architecture-track-port" aria-hidden="true" /><span className="min-w-0"><span className="block break-words">{item.name}</span><span className="mt-0.5 block text-xs font-normal text-muted-foreground">{item.owner}</span></span>
        </Button>
      </div>)}
    </div>
  );
}

export function ProjectProcessArchitecture({ project }: { project: Project }) {
  const { t } = useTranslation("projects");
  const [params] = useSearchParams();
  const [picked, setPicked] = useState<string | null>(() => params.get("process"));
  const [view, setView] = useState(() => params.get("process") ? "chain" : "map");
  const [scope, setScope] = useState(() => params.get("scope") === "company" ? "company" : "project");
  const company = scope === "company";
  const companyQuery = useClientProcessesQuery(project.clientId, company);
  const processes = company ? companyQuery.data ?? project.processItems : project.processItems;
  const { boundaries, busy, failed } = useProcessBoundaries(processes);
  const findNeighbors = matchProcessBoundaries(boundaries);
  const { passages, logs, query: links } = usePassages(project.clientId, processes, boundaries);
  const process = processes.find(item => item.id === picked) ?? processes[0];
  if (!process) return <EmptyState variant="inline" title={t("architecture.empty")} />;
  const selected = boundaries.find(item => item.process.id === process.id);
  const ports = selected?.ports ?? [];
  const areas = new Map<string, typeof processes>();
  for (const item of processes) {
    const area = item.processArea?.trim() || t("architecture.unplacedArea");
    const group = areas.get(area) ?? [];
    group.push(item);
    areas.set(area, group);
  }
  const open = (target: "canvas" | "tobe") => ROUTES.projects.process(process.projectId, process.id) + "?view=" + target;
  const downstream = ports.filter(port => port.direction === "output");
  return (
    <div className="architecture-workspace grid min-w-0 items-start gap-4 lg:grid-cols-[minmax(0,2.4fr)_minmax(16rem,1fr)]">
      <Surface variant="panel" className="min-w-0 overflow-hidden">
        <div className="architecture-header flex flex-wrap items-center justify-between gap-2 p-4">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold">{t("architecture.title")}</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">{t("architecture.description")}</p>
          </div>
          <SegmentedControl label={t("architecture.graphScope")} value={scope} onValueChange={setScope} options={[
            { value: "project", label: t("architecture.onlyProject") },
            { value: "company", label: t("architecture.wholeCompany") },
          ]} />
        </div>
        {company && (companyQuery.isPending || companyQuery.isError) && <p role="status" className="px-4 pb-2 text-xs text-muted-foreground">{t(companyQuery.isError ? "architecture.partialCompany" : "architecture.loading")}</p>}
        <Tabs value={view} onValueChange={setView} className="gap-0">
          <TabsList variant="line" aria-label={t("architecture.title")} className="mx-4 sm:mx-5">
            <TabsTrigger value="map"><Layers aria-hidden />{t("architecture.map")}</TabsTrigger>
            <TabsTrigger value="chain"><GitBranch aria-hidden />{t("architecture.chain")}</TabsTrigger>
          </TabsList>
          <TabsContent value="map" className="architecture-board grid min-w-0 items-start gap-3 p-4 sm:grid-cols-2 sm:p-5 xl:grid-cols-3">
            {[...areas].map(([area, members]) => (
              <section key={area} className="architecture-territory grid min-w-0 gap-2">
                <h3 className="flex items-center gap-2 text-xs font-medium text-muted-foreground"><Box aria-hidden className="size-4 shrink-0" />{area}</h3>
                <div className="grid gap-2">
                  {members.map(item => (
                    <Button key={item.id} variant={item.id === process.id ? "secondary" : "outline"} className="architecture-map-node h-auto min-h-16 w-full justify-start whitespace-normal text-left" aria-pressed={item.id === process.id} onClick={() => setPicked(item.id)}>
                      <span className="architecture-node-icon"><Workflow aria-hidden /></span><span className="min-w-0"><span className="block break-words">{item.name}</span><span className="mt-0.5 block text-xs font-normal text-muted-foreground">{item.stage}</span></span>
                    </Button>
                  ))}
                </div>
              </section>
            ))}
          </TabsContent>
          <TabsContent value="chain" className="architecture-board grid gap-3 p-4 sm:p-5">
            <div className="architecture-handoff-summary grid gap-2 sm:grid-cols-[auto_minmax(0,1fr)]">
              <span className="architecture-node-icon"><ArrowLeftRight aria-hidden /></span>
              <div><h3 className="text-sm font-semibold">{t("architecture.chainFocus", { process: process.name })}</h3><p className="text-xs text-muted-foreground">{t("architecture.chainDescription")}</p></div>
            </div>
            {busy && <p role="status" className="text-sm text-muted-foreground">{t("architecture.loading")}</p>}
            {failed && <p role="status" className="text-sm text-muted-foreground">{t("architecture.partial")}</p>}
            {links.isError && <LinksError retry={() => void links.refetch()} />}
            {(["input", "output"] as const).map(direction => {
              const rows = ports.filter(port => port.direction === direction);
              const around = passages.filter(passage => (direction === "input" ? passage.to : passage.from).id === process.id);
              const track = (passage: Passage) => (
                <div key={passage.from.id + ">" + passage.to.id} className="grid gap-2">
                  <PassageTrack passage={passage} current={process.id} pick={setPicked} />
                  <PassageEvidence clientId={project.clientId} passage={passage} logs={logs} />
                </div>
              );
              return <section key={direction} className="grid gap-2">
                <h3 className="text-sm font-semibold">{t(`architecture.${direction}`)}</h3>
                {!rows.length && <p className="text-sm text-muted-foreground">{t("architecture.noEvents")}</p>}
                {rows.map(port => {
                  const known = new Set(findNeighbors(process.id, port).map(neighbor => neighbor.id));
                  const matching = around.filter(({ from, to, events }) => known.has(direction === "input" ? from.id : to.id) && events.some(event => boundaryKey(event) === boundaryKey(port.label)));
                  return <Surface key={port.id} variant="panel" className="architecture-handoff grid gap-3 p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="min-w-0 break-words text-sm font-medium">{port.label}</span>
                      {matching.length === 1 ? <PassageBadge passage={matching[0]} /> : !matching.length && <Badge variant="outline">{t("architecture.noMatch")}</Badge>}
                    </div>
                    {matching.map(passage => <div key={passage.from.id + ">" + passage.to.id} className="grid gap-2">{matching.length > 1 && <PassageBadge passage={passage} />}{track(passage)}</div>)}
                  </Surface>;
                })}
                {around.filter(passage => passage.state === "found").map(passage => (
                  <Surface key={passage.from.id + ">" + passage.to.id} variant="panel" className="architecture-handoff grid gap-3 p-3">
                    <PassageBadge passage={passage} />
                    {track(passage)}
                  </Surface>
                ))}
              </section>;
            })}
          </TabsContent>
        </Tabs>
      </Surface>
      <Surface variant="panel" className="architecture-inspector grid min-w-0 gap-4 overflow-hidden p-4 sm:p-5">
        <div>
          <span className="architecture-node-icon mb-3"><Workflow aria-hidden /></span>
          <Badge variant="secondary">{process.stage}</Badge>
          <h3 className="mt-2 break-words text-lg font-semibold">{process.name}</h3>
          <p className="text-sm text-muted-foreground">{process.owner || t("architecture.noOwner")}</p>
          {Boolean(process.macroProcesses?.length) && <div className="mt-2 flex flex-wrap gap-1">{process.macroProcesses?.map(label => <Badge key={label} variant="outline" className="whitespace-normal">{label}</Badge>)}</div>}
        </div>
        <dl className="grid gap-3 text-sm">
          {(["input", "output"] as const).map(direction => (
            <div key={direction} className="border-t border-border pt-3">
              <dt className="text-xs text-muted-foreground">{t(`architecture.${direction}`)}</dt>
              <dd className="mt-1 break-words">{ports.filter(port => port.direction === direction).map(port => port.label).join(" · ") || "—"}</dd>
            </div>
          ))}
        </dl>
        {view === "chain" && downstream.length > 0 && <p className="border-l-2 border-primary/40 pl-3 text-xs leading-relaxed text-muted-foreground">{t("architecture.downstreamHint")}</p>}
        <div className="flex flex-wrap gap-2">
          {view === "map" && <Button variant="outline" size="sm" onClick={() => setView("chain")}>{t("architecture.openChain")}</Button>}
          <Button size="sm" asChild><Link to={open("canvas")}>{t("architecture.openFlow")}<ArrowRight aria-hidden /></Link></Button>
          <Button variant="outline" size="sm" asChild><Link to={open("tobe")}>{t("architecture.design")}</Link></Button>
        </div>
      </Surface>
    </div>
  );
}
