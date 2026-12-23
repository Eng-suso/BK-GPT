import { queryOptions, useQuery } from "@tanstack/react-query";
import type { TFunction } from "i18next";
import { z } from "zod";

import { http } from "@/lib/http";

import { savedRuleSchema } from "./eventlog/rulesApi";
import { spreadSchema } from "./eventlog/eventLogTypes";
import { ruleSentence } from "./eventlog/ruleView";
import { formatDuration } from "./simulationResults";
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

export type EffectsOf = { bpmnModelId: string; scenarioId: number; todayRunId: number; runId: number };

export function ruleEffectsQuery({ bpmnModelId, scenarioId, todayRunId, runId }: EffectsOf) {
  return queryOptions({
    // Due run finiti non cambiano piu'; le regole e i log si': si richiedono a ogni apertura.
    staleTime: 0,
    queryKey: ["workspace", "scenario-rules", bpmnModelId, scenarioId, todayRunId, runId],
    queryFn: async () => z.object({ rules: z.array(ruleEffectSchema) })
      .parse(await http<unknown>(`${base(bpmnModelId)}/simulation-scenarios/${scenarioId}/rules?today_run_id=${todayRunId}&run_id=${runId}`)).rules,
    retry: false,
  });
}

export function downstreamQuery(bpmnModelId: string) {
  return queryOptions({
    staleTime: 0,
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

export const useRuleEffects = (of: EffectsOf) => useQuery(ruleEffectsQuery(of));
export const useDownstream = (bpmnModelId: string) => useQuery(downstreamQuery(bpmnModelId));

// Le stesse parole a schermo e nel decision record ----------------------------

const KEY = "simulation.scenarios.effects";
type T = TFunction<"process">;
type Lang = "it" | "en";

/** Prima cio' che chiede attenzione. */
export function byAttention(rules: RuleEffect[]): RuleEffect[] {
  return [...rules].sort((a, b) => RULE_STATUSES.indexOf(a.status) - RULE_STATUSES.indexOf(b.status));
}

export function ruleWords(t: T, rule: RuleEffect, lang: Lang): { sentence: string; status: string; detail: string } {
  const number = (value: number | null) => (value ?? 0).toLocaleString(lang);
  return {
    sentence: ruleSentence(t, rule.rule, lang),
    status: t(`${KEY}.status.${rule.status}`),
    detail: t(`${KEY}.detail.${rule.status}`, {
      after: number(rule.proposed_violated), cases: number(rule.proposed_cases),
      before: number(rule.today_violated), casesToday: number(rule.today_cases),
      column: rule.rule.when?.column ?? "",
    }),
  };
}

export function downstreamWords(t: T, process: DownstreamProcess, shift: number | null, lang: Lang): { via: string | null; shift: string; detail: string | null } {
  const via = process.steps > 1 ? t(`${KEY}.after`, { name: process.from_name }) : null;
  if (shift === null) return { via, shift: t(`${KEY}.shift.unclear`), detail: null };
  // Chi comincia prima che questo processo finisca non aspetta la sua fine: un anticipo non lo tocca.
  if (process.after === 0) return { via, shift: t(`${KEY}.shift.none`), detail: null };
  const reach = t(`${KEY}.reach`, { after: process.after.toLocaleString(lang), linked: process.linked.toLocaleString(lang) });
  return {
    via,
    shift: t(`${KEY}.shift.${shift < 0 ? "earlier" : "later"}`, { time: formatDuration(Math.abs(shift), lang) }),
    detail: process.wait ? `${reach} ${t(`${KEY}.wait`, { time: formatDuration(process.wait.typical, lang) })}` : reach,
  };
}

/** Su che cosa poggia lo spostamento; con un run per parte non c'e' un intervallo, e si dice. */
export function shiftNote(t: T, cycle: ScenarioDelta | null): string {
  return [cycle?.kind === "single" ? t(`${KEY}.singleRun`) : "", t(`${KEY}.assumption`)].filter(Boolean).join(" ");
}
