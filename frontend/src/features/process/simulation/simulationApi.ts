import { http } from "@/lib/http";

import {
  experimentReportSchema,
  scenarioProvenanceSchema,
  scenarioTemplateSchema,
  simulationClaimsSchema,
  simulationParametersSchema,
  whatIfTranslationSchema,
  simulationNarrativeSchema,
  type SimulationNarrative,
  type SimulationNarrativeRequest,
  type WhatIfTranslation,
  type SimulationClaims,
  type SimulationParameters,
  simulationReplaySchema,
  simulationRunSchema,
  simulationRunsSchema,
  type CreateSimulationRunInput,
  type ExperimentReport,
  type ScenarioProvenance,
  type ScenarioTemplate,
  type SimulationReplay,
  type SimulationRun,
} from "./simulationTypes";
import type { SensitivityFactor } from "./sensitivity";

export async function runProsimosSimulation(
  bpmnModelId: string,
  input: CreateSimulationRunInput,
): Promise<SimulationRun> {
  const raw = await http<unknown>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/simulation-runs`,
    { method: "POST", body: runRequestBody(input) },
  );

  return simulationRunSchema.parse(raw);
}

/** SIM-25: il run centrale e due varianti per ogni ipotesi incerta, in coda come un gruppo. */
export async function runSensitivityStudy(
  bpmnModelId: string,
  input: CreateSimulationRunInput,
  factors: SensitivityFactor[],
): Promise<SimulationRun[]> {
  const raw = await http<unknown>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/simulation-sensitivity`,
    {
      method: "POST",
      body: {
        base: runRequestBody(input),
        factors: factors.map((f) => ({ kind: f.kind, element_id: f.elementId, label: f.label })),
      },
    },
  );

  return simulationRunsSchema.parse(raw);
}

export function runRequestBody(input: CreateSimulationRunInput) {
  return {
    scenario_name: input.scenarioName,
    total_cases: input.totalCases,
    current_bpmn_xml: input.currentBpmnXml,
    arrival_interval_seconds: input.arrivalIntervalSeconds,
    default_task_duration_seconds: input.defaultTaskDurationSeconds,
    default_cost_per_hour: input.defaultCostPerHour,
    resource_amount: input.resourceAmount,
    resource_name: input.resourceName,
    sla: input.sla && {
      target_seconds: input.sla.targetSeconds,
      share: input.sla.share,
      segments: input.sla.segments?.map((s) => ({ attribute: s.attribute, value: s.value, target_seconds: s.targetSeconds, share: s.share })),
    },
    case_fixed_cost: input.caseFixedCost,
    warmup_cases: input.warmupCases,
    horizon_days: input.horizonDays,
    replications: input.replications,
    arrival: input.arrival && {
      mean_seconds: input.arrival.meanSeconds,
      distribution: input.arrival.distribution,
      std_seconds: input.arrival.stdSeconds,
      min_seconds: input.arrival.minSeconds,
      max_seconds: input.arrival.maxSeconds,
      calendar_id: input.arrival.calendarId,
      bands: input.arrival.bands?.map((band) => ({
        from_day: band.fromDay,
        to_day: band.toDay,
        begin: band.begin,
        end: band.end,
        mean_seconds: band.meanSeconds,
      })),
      band_attribute: input.arrival.bandAttribute,
      months: input.arrival.months,
    },
    resources: input.resources?.map((r) => ({
      id: r.id,
      name: r.name,
      cost_per_hour: r.costPerHour,
      amount: r.amount,
      calendar_id: r.calendarId,
      shifts: r.shifts?.map((shift) => ({ amount: shift.amount, calendar_id: shift.calendarId })),
      kind: r.kind,
    })),
    tasks: input.tasks?.map((task) => ({
      element_id: task.elementId,
      mean_seconds: task.meanSeconds,
      distribution: task.distribution,
      resource_id: task.resourceId,
      std_seconds: task.stdSeconds,
      min_seconds: task.minSeconds,
      max_seconds: task.maxSeconds,
      claims: task.claims?.map((claim) => ({ claim_id: claim.claimId, label: claim.label })),
      fixed_cost: task.fixedCost,
      duration_by: task.durationBy && {
        attribute: task.durationBy.attribute,
        variants: task.durationBy.variants.map((v) => ({
          ...(v.upTo !== undefined ? { up_to: v.upTo } : { value: v.value }),
          mean_seconds: v.meanSeconds,
          distribution: v.distribution,
          std_seconds: v.stdSeconds,
          min_seconds: v.minSeconds,
          max_seconds: v.maxSeconds,
        })),
      },
      other_assignments: task.otherAssignments?.map((other) => ({
        resource_id: other.resourceId,
        mean_seconds: other.meanSeconds,
        distribution: other.distribution,
        std_seconds: other.stdSeconds,
        min_seconds: other.minSeconds,
        max_seconds: other.maxSeconds,
      })),
      skip: task.skip,
      rework: task.rework && {
        back_to: task.rework.backTo,
        probability: task.rework.probability,
        max_repeats: task.rework.maxRepeats,
        condition: task.rework.condition,
      },
      duration_windows: task.durationWindows?.map((w) => ({
        from_day: w.fromDay, to_day: w.toDay, begin: w.begin, end: w.end, factor: w.factor,
      })),
      batch: task.batch,
      instances: task.instances,
      outcome: task.outcome,
      removable: task.removable,
    })),
    gateways: input.gateways?.map((g) => ({
      element_id: g.elementId,
      branches: g.branches.map((b) => ({
        flow_id: b.flowId,
        probability: b.probability,
      })),
    })),
    calendars: input.calendars?.length ? input.calendars : undefined,
    waits: input.waits?.map((w) => ({
      element_id: w.elementId,
      mean_seconds: w.meanSeconds,
      distribution: w.distribution,
      std_seconds: w.stdSeconds,
      min_seconds: w.minSeconds,
      max_seconds: w.maxSeconds,
    })),
    model_patch: input.modelPatch,
    idempotency_key: input.idempotencyKey,
    seed: input.seed,
    workspace_scenario: input.workspaceScenario,
  };
}

