import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";
import { z } from "zod";

import {
  toApiMilestonePayload,
  toApiProcessPayload,
  toApiProjectPayload,
  toProcess,
  apiMacroProcessSchema,
  apiProcessSchema,
  type MacroProcess,
  type ProcessDraft,
  type ProjectDraft,
  type ProjectProcess,
  apiProjectSchema,
  apiProjectsSchema,
  apiProjectSourcesSchema,
  apiProjectSourceSchema,
  apiSourceClaimsSchema,
  apiClaimRelationsSchema,
  toClaimRelations,
  type ClaimRelation,
  type RelationDecision,
  toSourceClaims,
  apiUploadedSourceSchema,
  apiProjectDecisionsSchema,
  type Milestone,
  toProject,
  toProjectSource,
  toProjectDecision,
  toSourceDocument,
  apiSourceDocumentSchema,
  type SourceDocument,
  type ProjectSource,
  type SourceClaim,
  type SourceRole,
  type SourceUpload,
  type ProjectDecision,
  type ProjectTrackedField,
} from "@/contracts/workspace";
import type { Boxes } from "@/components/canvas/boardLayout";
import { http, httpBlob, httpList } from "@/lib/http";
import type { Project } from "./types";

export const projectKeys = {
  all: ["projects"] as const,
  list: () => [...projectKeys.all] as const,
  detail: (id: string) => [...projectKeys.all, id] as const,
  sources: (id: string) => [...projectKeys.all, id, "sources"] as const,
  // Sotto `projects` e finisce in `sources`: `invalidateEverySourcesList` la vede.
  clientSources: (clientId: string) => [...projectKeys.all, "client", clientId, "sources"] as const,
  clientProcesses: (clientId: string) => [...projectKeys.all, "client", clientId, "processes"] as const,
  macroProcesses: (clientId: string) => [...projectKeys.all, "client", clientId, "macro-processes"] as const,
  mapLayout: (clientId: string) => [...projectKeys.all, "client", clientId, "map-layout"] as const,
  sourceClaims: (sourceId: string) => [...projectKeys.all, "source", sourceId, "claims"] as const,
  sourceRelations: (sourceId: string) => [...projectKeys.all, "source", sourceId, "relations"] as const,
  sourceDocument: (sourceId: string) =>
    [...projectKeys.all, "source", sourceId, "document"] as const,
  decisions: (id: string) => [...projectKeys.all, id, "decisions"] as const,
};

/** Le righe arrivate e quante ne esistono: la lista ha un tetto (B12). */
export type ProjectsPage = { rows: Project[]; total: number | null };

/**
 * Una sola richiesta, due viste: chi vuole solo l'elenco lo ottiene con
 * `select`, chi deve dire che l'elenco e' tagliato legge anche il conteggio.
 */
function projectsPageOptions() {
  return {
    queryKey: projectKeys.list(),
    queryFn: async (): Promise<ProjectsPage> => {
      const page = await httpList<unknown>("/v1/workspace/projects");
      return { rows: apiProjectsSchema.parse(page.rows).map(toProject), total: page.total };
    },
  };
}

export function useProjectsQuery(): UseQueryResult<Project[]> {
  return useQuery({ ...projectsPageOptions(), select: (page: ProjectsPage) => page.rows });
}

/** Come sopra, ma con il conteggio: serve a dire che l'elenco e' tagliato. */
export function useProjectsPageQuery(): UseQueryResult<ProjectsPage> {
  return useQuery(projectsPageOptions());
}

export function useClientProcessesQuery(clientId: string, enabled = true): UseQueryResult<ProjectProcess[]> {
  return useQuery({
    queryKey: projectKeys.clientProcesses(clientId),
    enabled: Boolean(clientId) && enabled,
    queryFn: async () => {
      const raw = await http<unknown>(`/v1/workspace/clients/${encodeURIComponent(clientId)}/processes`);
      return z.array(apiProcessSchema).parse(raw).map(toProcess);
    },
  });
}

