import { NS } from "../canvas-engine/types";

const PHASES = "https://delir.app/schema/bpmn/phases";

export type ProcessFlow = { id: string; source: string; target: string; label: string };

/** I passaggi di un processo diviso in fasi, seguiti da una fase all'altra. */
export type FlowsAcrossPhases = {
  flows: ProcessFlow[];
  /** Cio' che esiste solo per disegnare le fasi: le fasi stesse e i loro confini. */
  borders: Set<string>;
  /** Il nome della fase di ogni elemento che sta dentro una fase. */
  phaseOf: Map<string, string>;
};

const children = (node: Element, name: string) =>
  Array.from(node.children).filter(child => child.namespaceURI === NS.bpmn && child.localName === name);
const continues = (node: Element) => (node.getAttributeNS(PHASES, "continues") ?? "").split(/\s+/).filter(Boolean);
const id = (node: Element) => node.getAttribute("id") ?? "";

/**
 * Segue il lavoro da una fase all'altra, come `backend/bpmn/unfold.py`: chi
 * legge i passi uno dopo l'altro non deve fermarsi al confine di una fase. Una
 * fase di cui non si possono piu' seguire i confini resta un passo solo.
 */
export function flowsAcrossPhases(document: Document): FlowsAcrossPhases {
  const flows = new Map<string, ProcessFlow>();
  for (const node of Array.from(document.getElementsByTagNameNS(NS.bpmn, "sequenceFlow")))
    flows.set(id(node), { id: id(node), source: node.getAttribute("sourceRef") ?? "", target: node.getAttribute("targetRef") ?? "", label: node.getAttribute("name") ?? "" });
  const borders = new Set<string>();
  const phaseOf = new Map<string, string>();
  const arrival = new Map<string, string>();
  const departure = new Map<string, string>();

  for (const phase of Array.from(document.getElementsByTagNameNS(NS.bpmn, "subProcess"))) {
    const inner = children(phase, "sequenceFlow");
    const entries = inner.filter(flow => continues(flow).length);
    const endings = children(phase, "endEvent").filter(end => continues(end).length);
    const known = [...entries, ...endings].flatMap(continues).every(flow => flows.has(flow));
    if (!entries.length || !known) continue;
    borders.add(id(phase));
    for (const node of Array.from(phase.children)) if (id(node)) phaseOf.set(id(node), phase.getAttribute("name") ?? "");
    for (const flow of entries) {
      for (const outer of continues(flow)) arrival.set(outer, flow.getAttribute("targetRef") ?? "");
      borders.add(flow.getAttribute("sourceRef") ?? "");
    }
    for (const start of children(phase, "startEvent")) borders.add(id(start));
    for (const end of endings) { departure.set(id(end), continues(end)[0]); borders.add(id(end)); }
    // Il gateway accanto alla fase distingue i suoi ingressi o le sue uscite:
    // dentro la fase quella scelta e' gia' scritta.
    for (const flow of flows.values()) {
      const beside = flow.source === id(phase) ? flow.target : flow.target === id(phase) ? flow.source : "";
      if (beside && document.getElementById(beside)?.localName === "exclusiveGateway" && !entries.concat(endings).flatMap(continues).includes(flow.id)) borders.add(beside);
    }
  }

  const landing = (flow: ProcessFlow, seen = new Set<string>()): string => {
    if (seen.has(flow.id)) return flow.target;
    seen.add(flow.id);
    const target = arrival.get(flow.id) ?? flow.target;
    const onward = flows.get(departure.get(target) ?? "");
    return onward ? landing(onward, seen) : target;
  };
  return {
    flows: [...flows.values()].filter(flow => !borders.has(flow.source)).map(flow => ({ ...flow, target: landing(flow) })),
    borders, phaseOf,
  };
}
