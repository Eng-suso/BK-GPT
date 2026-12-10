/**
 * What changed between two versions of the same diagram, as the consultant
 * reads it: steps, roles and pools added, renamed, moved or removed, and how
 * many connections changed. Geometry (diagram interchange) is not a change:
 * the layout redraws it on every save.
 */

const BPMN_NS = "http://www.omg.org/spec/BPMN/20100524/MODEL";

// Containers and bookkeeping that carry an id but are not something the
// consultant added or removed.
const IGNORED = new Set([
  "definitions", "process", "collaboration", "laneSet", "childLaneSet",
  "extensionElements",
]);
const CONNECTIONS = new Set([
  "sequenceFlow", "messageFlow", "association", "dataInputAssociation", "dataOutputAssociation",
]);
// Event definitions, conditions and the like belong to their parent element:
// a timer added to an event is a change of that event.
const PART_OF_PARENT = /EventDefinition$|^conditionExpression$|^timeDuration$|^timeDate$|^timeCycle$/;

export type CanvasChangeItem = {
  id: string;
  type: string;
  name: string;
  connection: boolean;
};

export type CanvasChanges = {
  added: CanvasChangeItem[];
  changed: CanvasChangeItem[];
  removed: CanvasChangeItem[];
};

type Snapshot = Map<string, { item: CanvasChangeItem; signature: string }>;

function snapshot(xml: string): Snapshot | null {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  if (doc.getElementsByTagName("parsererror").length) return null;
  const result: Snapshot = new Map();
  const all = doc.getElementsByTagNameNS(BPMN_NS, "*");
  for (const element of Array.from(all)) {
    const id = element.getAttribute("id");
    const type = element.localName;
    if (!id || IGNORED.has(type) || PART_OF_PARENT.test(type)) continue;
    const parts: string[] = [type, element.getAttribute("name") ?? ""];
    for (const attribute of ["sourceRef", "targetRef", "attachedToRef", "processRef"]) {
      parts.push(element.getAttribute(attribute) ?? "");
    }
    const parentId = element.parentElement?.getAttribute("id") ?? "";
    parts.push(parentId);
    for (const child of Array.from(element.children)) {
      if (child.namespaceURI !== BPMN_NS) continue;
      if (child.localName === "documentation") parts.push(`doc:${child.textContent ?? ""}`);
      else if (child.localName === "flowNodeRef") parts.push(`ref:${child.textContent ?? ""}`);
      else if (PART_OF_PARENT.test(child.localName)) parts.push(`def:${child.localName}`);
    }
    result.set(id, {
      item: { id, type, name: (element.getAttribute("name") ?? "").trim(), connection: CONNECTIONS.has(type) },
      signature: parts.join("\u0000"),
    });
  }
  return result;
}

/** `null` when either document cannot be read: no summary rather than a wrong one. */
export function diffCanvasModels(beforeXml: string, afterXml: string): CanvasChanges | null {
  const before = snapshot(beforeXml);
  const after = snapshot(afterXml);
  if (!before || !after) return null;
  const changes: CanvasChanges = { added: [], changed: [], removed: [] };
  for (const [id, entry] of after) {
    const previous = before.get(id);
    if (!previous) changes.added.push(entry.item);
    else if (previous.signature !== entry.signature) changes.changed.push(entry.item);
  }
  for (const [id, entry] of before) if (!after.has(id)) changes.removed.push(entry.item);
  return changes;
}

export function hasCanvasChanges(changes: CanvasChanges | null): changes is CanvasChanges {
  return Boolean(changes && (changes.added.length || changes.changed.length || changes.removed.length));
}