/** I macroprocessi dell'azienda, ognuno seguito da quelli che contiene. */
export function useMacroProcessesQuery(clientId: string, enabled = true): UseQueryResult<MacroProcess[]> {
  return useQuery({
    queryKey: projectKeys.macroProcesses(clientId),
    enabled: Boolean(clientId) && enabled,
    queryFn: async () =>
      z.array(apiMacroProcessSchema).parse(await http<unknown>(`/v1/workspace/clients/${encodeURIComponent(clientId)}/macro-processes`)),
  });
}

/** Solo i campi che cambiano: quelli assenti restano come sono. */
export type MacroProcessChange = Partial<Pick<MacroProcess, "name" | "owner" | "parent_id" | "process_ids">> & {
  position?: number;
  /** L'elenco da cui si e' partiti: se intanto un altro l'ha cambiato il server rifiuta invece di perderlo. */
  previous_process_ids?: string[];
};

/** Crea un macroprocesso, o cambia quello con questo `id`. */
export function useSaveMacroProcessMutation(clientId: string): UseMutationResult<MacroProcess, Error, { id?: string; change: MacroProcessChange }> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, change }) => apiMacroProcessSchema.parse(await http<unknown>(
      id ? `/v1/workspace/macro-processes/${id}` : `/v1/workspace/clients/${encodeURIComponent(clientId)}/macro-processes`,
      { method: id ? "PATCH" : "POST", body: change },
    )),
    // I processi mostrano i nomi dei loro macroprocessi: si rileggono insieme.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: projectKeys.all }),
  });
}

/** `onDeleted` arriva prima di rileggere gli elenchi: chi sta sulla sua pagina ne esce senza vederla sparire. */
export function useDeleteMacroProcessMutation(onDeleted?: () => void): UseMutationResult<void, Error, string> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id) => { await http<unknown>(`/v1/workspace/macro-processes/${id}`, { method: "DELETE" }); },
    onSuccess: () => {
      onDeleted?.();
      return queryClient.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}

/**
 * Fetches a project by ID.
 *
 * @param id - The project identifier
 * @param options - `enabled: false` keeps the query idle until an id exists
 * @returns The project query result
 */
export function useProjectQuery(
  id: string,
  options: { enabled?: boolean } = {},
): UseQueryResult<Project> {
  return useQuery({
    queryKey: projectKeys.detail(id),
    // Un id vuoto diventerebbe `GET /projects/`: nessun chiamante lo vuole.
    enabled: Boolean(id) && (options.enabled ?? true),
    queryFn: async () => {
      const raw = await http<unknown>(`/v1/workspace/projects/${id}`);
      return toProject(apiProjectSchema.parse(raw));
    },
  });
}

/**
 * Creates a project from a project draft.
 *
 * @param draft - The project details to submit
 * @returns The created project
 */
export function useCreateProjectMutation(): UseMutationResult<
  Project,
  Error,
  ProjectDraft
> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (draft: ProjectDraft) => {
      const raw = await http<unknown>("/v1/workspace/projects", {
        method: "POST",
        body: toApiProjectPayload(draft),
      });
      return toProject(apiProjectSchema.parse(raw));
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
      // Il conteggio progetti vive sulla riga cliente.
      void queryClient.invalidateQueries({ queryKey: ["clients"] });
    },
  });
}

/**
 * Provides a mutation for updating an existing project from a draft.
 *
 * @returns The mutation result for updating a project.
 */
export function useUpdateProjectMutation(): UseMutationResult<
  Project,
  Error,
  { id: string; draft: ProjectDraft }
> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, draft }) => {
      const raw = await http<unknown>(`/v1/workspace/projects/${id}`, {
        method: "PATCH",
        body: toApiProjectPayload(draft),
      });
      return toProject(apiProjectSchema.parse(raw));
    },
    onSuccess: (project) => {
      queryClient.setQueryData(projectKeys.detail(project.id), project);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
      void queryClient.invalidateQueries({ queryKey: ["clients"] });
    },
  });
}

/** I campi che una sezione del progetto puo' scrivere da sola. */
export type ProjectFields = Partial<{
  objective: string;
  lead: string;
  start_date: string;
  end_date: string;
  phase: string;
  status: string;
  progress: number;
  next_step: string;
  open_issues: string[];
  deliverables: string[];
  milestones: Record<string, unknown>[];
  /** Campi che tornano a DeliR dopo essere stati fissati a mano. */
  release: ProjectTrackedField[];
}>;

