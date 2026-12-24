import { useCallback, useMemo, useState } from "react";
import { Plus, Search } from "lucide-react";
import { useTranslation } from "react-i18next";

import { ROUTES } from "@/app/routes";
import { EmptyState, ErrorState } from "@/components/feedback";
import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Input } from "@/ui/input";
import { Skeleton } from "@/ui/skeleton";
import { withoutDivided } from "@/features/process/split/splitPlan";
import { useClientProcessesQuery, useMacroProcessesQuery } from "../api";
import { placementKey } from "../processPlacement";
import { useProcessBoundaries } from "../processHandoffs";
import { usePassages } from "../processLinks";
import { MacroProcessDialog } from "./MacroProcessDialog";
import { PassageLegend } from "./ProcessPassages";
import { ProcessBoard } from "./ProcessBoard";

type View = "area" | "macro";
const NONE: ProjectProcess[] = [];
const NO_MACROS: MacroProcess[] = [];

/** Tutti i processi del cliente, per area o per macroprocesso, su una lavagna. */
export function CompanyProcessLandscape({ clientId, view }: { clientId: string; view: View }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const query = useClientProcessesQuery(clientId);
  const [filter, setFilter] = useState("");
  const byMacro = view === "macro";
  const macroQuery = useMacroProcessesQuery(clientId, byMacro);
  // `null` = chiuso, "new" = uno nuovo.
  const [editing, setEditing] = useState<MacroProcess | "new" | null>(null);
  const everyProcess = query.data ?? NONE;
  const processes = useMemo(() => withoutDivided(everyProcess), [everyProcess]);
  const macros = macroQuery.data ?? NO_MACROS;
  const { boundaries, busy, failed } = useProcessBoundaries(view === "area" ? processes : NONE);
  const { passages } = usePassages(view === "area" ? clientId : "", processes, boundaries);
  const flowOf = useCallback((process: ProjectProcess) => ROUTES.projects.process(process.projectId, process.id) + "?view=canvas", []);

  if (query.isPending || (byMacro && macroQuery.isPending)) {
    return (
      <div className="grid gap-3 p-4 sm:grid-cols-3" role="status" aria-label={t("architecture.loading")}>
        {[1, 2, 3].map((key) => <Skeleton className="h-24" key={key} />)}
      </div>
    );
  }
  if (query.isError || (byMacro && macroQuery.isError)) return <div className="p-4"><ErrorState description={t("architecture.landscapeError")} onRetry={() => { void query.refetch(); if (byMacro) void macroQuery.refetch(); }} /></div>;

  const create = byMacro ? (
    <Button type="button" variant="outline" className="h-9" onClick={() => setEditing("new")}><Plus aria-hidden />{t("architecture.macro.new")}</Button>
  ) : null;
  const dialog = editing ? (
    <MacroProcessDialog clientId={clientId} macro={editing === "new" ? null : editing} macros={macros} processes={everyProcess} onClose={() => setEditing(null)} />
  ) : null;
  if (!processes.length && !macros.length) {
    return <div className="p-4"><EmptyState variant="inline" title={t(byMacro ? "architecture.macro.empty" : "architecture.empty")} action={create} />{dialog}</div>;
  }

  const needle = placementKey(filter);
  const matches = (process: ProjectProcess) =>
    [process.name, process.processArea, process.projectName, process.owner, ...(process.macroProcesses ?? [])].some(
      (value) => value && placementKey(value).includes(needle),
    );
  const crossing = passages.filter(({ from, to }) => {
    const [source, target] = [from, to].map((process) => placementKey(process.processArea ?? ""));
    return source && target && source !== target;
  });
  const note = view === "macro" ? null : busy ? "loading" : failed ? "partial" : null;

  return (
    <>
      <ProcessBoard
        key={view}
        clientId={clientId}
        view={view}
        label={t(view === "area" ? "architecture.areas" : "architecture.macros")}
        processes={processes}
        grouping={view}
        passages={passages}
        betweenGroups
        macros={macros}
        onEditMacro={byMacro ? setEditing : undefined}
        hrefOf={flowOf}
        matches={needle ? matches : undefined}
        toolbar={
          <div className="flex flex-wrap items-center gap-2">
            {create}
            <div className="relative w-full sm:max-w-60">
              <Search aria-hidden className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input className="h-9 ps-9" type="search" value={filter} onChange={(event) => setFilter(event.target.value)} aria-label={t("architecture.searchLandscape")} placeholder={t("architecture.searchLandscape")} />
            </div>
            {needle && !processes.some(matches) ? <p role="status" className="text-xs text-muted-foreground">{t("architecture.noSearch")}</p> : null}
          </div>
        }
        footer={
          <span className="flex flex-wrap items-center gap-2">
            {note ? <span role={note === "loading" ? "status" : undefined}>{t(`architecture.${note}`)}</span> : null}
            <PassageLegend passages={crossing} />
            <Badge variant="outline">{t("architecture.processCount", { count: processes.length })}</Badge>
          </span>
        }
      />
      {dialog}
    </>
  );
}
