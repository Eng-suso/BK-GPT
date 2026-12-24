import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Pencil } from "lucide-react";
import { useNavigate, useNavigationType, useParams, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { ROUTES } from "@/app/routes";
import type { BoardView } from "@/components/canvas/Board";
import { EmptyState, ErrorState } from "@/components/feedback";
import { PageHeader } from "@/components/layout";
import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import { useClientsQuery } from "@/features/clients/api";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";
import { Surface } from "@/ui/surface";
import { useClientProcessesQuery, useMacroProcessesQuery, useMapLayout } from "../api";
import { FlowNote, PassageProof } from "../components/FlowProof";
import { MacroProcessDialog } from "../components/MacroProcessDialog";
import { MacroProcessLinks } from "../components/MacroProcessLinks";
import { MacroProcessMembers } from "../components/MacroProcessMembers";
import { ProcessBoard } from "../components/ProcessBoard";
import { forgetPlace, keepPlace, placeIn } from "../macroPlace";
import { flowInside, macrosAbove, processesInside } from "../macroProcesses";
import { useProcessFlow } from "../processFlow";

/** Un macroprocesso dall'inizio alla fine: la mappa, i processi in ordine e i collegamenti. Da qui si entra in ognuno. */
export function MacroProcessPage(): React.JSX.Element {
  const { clientId = "", macroId = "" } = useParams();
  const { t } = useTranslation("projects");
  const navigate = useNavigate();
  const macros = useMacroProcessesQuery(clientId);
  const processes = useClientProcessesQuery(clientId);
  const macro = macros.data?.find((one) => one.id === macroId);

  if (macros.isPending || processes.isPending) {
    return <div className="flex flex-col gap-4 px-7 py-6 max-sm:px-4" role="status" aria-label={t("macroPage.loading")}><Skeleton className="h-4 w-48" /><Skeleton className="h-7 w-80 max-w-full" /><Skeleton className="h-96 w-full" /></div>;
  }
  // Un aggiornamento non riuscito non toglie la pagina che si sta leggendo.
  if (!macros.data || !processes.data || !macro) {
    const failed = !macros.data || !processes.data;
    return (
      <div className="flex flex-1 items-center justify-center p-4">
        <ErrorState
          title={failed ? undefined : t("macroPage.missing")}
          description={t(failed ? "macroPage.loadError" : "macroPage.missingBody")}
          onRetry={failed ? () => { void macros.refetch(); void processes.refetch(); } : undefined}
          action={<Button variant="ghost" size="sm" onClick={() => navigate(ROUTES.clients.detail(clientId))}>{t("macroPage.toClient")}</Button>}
        />
      </div>
    );
  }
  return <MacroProcessView key={macro.id} macro={macro} macros={macros.data} everyProcess={processes.data} />;
}

/** Chi torna da un processo ritrova la pagina com'era; chi arriva da un'altra parte comincia dall'inizio. */
function useReturn(macroId: string) {
  const [params, setParams] = useSearchParams();
  const returned = useNavigationType() === "POP" || params.has("process");
  const [start] = useState(() => {
    if (!returned) forgetPlace(macroId);
    return placeIn(macroId);
  });
  // L'ultimo processo aperto vale piu' dell'indirizzo, che Indietro riporta com'era prima di aprirlo.
  const [selectedId, setSelectedId] = useState(start.processId ?? params.get("process") ?? undefined);
  const select = useCallback((process: ProjectProcess) => {
    setSelectedId(process.id);
    keepPlace(macroId, { processId: process.id });
    setParams({ process: process.id }, { replace: true });
  }, [macroId, setParams]);
  const keepView = useCallback((view: BoardView | null) => keepPlace(macroId, { view }), [macroId]);
  return { start, selectedId, select, keepView };
}

function MacroProcessView({ macro, macros, everyProcess }: { macro: MacroProcess; macros: MacroProcess[]; everyProcess: ProjectProcess[] }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const navigate = useNavigate();
  const clientId = macro.client_id;
  const client = useClientsQuery().data?.find((one) => one.id === clientId);
  const [editing, setEditing] = useState(false);
  const processes = useMemo(() => processesInside(macros, macro, everyProcess), [macros, macro, everyProcess]);
  const flow = useProcessFlow(clientId, processes);
  const { start, selectedId, select, keepView } = useReturn(macro.id);
  const hrefOf = useCallback((process: ProjectProcess) => flowInside(macro.id, process), [macro.id]);
  const children = macros.filter((one) => one.parent_id === macro.id);
  const page = useRef<HTMLDivElement>(null);
  const listTitle = useId();
  const childrenTitle = useId();

  // Prima della mappa e dei collegamenti la pagina e' piu' corta, e il punto di prima potrebbe non esserci ancora.
  const mapReady = useMapLayout(clientId, "inside").ready;
  const settled = mapReady && !flow.busy && !flow.handoffs.isPending && !flow.links.isPending;
  const restored = useRef(false);
  useEffect(() => {
    if (!settled || restored.current) return;
    // Al fotogramma dopo: la mappa prende la sua altezza con un secondo disegno, e sposterebbe il punto.
    const frame = requestAnimationFrame(() => {
      if (!page.current) return;
      restored.current = true;
      if (start.processId) page.current.querySelector<HTMLElement>(`[data-process="${CSS.escape(start.processId)}"]`)?.focus({ preventScroll: true });
      if (start.top) page.current.scrollTop = start.top;
    });
    return () => cancelAnimationFrame(frame);
  }, [settled, start]);

  return (
    <div ref={page} className="flex h-full min-h-0 min-w-0 flex-col gap-6 overflow-auto bg-card px-7 py-6 max-sm:px-4" onScroll={(event) => { if (event.target === event.currentTarget && (restored.current || !start.top)) keepPlace(macro.id, { top: event.currentTarget.scrollTop }); }}>
      <PageHeader
        breadcrumbs={[
          { label: t("macroPage.clients"), to: ROUTES.clients.list },
          { label: client?.name ?? t("macroPage.client"), to: ROUTES.clients.detail(clientId) },
          ...macrosAbove(macros, macro).map((one) => ({ label: one.name, to: ROUTES.clients.macroProcess(clientId, one.id) })),
          { label: macro.name },
        ]}
        title={macro.name}
        meta={<><span>{macro.owner || t("architecture.noOwner")}</span><span aria-hidden>·</span><span>{t("architecture.processCount", { count: processes.length })}</span></>}
        actions={<Button variant="outline" size="sm" onClick={() => setEditing(true)}><Pencil aria-hidden />{t("macroPage.edit")}</Button>}
      />
      {processes.length ? (
        <>
          <Surface variant="panel" className="shrink-0 overflow-hidden">
            <ProcessBoard
              clientId={clientId}
              view="inside"
              insideId={macro.id}
              label={t("macroPage.map")}
              processes={processes}
              grouping={null}
              passages={flow.passages}
              hrefOf={hrefOf}
              selectedId={selectedId}
              onSelect={select}
              startView={start.view}
              onViewChange={keepView}
              toolbar={<h2 className="text-sm font-semibold">{t("macroPage.map")}</h2>}
              footer={<span className="flex flex-wrap items-center gap-2"><FlowNote state={flow} empty="macroPage.noLinks" /></span>}
            />
          </Surface>
          <section aria-labelledby={listTitle} className="grid shrink-0 gap-3">
            <h2 id={listTitle} className="text-sm font-semibold">{t("macroPage.processes")}</h2>
            <MacroProcessMembers macro={macro} processes={processes} passages={flow.passages} selectedId={selectedId} />
          </section>
        </>
      ) : (
        <EmptyState variant="inline" title={t("macroPage.empty")} action={<Button variant="outline" size="sm" onClick={() => setEditing(true)}>{t("macroPage.addProcesses")}</Button>} />
      )}
      {children.length ? (
        <section aria-labelledby={childrenTitle} className="grid shrink-0 gap-3">
          <h2 id={childrenTitle} className="text-sm font-semibold">{t("macroPage.children")}</h2>
          <MacroProcessLinks macros={macros} shown={children} processes={everyProcess} label={t("macroPage.children")} />
        </section>
      ) : null}
      {processes.length > 1 ? <Surface variant="panel" className="shrink-0 overflow-hidden [&_.passage-list]:border-t-0"><PassageProof clientId={clientId} state={flow} /></Surface> : null}
      {editing ? <MacroProcessDialog clientId={clientId} macro={macro} macros={macros} processes={everyProcess} onClose={() => setEditing(false)} onDeleted={() => navigate(ROUTES.clients.detail(clientId), { replace: true })} /> : null}
    </div>
  );
}