/** Scrive solo i campi toccati: il resto del record non viaggia e non si sovrascrive. */
export function useUpdateProjectFieldsMutation(projectId: string): UseMutationResult<Project, Error, ProjectFields> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (fields: ProjectFields) => {
      const raw = await http<unknown>(`/v1/workspace/projects/${projectId}`, { method: "PATCH", body: fields });
      return toProject(apiProjectSchema.parse(raw));
    },
    onSuccess: (project) => {
      queryClient.setQueryData(projectKeys.detail(project.id), project);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
      void queryClient.invalidateQueries({ queryKey: ["clients"] });
    },
  });
}

/**
 * Writes the project's milestone list with the state of each entry.
 *
 * Separate from `useUpdateProjectMutation`, which carries a whole draft: marking
 * a milestone reached touches one field and must not resend the rest of the
 * record from a view that may be a few seconds stale.
 *
 * @param projectId - The project whose milestones are written
 * @returns The mutation writing the milestone list
 */
export function useSetProjectMilestonesMutation(projectId: string) {
  const update = useUpdateProjectFieldsMutation(projectId);
  return {
    isPending: update.isPending,
    mutate: (milestones: Milestone[], options?: { onSuccess?: () => void; onError?: () => void }) =>
      update.mutate({ milestones: toApiMilestonePayload(milestones) }, options),
  };
}

/**
 * Creates a process within a project.
 *
 * @param projectId - The ID of the project that will contain the process
 * @returns The created project process
 */
export function useCreateProcessMutation(
  projectId: string,
): UseMutationResult<ProjectProcess, Error, ProcessDraft> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (draft: ProcessDraft) => {
      const raw = await http<unknown>(
        `/v1/workspace/projects/${projectId}/processes`,
        { method: "POST", body: toApiProcessPayload(draft) },
      );
      return toProcess(apiProcessSchema.parse(raw));
    },
    onSuccess: () => {
      // Il progetto porta i suoi processi e il loro conteggio.
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}

/**
 * Updates an existing project process from a draft.
 *
 * @param id - The process identifier and update payload.
 * @param draft - The process fields to update.
 * @returns The updated project process.
 */
export function useUpdateProcessMutation(): UseMutationResult<
  ProjectProcess,
  Error,
  { id: string; draft: ProcessDraft }
> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, draft }) => {
      const raw = await http<unknown>(`/v1/workspace/processes/${id}`, {
        method: "PATCH",
        body: toApiProcessPayload(draft),
      });
      return toProcess(apiProcessSchema.parse(raw));
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}

function withPatch(process: ProjectProcess, id: string, patch: Partial<ProjectProcess>): ProjectProcess {
  return process.id === id ? { ...process, ...patch } : process;
}

/**
 * Cambia un processo dalla lavagna: nome, area, macroprocessi.
 *
 * Lo schermo cambia subito: un riquadro lasciato in un'altra area non deve
 * tornare indietro mentre il server risponde.
 */
export function usePatchProcessMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, patch }: { id: string; patch: Partial<Pick<ProjectProcess, "name" | "processArea" | "macroProcesses">> }) => {
      const body = { name: patch.name, process_area: patch.processArea, macro_processes: patch.macroProcesses };
      const raw = await http<unknown>(`/v1/workspace/processes/${encodeURIComponent(id)}`, { method: "PATCH", body });
      return toProcess(apiProcessSchema.parse(raw));
    },
    onMutate: async ({ id, patch }) => {
      await queryClient.cancelQueries({ queryKey: projectKeys.all });
      queryClient.setQueriesData<ProjectProcess[]>(
        { predicate: (query) => query.queryKey[1] === "client" && query.queryKey.at(-1) === "processes" },
        (processes) => processes?.map((process) => withPatch(process, id, patch)),
      );
      queryClient.setQueriesData<Project>(
        { predicate: (query) => query.queryKey[0] === projectKeys.all[0] && query.queryKey.length === 2 },
        (project) => project && { ...project, processItems: project.processItems.map((process) => withPatch(process, id, patch)) },
      );
    },
    // La disposizione si salva a parte nello stesso gesto: rileggerla qui potrebbe
    // riportare quella di prima.
    onSettled: () => queryClient.invalidateQueries({ queryKey: projectKeys.all, predicate: (query) => query.queryKey.at(-1) !== "map-layout" }),
  });
}

