import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Board, type BoardGroup, type BoardItem } from "@/components/canvas/Board";
import { groupKey, itemKey, type BoardLink, type Boxes } from "@/components/canvas/boardLayout";
import type { ProjectProcess } from "@/contracts/workspace";
import { Skeleton } from "@/ui/skeleton";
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
  hrefOf: (process: ProjectProcess) => string;
  /** Il processo al centro della catena: le posizioni valgono per lui. */
  focusId?: string;
  selectedId?: string;
  onSelect?: (process: ProjectProcess) => void;
  matches?: (process: ProjectProcess) => boolean;
  toolbar?: React.ReactNode;
  footer?: React.ReactNode;
};

const MAX_BOXES = 500;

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
  hrefOf,
  focusId,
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
  const byId = useMemo(() => new Map(processes.map((process) => [process.id, process])), [processes]);

  const { groups, items, links } = useMemo(() => {
    const toneOf = processAreaTones(processes);
    const named = new Map<string, { label: string; count: number }>();
    const items: BoardItem[] = processes.flatMap((process): BoardItem[] => {
      const base = { id: process.id, title: process.name, tone: toneOf(process.processArea), href: hrefOf(process), focus: process.id === focusId };
      const owner = process.owner || t("architecture.noOwner");
      if (grouping === null) {
        const key = focusId ? `i:${focusId}|${process.id}` : itemKey(null, process.id);
        return [{ ...base, key, groupId: null, note: process.processArea || owner }];
      }
      return groupLabels(process, grouping).map((name) => {
        const id = placementKey(name);
        named.set(id, { label: named.get(id)?.label ?? name, count: (named.get(id)?.count ?? 0) + 1 });
        return { ...base, key: itemKey(id, process.id), groupId: id, note: grouping === "macro" ? process.processArea || owner : owner };
      });
    });
    const groups: BoardGroup[] = [...named]
      .map(([id, group]) => ({
        id,
        label: group.label || t(grouping === "area" ? "architecture.unplacedArea" : "architecture.independent"),
        tone: !id ? "neutral" : grouping === "macro" ? "blue" : toneOf(group.label),
        note: String(group.count),
      }))
      // Chi non ha ancora un posto sta per ultimo.
      .sort((a, b) => Number(!a.id) - Number(!b.id) || a.label.localeCompare(b.label));

    const keysOf = new Map<string, string[]>();
    for (const item of items) keysOf.set(item.id, [...(keysOf.get(item.id) ?? []), item.key]);
    const joined = new Map<string, { from: string; to: string; state: Passage["state"]; labels: string[] }>();
    for (const { from: source, to: target, events, state, link } of passages) {
      const [from, to] = [source, target].map((process) => {
        const area = placementKey(process.processArea ?? "");
        return betweenGroups ? (area ? groupKey(area) : undefined) : keysOf.get(process.id)?.[0];
      });
      if (!from || !to || from === to) continue;
      const key = `${from}→${to}`;
      const known = joined.get(key) ?? { from, to, state, labels: [] };
      known.state = weakestState(known.state, state);
      // Nella rete dei processi una freccia vista nei dati dice l'attesa: il nome del passaggio sta nell'elenco sotto.
      const waited = view === "dependencies" && PASSAGE_TONES[state] === "green" && link?.wait ? [formatDuration(link.wait.typical, lang)] : null;
      for (const name of waited ?? (events.length ? events : [t("passages.state.found")])) {
        if (!known.labels.some((label) => placementKey(label) === placementKey(name))) known.labels.push(name);
      }
      joined.set(key, known);
    }
    const links = [...joined.values()].map(({ from, to, state, labels }): BoardLink => ({ from, to, label: labels.join(" · "), tone: PASSAGE_TONES[state] }));
    return { groups, items, links };
  }, [processes, grouping, passages, betweenGroups, hrefOf, focusId, view, lang, t]);

  const options = useMemo(() => {
    const unique = (labels: string[]) => [...new Map(labels.filter(Boolean).map((name) => [placementKey(name), name])).values()].sort();
    return {
      areas: unique(processes.map((process) => process.processArea ?? "")),
      macroProcesses: unique(processes.flatMap((process) => process.macroProcesses ?? [])),
    };
  }, [processes]);

  if (!ready) return <Skeleton className="m-4 h-72" role="status" aria-label={t("architecture.loading")} />;

  const persist = (boxes: Boxes) => {
    const all = Object.keys(boxes).length ? { ...saved, ...boxes } : {};
    save.mutate(Object.keys(all).length > MAX_BOXES ? boxes : all, { onError: () => toast.error(t("architecture.layoutError")) });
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
        focusKey={focusId}
        name={view}
        label={label}
        groups={groups}
        items={items}
        links={links}
        saved={saved}
        onLayoutChange={persist}
        onRenameGroup={
          grouping
            ? (group, next) =>
                rename.mutate(
                  { kind: grouping, current: group.id && group.label, label: next },
                  { onError: () => toast.error(t("architecture.renameError")) },
                )
            : undefined
        }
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
