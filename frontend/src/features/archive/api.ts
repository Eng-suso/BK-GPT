import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import {
  apiArchiveImpactSchema,
  apiArchiveSchema,
  toClient,
  toProcess,
  toProject,
  type ArchiveImpact,
  type Client,
  type Project,
  type ProjectProcess,
} from "@/contracts/workspace";
import { http } from "@/lib/http";
import { clientKeys } from "@/features/clients/api";
import { projectKeys } from "@/features/projects/api";

/**
 * Il ciclo di vita dei record del workspace.
 *
 * Tre operazioni distinte, perche' sono tre decisioni distinte: archiviare
 * chiude un incarico e lo lascia leggibile, ripristinare lo riapre, eliminare
 * lo perde. Prima esisteva solo la creazione, e un cliente concluso restava
 * nell'elenco del lavoro corrente per sempre.
 */

export type RecordKind = "client" | "project" | "process";

const PATHS: Record<RecordKind, string> = {
  client: "clients",
  project: "projects",
  process: "processes",
};

export const archiveKeys = {
  all: ["workspace-archive"] as const,
  impact: (kind: RecordKind, id: string) =>
    ["workspace-impact", kind, id] as const,
};

export type WorkspaceArchive = {
  clients: Client[];
  projects: Project[];
  processes: ProjectProcess[];
};

/** Tutto cio' che e' stato chiuso. */
export function useArchiveQuery(): UseQueryResult<WorkspaceArchive> {
  return useQuery({
    queryKey: archiveKeys.all,
    queryFn: async () => {
      const raw = await http<unknown>("/v1/workspace/archive");
      const parsed = apiArchiveSchema.parse(raw);
      return {
        clients: parsed.clients.map(toClient),
        projects: parsed.projects.map(toProject),
        processes: parsed.processes.map(toProcess),
      };
    },
  });
}

/**
 * Cosa si porta dietro chiudere o eliminare questo record.
 *
 * Il numero lo conosce il database, non la UI: una conferma che dice "3
 * progetti e 5 processi" e' verificabile, "sei sicuro?" no.
 */
async function fetchImpact(kind: RecordKind, id: string): Promise<ArchiveImpact> {
  const raw = await http<unknown>(`/v1/workspace/${PATHS[kind]}/${id}/impact`);
  return apiArchiveImpactSchema.parse(raw);
}

export type ImpactTotal = {
  impact: ArchiveImpact | undefined;
  isLoading: boolean;
  /** Almeno un record non e' stato contato: il totale e' un minimo, non il conto. */
  isError: boolean;
};

/**
 * L'impatto di piu' record, sommato. Ogni record ha la sua query, cosi' la
 * cache e' la stessa del dialog su un solo record.
 */
export function useRecordsImpact(kind: RecordKind, ids: string[]): ImpactTotal {
  return useQueries({
    queries: ids.map((id) => ({
      queryKey: archiveKeys.impact(kind, id),
      queryFn: () => fetchImpact(kind, id),
    })),
    combine: (results) => {
      const loaded = results.flatMap((result) => (result.data ? [result.data] : []));
      const isLoading = results.some((result) => result.isLoading);
      const isError = results.some((result) => result.isError);
      if (isLoading || loaded.length === 0) {
        return { impact: undefined, isLoading, isError };
      }
      const sum = (key: "projects" | "processes" | "sources" | "decisions") =>
        loaded.reduce((total, item) => total + item[key], 0);
      return {
        impact: {
          ...loaded[0],
          projects: sum("projects"),
          processes: sum("processes"),
          sources: sum("sources"),
          decisions: sum("decisions"),
        },
        isLoading,
        isError,
      };
    },
  });
}

function useLifecycleInvalidation() {
  const queryClient = useQueryClient();
  return () => {
    // Chiudere un cliente muove progetti e processi: gli elenchi che li
    // mostrano vanno riletti tutti, non solo quello su cui si e' agito.
    void queryClient.invalidateQueries({ queryKey: clientKeys.all });
    void queryClient.invalidateQueries({ queryKey: projectKeys.all });
    void queryClient.invalidateQueries({ queryKey: archiveKeys.all });
  };
}

export type LifecycleAction = "archive" | "restore" | "delete";

export type LifecycleInput = {
  action: LifecycleAction;
  kind: RecordKind;
  ids: string[];
  reason?: string;
};

export type LifecycleOutcome = {
  done: string[];
  failed: { id: string; cause: unknown }[];
};

function runLifecycle(
  { action, kind, reason }: Omit<LifecycleInput, "ids">,
  id: string,
): Promise<unknown> {
  const base = `/v1/workspace/${PATHS[kind]}/${id}`;
  if (action === "archive") {
    return http(`${base}/archive`, {
      method: "POST",
      body: { reason: reason?.trim() || null },
    });
  }
  if (action === "restore") return http(`${base}/restore`, { method: "POST" });
  // Eliminare e' idempotente sul backend: un record gia' tolto non e' un errore.
  return http(base, { method: "DELETE", admin: true });
}

/**
 * Archivia, ripristina o elimina uno o piu' record dello stesso tipo.
 *
 * Uno alla volta: eliminare un processo cancella anche la sua evidenza nel
 * grafo, e dieci cancellazioni in parallelo caricano il database per niente.
 * Un errore su un record non ferma gli altri: l'esito dice quali sono andati e
 * quali no, cosi' il consulente riprova solo quelli.
 */
export function useRecordLifecycleMutation(): UseMutationResult<
  LifecycleOutcome,
  Error,
  LifecycleInput
> {
  const invalidate = useLifecycleInvalidation();
  return useMutation({
    mutationFn: async ({ ids, ...operation }) => {
      const outcome: LifecycleOutcome = { done: [], failed: [] };
      for (const id of ids) {
        try {
          await runLifecycle(operation, id);
          outcome.done.push(id);
        } catch (cause) {
          outcome.failed.push({ id, cause });
        }
      }
      return outcome;
    },
    onSettled: invalidate,
  });
}
