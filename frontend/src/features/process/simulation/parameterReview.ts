import type { MeasuredParameter } from "./eventlog/eventLogTypes";
import type { ParameterOrigin, ScenarioDraft } from "./simulationScenario";
import { CONFLICT_SPREAD } from "./sourceConflicts";
import type { ParameterAlternative, ParameterProposal, ParameterReason, ScenarioTemplate } from "./simulationTypes";

/**
 * «Revisione parametri»: ogni valore dello scenario, da dove viene e cosa resta
 * da fare. Regole: ciò che il consulente ha scritto non si sovrascrive mai; un
 * valore letto in un'intervista si inserisce da solo solo dove c'è ancora il
 * predefinito, e solo se la fonte ha un unico significato possibile.
 * Funzioni pure: nessun accesso alla rete.
 */

export type ParameterKind = ParameterProposal["kind"];
export type ParameterStatus = "review" | "missing" | "confirmed";
export type ParameterOriginKind = "interview" | "log" | "manual" | "default";

export type ParameterRow = {
  key: string;
  kind: ParameterKind;
  /** Attività, ruolo o decisione; vuoto per gli arrivi. */
  name: string;
  /** Il ramo di una decisione. */
  branch?: string;
  value: number;
  status: ParameterStatus;
  origin: ParameterOriginKind;
  /** Il valore letto nella fonte, quando il consulente l'ha cambiato. */
  restorable: number | null;
  /** Le letture nelle fonti: una sola se è quella in uso, tutte se c'è da scegliere. */
  alternatives: ParameterAlternative[];
  reasons: (ParameterReason | MeasuredReason)[];
  /** Lo stesso valore misurato sull'event log. */
  measured: MeasuredParameter | null;
  /** (misurato - in uso) / in uso; null se il valore in uso è già quello misurato. */
  gap: number | null;
};

type MeasuredReason = MeasuredParameter["reasons"][number] | "measured_gap";
/** Il log da cui vengono i valori misurati. */
export type MeasuredLog = { id: string; name: string };

const DEFAULT_ARRIVAL = 30;
const measuredKey = (m: MeasuredParameter) => parameterKey(m.kind, m.target_id, m.parent_id);
const sourced = (origin: ParameterOrigin | undefined): boolean => origin?.claimId !== undefined || origin?.logId !== undefined;

export function parameterKey(kind: ParameterKind, target: string | null, parent: string | null = null): string {
  if (kind === "arrival") return "arrival";
  return kind === "branch" ? `branch:${parent}/${target}` : `${kind}:${target}`;
}

const proposalKey = (p: ParameterProposal) => parameterKey(p.kind, p.target_id, p.parent_id);

/** Le proposte che si inseriscono da sole, come testo: cambia solo se cambia ciò che dicono. */
export function suggestionKey(proposals: ParameterProposal[]): string {
  return proposals.flatMap((p) => (p.suggested === null ? [] : [`${proposalKey(p)}=${p.alternatives[p.suggested]?.value}`])).join("|");
}

function split(key: string): { kind: ParameterKind; target: string; flow: string } {
  const at = key.indexOf(":");
  if (at < 0) return { kind: "arrival", target: "", flow: "" };
  const kind = key.slice(0, at) as ParameterKind;
  const target = key.slice(at + 1);
  if (kind !== "branch") return { kind, target, flow: "" };
  const slash = target.lastIndexOf("/");
  return { kind, target: target.slice(0, slash), flow: target.slice(slash + 1) };
}

export function readParameter(draft: ScenarioDraft, key: string): number | null {
  const { kind, target, flow } = split(key);
  if (kind === "arrival") return draft.arrivalIntervalMinutes;
  if (kind === "duration") return draft.tasks[target]?.meanMinutes ?? null;
  if (kind === "branch") return draft.gateways[target]?.[flow] ?? null;
  const resource = draft.resources.find((r) => r.id === target);
  return resource ? (kind === "headcount" ? resource.amount : resource.costPerHour) : null;
}

/** Il valore che DeliR scrive quando nessuno ha detto niente. */
function isDefault(draft: ScenarioDraft, key: string): boolean {
  const { kind, target } = split(key);
  const value = readParameter(draft, key);
  if (kind === "arrival") return value === DEFAULT_ARRIVAL && !draft.arrival;
  if (kind === "duration") return value === draft.defaultTaskMinutes;
  if (kind === "branch") {
    const shares = Object.values(draft.gateways[target] ?? {});
    return !draft.gatewayRules?.[target] && shares.every((share) => Math.abs(share - 100 / shares.length) <= 0.75);
  }
  const resource = draft.resources.find((r) => r.id === target);
  return resource?.parametersConfirmed === false && value === (kind === "headcount" ? 1 : 0);
}

