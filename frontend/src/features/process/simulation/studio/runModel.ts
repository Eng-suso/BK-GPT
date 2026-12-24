/**
 * The Simulation IR a run actually simulated (SIM-20a) —
 * `GET /v1/workspace/simulation-runs/{id}/model`, `backend/simulation/ir/model.py`.
 *
 * Only what the inspector reads is validated; unknown keys pass through, so a
 * richer IR does not break the screen. `model` is null for runs created before
 * the model was kept: the inspector then falls back on the v1 request.
 */

import { useQuery } from "@tanstack/react-query";
import { z } from "zod";

import { http } from "@/lib/http";

import { parameterProvenanceSchema } from "../simulationTypes";

const bounded = { minimum: z.number(), maximum: z.number() };

export const irDistributionSchema = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("fixed"), value: z.number() }),
  z.object({ kind: z.literal("exponential"), mean: z.number(), ...bounded }),
  z.object({ kind: z.literal("uniform"), ...bounded }),
  z.object({ kind: z.literal("normal"), mean: z.number(), std: z.number(), ...bounded }),
  z.object({ kind: z.literal("lognormal"), mean: z.number(), variance: z.number(), ...bounded }),
  z.object({ kind: z.literal("gamma"), mean: z.number(), variance: z.number(), ...bounded }),
]);
export type IrDistribution = z.infer<typeof irDistributionSchema>;

const provenance = parameterProvenanceSchema.nullable().optional();

const ruleSchema = z.object({
  attribute: z.string(),
  operator: z.enum([">", ">=", "<", "<=", "=", "!="]),
  value: z.union([z.string(), z.number()]),
});
export type IrRule = z.infer<typeof ruleSchema>;

export const runModelSchema = z.object({
  arrival: z.object({
    interarrival: irDistributionSchema,
    calendar_id: z.string(),
    provenance,
    // SIM-08: con le fasce gli arrivi seguono loro, non interarrival e calendario.
    bands: z.array(z.object({ from_day: z.string(), to_day: z.string(), begin: z.string(), end: z.string(), mean_seconds: z.number() })).default([]),
    // SIM-08b: il fattore sul ritmo per mese.
    months: z.array(z.object({ month: z.number(), factor: z.number() })).optional(),
  }).optional(),
  priority_rules: z.array(z.object({ level: z.number(), condition: z.object({ any_of: z.array(z.array(ruleSchema)) }) })).optional(),
  // SIM-11c: i timer intermedi del BPMN che il caso aspettava.
  waits: z.array(z.object({
    element_id: z.string(),
    name: z.string().default(""),
    kind: z.enum(["timer", "message", "signal", "conditional"]).default("timer"),
    duration: irDistributionSchema.nullable().optional(),
    provenance,
  })).optional(),
  calendars: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      periods: z.array(z.object({ from_day: z.string(), to_day: z.string(), begin: z.string(), end: z.string() })),
    }),
  ),
  pools: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      resources: z.array(
        z.object({
          id: z.string(),
          name: z.string(),
          cost_per_hour: z.number(),
          amount: z.number(),
          calendar_id: z.string(),
          provenance,
          // SIM-30: unita' in piu' presenti solo nel calendario del turno.
          shifts: z.array(z.object({ amount: z.number(), calendar_id: z.string() })).default([]),
          // SIM-09b: un sistema o una macchina.
          kind: z.enum(["person", "system", "agent"]).optional(),
        }),
      ),
    }),
  ),
  activities: z.array(
    z.object({
      element_id: z.string(),
      name: z.string().default(""),
      assignments: z.array(z.object({ resource_id: z.string(), duration: irDistributionSchema, provenance })),
      duration_by: z.object({
        attribute: z.string(),
        variants: z.array(z.object({ value: z.string().nullable().optional(), up_to: z.number().nullable().optional(), duration: irDistributionSchema })),
      }).nullable().optional(),
      // SIM-35: una quota dei casi salta l'attivita' o, finita, torna a rifarla.
      skip: z.object({
        probability: z.number(),
        condition: z.object({ any_of: z.array(z.array(ruleSchema)) }).nullable().optional(),
      }).nullable().optional(),
      rework: z.object({
        back_to: z.string(),
        probability: z.number(),
        max_repeats: z.number(),
        condition: z.object({ any_of: z.array(z.array(ruleSchema)) }).nullable().optional(),
      }).nullable().optional(),
      // SIM-11f: una multi-istanza con un numero fisso.
      instances: z.number().optional(),
      sequential_instances: z.boolean().optional(),
      batch: z.object({ days: z.array(z.string()), time: z.string() }).nullable().optional(),
      // SIM-33b: la durata cambia con l'ora d'inizio.
      duration_windows: z.array(z.object({
        from_day: z.string(), to_day: z.string(), begin: z.string(), end: z.string(), factor: z.number(),
      })).optional(),
    }),
  ),
  gateways: z
    .array(
      z.object({
        element_id: z.string(),
        branches: z.array(
          z.object({
            flow_id: z.string(),
            probability: z.number(),
            condition: z.object({ any_of: z.array(z.array(ruleSchema)) }).nullable().optional(),
            provenance,
          }),
        ),
        // SIM-35: la decisione era un timer; i rami non avevano una probabilita' propria.
        escalation: z.object({
          activity_id: z.string(), after_seconds: z.number(), normal_flow_id: z.string(),
          // SIM-11g: un timer non interrompente.
          interrupting: z.boolean().optional(),
        }).nullable().optional(),
      }),
    )
    .default([]),
  // SIM-31b: l'esito delle attivita' (con ``options``); gli altri aggiornamenti sono interni.
  attribute_updates: z.array(z.object({
    element_id: z.string(),
    name: z.string(),
    options: z.array(z.object({ value: z.string(), probability: z.number() })).nullable().optional(),
  })).optional(),
});
export type RunModel = z.infer<typeof runModelSchema>;

export const runModelResponseSchema = z.object({
  run_id: z.number(),
  model: runModelSchema.nullable(),
});

export async function fetchRunModel(runId: number): Promise<RunModel | null> {
  const raw = await http<unknown>(`/v1/workspace/simulation-runs/${runId}/model`);
  return runModelResponseSchema.parse(raw).model;
}

/** A run's model never changes once created: cache it for good. */
export function useRunModel(runId: number, enabled = true) {
  return useQuery({
    queryKey: ["workspace", "simulation-run-model", runId],
    queryFn: () => fetchRunModel(runId),
    enabled,
    staleTime: Infinity,
  });
}
