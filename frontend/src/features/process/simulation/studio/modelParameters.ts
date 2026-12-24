/**
 * What the inspector shows for one element of a run's Simulation IR (SIM-20a):
 * every assignment of an activity (resource, calendar, duration with all its
 * parameters) and every branch of a gateway (probability or rule), each with
 * its provenance on the IR's five-level scale.
 *
 * The IR is the truth of the run: a parameter without provenance is an
 * assumption nobody stated, never a value the consultant chose.
 *
 * Pure: no IO, no React.
 */

import {
  activityProvenance,
  gatewayProvenance,
  type FieldProvenance,
} from "../simulationProvenance";
import type { ParameterProvenance, ScenarioElementProvenance, ScenarioTemplate } from "../simulationTypes";
import type { IrDistribution, IrRule, RunModel } from "./runModel";

/** The calendar `ir/from_request.py` gives every resource without one. */
export const STANDARD_CALENDAR_ID = "delir-calendar-standard";
/** SIM-09b: il calendario dei sistemi senza calendario, 24 ore su 24. */
export const ALWAYS_CALENDAR_ID = "delir-calendar-always";

export type DurationView =
  | { kind: "fixed"; valueSeconds: number }
  | { kind: "uniform"; minSeconds: number; maxSeconds: number }
  | {
      kind: "exponential" | "normal" | "lognormal" | "gamma";
      meanSeconds: number;
      /** Spread; the exponential has none of its own. */
      stdSeconds: number | null;
      minSeconds: number;
      maxSeconds: number;
    };

export type CalendarView =
  | { standard: true }
  | { standard: false; always: true }
  | { standard: false; name: string; periods: { fromDay: string; toDay: string; begin: string; end: string }[] };

export type AssignmentView = {
  resource: { name: string; amount: number; costPerHour: number; calendar: CalendarView; shifts: { amount: number; calendar: CalendarView }[]; system: boolean; agent: boolean } | null;
  duration: DurationView;
  provenance: FieldProvenance;
};

export type BranchView = {
  flowId: string;
  /** Flow name, else target name, else the flow id. */
  label: string;
  probability: number;
  /** OR of AND groups; null = the branch is chosen by probability. */
  condition: IrRule[][] | null;
  provenance: FieldProvenance;
};

export type ArrivalBandView = { fromDay: string; toDay: string; begin: string; end: string; meanSeconds: number };
export type ArrivalView = {
  duration: DurationView; calendar: CalendarView; provenance: FieldProvenance; bands: ArrivalBandView[];
  /** SIM-08b: i mesi con un ritmo proprio, nell'ordine dell'anno. */
  months: { month: number; factor: number }[];
};

export type DurationByView = { attribute: string; variants: { value: string | null; upTo: number | null; duration: DurationView }[] };

/** SIM-35: chi saltava l'attivita' e chi tornava indietro a rifarla nel run. */
export type FlowRulesView = {
  skip: { probability: number; condition: IrRule[][] | null } | null;
  rework: { backTo: string; backToName: string; probability: number; maxRepeats: number; condition: IrRule[][] | null } | null;
};

/** SIM-33b: una fascia oraria d'inizio e il fattore sulla durata. */
export type DurationWindowView = { fromDay: string; toDay: string; begin: string; end: string; factor: number };
/** SIM-31b: l'esito che l'attivita' dava al caso, con la quota di ogni categoria. */
export type OutcomeView = { name: string; options: { value: string; probability: number }[] };
export type ElementView =
  | { kind: "activity"; assignments: AssignmentView[]; durationBy: DurationByView | null; flowRules: FlowRulesView; durationWindows: DurationWindowView[]; batch: { days: string[]; time: string } | null; instances: { count: number; sequential: boolean } | null; outcomes: OutcomeView[] }
  | { kind: "gateway"; branches: BranchView[]; provenance: FieldProvenance; escalation: EscalationView | null };

