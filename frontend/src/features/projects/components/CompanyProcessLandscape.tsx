import { useState } from "react";
import { ArrowDownLeft, ArrowUpRight, Box, Building2, GitBranch, Layers, Pencil, Plus, Search, Workflow } from "lucide-react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ROUTES } from "@/app/routes";
import { EmptyState, ErrorState } from "@/components/feedback";
import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import FlowVisual from "@/features/chat/components/visuals/FlowVisual";
import type { FlowVisual as FlowSpec, VisualTone } from "@/features/chat/lib/visualSpec";
import { useElementWidth } from "@/lib/useElementWidth";
import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Input } from "@/ui/input";
import { Skeleton } from "@/ui/skeleton";
import { Surface } from "@/ui/surface";
import { useClientProcessesQuery, useMacroProcessesQuery } from "../api";
import { placementKey, processAreaTones } from "../processPlacement";
import { useProcessBoundaries } from "../processHandoffs";
import { chainSteps, PASSAGE_TONES, usePassages, type Passage } from "../processLinks";
import { MacroProcessDialog } from "./MacroProcessDialog";
import { ProcessFormDialog } from "./ProcessFormDialog";

type View = "area" | "macro";
type Group = { id: string; label: string; processes: ProjectProcess[]; macro?: MacroProcess };
type AreaLink = { from: string; to: string; handoffs: string[]; state: Passage["state"] };

function groupByArea(processes: ProjectProcess[], unplaced: string): Group[] {
  const groups = new Map<string, Group>();
  const loose: Group = { id: "", label: unplaced, processes: [] };
  for (const process of processes) {
    const label = process.processArea ?? "";
    const key = placementKey(label);
    if (!key) loose.processes.push(process);
    else groups.set(key, { id: key, label: groups.get(key)?.label ?? label, processes: [...groups.get(key)?.processes ?? [], process] });
  }
  const placed = [...groups.values()].sort((a, b) => a.label.localeCompare(b.label));
  return loose.processes.length ? [...placed, loose] : placed;
}

/** I macroprocessi nel loro ordine, con i processi nel loro; in fondo i processi che non stanno in nessuno. */
function groupByMacro(macros: MacroProcess[], processes: ProjectProcess[], needle: string, unplaced: string): Group[] {
  const byId = new Map(processes.map(process => [process.id, process]));
  const placed = new Set(macros.flatMap(macro => macro.process_ids));
  const loose = processes.filter(process => !placed.has(process.id));
  const groups = macros.map(macro => ({
    id: macro.id, label: macro.name, macro, processes: macro.process_ids.flatMap(id => byId.get(id) ?? []),
  })).filter(group => !needle || group.processes.length || placementKey(group.label).includes(needle));
  return loose.length ? [...groups, { id: "", label: unplaced, processes: loose }] : groups;
}

/** Una freccia fra aree ne riassume tante: smentita se una lo e', vista nei dati solo se lo sono tutte. */
function areaState(one: Passage["state"], other: Passage["state"]): Passage["state"] {
  const order: Passage["state"][] = ["contradicted", "unverified", "found", "confirmed"];
  return order[Math.min(order.indexOf(one), order.indexOf(other))];
}

function areaHandoffs(passages: Passage[], groups: Group[], found: string): AreaLink[] {
  const areas = new Set(groups.map(group => group.id));
  const groupsByLink = new Map<string, AreaLink>();
  for (const passage of passages) {
    const from = placementKey(passage.from.processArea ?? "");
    const to = placementKey(passage.to.processArea ?? "");
    if (!from || !to || from === to || !areas.has(from) || !areas.has(to)) continue;
    const key = JSON.stringify([from, to]);
    const link = groupsByLink.get(key) ?? { from, to, handoffs: [], state: passage.state };
    link.state = areaState(link.state, passage.state);
    for (const name of passage.events.length ? passage.events : [found]) {
      if (!link.handoffs.some(label => placementKey(label) === placementKey(name))) link.handoffs.push(name);
    }
    groupsByLink.set(key, link);
  }
  return [...groupsByLink.values()];
}

