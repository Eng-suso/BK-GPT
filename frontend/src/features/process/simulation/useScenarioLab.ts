import React from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { HttpError } from "@/lib/http";

import { useBpmnModelQuery } from "../api";
import {
  getProsimosSimulationRun,
  fetchScenarioTemplate,
  fetchSimulationClaims,
  fetchSimulationParameters,
  runProsimosSimulation,
  runSensitivityStudy,
} from "./simulationApi";
import type { ScenarioTemplate, SimulationClaims, SimulationParameters, SimulationRun } from "./simulationTypes";
import type { MeasuredParameters } from "./eventlog/eventLogTypes";
import { useMeasuredParameters } from "./eventlog/useEventLogImport";
import { prefillDraft, prefillMeasured, suggestionKey } from "./parameterReview";
import {
  loadScenarioDraft,
  parseScenarioDraft,
  saveScenarioDraft,
  scenarioParameterIssues,
  scenarioToInput,
  scenarioResourceIssues,
  seedDraftFromTemplate,
  type ScenarioDraft,
} from "./simulationScenario";
import { diffScenario } from "./scenarioPatch";
import { answeredIds, drawingReference, newElements, seedOnDrawing } from "./proposalScenario";
import {
  createWorkspaceScenario,
  deleteScenarioOutcome,
  deleteWorkspaceScenario,
  fetchScenarioWorkspace,
  putScenarioBaseline,
  putScenarioOutcome,
  scenarioDisplayName,
  scenarioRef,
  updateWorkspaceScenario,
  WORKSPACE_SEED_MAX,
  workspaceScenarios,
  type ScenarioOutcomeInput,
  type ScenarioWorkspace,
  type WorkspaceScenario,
} from "./scenarioWorkspace";
import { resolveActiveRun, useSimulationSection } from "./useSimulationSection";
import { useInputConfidence } from "./useInputConfidence";
import type { InputConfidence } from "./simulationProvenance";
import type { SensitivityFactor } from "./sensitivity";
import type { ScenarioProvenance } from "./simulationTypes";

const POLL_INTERVAL_MS = 2000;
const POLL_TIMEOUT_MS = 15 * 60 * 1000;
/** Una modifica nel pannello si salva sul workspace dopo questa pausa. */
const SAVE_DELAY_MS = 600;
const delay = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** Un AS-IS creato dalla bozza locale una volta sola, anche con piu' pannelli aperti. */
const bootstrapping = new Set<string>();
/** Le proposte già inserite in questa pagina: due pannelli aperti non le salvano due volte. */
const prefilled = new Set<string>();

