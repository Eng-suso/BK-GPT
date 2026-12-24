import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Board, type BoardGroup, type BoardItem, type BoardView } from "@/components/canvas/Board";
import { groupKey, itemKey, newestScopes, type BoardLink, type Boxes } from "@/components/canvas/boardLayout";
import { ROUTES } from "@/app/routes";
import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import { Skeleton } from "@/ui/skeleton";
import { httpErrorMessage } from "@/lib/http";
import { useMapLayout, usePatchProcessMutation, useRenameProcessGroupMutation, type MapView } from "../api";
import { formatDuration } from "@/features/process/simulation/simulationResults";
import { useLang } from "@/features/process/simulation/eventlog/useLang";
import { PASSAGE_TONES, weakestState, type Passage } from "../processLinks";
import { placementKey, processAreaTones } from "../processPlacement";
import { ProcessFormDialog } from "./ProcessFormDialog";

type Grouping = "area" | "macro" | null;

type ProcessBoardProps = {
  clientId: string;
  view: MapView;
  label: string;
  processes: ProjectProcess[];
  grouping: Grouping;
  passages: Passage[];
  /** I passaggi si disegnano fra le aree invece che fra i processi. */
  betweenGroups?: boolean;
  /** I macroprocessi del cliente, nell'ordine in cui si leggono: si vedono anche quelli vuoti. */
  macros?: MacroProcess[];
  onEditMacro?: (macro: MacroProcess) => void;
  hrefOf: (process: ProjectProcess) => string;
  /** Il processo al centro della catena: le posizioni valgono per lui. */
  focusId?: string;
  /** Il macroprocesso di cui si vedono i processi: le posizioni valgono per lui. */
  insideId?: string;
  startView?: BoardView | null;
  onViewChange?: (view: BoardView | null) => void;
  selectedId?: string;
  onSelect?: (process: ProjectProcess) => void;
  matches?: (process: ProjectProcess) => boolean;
  toolbar?: React.ReactNode;
  footer?: React.ReactNode;
};

const MAX_BOXES = 500;
const NO_MACROS: MacroProcess[] = [];

function groupLabels(process: ProjectProcess, grouping: Grouping): string[] {
  if (grouping === null) return [];
  const labels = grouping === "area" ? [process.processArea ?? ""] : (process.macroProcesses ?? []);
  const named = new Map(labels.filter((label) => label.trim()).map((label) => [placementKey(label), label]));
  return named.size ? [...named.values()] : [""];
}

/**
 * I processi di un cliente sulla lavagna, con cio' che un gesto cambia davvero:
 * trascinare un processo in un'altra area lo riclassifica, rinominare un'area
 * la rinomina su tutti i suoi processi.
 */
