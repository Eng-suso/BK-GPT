import type {
  BpmnCanvasService,
  BpmnCanvasViewbox,
  BpmnDiagramElement,
  BpmnElementRegistry,
  BpmnEventBus,
  BpmnModeler,
  BpmnModeling,
  BpmnRegistryElement,
} from "./types";

export function canvas(modeler: Pick<BpmnModeler, "get">): BpmnCanvasService {
  return modeler.get("canvas") as BpmnCanvasService;
}

/**
 * Fits the complete diagram within the modeler's viewport with balanced padding.
 *
 * Skips fitting while the viewport has zero dimensions and falls back to viewport
 * fitting when diagram bounds or viewbox data are unavailable.
 */
export function fitCanvas(modeler: Pick<BpmnModeler, "get">): void {
  const canvasService = canvas(modeler);
  canvasService.resized?.();

  const elements =
    (modeler.get("elementRegistry") as BpmnElementRegistry).getAll?.() ?? [];
  const bounds = getDiagramBounds(elements);
  const outer = canvasService.viewbox?.().outer;

  // A mobile support pane can temporarily hide the mounted model. Fitting a
  // zero-size SVG produces a non-finite transform; its ResizeObserver refits
  // once the canvas is visible again.
  if (outer && (!outer.width || !outer.height)) return;

  if (!bounds || !outer || !canvasService.viewbox) {
    canvasService.zoom("fit-viewport");
    return;
  }

  // Always frame the whole diagram, centred, with padding. The old
  // `minReadableScale` floor cropped large diagrams (pinned top-left, let the
  // rest overflow off-screen) — worse than a smaller-but-complete view the user
  // can zoom into.
  canvasService.viewbox(
    withViewportPadding(bounds, outer.width / outer.height),
  );
}

/** Below this scale the names of the phases stop being readable. */
const READABLE_OVERVIEW_SCALE = 0.5;

/**
 * Open at the BPMN diagram's own pixel scale; overview is an explicit action.
 * The overview of a process divided into phases is there to be seen whole, so
 * it opens that way whenever its names stay readable.
 */
export function frameCanvasForReading(modeler: BpmnModeler, overview = false): void {
  const canvasService = canvas(modeler);
  canvasService.resized?.();
  const elements = (modeler.get("elementRegistry") as BpmnElementRegistry).getAll?.() ?? [];
  const bounds = getDiagramBounds(elements);
  const outer = canvasService.viewbox?.().outer;
  if (!bounds || !outer || !outer.width || !outer.height || !canvasService.viewbox) return;
  if (overview && opensWhole(bounds, outer)) return fitCanvas(modeler);
  const start = elements.find((element) => element.type === "bpmn:StartEvent");
  canvasService.viewbox(readableViewbox(bounds, outer, start));
}

/** Whether a drawing wider than the screen can still be read when it is all on it. */
export function opensWhole(bounds: BpmnCanvasViewbox, outer: { width: number; height: number }): boolean {
  const scale = outer.width / withViewportPadding(bounds, outer.width / outer.height).width;
  return scale < 1 && scale >= READABLE_OVERVIEW_SCALE;
}

export function readableViewbox(
  bounds: BpmnCanvasViewbox,
  outer: { width: number; height: number },
  start?: BpmnDiagramElement,
): BpmnCanvasViewbox {
  const width = outer.width;
  const height = outer.height;
  const firstX = start?.x ?? bounds.x;
  const firstY = start?.y ?? bounds.y;
  return {
    x: bounds.width <= width - 80
      ? bounds.x - (width - bounds.width) / 2
      : Math.max(bounds.x - 40, firstX - width * 0.16),
    y: bounds.height <= height - 80
      ? bounds.y - (height - bounds.height) / 2
      : Math.max(bounds.y - 40, firstY - height * 0.16),
    width,
    height,
  };
}

/** Structural element types kept in the registry even for an empty diagram. */
const STRUCTURAL_TYPES = new Set([
  "bpmn:Definitions",
  "bpmn:Process",
  "bpmn:Collaboration",
  "label",
]);

