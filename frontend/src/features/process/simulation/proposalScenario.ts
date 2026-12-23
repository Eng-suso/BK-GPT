import { diffScenario } from "./scenarioPatch";
import { seedDraftFromTemplate, type ResourceDraft, type ScenarioDraft, type TaskDraft } from "./simulationScenario";
import type { WorkspaceScenario } from "./scenarioWorkspace";
import type { ScenarioTemplate } from "./simulationTypes";

/**
 * M7: una proposta To-Be disegnata diventa uno scenario. I passi rimasti tengono i
 * valori di oggi; quello che oggi non esiste lo dice il consulente, mai un default.
 * Stessa regola di `backend/simulation/drawings.py` (`new_elements`).
 */

export type NewElements = {
  tasks: ScenarioTemplate["tasks"];
  gateways: ScenarioTemplate["gateways"];
  /** Le attese senza una durata scritta nel disegno: senza risposta varrebbero zero. */
  waits: NonNullable<ScenarioTemplate["waits"]>;
  /** I ruoli del disegno nuovo che lo scenario di oggi non ha. */
  resources: NonNullable<ScenarioTemplate["resources"]>;
};

export function newElements(today: ScenarioTemplate, proposed: ScenarioTemplate, asIs: ScenarioDraft): NewElements {
  const tasks = new Set(today.tasks.map((task) => task.element_id));
  const flows = new Map(today.gateways.map((gateway) => [gateway.element_id, new Set(gateway.branches.map((branch) => branch.flow_id))]));
  const waits = new Set((today.waits ?? []).map((wait) => wait.element_id));
  const roles = new Set([...asIs.resources.map((resource) => resource.id), ...(asIs.excludedResourceIds ?? [])]);
  return {
    tasks: proposed.tasks.filter((task) => !tasks.has(task.element_id)),
    gateways: proposed.gateways.filter((gateway) => !gateway.escalation
      && gateway.branches.some((branch) => !flows.get(gateway.element_id)?.has(branch.flow_id))),
    waits: (proposed.waits ?? []).filter((wait) => !waits.has(wait.element_id) && wait.seconds == null),
    resources: (proposed.resources ?? []).filter((resource) => !roles.has(resource.id)),
  };
}

/** La bozza sul disegno della proposta. Un ruolo che il disegno non nomina piu' resta quello confermato oggi. */
export function seedOnDrawing(draft: ScenarioDraft, drawing: ScenarioTemplate): ScenarioDraft {
  const seeded = seedDraftFromTemplate(draft, drawing);
  const confirmed = new Map(draft.resources.map((resource) => [resource.id, resource.parametersConfirmed]));
  return {
    ...seeded,
    resources: seeded.resources.map((resource) => confirmed.has(resource.id)
      ? { ...resource, parametersConfirmed: confirmed.get(resource.id) } : resource),
  };
}

/** L'AS-IS visto sul disegno della proposta, senza gli elementi nuovi: cosi' le loro risposte restano sempre nella patch. */
export function drawingReference(asIs: ScenarioDraft, today: ScenarioTemplate, drawing: ScenarioTemplate): ScenarioDraft {
  const added = newElements(today, drawing, asIs);
  const seeded = seedOnDrawing(asIs, drawing);
  const roles = new Set(added.resources.map((resource) => resource.id));
  return {
    ...seeded,
    resources: seeded.resources.filter((resource) => !roles.has(resource.id)),
    tasks: omit(seeded.tasks, added.tasks.map((task) => task.element_id)),
    gateways: omit(seeded.gateways, added.gateways.map((gateway) => gateway.element_id)),
    ...(seeded.waits ? { waits: omit(seeded.waits, added.waits.map((wait) => wait.element_id)) } : {}),
  };
}

/** Le risposte come le scrive il consulente: vuote finche' non le da'. */
export type ProposalAnswers = {
  tasks: Record<string, { minutes: string; resourceId: string }>;
  /** Percentuale di casi per ogni uscita di una scelta nuova. */
  gateways: Record<string, Record<string, string>>;
  resources: Record<string, { amount: string; costPerHour: string }>;
  /** Ore di attesa. */
  waits: Record<string, string>;
};

export function emptyAnswers(added: NewElements, drawing: ScenarioTemplate): ProposalAnswers {
  return {
    // Chi fa il lavoro lo dice gia' il disegno, se il passo sta in una corsia.
    tasks: Object.fromEntries(added.tasks.map((task) => [task.element_id, {
      minutes: "", resourceId: (drawing.resources ?? []).find((resource) => resource.task_ids.includes(task.element_id))?.id ?? "",
    }])),
    gateways: Object.fromEntries(added.gateways.map((gateway) => [gateway.element_id, Object.fromEntries(gateway.branches.map((branch) => [branch.flow_id, ""]))])),
    resources: Object.fromEntries(added.resources.map((resource) => [resource.id, { amount: "", costPerHour: "" }])),
    waits: Object.fromEntries(added.waits.map((wait) => [wait.element_id, ""])),
  };
}