/** SIM-11c: un timer intermedio che il caso aspettava, con la durata simulata. */
export type WaitView = { name: string; kind: "timer" | "message" | "signal" | "conditional"; duration: DurationView | null; manual: boolean };

export function waitFromModel(model: RunModel, elementId: string): WaitView | null {
  const wait = (model.waits ?? []).find((w) => w.element_id === elementId);
  if (!wait) return null;
  return {
    name: wait.name || wait.element_id,
    kind: wait.kind,
    duration: wait.duration ? durationView(wait.duration) : null,
    manual: wait.provenance?.origin === "manual",
  };
}

/** SIM-35: un timer d'escalation; la quota dei rami veniva dalla durata dell'attivita'. */
/** SIM-11g: ``interrupting`` falso per un timer che fa partire il ramo senza fermare l'attivita'. */
export type EscalationView = { afterSeconds: number; activityName: string; interrupting: boolean };

/** SIM-12: chi passava prima in coda nel run, dalla priorita' 1. */
export function prioritiesFromModel(model: RunModel): { level: number; condition: IrRule[][] }[] {
  return [...(model.priority_rules ?? [])].sort((a, b) => a.level - b.level).map((rule) => ({ level: rule.level, condition: rule.condition.any_of }));
}

/** Come arrivavano i casi nel run (A2-3): lo mostra l'evento di inizio. */
export function arrivalFromModel(model: RunModel): ArrivalView | null {
  if (!model.arrival) return null;
  return {
    duration: durationView(model.arrival.interarrival),
    calendar: calendarView(model, model.arrival.calendar_id),
    provenance: parameterProvenance(model.arrival.provenance, activityProvenance(false, undefined), activityProvenance(true, undefined)),
    bands: (model.arrival.bands ?? []).map((band) => ({
      fromDay: band.from_day, toDay: band.to_day, begin: band.begin.slice(0, 5), end: band.end.slice(0, 5), meanSeconds: band.mean_seconds,
    })),
    months: [...(model.arrival.months ?? [])].sort((a, b) => a.month - b.month),
  };
}

export function durationView(distribution: IrDistribution): DurationView {
  switch (distribution.kind) {
    case "fixed":
      return { kind: "fixed", valueSeconds: distribution.value };
    case "uniform":
      return { kind: "uniform", minSeconds: distribution.minimum, maxSeconds: distribution.maximum };
    case "exponential":
      return { kind: "exponential", meanSeconds: distribution.mean, stdSeconds: null, minSeconds: distribution.minimum, maxSeconds: distribution.maximum };
    case "normal":
      return { kind: "normal", meanSeconds: distribution.mean, stdSeconds: distribution.std, minSeconds: distribution.minimum, maxSeconds: distribution.maximum };
    case "lognormal":
    case "gamma":
      return {
        kind: distribution.kind,
        meanSeconds: distribution.mean,
        stdSeconds: Math.sqrt(distribution.variance),
        minSeconds: distribution.minimum,
        maxSeconds: distribution.maximum,
      };
  }
}

/** The IR's own provenance, with the structural one (discovery) as context. */
function parameterProvenance(
  own: ParameterProvenance | null | undefined,
  structural: FieldProvenance,
  manual: FieldProvenance,
): FieldProvenance {
  if (!own) return structural;
  const sources = [...own.sources, ...(structural.sources ?? [])];
  const base: FieldProvenance =
    own.origin === "manual"
      ? manual
      : { origin: own.origin, confidence: own.confidence ?? structural.confidence, evidence: structural.evidence, hintRef: structural.hintRef };
  return { ...base, confidence: own.confidence ?? base.confidence, sources: sources.length ? sources : undefined };
}

function calendarView(model: RunModel, calendarId: string): CalendarView {
  if (calendarId === STANDARD_CALENDAR_ID) return { standard: true };
  if (calendarId === ALWAYS_CALENDAR_ID) return { standard: false, always: true };
  const calendar = model.calendars.find((c) => c.id === calendarId);
  if (!calendar) return { standard: false, name: calendarId, periods: [] };
  return {
    standard: false,
    name: calendar.name,
    periods: calendar.periods.map((p) => ({ fromDay: p.from_day, toDay: p.to_day, begin: p.begin.slice(0, 5), end: p.end.slice(0, 5) })),
  };
}