export type ScenarioLab = {
  bpmnModelId: string;
  /** Il disegno dello scenario scelto: quello di oggi, o quello della sua proposta To-Be. */
  bpmnXml: string | null;
  template: ScenarioTemplate | null;
  /** M7: le attivita' e le scelte del disegno di uno scenario; null finche' non arrivano. */
  templateOf: (scenario: WorkspaceScenario | null) => ScenarioTemplate | null;
  /** M7: gli elementi che oggi non esistono: il loro valore si cambia, non si toglie. */
  addedElements: (scenario: WorkspaceScenario) => Set<string>;
  templateLoading: boolean;
  /** SIM-07: le affermazioni dei file proposte come fonte; null finche' non arrivano. */
  claims: SimulationClaims | null;
  /** I valori letti in interviste e documenti, per l'AS-IS; null finché non arrivano o per un'alternativa. */
  parameters: SimulationParameters | null;
  parametersLoading: boolean;
  /** I valori misurati sull'ultimo event log del processo, per l'AS-IS. */
  measured: MeasuredParameters | null;
  draft: ScenarioDraft;
  updateDraft: (next: ScenarioDraft) => void;
  provenance: ScenarioProvenance | null;
  confidence: InputConfidence;
  activeRun: SimulationRun | null;
  isRunning: boolean;
  isPending: boolean;
  error: string | null;
  handleRun: () => Promise<void>;
  /** SIM-25: il run centrale e due varianti per ogni ipotesi incerta. */
  handleSensitivity: (factors: SensitivityFactor[]) => Promise<void>;
  /** SIM-14: il workspace AS-IS | A | B | C e lo scenario che il pannello modifica. */
  workspace: ScenarioWorkspace | null;
  workspaceError: string | null;
  selectedScenario: WorkspaceScenario | null;
  selectScenario: (id: number | null) => void;
  /** L'AS-IS con i default del template: il riferimento delle modifiche di ogni scenario. */
  baselineDraft: ScenarioDraft | null;
  isSaving: boolean;
  createScenario: (name: string, from?: WorkspaceScenario) => Promise<WorkspaceScenario | null>;
  /** M7: lo scenario che simula il disegno di una proposta To-Be. */
  createFromProposal: (name: string, proposalId: string, patch: WorkspaceScenario["patch"]) => Promise<WorkspaceScenario | null>;
  deleteScenario: (scenario: WorkspaceScenario) => Promise<boolean>;
  /** Toglie una modifica dallo scenario: per quel punto torna come l'AS-IS. */
  revertChange: (scenario: WorkspaceScenario, index: number) => Promise<void>;
  /** SIM-28: registra (o, con ``null``, toglie) l'esito osservato di un'alternativa implementata. */
  recordOutcome: (scenario: WorkspaceScenario, body: ScenarioOutcomeInput | null) => Promise<boolean>;
  newSeed: () => Promise<void>;
  /** Avvia uno scenario del workspace, con il seed comune. */
  runScenario: (scenario: WorkspaceScenario) => Promise<boolean>;
  /** Il motivo per cui uno scenario non puo' partire, o null. */
  scenarioBlocker: (scenario: WorkspaceScenario) => string | null;
  /** La bozza di uno scenario del workspace, con le modifiche non ancora salvate. */
  draftOf: (scenario: WorkspaceScenario) => ScenarioDraft;
};

/**
 * The shared scenario workbench: the workspace scenarios (SIM-14), the draft of
 * the selected one, the element template, the input-confidence roll-up and the
 * run+poll machinery. Panoramica and the scenario builder both drive the same
 * lab so a run launched from either shows up everywhere without a reload.
 */