export function ProcessBoard({
  clientId,
  view,
  label,
  processes,
  grouping,
  passages,
  betweenGroups = false,
  macros = NO_MACROS,
  onEditMacro,
  hrefOf,
  focusId,
  insideId,
  startView,
  onViewChange,
  selectedId,
  onSelect,
  matches,
  toolbar,
  footer,
}: ProcessBoardProps): React.JSX.Element {
  const { t } = useTranslation("projects");
  const lang = useLang();
  const { ready, saved, save } = useMapLayout(clientId, view);
  const patch = usePatchProcessMutation();
  const rename = useRenameProcessGroupMutation(clientId);
  const [editing, setEditing] = useState<ProjectProcess | null>(null);
  const [picked, setPicked] = useState<string>();
  const scopeId = focusId ?? insideId;
  const byId = useMemo(() => new Map(processes.map((process) => [process.id, process])), [processes]);

  const { groups, items, links } = useMemo(() => {
    const toneOf = processAreaTones(processes);
    const ranked = macros.map((macro) => ({ macro, id: placementKey(macro.name) }));
    const macroOf = new Map(ranked.map(({ macro, id }) => [id, macro]));
    const named = new Map(ranked.map(({ macro, id }) => [id, { label: macro.name, count: 0 }]));
    /** Il posto di un processo nel suo macroprocesso; chi e' appena arrivato sta in fondo. */
    const placeOf = (item: BoardItem) => {
      const place = macroOf.get(item.groupId ?? "")?.process_ids.indexOf(item.id) ?? -1;
      return place < 0 ? Infinity : place;
    };
    const items: BoardItem[] = processes.flatMap((process): BoardItem[] => {
      const base = { id: process.id, title: process.name, tone: toneOf(process.processArea), href: hrefOf(process), focus: process.id === focusId };
      const owner = process.owner || t("architecture.noOwner");
      if (grouping === null) {
        const key = scopeId ? `i:${scopeId}|${process.id}` : itemKey(null, process.id);
        return [{ ...base, key, groupId: null, note: process.processArea || owner }];
      }
      return groupLabels(process, grouping).map((name) => {
        const id = placementKey(name);
        named.set(id, { label: named.get(id)?.label ?? name, count: (named.get(id)?.count ?? 0) + 1 });
        return { ...base, key: itemKey(id, process.id), groupId: id, note: grouping === "macro" ? process.processArea || owner : owner };
      });
    });
    if (grouping === "macro") {
      items.sort((a, b) => Math.sign(placeOf(a) - placeOf(b)) || 0);
      for (const item of items) if (placeOf(item) < Infinity) item.note = `${placeOf(item) + 1} · ${item.note}`;
    }
    const rank = new Map(ranked.map(({ id }, index) => [id, index]));
    const detailOf = (macro: MacroProcess | undefined) => {
      const parent = macros.find((one) => one.id === macro?.parent_id);
      if (!macro?.owner) return parent && t("architecture.macro.partOf", { name: parent.name });
      // Prima la persona: se la riga e' stretta si taglia il resto.
      return parent ? t("architecture.macro.ownerWithin", { owner: macro.owner, name: parent.name }) : macro.owner;
    };
    const groups: BoardGroup[] = [...named]
      .map(([id, group]) => ({
        detail: detailOf(macroOf.get(id)),
        id,
        label: group.label || t(grouping === "area" ? "architecture.unplacedArea" : "architecture.independent"),
        tone: !id ? "neutral" : grouping === "macro" ? "blue" : toneOf(group.label),
        note: String(group.count),
        href: macroOf.has(id) ? ROUTES.clients.macroProcess(clientId, macroOf.get(id)!.id) : undefined,
      }))
      // Chi non ha ancora un posto sta per ultimo.
      .sort((a, b) => Number(!a.id) - Number(!b.id) || (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0) || a.label.localeCompare(b.label));

    const keysOf = new Map<string, string[]>();
    for (const item of items) keysOf.set(item.id, [...(keysOf.get(item.id) ?? []), item.key]);
    const joined = new Map<string, { from: string; to: string; state: Passage["state"]; back: boolean; labels: string[] }>();
    for (const { from: source, to: target, events, state, link, saved: kept } of passages) {
      const [from, to] = [source, target].map((process) => {
        const area = placementKey(process.processArea ?? "");
        return betweenGroups ? (area ? groupKey(area) : undefined) : keysOf.get(process.id)?.[0];
      });
      if (!from || !to || from === to) continue;
      const key = `${from}→${to}`;
      const known = joined.get(key) ?? { from, to, state, back: true, labels: [] };
      known.back &&= kept?.goes_back ?? false;
      known.state = weakestState(known.state, state);
      // Nella rete dei processi una freccia vista nei dati dice l'attesa: il nome del passaggio sta nell'elenco sotto.
      const waited = (view === "dependencies" || view === "inside") && PASSAGE_TONES[state] === "green" && link?.wait ? [formatDuration(link.wait.typical, lang)] : null;
      for (const name of waited ?? (events.length ? events : state === "found" ? [t("passages.state.found")] : [])) {
        if (!known.labels.some((label) => placementKey(label) === placementKey(name))) known.labels.push(name);
      }
      joined.set(key, known);
    }
    const links = [...joined.values()].map(({ from, to, state, back, labels }): BoardLink => ({
      // Senza un evento o un'attesa da dire, lo stato lo dice gia' il tratto.
      from, to, back, quiet: !labels.length, label: labels.join(" · ") || t(`passages.state.${state}`), tone: PASSAGE_TONES[state],
    }));
    return { groups, items, links };
  }, [processes, macros, grouping, passages, betweenGroups, hrefOf, clientId, focusId, scopeId, view, lang, t]);

  const options = useMemo(() => {
    const unique = (labels: string[]) => [...new Map(labels.filter(Boolean).map((name) => [placementKey(name), name])).values()].sort();
    return {
      areas: unique(processes.map((process) => process.processArea ?? "")),
      macroProcesses: unique([...macros.map((macro) => macro.name), ...processes.flatMap((process) => process.macroProcesses ?? [])]),
    };
  }, [processes, macros]);

  if (!ready) return <Skeleton className="m-4 h-72" role="status" aria-label={t("architecture.loading")} />;

  // Gli altri macroprocessi stanno nella stessa vista: rimetterne in ordine uno non li tocca.
  const isHere = (key: string) => !insideId || key.startsWith(`i:${insideId}|`);
  const [here, others] = [true, false].map((mine) => Object.fromEntries(Object.entries(saved ?? {}).filter(([key]) => isHere(key) === mine)));
  const persist = (boxes: Boxes) => {
    // I riquadri toccati per ultimi stanno in fondo: oltre il limite si perdono i meno recenti.
    const all = Object.keys(boxes).length ? { ...others, ...here, ...boxes } : others;
    save.mutate(insideId ? newestScopes(all, MAX_BOXES) : Object.keys(all).length > MAX_BOXES ? boxes : all, { onError: () => toast.error(t("architecture.layoutError")) });
  };
  const moveTo = (item: BoardItem, to: BoardGroup) => {
    const process = byId.get(item.id);
    if (!process) return;
    const change =
      grouping === "area"
        ? { processArea: to.label }
        : { macroProcesses: [...(process.macroProcesses ?? []).filter((name) => placementKey(name) !== item.groupId && placementKey(name) !== to.id), to.label] };
    patch.mutate(
      { id: process.id, patch: change },
      {
        onSuccess: () => toast.success(t("architecture.moved", { name: process.name, group: to.label })),
        onError: () => toast.error(t("architecture.moveError")),
      },
    );
  };

  return (
    <>
      <Board
        focusKey={scopeId}
        startView={startView}
        onViewChange={onViewChange}
        name={view}
        label={label}
        groups={groups}
        items={items}
        links={links}
        saved={here}
        onLayoutChange={persist}
        onRenameGroup={
          grouping
            ? (group, next) =>
                rename.mutate(
                  { kind: grouping, current: group.id && group.label, label: next },
                  { onError: (error) => toast.error(httpErrorMessage(error, t("architecture.renameError"))) },
                )
            : undefined
        }
        onEditGroup={onEditMacro && ((group) => { const macro = macros.find((one) => placementKey(one.name) === group.id); if (macro) onEditMacro(macro); })}
        onRenameItem={(item, name) => patch.mutate({ id: item.id, patch: { name } }, { onError: () => toast.error(t("architecture.renameError")) })}
        onMoveItem={grouping ? moveTo : undefined}
        onEditItem={(item) => setEditing(byId.get(item.id) ?? null)}
        onSelectItem={(item) => {
          const process = byId.get(item.id);
          if (!process) return;
          if (onSelect) onSelect(process);
          else setPicked(process.id);
        }}
        selectedId={selectedId ?? picked}
        matches={matches && ((item) => { const process = byId.get(item.id); return Boolean(process && matches(process)); })}
        toolbar={toolbar}
        footer={footer}
      />
      {editing ? (
        <ProcessFormDialog key={editing.id} process={editing} projectId={editing.projectId} architectureOptions={options} open onOpenChange={(open) => { if (!open) setEditing(null); }} />
      ) : null}
    </>
  );
}