export function elementFromModel(
  model: RunModel,
  elementId: string,
  element?: ScenarioElementProvenance,
  template?: ScenarioTemplate | null,
): ElementView | null {
  const activity = model.activities.find((a) => a.element_id === elementId);
  if (activity) {
    const resources = new Map(model.pools.flatMap((pool) => pool.resources).map((r) => [r.id, r]));
    const structural = activityProvenance(false, element);
    return {
      kind: "activity",
      flowRules: {
        skip: activity.skip ? { probability: activity.skip.probability, condition: activity.skip.condition?.any_of ?? null } : null,
        rework: activity.rework
          ? {
            backTo: activity.rework.back_to,
            backToName: model.activities.find((a) => a.element_id === activity.rework?.back_to)?.name || activity.rework.back_to,
            probability: activity.rework.probability,
            maxRepeats: activity.rework.max_repeats,
            condition: activity.rework.condition?.any_of ?? null,
          }
          : null,
      },
      instances: (activity.instances ?? 1) > 1 ? { count: activity.instances ?? 1, sequential: activity.sequential_instances ?? true } : null,
      outcomes: (model.attribute_updates ?? []).flatMap((update) => update.element_id === elementId && update.options
        ? [{ name: update.name, options: update.options }] : []),
      batch: activity.batch ? { days: activity.batch.days, time: activity.batch.time.slice(0, 5) } : null,
      durationWindows: (activity.duration_windows ?? []).map((w) => ({
        fromDay: w.from_day, toDay: w.to_day, begin: w.begin.slice(0, 5), end: w.end.slice(0, 5), factor: w.factor,
      })),
      durationBy: activity.duration_by
        ? { attribute: activity.duration_by.attribute, variants: activity.duration_by.variants.map((v) => ({ value: v.value ?? null, upTo: v.up_to ?? null, duration: durationView(v.duration) })) }
        : null,
      assignments: activity.assignments.map((assignment) => {
        const resource = resources.get(assignment.resource_id);
        return {
          resource: resource
            ? {
              name: resource.name, amount: resource.amount, costPerHour: resource.cost_per_hour, calendar: calendarView(model, resource.calendar_id),
              shifts: (resource.shifts ?? []).map((shift) => ({ amount: shift.amount, calendar: calendarView(model, shift.calendar_id) })),
              system: resource.kind === "system", agent: resource.kind === "agent",
            }
            : null,
          duration: durationView(assignment.duration),
          provenance: parameterProvenance(assignment.provenance, structural, activityProvenance(true, element)),
        };
      }),
    };
  }

  const gateway = model.gateways.find((g) => g.element_id === elementId);
  if (!gateway) return null;
  const flows = new Map(
    (template?.gateways.find((g) => g.element_id === elementId)?.branches ?? []).map((b) => [b.flow_id, b.flow_name || b.target_name]),
  );
  const touched = gateway.branches.some((b) => b.provenance != null || b.condition != null);
  const structural = gatewayProvenance(touched, element);
  return {
    kind: "gateway",
    provenance: structural,
    escalation: gateway.escalation
      ? {
        afterSeconds: gateway.escalation.after_seconds,
        interrupting: gateway.escalation.interrupting ?? true,
        activityName: model.activities.find((a) => a.element_id === gateway.escalation?.activity_id)?.name || gateway.escalation.activity_id,
      }
      : null,
    branches: gateway.branches.map((branch) => ({
      flowId: branch.flow_id,
      label: flows.get(branch.flow_id) || branch.flow_id,
      probability: branch.probability,
      condition: branch.condition?.any_of ?? null,
      provenance: parameterProvenance(branch.provenance, gatewayProvenance(false, element), gatewayProvenance(true, element)),
    })),
  };
}
