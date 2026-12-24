import type { BpmnElementRegistry, BpmnPoint, BpmnShape } from "./bpmnViewer";

const isFlow = (el: BpmnShape) => Array.isArray(el.waypoints) && el.type === "bpmn:SequenceFlow";
const isActivity = (el: BpmnShape | undefined) =>
  Boolean(el?.type && /Task$|SubProcess$|CallActivity$/.test(el.type));

/**
 * The drawn path a token follows between two steps: the sequence flows from
 * `from` to `to`, through any gateways and intermediate events in between
 * (fewest hops). `from: null` starts at a start event, `to: null` ends at an
 * end event. Each flow keeps its own geometry. The gap inside a gateway
 * or event has no drawable line, so it never contributes to a token position.
 */
type Segment = { from: BpmnPoint; to: BpmnPoint; start: number; length: number };
export type TokenFlow = { id: string; segments: Segment[]; length: number };
export type TokenRoute = { flows: TokenFlow[]; length: number };

export function routeBetween(
  registry: BpmnElementRegistry,
  from: string | null,
  to: string | null,
): TokenRoute | null {
  const flows = registry.filter(isFlow);
  const out = new Map<string, BpmnShape[]>();
  for (const flow of flows) {
    const id = flow.source?.id;
    if (id) out.set(id, [...(out.get(id) ?? []), flow]);
  }
  const starts = from
    ? [from]
    : registry.filter((el) => el.type === "bpmn:StartEvent").map((el) => el.id);
  const reached = (id: string) =>
    to ? id === to : registry.get(id)?.type === "bpmn:EndEvent";

  const via = new Map<string, BpmnShape | null>(starts.map((id) => [id, null]));
  const queue = [...starts];
  let last: BpmnShape | null = null; // the flow that reaches the goal
  while (queue.length && !last) {
    const id = queue.shift()!;
    for (const flow of out.get(id) ?? []) {
      const next = flow.target?.id;
      if (!next) continue;
      // checked before "visited": a rework loop goes back to the step it left
      if (reached(next)) {
        last = flow;
        break;
      }
      if (via.has(next)) continue;
      via.set(next, flow);
      // only pass through gateways and events, never through another step
      if (!isActivity(registry.get(next))) queue.push(next);
    }
  }
  if (!last) return null;

  const hops: BpmnShape[] = [];
  for (let flow: BpmnShape | null | undefined = last; flow; flow = via.get(flow.source!.id!)) hops.unshift(flow);
  const drawable = hops.flatMap((flow) => {
    const points = flow.waypoints ?? [];
    const segments: Segment[] = [];
    let length = 0;
    for (let i = 1; i < points.length; i += 1) {
      const from = points[i - 1];
      const to = points[i];
      const size = Math.hypot(to.x - from.x, to.y - from.y);
      if (size === 0) continue;
      segments.push({ from, to, start: length, length: size });
      length += size;
    }
    return length > 0 ? [{ id: flow.id, segments, length }] : [];
  });
  return drawable.length ? { flows: drawable, length: drawable.reduce((total, flow) => total + flow.length, 0) } : null;
}

/** Maps continuous playback progress to distance on a single painted flow. */
export function locateToken(route: TokenRoute, progress: number): { flow: TokenFlow; distance: number } {
  let distance = Math.min(1, Math.max(0, progress)) * route.length;
  for (const flow of route.flows) {
    if (distance <= flow.length) return { flow, distance };
    distance -= flow.length;
  }
  const last = route.flows[route.flows.length - 1];
  return { flow: last, distance: last.length };
}

/** Nearby cases share a marker, without inventing parallel lanes or start times. */
export function groupAlong(distances: number[], gap: number): { distance: number; count: number }[] {
  distances.sort((a, b) => a - b);
  const groups: { distance: number; count: number }[] = [];
  let start = 0;
  let sum = 0;
  let count = 0;
  for (const distance of distances) {
    if (count && distance - start >= gap) {
      groups.push({ distance: sum / count, count });
      sum = 0;
      count = 0;
    }
    if (!count) start = distance;
    sum += distance;
    count += 1;
  }
  if (count) groups.push({ distance: sum / count, count });
  return groups;
}

export function pointOnFlow(flow: TokenFlow, distance: number): BpmnPoint {
  const d = Math.min(flow.length, Math.max(0, distance));
  const segment = flow.segments.find(({ start, length }) => d <= start + length)
    ?? flow.segments[flow.segments.length - 1];
  const fraction = (d - segment.start) / segment.length;
  return { x: segment.from.x + (segment.to.x - segment.from.x) * fraction, y: segment.from.y + (segment.to.y - segment.from.y) * fraction };
}