/** «1.500» puo' essere millecinquecento o uno e mezzo: non si indovina, si chiede di riscriverlo. */
export function hasThousands(text: string): boolean {
  return /^[1-9]\d{0,2}([.,]\d{3})+([.,]\d+)?$/.test(text.trim());
}

/** Un numero scritto all'italiana o all'inglese; `null` se non e' un numero da zero in su, o se e' ambiguo. */
export function readNumber(text: string): number | null {
  if (hasThousands(text)) return null;
  const clean = text.trim().replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(clean)) return null;
  return Number(clean);
}

/** Con due sole uscite la seconda e' il resto: si scrive una volta sola. */
export function withShare(shares: Record<string, string>, flow: string, value: string): Record<string, string> {
  const others = Object.keys(shares).filter((key) => key !== flow);
  const share = readNumber(value);
  if (others.length !== 1) return { ...shares, [flow]: value };
  const rest = share !== null && share <= 100 ? String(Math.round((100 - share) * 100) / 100) : "";
  return { ...shares, [flow]: value, [others[0]!]: rest };
}

export function sharesTotal(shares: Record<string, string>): number | null {
  const values = Object.values(shares).map(readNumber);
  return values.some((value) => value === null) ? null : Math.round(values.reduce<number>((sum, value) => sum + value!, 0) * 100) / 100;
}

/** La patch dello scenario, o `null` finche' manca una risposta. */
export function proposalPatch(
  asIs: ScenarioDraft, today: ScenarioTemplate, drawing: ScenarioTemplate, answers: ProposalAnswers,
): WorkspaceScenario["patch"] | null {
  const reference = drawingReference(asIs, today, drawing);
  const added = newElements(today, drawing, asIs);
  const seeded = seedOnDrawing(asIs, drawing);
  const resources: ResourceDraft[] = [];
  for (const role of added.resources) {
    const answer = answers.resources[role.id];
    const amount = readNumber(answer?.amount ?? "");
    const costPerHour = readNumber(answer?.costPerHour ?? "");
    if (amount === null || !Number.isInteger(amount) || amount < 1 || costPerHour === null) return null;
    resources.push({ ...seeded.resources.find((resource) => resource.id === role.id)!, amount, costPerHour, parametersConfirmed: true });
  }
  const roles = new Set([...reference.resources, ...resources].map((resource) => resource.id));
  const tasks: Record<string, TaskDraft> = {};
  for (const task of added.tasks) {
    const answer = answers.tasks[task.element_id];
    const minutes = readNumber(answer?.minutes ?? "");
    if (minutes === null || !answer || !roles.has(answer.resourceId)) return null;
    // Una durata sola detta dal consulente e' quella per tutti: nessuna variabilita' aggiunta.
    tasks[task.element_id] = { meanMinutes: minutes, distribution: "fixed", resourceId: answer.resourceId, assignmentSource: "manual" };
  }
  const moved = Object.fromEntries(Object.entries(reference.tasks).flatMap(([id, task]) => {
    const role = movedTo(id, today, drawing);
    return role && role !== task.resourceId && roles.has(role) ? [[id, { ...task, resourceId: role, assignmentSource: "manual" as const }]] : [];
  }));
  const gateways: Record<string, Record<string, number>> = {};
  for (const gateway of added.gateways) {
    const shares = answers.gateways[gateway.element_id];
    if (!shares || sharesTotal(shares) !== 100) return null;
    gateways[gateway.element_id] = Object.fromEntries(Object.entries(shares).map(([flow, share]) => [flow, readNumber(share)!]));
  }
  const waits: NonNullable<ScenarioDraft["waits"]> = {};
  for (const wait of added.waits) {
    const hours = readNumber(answers.waits[wait.element_id] ?? "");
    if (hours === null) return null;
    waits[wait.element_id] = { meanMinutes: hours * 60, distribution: "fixed" };
  }
  return diffScenario(reference, {
    ...reference,
    resources: [...reference.resources, ...resources],
    tasks: { ...reference.tasks, ...moved, ...tasks },
    gateways: { ...reference.gateways, ...gateways },
    ...(added.waits.length ? { waits: { ...reference.waits, ...waits } } : {}),
  }) as WorkspaceScenario["patch"];
}

/** Il ruolo a cui il disegno nuovo sposta un passo rimasto, o `null`: anche se oggi chi lo fa l'ha scelto il consulente. */
function movedTo(taskId: string, today: ScenarioTemplate, drawing: ScenarioTemplate): string | null {
  const roleOf = (template: ScenarioTemplate) => (template.resources ?? []).find((resource) => resource.task_ids.includes(taskId));
  const [before, after] = [roleOf(today), roleOf(drawing)];
  return before && after && before.id !== after.id && before.name !== after.name ? after.id : null;
}

/** Gli id nuovi del disegno: la loro risposta non si puo' togliere, solo cambiare. */
export function answeredIds(added: NewElements): Set<string> {
  return new Set([...added.tasks, ...added.gateways, ...added.waits].map((element) => element.element_id));
}

function omit<T>(all: Record<string, T>, ids: string[]): Record<string, T> {
  return Object.fromEntries(Object.entries(all).filter(([id]) => !ids.includes(id)));
}
