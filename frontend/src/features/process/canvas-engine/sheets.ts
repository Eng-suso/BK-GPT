import { NS } from "./types";

/** Le attivita' che contengono un flusso loro. */
export const CONTAINER = /^(subProcess|transaction|adHocSubProcess)$/;

/** Una parte del processo con un foglio suo. */
export type Sheet = { id: string; name: string };

const isContainer = (node: Element) => node.namespaceURI === NS.bpmn && CONTAINER.test(node.localName);
const sheetOf = (node: Element): Sheet => ({ id: node.id, name: node.getAttribute("name")?.trim() ?? "" });

/**
 * I fogli di un documento BPMN.
 *
 * Un sottoprocesso chiuso mostra un rettangolo sul foglio che lo contiene, e
 * il suo flusso su un foglio suo. Qui si risponde a due domande: su quale
 * foglio sta un elemento, e quale strada porta a quel foglio.
 */
export class Sheets {
  private readonly nodes = new Map<string, Element>();
  private readonly containers: Element[] = [];

  constructor(document: Document) {
    const drawnOpen = new Set<string>();
    for (const shape of Array.from(document.getElementsByTagNameNS(NS.bpmndi, "BPMNShape")))
      if (shape.getAttribute("isExpanded") === "true") drawnOpen.add(shape.getAttribute("bpmnElement") ?? "");
    for (const node of Array.from(document.getElementsByTagNameNS(NS.bpmn, "*"))) {
      if (!node.id) continue;
      this.nodes.set(node.id, node);
      // Un sottoprocesso disegnato aperto mostra gia' il suo flusso dov'e'.
      if (isContainer(node) && !drawnOpen.has(node.id)) this.containers.push(node);
    }
  }

  has(id: string | null | undefined): id is string {
    return Boolean(id && this.containers.some(node => node.id === id));
  }

  /** Il foglio di un elemento: `null` la vista d'insieme, `undefined` se il documento non lo contiene. */
  of(id: string): string | null | undefined {
    const node = this.nodes.get(id);
    return node ? this.above(node)?.id ?? null : undefined;
  }

  /** I fogli attraversati per arrivare a quello aperto, lui compreso. */
  trail(id: string | null): Sheet[] {
    const trail: Sheet[] = [];
    let node = id ? this.nodes.get(id) : undefined;
    while (node) {
      trail.unshift(sheetOf(node));
      node = this.above(node);
    }
    return trail;
  }

  /** Le parti che stanno accanto a quella aperta, nell'ordine del processo; dalla
   * vista d'insieme, quelle che si possono aprire. */
  siblings(id: string | null): Sheet[] {
    const node = id ? this.nodes.get(id) : undefined;
    const parent = node && this.above(node);
    return inFlowOrder(this.containers.filter(other => this.above(other) === parent)).map(sheetOf);
  }

  /** Quanti elementi un sottoprocesso contiene, anche se non si vedono. */
  holdsContent(id: string): boolean {
    const node = this.nodes.get(id);
    return Boolean(node && isContainer(node) && Array.from(node.children).some(child =>
      child.namespaceURI === NS.bpmn && /Task$|^task$|Event$|Gateway$|Activity$|ubProcess$|^transaction$/.test(child.localName)));
  }

  /** Gli elementi che stanno sotto un foglio, a qualunque profondita'. */
  within(id: string): Element[] {
    const node = this.nodes.get(id);
    return node ? Array.from(node.getElementsByTagNameNS(NS.bpmn, "*")).filter(child => child.id) : [];
  }

  private above(node: Element): Element | undefined {
    for (let parent = node.parentElement; parent; parent = parent.parentElement)
      if (this.containers.includes(parent)) return parent;
    return undefined;
  }
}

/** Le parti nell'ordine in cui il lavoro le attraversa; l'ordine del documento
 * decide fra quelle che non dipendono l'una dall'altra. */
function inFlowOrder(nodes: Element[]): Element[] {
  const scope = nodes[0]?.parentElement;
  if (!scope) return nodes;
  const next = new Map<string, string[]>();
  const targets = new Set<string>();
  for (const flow of Array.from(scope.children).filter(child => child.localName === "sequenceFlow")) {
    const from = flow.getAttribute("sourceRef") ?? "", to = flow.getAttribute("targetRef") ?? "";
    next.set(from, [...(next.get(from) ?? []), to]);
    targets.add(to);
  }
  // Visita in ampiezza dagli inizi: un ritorno indietro non cambia l'ordine.
  const queue = Array.from(scope.children).filter(child => child.id && !targets.has(child.id)).map(child => child.id);
  const reached = new Map<string, number>();
  for (let index = 0; index < queue.length; index++) {
    const id = queue[index];
    if (reached.has(id)) continue;
    reached.set(id, reached.size);
    queue.push(...(next.get(id) ?? []));
  }
  const rank = (node: Element) => reached.get(node.id) ?? Number.MAX_SAFE_INTEGER;
  return nodes.map((node, index) => ({ node, index })).sort((a, b) => rank(a.node) - rank(b.node) || a.index - b.index).map(item => item.node);
}
