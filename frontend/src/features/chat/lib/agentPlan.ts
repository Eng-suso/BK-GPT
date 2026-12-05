/**
 * Il piano del compito che arriva dallo stream (evento `trace` di tipo `plan`).
 *
 * Il backend lo manda a ogni aggiornamento con il piano intero: qui si legge e
 * si scarta quello che non ha la forma attesa, invece di fidarsi del payload.
 */

import type { AgentPlanStep, AgentPlanStepStatus } from "../types";

const STATUSES: ReadonlySet<string> = new Set<AgentPlanStepStatus>(["pending", "in_progress", "done", "blocked"]);

export function readPlanSteps(payload: unknown): AgentPlanStep[] | null {
  const steps = (payload as { steps?: unknown } | null | undefined)?.steps;
  if (!Array.isArray(steps)) return null;
  const plan: AgentPlanStep[] = [];
  for (const raw of steps) {
    const step = raw as { title?: unknown; status?: unknown; note?: unknown } | null;
    if (!step || typeof step.title !== "string" || !step.title.trim()) continue;
    if (typeof step.status !== "string" || !STATUSES.has(step.status)) continue;
    plan.push({
      title: step.title,
      status: step.status as AgentPlanStepStatus,
      ...(typeof step.note === "string" && step.note.trim() ? { note: step.note } : {}),
    });
  }
  return plan.length ? plan : null;
}