/** Rinomina un'area o un macroprocesso su tutti i processi del cliente. */
export function useRenameProcessGroupMutation(clientId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { kind: "area" | "macro"; current: string; label: string }) =>
      http<unknown>(`/v1/workspace/clients/${encodeURIComponent(clientId)}/process-groups/rename`, { method: "POST", body }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: projectKeys.all }),
  });
}

export type MapView = "area" | "macro" | "dependencies" | "map" | "chain" | "inside";
type MapViews = Partial<Record<MapView, Boxes>>;

const boxSchema = z.object({ x: z.number(), y: z.number(), w: z.number(), h: z.number() });
export const apiMapLayoutSchema = z.object({ views: z.record(z.string(), z.record(z.string(), boxSchema)) });

/** Dove il consulente ha messo i riquadri: vale per tutto il cliente, su ogni computer. */
export function useMapLayout(clientId: string, view: MapView) {
  const queryClient = useQueryClient();
  const key = projectKeys.mapLayout(clientId);
  const path = `/v1/workspace/clients/${encodeURIComponent(clientId)}/map-layout`;
  const query = useQuery({
    queryKey: key,
    enabled: Boolean(clientId),
    queryFn: async (): Promise<MapViews> => apiMapLayoutSchema.parse(await http<unknown>(path)).views,
  });
  const save = useMutation({
    // Uno alla volta e in ordine: due gesti ravvicinati non si scavalcano.
    scope: { id: `map-layout-${clientId}` },
    mutationFn: async (boxes: Boxes) =>
      apiMapLayoutSchema.parse(await http<unknown>(path, { method: "PUT", body: { view, boxes } })).views,
    onMutate: async (boxes) => {
      await queryClient.cancelQueries({ queryKey: key });
      queryClient.setQueryData<MapViews>(key, (views) => ({ ...views, [view]: boxes }));
    },
    onError: () => queryClient.invalidateQueries({ queryKey: key }),
  });
  return { ready: !query.isPending, saved: query.data?.[view], save };
}

/**
 * Fetches the sources associated with a project.
 *
 * @param id - The project identifier
 * @returns The project's sources
 */
export function useProjectSourcesQuery(
  id: string,
  options: { enabled?: boolean } = {},
): UseQueryResult<ProjectSource[]> {
  return useQuery({
    queryKey: projectKeys.sources(id),
    // Un id vuoto diventerebbe `GET /projects/`: nessun chiamante lo vuole.
    enabled: Boolean(id) && (options.enabled ?? true),
    queryFn: async () => {
      const raw = await http<unknown>(`/v1/workspace/projects/${id}/sources`);
      return apiProjectSourcesSchema.parse(raw).map(toProjectSource);
    },
    refetchInterval: refetchWhileReading,
  });
}

/**
 * Un file caricato viene letto dal worker dopo la risposta: finche' una fonte
 * e' in lettura la lista si aggiorna da sola, poi smette. Anche mentre DeliR
 * estrae le affermazioni: il dettaglio della fonte le mostra appena ci sono.
 */
function refetchWhileReading(query: { state: { data?: ProjectSource[] } }): number | false {
  return query.state.data?.some(
    (source) =>
      source.acquisitionStatus === "pending" ||
      source.claimsStatus === "pending" ||
      source.reconcileStatus === "pending",
  )
    ? 1500
    : false;
}

/** Le fonti caricate per tutto il cliente (P1.16): solo le sue, senza quelle dei progetti. */
export function useClientSourcesQuery(clientId: string): UseQueryResult<ProjectSource[]> {
  return useQuery({
    queryKey: projectKeys.clientSources(clientId),
    enabled: clientId !== "",
    queryFn: async () => {
      const raw = await http<unknown>(`/v1/workspace/clients/${clientId}/sources`);
      return apiProjectSourcesSchema.parse(raw).map(toProjectSource);
    },
    refetchInterval: refetchWhileReading,
  });
}