const round = (value: number) => Math.round(value * 100) / 100;

/** Scrive un valore nella bozza, senza toccarne l'origine. */
function writeParameter(draft: ScenarioDraft, key: string, value: number): ScenarioDraft {
  const { kind, target, flow } = split(key);
  if (kind === "arrival") return { ...draft, arrivalIntervalMinutes: value };
  if (kind === "duration") return { ...draft, tasks: { ...draft.tasks, [target]: { ...draft.tasks[target], meanMinutes: value } } };
  if (kind === "branch") {
    const shares = { ...draft.gateways[target], [flow]: value };
    const others = Object.keys(shares).filter((id) => id !== flow);
    // Con due rami il secondo è ciò che resta: le quote tornano sempre a 100.
    if (others.length === 1 && value >= 0 && value <= 100) shares[others[0]] = round(100 - value);
    return { ...draft, gateways: { ...draft.gateways, [target]: shares } };
  }
  const field = kind === "headcount" ? { amount: value } : { costPerHour: value };
  return { ...draft, resources: draft.resources.map((r) => (r.id === target ? { ...r, ...field, parametersConfirmed: false } : r)) };
}

function withOrigin(draft: ScenarioDraft, key: string, origin: ParameterOrigin): ScenarioDraft {
  return { ...draft, parameterOrigins: { ...draft.parameterOrigins, [key]: origin } };
}

/** L'origine di un valore ancora uguale a quello letto nella fonte o misurato sul log. */
export function sourceOrigin(draft: ScenarioDraft, key: string): ParameterOrigin | null {
  const origin = draft.parameterOrigins?.[key];
  return origin && sourced(origin) && origin.value === readParameter(draft, key) ? origin : null;
}

/** Usa il valore misurato sul log. */
export function applyMeasured(draft: ScenarioDraft, key: string, measured: MeasuredParameter, log: MeasuredLog, confirmed: boolean): ScenarioDraft {
  const value = round(measured.value);
  const next = withOrigin(writeParameter(draft, key, value), key, { value, logId: log.id, label: log.name, ...(confirmed ? { confirmed } : {}) });
  return confirmed ? settleResources(next) : next;
}

/**
 * Inserisce i valori misurati dove c'è ancora il predefinito, e aggiorna quelli di un log
 * precedente che nessuno ha confermato né cambiato. La stessa bozza se non cambia niente.
 */
export function prefillMeasured(draft: ScenarioDraft, parameters: MeasuredParameter[], log: MeasuredLog): ScenarioDraft {
  const free = (m: MeasuredParameter) => {
    const key = measuredKey(m);
    const value = readParameter(draft, key);
    const known = draft.parameterOrigins?.[key];
    if (value === null || m.reasons.length > 0) return false;
    // Un ruolo si conferma anche dalla sua sezione, senza passare da qui.
    if (m.kind === "headcount" && draft.resources.find((r) => r.id === m.target_id)?.parametersConfirmed !== false) return false;
    return known ? known.logId !== undefined && !known.confirmed && known.value === value : isDefault(draft, key);
  };
  // Le quote di una decisione tornano a 100 insieme: se una è decisa, restano ferme tutte.
  const held = new Set(parameters.filter((m) => m.kind === "branch" && !free(m)).map((m) => m.parent_id));
  const open = parameters.filter((m) => free(m) && !(m.kind === "branch" && held.has(m.parent_id))
    && !(draft.parameterOrigins?.[measuredKey(m)]?.logId === log.id && readParameter(draft, measuredKey(m)) === round(m.value)));
  return open.reduce((next, m) => applyMeasured(next, measuredKey(m), m, log, false), draft);
}

/** Usa una lettura della fonte: valore, origine e, per una durata, la fonte collegata all'attività. */
export function applyAlternative(draft: ScenarioDraft, key: string, alternative: ParameterAlternative, confirmed: boolean): ScenarioDraft {
  const { kind, target } = split(key);
  const value = round(alternative.value);
  let next = writeParameter(draft, key, value);
  if (kind === "duration") {
    const task = next.tasks[target];
    const linked = task.claims ?? [];
    if (!linked.some((claim) => claim.claimId === alternative.claim_id)) {
      const claims = [...linked, { claimId: alternative.claim_id, label: alternative.source_name }];
      next = { ...next, tasks: { ...next.tasks, [target]: { ...task, claims } } };
    }
  }
  next = withOrigin(next, key, { value, claimId: alternative.claim_id, label: alternative.source_name, ...(confirmed ? { confirmed } : {}) });
  return confirmed ? settleResources(next) : next;
}