export function useScenarioLab(): ScenarioLab {
  const { t } = useTranslation("process");
  const queryClient = useQueryClient();
  const { process, processId, runs: sectionRuns, refetchRuns, activeRunId, selectRun } = useSimulationSection();
  const bpmnModelId = process.bpmnModelId;
  const [params, setParams] = useSearchParams();

  const modelQuery = useBpmnModelQuery(bpmnModelId);
  const asIsXml = modelQuery.data?.xml ?? null;

  const [pickedRunId, setPickedRunId] = React.useState<number | null>(null);
  const [polledRun, setPolledRun] = React.useState<SimulationRun | null>(null);
  const [isRunning, setIsRunning] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const mountedRef = React.useRef(true);

  React.useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const activeRun: SimulationRun | null = React.useMemo(() => {
    if (polledRun && (activeRunId == null || polledRun.id === activeRunId)) return polledRun;
    if (activeRunId == null && pickedRunId != null) {
      return sectionRuns.find((r) => r.id === pickedRunId) ?? null;
    }
    return resolveActiveRun(sectionRuns, activeRunId != null ? String(activeRunId) : undefined);
  }, [polledRun, pickedRunId, sectionRuns, activeRunId]);

  // Finche' il workspace non risponde il pannello lavora sulla bozza del browser.
  const [storedDraft, setStoredDraft] = React.useState<ScenarioDraft>(() =>
    loadScenarioDraft(bpmnModelId),
  );

  const templateQuery = useQuery<ScenarioTemplate>({
    queryKey: ["workspace", "simulation-template", bpmnModelId],
    queryFn: () => fetchScenarioTemplate(bpmnModelId, null),
    enabled: asIsXml !== null,
    staleTime: 60_000,
  });
  const asIsTemplate = templateQuery.data ?? null;
  // SIM-07: proposte di fonti dai file del cliente. Un errore qui non blocca lo scenario.
  const claimsQuery = useQuery<SimulationClaims>({
    queryKey: ["workspace", "simulation-claims", bpmnModelId],
    queryFn: () => fetchSimulationClaims(bpmnModelId, null),
    enabled: asIsXml !== null,
    staleTime: 60_000,
  });

  // I valori che interviste e documenti dicono già. Un errore qui non blocca lo scenario.
  const parametersQuery = useQuery<SimulationParameters>({
    queryKey: ["workspace", "simulation-parameters", bpmnModelId],
    queryFn: () => fetchSimulationParameters(bpmnModelId),
    enabled: asIsXml !== null,
    staleTime: 60_000,
    retry: false,
  });

  // --- SIM-14: il workspace degli scenari -----------------------------------
  const workspaceKey = React.useMemo(() => ["workspace", "simulation-scenarios", bpmnModelId], [bpmnModelId]);
  const workspaceQuery = useQuery<ScenarioWorkspace>({
    queryKey: workspaceKey,
    queryFn: () => fetchScenarioWorkspace(bpmnModelId),
    enabled: asIsXml !== null,
    staleTime: 30_000,
  });
  const workspace = workspaceQuery.data ?? null;
  // I salvataggi in coda leggono la revisione piu' recente, anche fra due render.
  const workspaceRef = React.useRef(workspace);
  React.useEffect(() => { workspaceRef.current = workspace; }, [workspace]);
  const setWorkspace = React.useCallback((next: ScenarioWorkspace) => {
    workspaceRef.current = next;
    queryClient.setQueryData(workspaceKey, next);
  }, [queryClient, workspaceKey]);

  const scenarios = workspaceScenarios(workspace);
  const requestedId = Number(params.get("scenario")) || null;
  const selectedScenario = scenarios.find((s) => s.id === requestedId) ?? workspace?.baseline ?? null;

  // M7: ogni proposta To-Be ha il suo disegno, quindi le sue attivita' e le sue scelte.
  const drawn = scenarios.filter((scenario) => scenario.drawing);
  const { templates: drawnTemplates, error: drawingError } = useQueries({
    queries: drawn.map((scenario) => ({
      queryKey: ["workspace", "simulation-template", bpmnModelId, scenario.drawing!.fingerprint],
      queryFn: () => fetchScenarioTemplate(bpmnModelId, scenario.drawing!.bpmn_xml),
      staleTime: Infinity,
    })),
    combine: templatesByKey,
  });
  const templateOf = React.useCallback(
    (scenario: WorkspaceScenario | null) => scenario?.drawing ? drawnTemplates[drawn.findIndex((item) => item.id === scenario.id)] ?? null : asIsTemplate,
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `drawn` cambia solo con il workspace
    [asIsTemplate, drawnTemplates, workspace],
  );
  const bpmnXml = selectedScenario?.drawing?.bpmn_xml ?? asIsXml;
  const template = templateOf(selectedScenario);
  const templateLoading = modelQuery.isLoading || (template === null && !templateQuery.error && !drawingError && asIsXml !== null);
  const selectScenario = React.useCallback((id: number | null) => {
    const next = new URLSearchParams(params);
    if (id == null) next.delete("scenario");
    else next.set("scenario", String(id));
    setParams(next, { replace: true });
  }, [params, setParams]);

  // Modifiche non ancora confermate dal server, per scenario.
  const [pending, setPending] = React.useState<Record<number, ScenarioDraft>>({});
  // Dopo un salvataggio, cio' che e' rimasto in attesa (= non salvato), letto fuori dal render.
  const pendingRef = React.useRef(pending);
  React.useEffect(() => { pendingRef.current = pending; }, [pending]);
  const [isSaving, setIsSaving] = React.useState(false);
  const [workspaceError, setWorkspaceError] = React.useState<string | null>(null);

  const seed = React.useCallback(
    (value: ScenarioDraft) => (asIsTemplate ? seedDraftFromTemplate(value, asIsTemplate) : value),
    [asIsTemplate],
  );
  const baselineDraft = React.useMemo(
    () => (workspace?.baseline ? seed(pending[workspace.baseline.id] ?? parseScenarioDraft(workspace.baseline.draft)) : null),
    [workspace, pending, seed],
  );
  const draftOf = React.useCallback(
    (scenario: WorkspaceScenario): ScenarioDraft => {
      const edited = pending[scenario.id];
      // Il nome e' quello del workspace (o quello appena scritto nel campo del pannello).
      const value = { ...(edited ?? parseScenarioDraft(scenario.draft)), scenarioName: edited?.scenarioName ?? scenario.name };
      const drawing = scenario.drawing ? templateOf(scenario) : null;
      return drawing ? seedOnDrawing(value, drawing) : scenario.drawing ? value : seed(value);
    },
    [pending, seed, templateOf],
  );

  const draft = React.useMemo(
    () => (selectedScenario ? draftOf(selectedScenario) : seed(storedDraft)),
    [selectedScenario, draftOf, seed, storedDraft],
  );

  const { provenance, confidence } = useInputConfidence(
    bpmnModelId,
    draft,
    template,
    asIsXml !== null,
  );

  const queued = React.useRef<{ id: number; draft: ScenarioDraft } | null>(null);
  const readFailure = React.useCallback(async (err: unknown, scenarioId?: number) => {
    if (err instanceof HttpError && err.status === 409) {
      // Un'altra scheda ha cambiato lo scenario: per quello si riparte dal salvato,
      // le modifiche in attesa sugli altri restano.
      setPending((all) => (scenarioId === undefined ? {} : without(all, scenarioId)));
      if (scenarioId === undefined || queued.current?.id === scenarioId) queued.current = null;
      await workspaceQuery.refetch();
      setWorkspaceError(t("simulation.scenarios.conflict"));
      return;
    }
    setWorkspaceError(readError(err));
  }, [t, workspaceQuery]);

  // L'AS-IS nasce dalla bozza che il consulente aveva gia' nel browser.
  React.useEffect(() => {
    if (!workspace || workspace.baseline || !asIsTemplate || bootstrapping.has(bpmnModelId)) return;
    bootstrapping.add(bpmnModelId);
    const local = seed(loadScenarioDraft(bpmnModelId));
    putScenarioBaseline(bpmnModelId, { name: local.scenarioName.trim() || t("simulation.scenarios.asIsName"), draft: local })
      .then(setWorkspace)
      .catch(readFailure)
      .finally(() => bootstrapping.delete(bpmnModelId));
  }, [workspace, asIsTemplate, bpmnModelId, seed, setWorkspace, readFailure, t]);

  const persist = React.useCallback(async (scenarioId: number, next: ScenarioDraft) => {
    const current = workspaceRef.current;
    const scenario = workspaceScenarios(current).find((s) => s.id === scenarioId);
    if (!current?.baseline || !scenario) return;
    try {
      const name = next.scenarioName.trim();
      let updated: ScenarioWorkspace;
      if (scenario.kind === "baseline") {
        updated = await putScenarioBaseline(bpmnModelId, { name: name || scenario.name, draft: next, revision: scenario.revision });
      } else {
        const asIs = parseScenarioDraft(current.baseline.draft);
        const drawing = scenario.drawing ? templateOf(scenario) : null;
        if (scenario.drawing && (!drawing || !asIsTemplate)) return;
        const reference = drawing && asIsTemplate ? drawingReference(seed(asIs), asIsTemplate, drawing) : seed(asIs);
        // Il nome non e' una differenza dall'AS-IS: si salva a parte.
        const patch = diffScenario(reference, { ...next, scenarioName: reference.scenarioName });
        updated = await updateWorkspaceScenario(bpmnModelId, scenario.id, {
          patch,
          revision: scenario.revision,
          ...(name && name !== scenario.name ? { name } : {}),
        });
      }
      setWorkspace(updated);
      setWorkspaceError(null);
      setPending((all) => (all[scenarioId] === next ? without(all, scenarioId) : all));
    } catch (err) {
      await readFailure(err, scenarioId);
    }
  }, [bpmnModelId, seed, asIsTemplate, templateOf, setWorkspace, readFailure]);

  // Un salvataggio alla volta: ognuno parte dalla revisione lasciata dal precedente.
  const saveChain = React.useRef<Promise<void>>(Promise.resolve());
  const timer = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const flushSave = React.useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const job = queued.current;
    queued.current = null;
    if (job) {
      setIsSaving(true);
      saveChain.current = saveChain.current
        .then(() => persist(job.id, job.draft))
        .finally(() => { if (mountedRef.current && !queued.current) setIsSaving(false); });
    }
    return saveChain.current;
  }, [persist]);
  React.useEffect(() => () => { void flushSave(); }, [flushSave]);
  // Chi chiude o ricarica con una modifica in attesa la perderebbe: il salvataggio parte e il browser chiede conferma.
  React.useEffect(() => {
    if (!isSaving) return undefined;
    const warn = (event: BeforeUnloadEvent) => {
      void flushSave();
      event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [isSaving, flushSave]);

  const updateDraft = React.useCallback(
    (next: ScenarioDraft) => {
      if (!selectedScenario) {
        setStoredDraft(next);
        saveScenarioDraft(bpmnModelId, next);
        return;
      }
      // La copia nel browser resta quella dell'AS-IS: serve se il workspace non risponde.
      if (selectedScenario.kind === "baseline") saveScenarioDraft(bpmnModelId, next);
      setPending((all) => ({ ...all, [selectedScenario.id]: next }));
      queued.current = { id: selectedScenario.id, draft: next };
      // Da qui, non da quando parte la richiesta: fino ad allora la modifica non è salvata.
      setIsSaving(true);
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(() => { void flushSave(); }, SAVE_DELAY_MS);
    },
    [bpmnModelId, selectedScenario, flushSave],
  );

  // I valori delle interviste e del log entrano da soli nell'AS-IS, solo dove nessuno ha ancora scritto.
  const onAsIs = selectedScenario ? selectedScenario.kind === "baseline" : workspaceQuery.isError;
  const parameters = onAsIs ? parametersQuery.data ?? null : null;
  const measuredQuery = useMeasuredParameters(processId);
  const measured = onAsIs ? measuredQuery.data ?? null : null;
  const interviewsRead = parameters !== null || parametersQuery.isError;
  React.useEffect(() => {
    // Prima le interviste, poi il log dove non hanno detto niente: finché si leggono, il log aspetta.
    if (!onAsIs || !template || !interviewsRead) return;
    const log = measured?.event_log ?? null;
    const saidKey = parameters && `${bpmnModelId}:${suggestionKey(parameters.proposals)}`;
    const logKey = log && `${bpmnModelId}:${log.id}:${log.mapped_at}`;
    const isNew = (key: string | null) => key !== null && !prefilled.has(key);
    if (!isNew(saidKey) && !isNew(logKey)) return;
    const frame = window.requestAnimationFrame(() => {
      let next = draft;
      if (parameters && isNew(saidKey)) next = prefillDraft(next, parameters.proposals);
      if (measured && log && isNew(logKey)) next = prefillMeasured(next, measured.parameters, log);
      for (const key of [saidKey, logKey]) if (key) prefilled.add(key);
      if (next !== draft) updateDraft(next);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [onAsIs, parameters, interviewsRead, measured, template, bpmnModelId, draft, updateDraft]);

  const mutate = React.useCallback(async (action: () => Promise<ScenarioWorkspace>): Promise<ScenarioWorkspace | null> => {
    await flushSave();
    try {
      const updated = await action();
      setWorkspace(updated);
      setWorkspaceError(null);
      return updated;
    } catch (err) {
      await readFailure(err);
      return null;
    }
  }, [flushSave, setWorkspace, readFailure]);

  const addScenario = React.useCallback(async (body: Parameters<typeof createWorkspaceScenario>[1]) => {
    const before = new Set(workspaceScenarios(workspaceRef.current).map((s) => s.id));
    const updated = await mutate(() => createWorkspaceScenario(bpmnModelId, body));
    const created = updated?.alternatives.find((s) => !before.has(s.id)) ?? null;
    if (created) selectScenario(created.id);
    return created;
  }, [bpmnModelId, mutate, selectScenario]);
  const createScenario = React.useCallback((name: string, from?: WorkspaceScenario) => addScenario({
    name,
    patch: from?.kind === "alternative" ? from.patch : [],
    ...(from?.drawing ? { proposal_id: from.drawing.proposal_id } : {}),
  }), [addScenario]);
  const createFromProposal = React.useCallback(
    (name: string, proposalId: string, patch: WorkspaceScenario["patch"]) => addScenario({ name, patch, proposal_id: proposalId }),
    [addScenario],
  );

  const addedElements = React.useCallback((scenario: WorkspaceScenario) => {
    const drawing = scenario.drawing ? templateOf(scenario) : null;
    return drawing && asIsTemplate && baselineDraft ? answeredIds(newElements(asIsTemplate, drawing, baselineDraft)) : new Set<string>();
  }, [templateOf, asIsTemplate, baselineDraft]);

  const deleteScenario = React.useCallback(async (scenario: WorkspaceScenario) => {
    const updated = await mutate(() => deleteWorkspaceScenario(bpmnModelId, scenario.id));
    if (updated && requestedId === scenario.id) selectScenario(null);
    return updated !== null;
  }, [bpmnModelId, mutate, requestedId, selectScenario]);

  /** SIM-28: l'esito osservato di un'alternativa implementata; ``null`` lo toglie. */
  const recordOutcome = React.useCallback(async (scenario: WorkspaceScenario, body: ScenarioOutcomeInput | null) => {
    const updated = await mutate(() => body ? putScenarioOutcome(bpmnModelId, scenario.id, body) : deleteScenarioOutcome(bpmnModelId, scenario.id));
    return updated !== null;
  }, [bpmnModelId, mutate]);

  const revertChange = React.useCallback(async (scenario: WorkspaceScenario, index: number) => {
    // La riga mostrata, non la sua posizione: un salvataggio in coda puo' rigenerare la patch.
    const target = scenario.patch[index];
    if (!target) return;
    await flushSave();
    const latest = workspaceScenarios(workspaceRef.current).find((s) => s.id === scenario.id);
    if (!latest || latest.kind !== "alternative") return;
    const key = JSON.stringify(target);
    const found = latest.patch.findIndex((op) => JSON.stringify(op) === key);
    if (found < 0) return;
    const patch = latest.patch.filter((_, i) => i !== found);
    setPending((all) => without(all, scenario.id));
    await mutate(() => updateWorkspaceScenario(bpmnModelId, latest.id, { patch, revision: latest.revision }));
  }, [bpmnModelId, flushSave, mutate]);

  const newSeed = React.useCallback(async () => {
    // Prima le modifiche in attesa: poi si rimanda l'AS-IS cosi' com'e' salvato, alla sua revisione.
    await flushSave();
    const seedValue = Math.floor(Math.random() * (WORKSPACE_SEED_MAX + 1));
    await mutate(() => {
      const baseline = workspaceRef.current?.baseline;
      if (!baseline) return Promise.reject(new Error(t("simulation.scenarios.unavailable")));
      return putScenarioBaseline(bpmnModelId, { name: baseline.name, draft: baseline.draft, revision: baseline.revision, seed: seedValue });
    });
  }, [bpmnModelId, mutate, flushSave, t]);

  const syncSection = React.useCallback(() => {
    void queryClient.invalidateQueries({
      queryKey: ["workspace", "simulation-runs", bpmnModelId],
    });
    refetchRuns();
  }, [queryClient, bpmnModelId, refetchRuns]);

  const pollRun = React.useCallback(
    async (runId: number) => {
      const deadline = Date.now() + POLL_TIMEOUT_MS;
      while (Date.now() < deadline) {
        await delay(POLL_INTERVAL_MS);
        if (!mountedRef.current) return;
        let latest: SimulationRun;
        try {
          latest = await getProsimosSimulationRun(runId);
        } catch (err) {
          if (mountedRef.current) setError(readError(err));
          return;
        }
        if (!mountedRef.current) return;
        setPolledRun(latest);
        if (latest.status !== "pending") {
          syncSection();
          setPickedRunId(latest.id);
          setPolledRun(null);
          if (latest.status === "failed" && latest.error) setError(latest.error);
          return;
        }
      }
      setError(t("simulation.timeout"));
    },
    [t, syncSection],
  );

  const scenarioBlocker = React.useCallback((scenario: WorkspaceScenario) => {
    const value = draftOf(scenario);
    if (!scenarioResourceIssues(value).ready) return t("simulation.config.resourceSetupRequired");
    if (!scenarioParameterIssues(value).ready) return t("simulation.scenarios.fixParameters");
    return null;
  }, [draftOf, t]);

  /** Il run di una bozza: dentro il workspace porta lo scenario, le revisioni e il seed comune. */
  const submit = React.useCallback(async (value: ScenarioDraft, scenario: WorkspaceScenario | null) => {
    const current = workspaceRef.current;
    const latest = scenario ? workspaceScenarios(current).find((s) => s.id === scenario.id) ?? scenario : null;
    const ref = current && latest ? scenarioRef(current, latest) : null;
    return runProsimosSimulation(bpmnModelId, {
      ...scenarioToInput(latest ? { ...value, scenarioName: scenarioDisplayName(latest) } : value, latest?.drawing?.bpmn_xml ?? asIsXml),
      ...(ref ? { workspaceScenario: ref, seed: current?.seed ?? undefined } : {}),
    });
  }, [bpmnModelId, asIsXml]);

  const handleRun = React.useCallback(async () => {
    if (!template || templateLoading || !bpmnXml || !scenarioResourceIssues(draft).ready) {
      setError(t("simulation.config.resourceSetupRequired"));
      return;
    }
    setIsRunning(true);
    setError(null);
    try {
      // Il run parte dallo scenario salvato: prima le modifiche in attesa.
      await flushSave();
      // Un run cita solo cio' che e' salvato: se il salvataggio non e' riuscito, prima quello.
      if (selectedScenario && pendingRef.current[selectedScenario.id]) throw new Error(t("simulation.scenarios.notSaved"));
      const run = await submit(draft, selectedScenario);
      setPolledRun(run);
      selectRun?.(run.id);
      syncSection();
      if (run.status === "pending") await pollRun(run.id);
      else { setPickedRunId(run.id); selectRun?.(run.id); }
    } catch (err) {
      setError(readError(err));
    } finally {
      if (mountedRef.current) setIsRunning(false);
    }
  }, [draft, bpmnXml, template, templateLoading, t, syncSection, pollRun, selectRun, flushSave, submit, selectedScenario]);

  /** SIM-25: lo studio di sensitivita' della bozza; il pannello segue il run centrale. */
  const handleSensitivity = React.useCallback(async (factors: SensitivityFactor[]) => {
    if (!template || templateLoading || !bpmnXml || !scenarioResourceIssues(draft).ready) {
      setError(t("simulation.config.resourceSetupRequired"));
      return;
    }
    if (factors.length === 0) return;
    setIsRunning(true);
    setError(null);
    try {
      await flushSave();
      if (selectedScenario && pendingRef.current[selectedScenario.id]) throw new Error(t("simulation.scenarios.notSaved"));
      const current = workspaceRef.current;
      const latest = selectedScenario ? workspaceScenarios(current).find((s) => s.id === selectedScenario.id) ?? selectedScenario : null;
      const ref = current && latest ? scenarioRef(current, latest) : null;
      const [central] = await runSensitivityStudy(bpmnModelId, {
        ...scenarioToInput(latest ? { ...draft, scenarioName: scenarioDisplayName(latest) } : draft, bpmnXml),
        ...(ref ? { workspaceScenario: ref, seed: current?.seed ?? undefined } : {}),
      }, factors);
      setPolledRun(central);
      selectRun?.(central.id);
      syncSection();
      if (central.status === "pending") await pollRun(central.id);
      else setPickedRunId(central.id);
    } catch (err) {
      setError(readError(err));
    } finally {
      if (mountedRef.current) setIsRunning(false);
    }
  }, [draft, bpmnXml, bpmnModelId, template, templateLoading, t, syncSection, pollRun, selectRun, flushSave, selectedScenario]);

  const runScenario = React.useCallback(async (scenario: WorkspaceScenario) => {
    if (!templateOf(scenario) || !asIsXml) return false;
    const blocker = scenarioBlocker(scenario);
    if (blocker) {
      setWorkspaceError(`${scenarioDisplayName(scenario)}: ${blocker}`);
      return false;
    }
    try {
      await flushSave();
      if (pendingRef.current[scenario.id]) throw new Error(t("simulation.scenarios.notSaved"));
      await submit(draftOf(scenario), scenario);
      syncSection();
      return true;
    } catch (err) {
      setWorkspaceError(`${scenarioDisplayName(scenario)}: ${readError(err)}`);
      return false;
    }
  }, [templateOf, asIsXml, scenarioBlocker, flushSave, submit, draftOf, syncSection, t]);

  return {
    bpmnModelId,
    bpmnXml,
    template,
    templateOf,
    addedElements,
    templateLoading,
    claims: claimsQuery.data ?? null,
    parameters,
    parametersLoading: onAsIs && parametersQuery.isLoading,
    measured,
    draft,
    updateDraft,
    provenance,
    confidence,
    activeRun,
    isRunning,
    isPending: activeRun?.status === "pending",
    error,
    handleRun,
    handleSensitivity,
    workspace,
    // Senza workspace il pannello resta utilizzabile sulla bozza del browser: lo si dice in chiaro.
    workspaceError: workspaceError ?? (workspaceQuery.error ? t("simulation.scenarios.unavailable") : drawingError ? t("simulation.scenarios.drawingUnavailable") : null),
    selectedScenario,
    selectScenario,
    baselineDraft,
    isSaving,
    createScenario,
    createFromProposal,
    deleteScenario,
    revertChange,
    recordOutcome,
    newSeed,
    runScenario,
    scenarioBlocker,
    draftOf,
  };
}

/** Fuori dal componente: lo stesso risultato finche' le risposte non cambiano. */
function templatesByKey(results: { data?: ScenarioTemplate; error: unknown }[]): { templates: (ScenarioTemplate | null)[]; error: unknown } {
  return { templates: results.map((result) => result.data ?? null), error: results.find((result) => result.error)?.error ?? null };
}

function without<T>(all: Record<number, T>, id: number): Record<number, T> {
  return Object.fromEntries(Object.entries(all).filter(([key]) => Number(key) !== id));
}

export function readError(error: unknown): string {
  if (error instanceof HttpError) {
    const body = error.body;
    if (body && typeof body === "object") {
      if ("detail" in body && typeof body.detail === "string") return body.detail;
      const nested = (body as { error?: { message?: unknown } }).error;
      if (nested && typeof nested.message === "string") return nested.message;
    }
    return error.message;
  }
  return error instanceof Error ? error.message : "Simulazione non riuscita.";
}