export type UploadedSource = ProjectSource & {
  /** `false`: lo stesso file c'era gia' tra le Fonti. */
  created: boolean;
  /** I ruoli che il nome e il formato suggeriscono; `null` se non dicono niente. */
  suggestedRoles: SourceRole[] | null;
};

export function useUploadProjectSourceMutation(
  projectId: string,
): UseMutationResult<UploadedSource, Error, SourceUpload> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, roles, retention, scopes }) => {
      const body = sourceUploadForm({ file, roles, retention, scopes });
      const raw = await http<unknown>(
        `/v1/workspace/projects/${projectId}/sources/upload`,
        { method: "POST", body },
      );
      const parsed = apiUploadedSourceSchema.parse(raw);
      return {
        ...toProjectSource(parsed),
        created: parsed.created,
        suggestedRoles: parsed.suggested_roles,
      };
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: projectKeys.sources(projectId) });
      void queryClient.invalidateQueries({ queryKey: projectKeys.detail(projectId) });
    },
  });
}

/**
 * Conferma un file caricato come evidenza del processo.
 *
 * Il testo estratto da un parser non e' ancora una fonte che il consulente ha
 * fatto propria: entra nel registro dell'evidenza solo da qui.
 */
export function useVerifyProjectSourceMutation(
  projectId: string,
): UseMutationResult<ProjectSource, Error, string> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (sourceId) => {
      const raw = await http<unknown>(`/v1/workspace/sources/${sourceId}/verify`, {
        method: "POST",
      });
      return toProjectSource(apiProjectSourceSchema.parse(raw));
    },
    onSuccess: (source) => {
      // Una fonte del cliente sta nelle Fonti di ogni suo progetto.
      if (source.projectId === null) invalidateEverySourcesList(queryClient);
      else void queryClient.invalidateQueries({ queryKey: projectKeys.sources(projectId) });
    },
  });
}

/**
 * Carica un file per tutto il cliente (P1.16): appartiene al cliente e compare
 * nelle Fonti di ogni suo progetto. Per questo si rileggono le Fonti di tutti
 * i progetti in cache, non solo quelle del progetto aperto.
 */
export function useUploadClientSourceMutation(
  clientId: string,
): UseMutationResult<UploadedSource, Error, Omit<SourceUpload, "scopes">> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, roles, retention }) => {
      const body = sourceUploadForm({ file, roles, retention, scopes: [] });
      const raw = await http<unknown>(`/v1/workspace/clients/${clientId}/sources/upload`, {
        method: "POST",
        body,
      });
      const parsed = apiUploadedSourceSchema.parse(raw);
      return {
        ...toProjectSource(parsed),
        created: parsed.created,
        suggestedRoles: parsed.suggested_roles,
      };
    },
    onSuccess: () => invalidateEverySourcesList(queryClient),
  });
}

/** Rilegge le Fonti di ogni progetto in cache: una fonte del cliente sta in tutte. */
export function invalidateEverySourcesList(queryClient: QueryClient): void {
  void queryClient.invalidateQueries({
    predicate: (query) =>
      query.queryKey[0] === projectKeys.all[0] && query.queryKey.at(-1) === "sources",
  });
}

export function sourceUploadForm({ file, roles, retention, scopes }: SourceUpload): FormData {
  const body = new FormData();
  body.append("file", file);
  body.append("roles", JSON.stringify(roles));
  body.append("retention", retention);
  body.append("scopes", JSON.stringify(scopes));
  return body;
}

/**
 * Scarta un file caricato e non ancora confermato come evidenza.
 *
 * E' la regola della card del composer: un file nuovo tolto prima dell'invio
 * non resta tra le Fonti.
 */
/** Cambia a cosa serve una fonte: la stessa fonte, un altro attributo. */
export async function updateSourceRoles(sourceId: string, roles: SourceRole[]): Promise<ProjectSource> {
  const raw = await http<unknown>(`/v1/workspace/sources/${sourceId}`, {
    method: "PATCH",
    body: { roles },
  });
  return toProjectSource(apiProjectSourceSchema.parse(raw));
}