/** Inserisce i valori delle interviste dove c'è ancora il predefinito. La stessa bozza se non cambia niente. */
export function prefillDraft(draft: ScenarioDraft, proposals: ParameterProposal[]): ScenarioDraft {
  // Prima si decide su tutta la bozza com'è: scrivere un ramo toglie il predefinito anche all'altro.
  const open = proposals.filter((p) => {
    const key = proposalKey(p);
    return p.suggested !== null && p.alternatives[p.suggested] !== undefined && !draft.parameterOrigins?.[key]
      && readParameter(draft, key) !== null && isDefault(draft, key)
      && !(p.target_id && draft.dismissedClaims?.[p.target_id]?.includes(p.alternatives[p.suggested].claim_id));
  });
  return open.reduce((next, p) => applyAlternative(next, proposalKey(p), p.alternatives[p.suggested!], false), draft);
}

/** Un valore scritto a mano: è già una decisione. La proposta resta, per poterla ripristinare. */
export function editParameter(draft: ScenarioDraft, key: string, value: number): ScenarioDraft {
  const known = draft.parameterOrigins?.[key];
  const next = writeParameter(draft, key, value);
  const { kind } = split(key);
  if (kind !== "headcount" && kind !== "hourly_cost") return next;
  // Un ruolo si conferma valore per valore: ciò che è scritto a mano si ricorda come deciso, se è un valore valido.
  if (!known || !sourced(known)) return settleResources(withOrigin(next, key, { value, confirmed: validParameter(kind, value) }));
  return settleResources(withOrigin(next, key, { ...known, manual: value !== known.value && validParameter(kind, value) ? value : undefined }));
}

export function confirmParameter(draft: ScenarioDraft, key: string): ScenarioDraft {
  const value = readParameter(draft, key);
  if (value === null) return draft;
  const known = draft.parameterOrigins?.[key];
  const origin = known && known.value === value ? { ...known, confirmed: true } : { value, confirmed: true };
  return settleResources(withOrigin(draft, key, origin));
}

export function confirmParameters(draft: ScenarioDraft, keys: string[]): ScenarioDraft {
  return keys.reduce(confirmParameter, draft);
}

const decided = (origin: ParameterOrigin | undefined, value: number) =>
  origin !== undefined && (origin.manual === value || (origin.confirmed === true && origin.value === value));

/** Un ruolo è pronto quando persone e costo sono confermati tutti e due. */
function settleResources(draft: ScenarioDraft): ScenarioDraft {
  const settled = (kind: "headcount" | "hourly_cost", id: string, value: number) => {
    const origin = draft.parameterOrigins?.[`${kind}:${id}`];
    return decided(origin, value);
  };
  return { ...draft, resources: draft.resources.map((r) =>
    r.parametersConfirmed === false && settled("headcount", r.id, r.amount) && settled("hourly_cost", r.id, r.costPerHour)
      ? { ...r, parametersConfirmed: true } : r) };
}

/** Un valore che la bozza può usare. */
export function validParameter(kind: ParameterKind, value: number): boolean {
  if (!Number.isFinite(value)) return false;
  if (kind === "headcount") return Number.isInteger(value) && value >= 1 && value <= 1000;
  if (kind === "branch") return value >= 0 && value <= 100;
  return kind === "hourly_cost" ? value >= 0 : value > 0;
}

export function parameterRows({ draft, template, proposals, measured }: {
  draft: ScenarioDraft;
  template: ScenarioTemplate | null;
  proposals: ParameterProposal[];
  measured: MeasuredParameter[];
}): ParameterRow[] {
  const byKey = new Map(proposals.map((p) => [proposalKey(p), p]));
  const measuredByKey = new Map(measured.map((m) => [measuredKey(m), m]));
  const row = (kind: ParameterKind, target: string | null, name: string, parent: string | null = null, branch?: string): ParameterRow[] => {
    const key = parameterKey(kind, target, parent);
    const value = readParameter(draft, key);
    if (value === null) return [];
    const real = measuredByKey.get(key) ?? null;
    const judged = judge(draft, key, value, byKey.get(key), real);
    const gap = real && value > 0 && round(real.value) !== value ? (real.value - value) / value : null;
    // Un predefinito non lo ha dichiarato nessuno: non può essere in disaccordo.
    const disagrees = judged.status === "review" && judged.origin !== "default" && gap !== null && Math.abs(gap) > CONFLICT_SPREAD;
    return [{ key, kind, name, ...(branch === undefined ? {} : { branch }), value, measured: real, gap, ...judged,
      reasons: disagrees ? [...judged.reasons, "measured_gap" as const] : judged.reasons }];
  };
  return [
    // Con le fasce orarie il ritmo degli arrivi si legge nella sua sezione, non in un numero solo.
    ...(draft.arrival?.bands?.length ? [] : row("arrival", null, "")),
    ...(template?.tasks ?? []).flatMap((task) => row("duration", task.element_id, task.name || task.element_id)),
    ...draft.resources.flatMap((r) => [...row("headcount", r.id, r.name), ...row("hourly_cost", r.id, r.name)]),
    ...(template?.gateways ?? []).flatMap((gateway) => (gateway.escalation || draft.gatewayRules?.[gateway.element_id] ? []
      : gateway.branches.flatMap((b) => row("branch", b.flow_id, gateway.name || gateway.element_id, gateway.element_id, b.flow_name || b.target_name)))),
  ];
}

