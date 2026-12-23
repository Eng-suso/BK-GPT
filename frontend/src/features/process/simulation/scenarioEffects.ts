import { useQuery } from "@tanstack/react-query";
import { z } from "zod";

import { http } from "@/lib/http";

import { savedRuleSchema } from "./eventlog/rulesApi";
import { spreadSchema } from "./eventlog/eventLogTypes";
import type { ScenarioDelta } from "./scenarioWorkspace";

/** M7: che cosa cambia intorno a uno scenario (backend: `simulation/drawing_effects.py`). */

export const RULE_STATUSES = ["broken", "idle", "condition", "people", "not_drawn", "as_today", "kept"] as const;
export type RuleEffectStatus = (typeof RULE_STATUSES)[number];

const ruleEffectSchema = savedRuleSchema.extend({
  status: z.enum(RULE_STATUSES),
  today_violated: z.number().nullable(),
  today_cases: z.number().nullable(),
  proposed_violated: z.number().nullable(),
  proposed_cases: z.number().nullable(),
});
export type RuleEffect = z.infer<typeof ruleEffectSchema>;

const downstreamSchema = z.object({
  process_id: z.string(),
  name: z.string(),
  from_name: z.string(),
  steps: z.number(),
  linked: z.number(),
  after: z.number(),
  wait: spreadSchema.nullable(),
});
export type DownstreamProcess = z.infer<typeof downstreamSchema>;

const base = (bpmnModelId: string) => `/v1/workspace/bpmn-models/${bpmnModelId}`;

export function useRuleEffects(bpmnModelId: string, scenarioId: number, todayRunId: number, runId: number) {
  return useQuery({
    // Due run finiti non cambiano piu'; le regole si': si richiedono a ogni apertura.
    queryKey: ["workspace", "scenario-rules", bpmnModelId, scenarioId, todayRunId, runId],
    queryFn: async () => z.object({ rules: z.array(ruleEffectSchema) })
      .parse(await http<unknown>(`${base(bpmnModelId)}/simulation-scenarios/${scenarioId}/rules?today_run_id=${todayRunId}&run_id=${runId}`)).rules,
    retry: false,
  });
}

export function useDownstream(bpmnModelId: string) {
  return useQuery({
    queryKey: ["workspace", "downstream-processes", bpmnModelId],
    queryFn: async () => z.object({ processes: z.array(downstreamSchema) })
      .parse(await http<unknown>(`${base(bpmnModelId)}/downstream-processes`)).processes,
    retry: false,
  });
}

/** Di quanto si sposta l'arrivo al processo dopo, in secondi (negativo = prima); `null` se la differenza puo' essere il caso. */
export function arrivalShift(cycle: ScenarioDelta | null | undefined): number | null {
  if (!cycle) return null;
  if (cycle.kind === "single") return cycle.delta || null;
  return cycle.value.verdict === "better" || cycle.value.verdict === "worse" ? cycle.value.delta : null;
}
