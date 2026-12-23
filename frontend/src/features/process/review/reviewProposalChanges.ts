import { NS } from "../canvas-engine/types";

type ElementRecord = { id: string; label: string; kind: string; rule: string };
type Route = { id: string; source: string; target: string; label: string; rule: string };
type Change = { id: string; kind: "added" | "removed" | "changed" | "routeAdded" | "routeRemoved"; label: string; before?: string; after?: string };

function read(xml: string | null | undefined) {
  if (!xml) return null;
  const document = new DOMParser().parseFromString(xml, "text/xml");
  if (document.querySelector("parsererror")) return null;
  const model = Array.from(document.getElementsByTagNameNS(NS.bpmn, "*"));
  if (!model.some(element => element.localName === "process")) return null;
  const nodes = new Map<string, ElementRecord>();
  const routes: Route[] = [];
  for (const element of model) {
    const kind = element.localName;
    const label = element.getAttribute("name")?.trim() ?? "";
    if (kind === "sequenceFlow") {
      const source = element.getAttribute("sourceRef");
      const target = element.getAttribute("targetRef");
      const rule = element.getElementsByTagNameNS(NS.bpmn, "conditionExpression")[0]?.textContent?.trim() ?? "";
      const id = element.getAttribute("id");
      if (id && source && target) routes.push({ id, source, target, label, rule });
    } else if (/(?:task|event|gateway|subprocess|callactivity)$/i.test(kind)) {
      const id = element.getAttribute("id");
      const rule = element.getAttribute("default") ?? "";
      if (id) nodes.set(id, { id, label, kind, rule });
    }
  }
  return { nodes, routes };
}

export function reviewProposalChanges(baseline: string | null, proposal: string | null | undefined): Change[] | null {
  const before = read(baseline);
  const after = read(proposal);
  if (!before || !after) return null;
  const changes: Change[] = [];
  for (const [id, node] of before.nodes) {
    const next = after.nodes.get(id);
    if (!next) changes.push({ id, kind: "removed", label: node.label || node.kind });
    else if (node.label !== next.label || node.kind !== next.kind || node.rule !== next.rule) {
      const label = (item: ElementRecord) => item.label || item.kind;
      changes.push({ id, kind: "changed", label: label(next), before: label(node), after: label(next) });
    }
  }
  for (const [id, node] of after.nodes) {
    if (!before.nodes.has(id)) changes.push({ id, kind: "added", label: node.label || node.kind });
  }
  const routeKey = ({ source, target, label, rule }: Route) => JSON.stringify([source, target, label, rule]);
  const oldKeys = new Set(before.routes.map(routeKey));
  const newKeys = new Set(after.routes.map(routeKey));
  for (const [model, keys, kind] of [[before, newKeys, "routeRemoved"], [after, oldKeys, "routeAdded"]] as const) {
    for (const route of model.routes) {
      if (keys.has(routeKey(route))) continue;
      const from = model.nodes.get(route.source);
      const to = model.nodes.get(route.target);
      if (!from || !to) continue;
      changes.push({ id: route.id, kind, label: route.label, before: from.label || from.kind, after: to.label || to.kind });
    }
  }
  return changes;
}