function judge(draft: ScenarioDraft, key: string, value: number, proposal: ParameterProposal | undefined, measured: MeasuredParameter | null):
  Pick<ParameterRow, "status" | "origin" | "restorable" | "alternatives" | "reasons"> {
  const known = draft.parameterOrigins?.[key];
  const all = proposal?.alternatives ?? [];
  const reasonsOf = (list: ParameterAlternative[]): ParameterReason[] => [...new Set(list.flatMap((a) => a.reasons))];
  const { kind, target } = split(key);
  const staffing = kind === "headcount" || kind === "hourly_cost";
  const ready = !staffing || draft.resources.find((r) => r.id === target)?.parametersConfirmed !== false;

  if (known?.claimId !== undefined && known.value === value) {
    const used = all.filter((a) => a.claim_id === known.claimId);
    const confirmed = known.confirmed === true || (staffing && ready);
    return { status: confirmed ? "confirmed" : "review", origin: "interview", restorable: null, alternatives: used, reasons: confirmed ? [] : reasonsOf(used) };
  }
  if (known?.logId !== undefined && known.value === value) {
    const confirmed = known.confirmed === true || (staffing && ready);
    // Le letture nelle interviste restano a portata di mano: si può tornare al valore dichiarato.
    return { status: confirmed ? "confirmed" : "review", origin: "log", restorable: null, alternatives: all, reasons: confirmed ? [] : measured?.reasons ?? [] };
  }
  const restorable = known && sourced(known) ? known.value : null;
  const byHand = known !== undefined && (known.manual === value || (!sourced(known) && known.value === value));
  const origin: ParameterOriginKind = isDefault(draft, key) && !(staffing && byHand) ? "default" : "manual";
  if (decided(known, value) || (staffing && ready)) return { status: "confirmed", origin, restorable, alternatives: [], reasons: [] };
  if (!staffing && origin !== "default") return { status: "confirmed", origin, restorable, alternatives: [], reasons: [] };
  if (all.length > 0 && restorable === null) return { status: "review", origin, restorable, alternatives: all, reasons: reasonsOf(all) };
  return { status: origin === "default" ? "missing" : "review", origin, restorable, alternatives: [], reasons: [] };
}

/** I valori che si confermano tutti insieme: già inseriti da una fonte, e che il log non smentisce. */
export function confirmableKeys(rows: ParameterRow[]): string[] {
  return rows.filter((r) => r.status === "review" && (r.origin === "interview" || r.origin === "log") && !r.reasons.includes("measured_gap")
    && validParameter(r.kind, r.value)).map((r) => r.key);
}

/** Le righe non ancora decise che possono prendere il valore misurato, senza riserve. */
export function measurableRows(rows: ParameterRow[]): (ParameterRow & { measured: MeasuredParameter })[] {
  const decision = (r: ParameterRow) => split(r.key).target;
  const held = new Set(rows.filter((r) => r.kind === "branch" && r.status === "confirmed").map(decision));
  return rows.filter((r): r is ParameterRow & { measured: MeasuredParameter } =>
    r.status !== "confirmed" && !(r.kind === "branch" && held.has(decision(r))) && r.origin !== "log" && r.measured !== null && r.measured.reasons.length === 0 && validParameter(r.kind, round(r.measured.value)));
}

/** Usa i valori misurati di più righe insieme: li sceglie il consulente, quindi sono confermati. */
export function applyMeasuredRows(draft: ScenarioDraft, rows: ReturnType<typeof measurableRows>, log: MeasuredLog): ScenarioDraft {
  return rows.reduce((next, r) => applyMeasured(next, r.key, r.measured, log, true), draft);
}