/**
 * Reports whether the model carries anything someone actually drew.
 *
 * Distinguishes "the process has not been reconstructed yet" from "the canvas
 * failed to load": an empty model is a valid, expected state for a process that
 * has only just been recorded.
 *
 * @param modeler - The mounted DeliR modeler
 * @returns `true` when at least one diagram element exists
 */
export function hasDiagramContent(modeler: BpmnModeler): boolean {
  const elementRegistry = modeler.get("elementRegistry") as BpmnElementRegistry;
  const drawn = elementRegistry.filter((element) => {
    const type = element.type ?? element.businessObject?.$type;
    return (
      element.id !== "__implicitroot" &&
      (!type || !STRUCTURAL_TYPES.has(type))
    );
  });

  return drawn.length > 0;
}

export function isConnection(element: BpmnRegistryElement): boolean {
  return Boolean(
    element.id &&
      element.source &&
      element.target &&
      Array.isArray(element.waypoints),
  );
}

export function isDockableSequenceConnection(
  element: BpmnRegistryElement,
): boolean {
  return (
    isConnection(element) &&
    element.businessObject?.$type === "bpmn:SequenceFlow"
  );
}

export function getDiagramBounds(
  elements: BpmnDiagramElement[],
): BpmnCanvasViewbox | null {
  let minX = Number.POSITIVE_INFINITY;
  let minY = Number.POSITIVE_INFINITY;
  let maxX = Number.NEGATIVE_INFINITY;
  let maxY = Number.NEGATIVE_INFINITY;

  for (const element of elements) {
    if (element.id === "__implicitroot") continue;

    if (
      typeof element.x === "number" &&
      typeof element.y === "number" &&
      typeof element.width === "number" &&
      typeof element.height === "number"
    ) {
      minX = Math.min(minX, element.x);
      minY = Math.min(minY, element.y);
      maxX = Math.max(maxX, element.x + element.width);
      maxY = Math.max(maxY, element.y + element.height);
    }

    for (const point of element.waypoints ?? []) {
      minX = Math.min(minX, point.x);
      minY = Math.min(minY, point.y);
      maxX = Math.max(maxX, point.x);
      maxY = Math.max(maxY, point.y);
    }
  }

  if (!Number.isFinite(minX) || !Number.isFinite(minY)) return null;

  return {
    x: minX,
    y: minY,
    width: maxX - minX,
    height: maxY - minY,
  };
}

export function withViewportPadding(
  bounds: BpmnCanvasViewbox,
  viewportRatio: number,
): BpmnCanvasViewbox {
  const paddingX = 48;
  const paddingY = 48;
  let x = bounds.x - paddingX;
  let y = bounds.y - paddingY;
  let width = bounds.width + paddingX * 2;
  let height = Math.max(bounds.height + paddingY * 2, 240);
  const boundsRatio = width / height;

  if (boundsRatio > viewportRatio) {
    const centeredHeight = width / viewportRatio;
    y -= (centeredHeight - height) / 2;
    height = centeredHeight;
  } else {
    const centeredWidth = height * viewportRatio;
    x -= (centeredWidth - width) / 2;
    width = centeredWidth;
  }

  return { x, y, width, height };
}

export function keepSequenceConnectionsDocked(modeler: BpmnModeler): void {
  const eventBus = modeler.get("eventBus") as BpmnEventBus;
  const elementRegistry = modeler.get("elementRegistry") as BpmnElementRegistry;
  const modeling = modeler.get("modeling") as BpmnModeling;
  let layingOut = false;

  function relayoutConnections() {
    if (layingOut) return;
    // Run inside the move/resize command group. A deferred relayout adds one
    // undo step per connection, making a single drag require many undos.
    layingOut = true;
    try {
      for (const connection of elementRegistry.filter(isDockableSequenceConnection)) {
        try { modeling.layoutConnection(connection); } catch {
          // Preserve the existing tolerance for transient invalid connections.
        }
      }
    } finally {
      layingOut = false;
    }
  }

  eventBus.on(
    [
      "commandStack.shape.move.postExecuted",
      "commandStack.elements.move.postExecuted",
      "commandStack.shape.resize.postExecuted",
    ],
    relayoutConnections,
  );
}
