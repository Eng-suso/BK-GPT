import type { CanvasElement, Point } from "./types";

/** A drop transfers the selected subgraph, never silently changes flow kinds. */
export function canMoveElements(shapes: CanvasElement[], target: CanvasElement | undefined, elements: CanvasElement[], delta?: Point): boolean {
  if (!target) return true; // Initial drag validation has no hover target yet.
  if (!/Process$|Collaboration$|Participant$|Lane$|SubProcess$/.test(target.type)) return false;
  const roots = new Set(shapes.filter(el => !el.labelTarget && !el.waypoints));
  const moving = (element: CanvasElement | undefined): boolean => {
    while (element) { if (roots.has(element)) return true; element = element.parent; }
    return false;
  };
  if (moving(target)) return false;
  const parent = (element: CanvasElement) => roots.has(element) ? target : element.parent;
  const owner = (element: CanvasElement | undefined, pattern: RegExp): CanvasElement | undefined => {
    while (element && !pattern.test(element.type)) element = parent(element);
    return element;
  };
  for (const shape of roots) {
    if (/Participant$|Lane$/.test(shape.type) && shape.parent !== target) return false;
    if (target.type === "bpmn:Collaboration" && /Task$|Activity$|Event$|Gateway$|SubProcess$/.test(shape.type) && shape.parent !== target) return false;
    if (delta && /Participant$|Lane$|SubProcess$/.test(target.type) && !/Participant$|Lane$/.test(shape.type)) {
      if (shape.x + delta.x < target.x + (/Participant$|Lane$/.test(target.type) ? 30 : 0) || shape.y + delta.y < target.y || shape.x + delta.x + shape.width > target.x + target.width || shape.y + delta.y + shape.height > target.y + target.height) return false;
    }
  }
  for (const edge of elements) {
    if (!edge.waypoints || !edge.source || !edge.target || !moving(edge.source) && !moving(edge.target)) continue;
    if (edge.type === "bpmn:SequenceFlow" && owner(parent(edge.source), /Process$|Participant$|SubProcess$|Collaboration$/) !== owner(parent(edge.target), /Process$|Participant$|SubProcess$|Collaboration$/)) return false;
    if (edge.type === "bpmn:MessageFlow") {
      const from = owner(edge.source, /Participant$/), to = owner(edge.target, /Participant$/);
      if (!from || !to || from === to) return false;
    }
  }
  return true;
}

/** A hovered task, edge or moving shape is not a semantic container. Keep the
 * current parent when a drop cannot legally transfer the selection. */
export function moveTarget(shapes: CanvasElement[], hover: CanvasElement | undefined, elements: CanvasElement[], delta?: Point): CanvasElement | undefined {
  const roots = shapes.filter(shape => !shape.labelTarget && !shape.waypoints);
  if (!roots.length && shapes.length && shapes.every(shape => shape.labelTarget)) return shapes[0].parent;
  const current = roots[0]?.parent;
  // Hover is the element under the pointer, which can be a connection, label,
  // or a sibling node. Resolve ownership from the dropped bounds as well so a
  // shape placed inside a lane joins that lane even when the pointer is over a
  // child or the canvas reports the pool underneath.
  if (delta && roots.length && roots.every(shape => !/Participant$|Lane$/.test(shape.type))) {
    const containing = elements.filter(element => /Participant$|Lane$|SubProcess$/.test(element.type) &&
      roots.every(shape => shape.x + delta.x >= element.x + (/Participant$|Lane$/.test(element.type) ? 30 : 0) &&
        shape.y + delta.y >= element.y && shape.x + delta.x + shape.width <= element.x + element.width &&
        shape.y + delta.y + shape.height <= element.y + element.height))
      .sort((a, b) => a.width * a.height - b.width * b.height);
    for (const container of containing)
      if (canMoveElements(shapes, container, elements, delta)) return container;
    if (containing.length) return undefined;
  }
  let candidate = hover;
  while (candidate && !/Process$|Collaboration$|Participant$|Lane$|SubProcess$/.test(candidate.type)) candidate = candidate.parent;
  if (candidate && canMoveElements(shapes, candidate, elements, delta)) return candidate;
  return current && canMoveElements(shapes, current, elements, delta) ? current : undefined;
}

const LANE_MARGIN = 8;
/** What somebody does. Groups, notes and documents may lie across lanes. */
const WORK = /Task$|Activity$|SubProcess$|Transaction$|Gateway$|(?:Start|End|Catch|Throw)Event$/;

/**
 * Where a drop comes to rest: work dropped across the border of two lanes goes
 * whole into the one that holds its middle. Refusing it would send it back
 * without a word, and nobody can belong to half a lane.
 */
export function restInLane(shapes: CanvasElement[], elements: CanvasElement[], delta: Point): Point {
  const roots = shapes.filter(shape => !shape.labelTarget && !shape.waypoints);
  if (!roots.length || !roots.every(shape => WORK.test(shape.type))) return delta;
  const left = Math.min(...roots.map(shape => shape.x)) + delta.x, right = Math.max(...roots.map(shape => shape.x + shape.width)) + delta.x;
  const top = Math.min(...roots.map(shape => shape.y)) + delta.y, bottom = Math.max(...roots.map(shape => shape.y + shape.height)) + delta.y;
  const x = (left + right) / 2, y = (top + bottom) / 2;
  const lane = elements
    .filter(element => /Lane$/.test(element.type) && x >= element.x && x <= element.x + element.width && y >= element.y && y <= element.y + element.height)
    .sort((a, b) => a.width * a.height - b.width * b.height)[0];
  if (!lane) return delta;
  const shift = (from: number, to: number, low: number, high: number) => {
    if (from >= low && to <= high || to - from > high - low) return 0;
    const margin = Math.min(LANE_MARGIN, (high - low - (to - from)) / 2);
    return from < low ? low + margin - from : high - margin - to;
  };
  return {
    x: delta.x + shift(left, right, lane.x + 30, lane.x + lane.width),
    y: delta.y + shift(top, bottom, lane.y, lane.y + lane.height),
  };
}