function AreaNetwork({ groups, links, pick, selected, toneOf, partial }: {
  groups: Group[]; links: AreaLink[]; pick: (id: string) => void; selected: string;
  toneOf: (group: Group) => VisualTone; partial: boolean;
}) {
  const { t } = useTranslation("projects");
  const { ref, width } = useElementWidth<HTMLDivElement>();
  // Una catena lunga in un riquadro stretto si legge dall'alto in basso.
  const direction = width >= 480 && width >= Math.max(1, ...chainSteps(links).values()) * 200 - 100 ? "right" : "down";
  const spec: FlowSpec = {
    type: "flow", direction,
    nodes: groups.map(group => ({
      // The unplaced bucket is intentionally distinct from a business area.
      id: group.id, kind: "step", label: group.label, tone: toneOf(group),
      detail: t("architecture.processCount", { count: group.processes.length }),
    })),
    edges: links.map(link => ({
      from: link.from, to: link.to, tone: PASSAGE_TONES[link.state],
      label: link.handoffs.length === 1 ? link.handoffs[0] : t("architecture.linkCount", { count: link.handoffs.length }),
    })),
  };
  return (
    <Surface asChild variant="panel"><section className="architecture-area-network min-w-0 overflow-hidden" aria-label={t("architecture.areaNetwork")}>
      <header className="architecture-area-network-header flex items-center justify-between gap-2 px-3 py-2.5">
        <h3 className="flex items-center gap-2 text-sm font-semibold"><GitBranch aria-hidden className="size-4 text-primary" />{t("architecture.areaNetwork")}</h3>
        <Badge variant="outline">{t("architecture.areaCount", { count: groups.filter(group => group.id).length })}</Badge>
      </header>
      <div ref={ref} className="architecture-board architecture-overview-board architecture-area-network-board px-3 py-4">
        <FlowVisual spec={spec} edgeGutter={direction === "right" ? 114 : 54} selectedId={selected} nodeIcon={Box} onNodeSelect={pick} />
      </div>
      <footer className="architecture-overview-footer px-3 py-2 text-xs text-muted-foreground">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {links.some(link => PASSAGE_TONES[link.state] === "green") && <span className="flex items-center gap-2"><span className="architecture-legend-line" data-tone="green" aria-hidden="true" />{t("passages.legend.seen")}</span>}
          {links.some(link => link.state === "contradicted") && <span className="flex items-center gap-2"><span className="architecture-legend-line" data-tone="red" aria-hidden="true" />{t("passages.legend.contradicted")}</span>}
          {links.some(link => link.state === "unverified") && <span className="flex items-center gap-2"><span className="architecture-legend-line" aria-hidden="true" />{t("architecture.suggestedLegend")}</span>}
        </div>
        {partial && <p className="mt-1">{t("architecture.partial")}</p>}
      </footer>
    </section></Surface>
  );
}