export async function discardSource(sourceId: string): Promise<void> {
  await http<unknown>(`/v1/workspace/sources/${sourceId}`, { method: "DELETE" });
}

export function downloadSourceOriginal(sourceId: string): Promise<Blob> {
  return httpBlob(`/v1/workspace/sources/${sourceId}/original`);
}

/**
 * Fetches one source with its summary and its full text.
 *
 * Only runs when a source is actually open: a transcript is not something to
 * prefetch for every row of the list.
 *
 * @param sourceId - The source to read, or null when none is open
 * @returns The source document
 */
export function useSourceDocumentQuery(
  sourceId: string | null,
  acquisitionStatus: string | null = null,
): UseQueryResult<SourceDocument> {
  return useQuery({
    // Lo stato fa parte della chiave: quando la lettura finisce, il testo
    // aperto si ricarica invece di restare quello vuoto di prima.
    queryKey: [...projectKeys.sourceDocument(sourceId ?? ""), acquisitionStatus],
    enabled: sourceId !== null,
    queryFn: async () => {
      const raw = await http<unknown>(
        `/v1/workspace/sources/${sourceId}/document`,
      );
      return toSourceDocument(apiSourceDocumentSchema.parse(raw));
    },
  });
}

/**
 * Le affermazioni di una fonte, quando l'estrazione e' finita.
 *
 * Lo stato fa parte della chiave: quando l'estrazione passa a `done` la lista
 * si ricarica invece di restare quella vuota di prima.
 */
export function useSourceClaimsQuery(
  sourceId: string | null,
  claimsStatus: string | null,
): UseQueryResult<SourceClaim[]> {
  return useQuery({
    queryKey: [...projectKeys.sourceClaims(sourceId ?? ""), claimsStatus],
    enabled: sourceId !== null && claimsStatus === "done",
    queryFn: async () => {
      const raw = await http<unknown>(`/v1/workspace/sources/${sourceId}/claims`);
      return toSourceClaims(apiSourceClaimsSchema.parse(raw));
    },
  });
}

/**
 * Le affermazioni di una fonte che altri file confermano o contraddicono.
 *
 * Una relazione puo' nascere anche dal confronto di un altro file, arrivato
 * dopo: per questo la lista si rilegge ogni volta che il dettaglio si apre.
 */
export function useSourceRelationsQuery(
  sourceId: string | null,
  reconcileStatus: string | null,
): UseQueryResult<ClaimRelation[]> {
  return useQuery({
    queryKey: [...projectKeys.sourceRelations(sourceId ?? ""), reconcileStatus],
    enabled: sourceId !== null && (reconcileStatus === "done" || reconcileStatus === "failed"),
    staleTime: 0,
    refetchOnMount: "always",
    queryFn: async () => {
      const raw = await http<unknown>(`/v1/workspace/sources/${sourceId}/relations`);
      return toClaimRelations(apiClaimRelationsSchema.parse(raw));
    },
  });
}

/**
 * Quale delle due versioni vale; `null` annulla la scelta.
 *
 * Cambia cio' che si legge altrove (l'altra fonte, le affermazioni, i parametri della
 * simulazione): si rilegge tutto il progetto, non solo questo confronto.
 */
export function useDecideRelation(relation: ClaimRelation) {
  const client = useQueryClient();
  const path = `/v1/workspace/sources/${encodeURIComponent(relation.claim.sourceId)}/relations/${relation.id}/decision`;
  return useMutation({
    mutationFn: (decision: RelationDecision | null) =>
      http<unknown>(path, decision ? { method: "PUT", body: decision } : { method: "DELETE" }),
    onSuccess: () => client.invalidateQueries({ queryKey: projectKeys.all }),
  });
}

export function useProjectDecisionsQuery(
  id: string,
): UseQueryResult<ProjectDecision[]> {
  return useQuery({
    queryKey: projectKeys.decisions(id),
    queryFn: async () => {
      const raw = await http<unknown>(`/v1/workspace/projects/${id}/decisions`);
      return apiProjectDecisionsSchema.parse(raw).map(toProjectDecision);
    },
  });
}