export async function fetchScenarioTemplate(
  bpmnModelId: string,
  currentBpmnXml: string | null,
): Promise<ScenarioTemplate> {
  const raw = await http<unknown>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/simulation-template`,
    { method: "POST", body: { current_bpmn_xml: currentBpmnXml } },
  );

  return scenarioTemplateSchema.parse(raw);
}

/** SIM-07: le affermazioni dei file che nominano ogni attivita'. */
export async function fetchSimulationClaims(bpmnModelId: string, currentBpmnXml: string | null): Promise<SimulationClaims> {
  const raw = await http<unknown>(`/v1/workspace/bpmn-models/${bpmnModelId}/simulation-claims`, {
    method: "POST",
    body: { current_bpmn_xml: currentBpmnXml },
  });
  return simulationClaimsSchema.parse(raw);
}

/** I valori della simulazione che interviste e documenti contengono già, ognuno con la sua citazione. */
export async function fetchSimulationParameters(bpmnModelId: string): Promise<SimulationParameters> {
  const raw = await http<unknown>(`/v1/workspace/bpmn-models/${bpmnModelId}/simulation-parameters`, {
    method: "POST",
    body: { current_bpmn_xml: null },
  });
  return simulationParametersSchema.parse(raw);
}

/** SIM-23: una frase come modifiche dello scenario. Solo l'anteprima: nessun run parte da qui. */
export async function translateWhatIf(
  bpmnModelId: string,
  body: { sentence: string; activities: { id: string; name: string }[]; resources: { id: string; name: string; units: number }[] },
): Promise<WhatIfTranslation> {
  const raw = await http<unknown>(`/v1/workspace/bpmn-models/${bpmnModelId}/simulation-what-if`, { method: "POST", body });
  return whatIfTranslationSchema.parse(raw);
}

/** SIM-24b: la lettura calcolata di un'alternativa, redatta per il cliente. I numeri vengono dai run. */
export async function writeSimulationNarrative(bpmnModelId: string, body: SimulationNarrativeRequest): Promise<SimulationNarrative> {
  const raw = await http<unknown>(`/v1/workspace/bpmn-models/${bpmnModelId}/simulation-narrative`, { method: "POST", body });
  return simulationNarrativeSchema.parse(raw);
}

/** Where each simulable element came from — discovery evidence or inference. */
export async function fetchScenarioProvenance(
  bpmnModelId: string,
  currentBpmnXml: string | null,
): Promise<ScenarioProvenance> {
  const raw = await http<unknown>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/simulation-provenance`,
    { method: "POST", body: { current_bpmn_xml: currentBpmnXml } },
  );

  return scenarioProvenanceSchema.parse(raw);
}

export async function listProsimosSimulationRuns(
  bpmnModelId: string,
): Promise<SimulationRun[]> {
  const raw = await http<unknown>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/simulation-runs`,
  );

  return simulationRunsSchema.parse(raw);
}

export async function getProsimosSimulationRun(
  runId: number,
): Promise<SimulationRun> {
  const raw = await http<unknown>(`/v1/workspace/simulation-runs/${runId}`);

  return simulationRunSchema.parse(raw);
}

/** Heuristic "what should I try next" for a completed run (Phase 9). */
export async function fetchSimulationExperiments(
  runId: number,
): Promise<ExperimentReport> {
  const raw = await http<unknown>(
    `/v1/workspace/simulation-runs/${runId}/experiments`,
  );
  return experimentReportSchema.parse(raw);
}

/** The heavy replay artifact — only the replay / dashboard screens need it. */
export async function getSimulationReplay(
  runId: number,
): Promise<SimulationReplay> {
  const raw = await http<unknown>(
    `/v1/workspace/simulation-runs/${runId}/replay`,
  );

  return simulationReplaySchema.parse(raw);
}