export function CompanyProcessLandscape({ clientId, clientName, view }: { clientId: string; clientName: string; view: View }) {
  const { t } = useTranslation("projects");
  const query = useClientProcessesQuery(clientId);
  const [filter, setFilter] = useState("");
  const [editing, setEditing] = useState<ProjectProcess | null>(null);
  // `null` = chiuso, "new" = uno nuovo.
  const [editingMacro, setEditingMacro] = useState<MacroProcess | "new" | null>(null);
  const [picked, setPicked] = useState<Record<View, string | undefined>>({ area: undefined, macro: undefined });
  const macroQuery = useMacroProcessesQuery(clientId);
  const processes = query.data ?? [];
  const macros = macroQuery.data ?? [];
  const reading = query.isPending || (view === "macro" && macroQuery.isPending);
  const broken = query.isError || (view === "macro" && macroQuery.isError);
  const { boundaries, busy, failed } = useProcessBoundaries(view === "area" ? processes : []);
  const { passages } = usePassages(view === "area" ? clientId : "", processes, boundaries);
  const areas = groupByArea(processes.filter(process => process.processArea), "");
  const options = { areas: areas.map(group => group.label), macroProcesses: macros.map(macro => macro.name) };
  const needle = placementKey(filter);
  const selected = processes.filter(item => [
    item.name, item.processArea, item.projectName, item.owner, ...(item.macroProcesses ?? []),
  ].some(value => value && placementKey(value).includes(needle)));
  const groups = view === "area"
    ? groupByArea(selected, t("architecture.unplacedArea"))
    : groupByMacro(macros, selected, needle, t("architecture.independent"));
  const active = groups.find(group => group.id === picked[view]) ?? groups[0];
  const Icon = view === "area" ? Box : Layers;
  const areaTone = processAreaTones(processes);
  const toneOf = (group: Group) => group.id && view === "macro" ? "blue" : areaTone(group.id);
  const links = view === "area" ? areaHandoffs(passages, groups, t("passages.state.found")) : [];
  const pick = (id: string) => setPicked(current => ({ ...current, [view]: id }));
  const connected = links.length > 0;
  const inside = active?.macro ? macros.filter(macro => macro.parent_id === active.id) : [];
  const parent = macros.find(macro => macro.id === active?.macro?.parent_id);
  const related = active ? links.filter(link => link.from === active.id || link.to === active.id) : [];

  return (
    <div className="architecture-landscape">
      <div className="architecture-landscape-controls flex flex-wrap items-center justify-end gap-2">
        {view === "macro" && <Button type="button" variant="outline" className="h-9 max-sm:w-full" disabled={!macroQuery.data || !query.data} onClick={() => setEditingMacro("new")}><Plus aria-hidden />{t("architecture.macro.new")}</Button>}
        <div className="relative w-full sm:max-w-60">
          <Search aria-hidden className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input className="h-9 ps-9" type="search" value={filter} onChange={event => setFilter(event.target.value)} aria-label={t("architecture.searchLandscape")} placeholder={t("architecture.searchLandscape")} />
        </div>
      </div>
      {reading ? <div className="grid gap-3 p-4 sm:grid-cols-3" role="status" aria-label={t("architecture.loading")}>
        {[1, 2, 3].map(key => <Skeleton className="h-24" key={key} />)}
      </div> : broken ? <div className="p-4"><ErrorState description={t("architecture.landscapeError")} onRetry={() => { void query.refetch(); void macroQuery.refetch(); }} /></div>
      : !active ? <div className="p-4"><EmptyState variant="inline" title={t(needle ? "architecture.noSearch" : view === "macro" ? "architecture.macro.empty" : "architecture.empty")} /></div>
      : <div className={`architecture-landscape-grid grid items-start gap-3 p-3 sm:p-4 ${connected ? "architecture-landscape-grid--connected" : "sm:grid-cols-[minmax(10rem,13rem)_minmax(0,1fr)] xl:grid-cols-[minmax(12rem,15rem)_minmax(0,1fr)]"}`}>
        {connected ? <AreaNetwork groups={groups} links={links} pick={pick} selected={active.id} toneOf={toneOf} partial={failed} /> :
        <div className={`architecture-landscape-selector grid min-w-0 gap-1.5 sm:grid-cols-1 ${groups.some(group => group.macro?.level) ? "" : "grid-cols-2"}`} role="group" aria-label={t(view === "area" ? "architecture.areas" : "architecture.macros")}>
          {groups.map(group => (
            <Button key={group.id} type="button" variant={active.id === group.id ? "secondary" : "outline"} className="architecture-landscape-choice h-auto min-h-11 w-full justify-start gap-1.5 whitespace-normal p-2 text-left sm:gap-2.5" data-tone={toneOf(group)} style={group.macro && !needle ? { marginInlineStart: `${Math.min(group.macro.level, 3) * 0.75}rem`, width: "auto" } : undefined} aria-pressed={active.id === group.id} aria-label={group.label} onClick={() => pick(group.id)}>
              <span className="architecture-landscape-glyph"><Icon aria-hidden /></span>
              <span className="min-w-0 flex-1 break-words text-xs font-medium sm:text-sm">{group.label}</span>
              <Badge variant="outline" className="landscape-group-count shrink-0" aria-label={t("architecture.processCount", { count: group.processes.length })}>{group.processes.length}</Badge>
            </Button>
          ))}
          {view === "area" && <p role={busy ? "status" : undefined} className="col-span-full px-1 text-xs text-muted-foreground">{t(busy ? "architecture.loading" : failed ? "architecture.partial" : "architecture.noAreaLinks")}</p>}
        </div>}
        <Surface asChild variant="panel"><section className="architecture-landscape-group min-w-0 overflow-hidden" data-tone={toneOf(active)}>
            <header className="flex items-center gap-2 border-b border-border px-3 py-2.5">
              <span className="architecture-node-icon"><Icon aria-hidden /></span>
              <div className="min-w-0 flex-1">
                <h3 className="break-words text-base font-semibold">{active.label}</h3>
                {active.macro && <p className="break-words text-xs text-muted-foreground">
                  {active.macro.owner ? t("architecture.macro.ownedBy", { owner: active.macro.owner }) : t("architecture.noOwner")}
                  {parent && <> · {t("architecture.macro.partOf", { name: parent.name })}</>}
                </p>}
              </div>
              <Badge variant="outline">{t("architecture.processCount", { count: active.processes.length })}</Badge>
              {active.macro && <Button size="icon-sm" variant="ghost" className="architecture-landscape-edit" aria-label={t("architecture.macro.edit", { name: active.label })} title={t("architecture.macro.editTitle")} onClick={() => setEditingMacro(active.macro ?? null)}><Pencil aria-hidden /></Button>}
            </header>
            {inside.length > 0 && <div className="flex flex-wrap items-center gap-1.5 border-b border-border p-2.5">
              <span className="text-xs text-muted-foreground">{t("architecture.macro.contains")}</span>
              {inside.map(macro => <Button key={macro.id} type="button" size="sm" variant="outline" className="h-auto min-h-8 whitespace-normal text-left" onClick={() => { setFilter(""); pick(macro.id); }}><Layers aria-hidden />{macro.name}</Button>)}
            </div>}
            {active.macro && !active.processes.length && <p className="p-3 text-sm text-muted-foreground">{t(inside.length ? "architecture.macro.onlyInside" : "architecture.macro.noProcesses")}</p>}
            {connected && <div className="architecture-area-handoffs grid gap-1 border-b border-border p-2.5">
              {related.length ? related.map(link => {
                const incoming = link.to === active.id;
                const neighbor = groups.find(group => group.id === (incoming ? link.from : link.to));
                if (!neighbor) return null;
                const Connector = incoming ? ArrowDownLeft : ArrowUpRight;
                return <Button key={JSON.stringify([link.from, link.to])} type="button" variant="ghost" className="architecture-area-handoff h-auto min-h-11 w-full justify-start gap-2 whitespace-normal text-left" data-tone={toneOf(neighbor)} onClick={() => pick(neighbor.id)}>
                  <span className="architecture-landscape-glyph"><Connector aria-hidden /></span>
                  <span className="min-w-0">
                    <span className="block break-words text-xs font-medium">{t(incoming ? "architecture.areaReceives" : "architecture.areaSends", { area: neighbor.label })}</span>
                    <span className="block break-words text-xs font-normal text-muted-foreground">{link.handoffs.join(" · ")}</span>
                  </span>
                </Button>;
              }) : <p className="px-1 text-xs text-muted-foreground">{t("architecture.noAreaLinks")}</p>}
            </div>}
            <ul className={`architecture-landscape-processes grid min-w-0 gap-2 p-2.5 ${connected ? "" : "xl:grid-cols-2"}`}>
              {active.processes.map((process, index) => (
                <li key={process.id} data-tone={areaTone(process.processArea)} className="architecture-landscape-item grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-1 p-1">
                  <Link className="flex min-w-0 items-center gap-2 rounded-md p-1.5 focus-visible:outline-2 focus-visible:outline-primary" to={ROUTES.projects.process(process.projectId, process.id) + "?view=canvas"}>
                    <span className="architecture-landscape-glyph">{active.macro && !needle ? <span className="text-xs font-semibold tabular-nums">{index + 1}</span> : <Workflow aria-hidden />}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block break-words text-sm font-medium leading-tight">{process.name}</span>
                      <span className="mt-1 block break-words text-xs text-muted-foreground">{view === "macro" ? process.processArea || t("architecture.unplacedArea") : process.projectName || process.owner}</span>
                    </span>
                    <ArrowUpRight aria-hidden className="mt-1 size-3.5 shrink-0 text-muted-foreground" />
                  </Link>
                  <Button size="icon-sm" variant="ghost" className="architecture-landscape-edit" aria-label={t("architecture.editPlacement", { name: process.name })} title={t("architecture.placement")} onClick={() => setEditing(process)}><Pencil aria-hidden /></Button>
                </li>
              ))}
            </ul>
        </section></Surface>
      </div>}
      <div className="architecture-landscape-footer flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5">
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground"><Building2 aria-hidden className="size-3.5" />{clientName}</span>
        <div className="flex flex-wrap gap-1.5">
          <Badge variant="outline">{t("architecture.processCount", { count: processes.length })}</Badge>
          <Badge variant="outline">{t("architecture.areaCount", { count: areas.length })}</Badge>
          <Badge variant="outline">{t("architecture.macroCount", { count: macros.length })}</Badge>
        </div>
      </div>
      {editingMacro && <MacroProcessDialog clientId={clientId} macro={editingMacro === "new" ? null : editingMacro} macros={macros} processes={processes} onClose={() => setEditingMacro(null)} onSaved={id => { setFilter(""); pick(id); }} />}
      {editing && <ProcessFormDialog key={editing.id} process={editing} projectId={editing.projectId} architectureOptions={options} open onOpenChange={open => { if (!open) setEditing(null); }} />}
    </div>
  );
}
