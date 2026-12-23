import React from "react";
import dagre from "@dagrejs/dagre";
import { Workflow, type LucideIcon } from "lucide-react";

import type { FlowNode, FlowVisual as FlowSpec, VisualTone } from "../../lib/visualSpec";

/**
 * A decision tree or a flow, drawn as DeliR nodes.
 *
 * dagre only computes where each node goes; nodes are HTML (crisp text, design
 * tokens, real wrapping) and connectors are orthogonal SVG lines, so a branch
 * reads like a tidy org chart rather than a generic graph. Sizes are measured
 * from the text before layout. When the frame is narrow (a phone) the layout
 * is recomputed with narrower nodes and tighter gaps, and only then scaled
 * down a little - never below MIN_SCALE, so the words stay readable; a tree
 * still wider than that scrolls inside its frame. Branches keep the order the
 * agent declared them in ("Si'" before "No").
 */

const FONT_FAMILY =
  '"Geist Variable", Geist, ui-sans-serif, system-ui, sans-serif';
const LABEL = { size: 13, line: 18, weight: 600 };
const DETAIL = { size: 12, line: 16, weight: 400 };
const PAD_X = 14;
const PAD_Y = 10;
const TEXT_MAX = 176;
const TEXT_MAX_COMPACT = 128;
const MIN_SCALE = 0.85;
const NODE_MIN = 96;
const EDGE_LABEL_LINE = 16;

let measureContext: CanvasRenderingContext2D | null | undefined;

function textWidth(value: string, size: number, weight: number): number {
  if (measureContext === undefined) {
    try {
      measureContext = document.createElement("canvas").getContext("2d");
    } catch {
      measureContext = null;
    }
  }
  if (!measureContext) return value.length * size * 0.55;
  measureContext.font = `${weight} ${size}px ${FONT_FAMILY}`;
  return measureContext.measureText(value).width;
}

function wrap(
  value: string,
  size: number,
  weight: number,
  max: number,
): { lines: number; width: number } {
  const words = value.split(/\s+/).filter(Boolean);
  let lines = 1;
  let current = "";
  let widest = 0;
  for (const word of words) {
    const candidate = current ? `${current} ${word}` : word;
    if (current && textWidth(candidate, size, weight) > max) {
      widest = Math.max(widest, textWidth(current, size, weight));
      current = word;
      lines += 1;
    } else {
      current = candidate;
    }
  }
  widest = Math.max(widest, textWidth(current, size, weight));
  return { lines, width: Math.min(widest, max) };
}

function nodeSize(
  node: FlowNode,
  compact: boolean,
): { width: number; height: number } {
  const max = compact ? TEXT_MAX_COMPACT : TEXT_MAX;
  const label = wrap(node.label, LABEL.size, LABEL.weight, max);
  const detail = node.detail
    ? wrap(node.detail, DETAIL.size, DETAIL.weight, max)
    : null;
  const textW = Math.max(label.width, detail?.width ?? 0);
  const textH =
    label.lines * LABEL.line + (detail ? 2 + detail.lines * DETAIL.line : 0);
  return {
    width: Math.max(compact ? 80 : NODE_MIN, Math.ceil(textW) + PAD_X * 2 + 2),
    height: textH + PAD_Y * 2 + 2,
  };
}

type Point = { x: number; y: number };

interface LaidNode extends FlowNode {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface LaidEdge {
  key: string;
  from: string;
  to: string;
  path: string;
  label?: string;
  labelAt: Point;
  labelWidth?: number;
  tone?: VisualTone;
}

/** An orthogonal polyline with softly rounded corners. */
function roundedPath(points: Point[], radius = 6): string {
  if (points.length < 2) return "";
  let d = `M ${points[0].x} ${points[0].y}`;
  for (let i = 1; i < points.length - 1; i += 1) {
    const prev = points[i - 1];
    const here = points[i];
    const next = points[i + 1];
    const inLen = Math.hypot(here.x - prev.x, here.y - prev.y);
    const outLen = Math.hypot(next.x - here.x, next.y - here.y);
    const r = Math.min(radius, inLen / 2, outLen / 2);
    if (r < 0.5) {
      d += ` L ${here.x} ${here.y}`;
      continue;
    }
    const a = {
      x: here.x - ((here.x - prev.x) / inLen) * r,
      y: here.y - ((here.y - prev.y) / inLen) * r,
    };
    const b = {
      x: here.x + ((next.x - here.x) / outLen) * r,
      y: here.y + ((next.y - here.y) / outLen) * r,
    };
    d += ` L ${a.x} ${a.y} Q ${here.x} ${here.y} ${b.x} ${b.y}`;
  }
  const last = points[points.length - 1];
  return `${d} L ${last.x} ${last.y}`;
}

/** Siblings stay in the order the agent wrote their edges. */
function siblingOrder(spec: FlowSpec): { left: string; right: string }[] {
  const children = new Map<string, string[]>();
  for (const edge of spec.edges) {
    const list = children.get(edge.from) ?? [];
    if (!list.includes(edge.to)) list.push(edge.to);
    children.set(edge.from, list);
  }
  const constraints: { left: string; right: string }[] = [];
  for (const list of children.values()) {
    for (let i = 0; i + 1 < list.length; i += 1) {
      constraints.push({ left: list[i], right: list[i + 1] });
    }
  }
  return constraints;
}

function layout(
  spec: FlowSpec,
  compact: boolean,
  edgeGutter?: number,
  interactive = false,
): {
  nodes: LaidNode[];
  edges: LaidEdge[];
  width: number;
  height: number;
} {
  const down = spec.direction !== "right";
  const graph = new dagre.graphlib.Graph({ multigraph: true });
  graph.setGraph({
    rankdir: down ? "TB" : "LR",
    nodesep: compact ? 12 : down ? 24 : 18,
    ranksep: edgeGutter ?? (compact ? 40 : down ? 46 : 56),
    edgesep: 12,
    marginx: 2,
    marginy: 2,
  });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const node of spec.nodes) {
    const size = nodeSize(node, compact);
    graph.setNode(node.id, { ...size, height: size.height + (interactive ? 20 : 0) });
  }
  spec.edges.forEach((edge, index) =>
    graph.setEdge(edge.from, edge.to, {}, `e${index}`),
  );
  try {
    dagre.layout(graph, { constraints: siblingOrder(spec) });
  } catch {
    // Contradictory constraints (a node with two parents): plain layout.
    dagre.layout(graph);
  }

  const nodes: LaidNode[] = spec.nodes.map((node) => {
    const box = graph.node(node.id);
    return {
      ...node,
      x: box.x,
      y: box.y,
      width: box.width,
      height: box.height,
    };
  });
  const byId = new Map(nodes.map((node) => [node.id, node]));

  const edges: LaidEdge[] = spec.edges.map((edge, index) => {
    const s = byId.get(edge.from)!;
    const t = byId.get(edge.to)!;
    const key = `e${index}`;
    const endpoints = { from: edge.from, to: edge.to, tone: edge.tone };
    if (interactive && down && t.y - t.height / 2 > s.y + s.height / 2 && s.x !== t.x) {
      const start = { x: s.x, y: s.y + s.height / 2 };
      const end = { x: t.x, y: t.y - t.height / 2 };
      const gap = end.y - start.y;
      return { key, ...endpoints, path: `M ${start.x} ${start.y} C ${start.x} ${start.y + gap * .65} ${end.x} ${end.y - gap * .4} ${end.x} ${end.y}`,
        label: edge.label, labelAt: { x: end.x, y: start.y + gap * .57 }, labelWidth: t.width };
    }
    if (interactive && !down && t.x - t.width / 2 > s.x + s.width / 2 && s.y !== t.y) {
      const start = { x: s.x + s.width / 2, y: s.y };
      const end = { x: t.x - t.width / 2, y: t.y };
      const bend = (start.x + end.x) / 2;
      return { key, ...endpoints, path: `M ${start.x} ${start.y} C ${bend} ${start.y} ${bend} ${end.y} ${end.x} ${end.y}`,
        label: edge.label, labelAt: { x: bend, y: (start.y + end.y) / 2 } };
    }
    if (down && t.y - t.height / 2 > s.y + s.height / 2) {
      const start = { x: s.x, y: s.y + s.height / 2 };
      const end = { x: t.x, y: t.y - t.height / 2 };
      const bus = start.y + Math.min(22, (end.y - start.y) / 2);
      const points =
        Math.abs(start.x - end.x) < 1
          ? [start, end]
          : [start, { x: start.x, y: bus }, { x: end.x, y: bus }, end];
      const labelAt = {
        x: end.x,
        y:
          Math.abs(start.x - end.x) < 1
            ? (start.y + end.y) / 2
            : // Same height for every sibling: just under the shared bus.
              bus + Math.min(12, (end.y - bus) / 2),
      };
      return { key, ...endpoints, path: roundedPath(points), label: edge.label, labelAt };
    }
    if (!down && t.x - t.width / 2 > s.x + s.width / 2) {
      const start = { x: s.x + s.width / 2, y: s.y };
      const end = { x: t.x - t.width / 2, y: t.y };
      const bus = start.x + Math.min(24, (end.x - start.x) / 2);
      const points =
        Math.abs(start.y - end.y) < 1
          ? [start, end]
          : [start, { x: bus, y: start.y }, { x: bus, y: end.y }, end];
      const labelAt = {
        x:
          Math.abs(start.y - end.y) < 1
            ? (start.x + end.x) / 2
            : bus + Math.min(28, (end.x - bus) / 2),
        y: end.y,
      };
      return { key, ...endpoints, path: roundedPath(points), label: edge.label, labelAt };
    }
    // A loop back: follow dagre's own route.
    const route =
      graph.edge({ v: edge.from, w: edge.to, name: key })?.points ?? [];
    const points: Point[] = route.length
      ? route
      : [
          { x: s.x, y: s.y },
          { x: t.x, y: t.y },
        ];
    return {
      key,
      ...endpoints,
      path: roundedPath(points, 10),
      label: edge.label,
      labelAt: points[Math.floor(points.length / 2)],
    };
  });

  const meta = graph.graph();
  return {
    nodes,
    edges,
    width: Math.ceil(meta.width ?? 0),
    height: Math.ceil(meta.height ?? 0),
  };
}

function summary(spec: FlowSpec): string[] {
  const labels = new Map(spec.nodes.map((node) => [node.id, node.label]));
  return spec.nodes.map((node) => {
    const out = spec.edges
      .filter((edge) => edge.from === node.id)
      .map(
        (edge) =>
          `${edge.label ? `${edge.label}: ` : ""}${labels.get(edge.to)}`,
      );
    return out.length ? `${node.label} → ${out.join("; ")}` : node.label;
  });
}

/** The width the frame gives the drawing, followed as it resizes. */
function useAvailableWidth(): [
  React.RefObject<HTMLDivElement | null>,
  number | null,
] {
  const ref = React.useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = React.useState<number | null>(null);
  React.useLayoutEffect(() => {
    const element = ref.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) =>
      setWidth(Math.floor(entry.contentRect.width)),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

/** The colour a node is drawn in: its own tone, or blue for an untoned outcome. */
function nodeTone(node: FlowSpec["nodes"][number]): string {
  return node.tone ?? (node.kind === "outcome" ? "blue" : "neutral");
}

/**
 * The same flow as a numbered outline, for frames too narrow for the tree:
 * each question once, its branches as rows that lead to an outcome or to the
 * number of the next question. Reads top to bottom, never sideways.
 */
function FlowOutline({ spec, onNodeSelect, selectedId }: { spec: FlowSpec; onNodeSelect?: (id: string) => void; selectedId?: string }) {
  const outgoing = new Map<string, FlowSpec["edges"]>();
  for (const edge of spec.edges) {
    outgoing.set(edge.from, [...(outgoing.get(edge.from) ?? []), edge]);
  }
  const byId = new Map(spec.nodes.map((node) => [node.id, node]));
  const incoming = new Set(spec.edges.map((edge) => edge.to));

  // Breadth-first from the roots, so a question is numbered before the
  // questions its branches lead to; then from any node still unseen (a loop
  // or a part no root reaches), so nothing of the flow is left out.
  const order: string[] = [];
  const seen = new Set<string>();
  const walk = (starts: string[]) => {
    const queue = starts.filter((id) => !seen.has(id));
    queue.forEach((id) => seen.add(id));
    while (queue.length) {
      const id = queue.shift()!;
      if (outgoing.has(id) || !incoming.has(id)) order.push(id);
      for (const edge of outgoing.get(id) ?? []) {
        if (!seen.has(edge.to)) {
          seen.add(edge.to);
          queue.push(edge.to);
        }
      }
    }
  };
  walk(
    spec.nodes.filter((node) => !incoming.has(node.id)).map((node) => node.id),
  );
  for (const node of spec.nodes) walk([node.id]);
  const number = new Map(order.map((id, index) => [id, index + 1]));

  return (
    <ol className="visual-outline">
      {order.map((id) => {
        const node = byId.get(id)!;
        return (
          <li key={id} className="visual-outline-item" data-kind={node.kind}>
            <span className="visual-outline-num" aria-hidden="true">
              {number.get(id)}
            </span>
            <div className="visual-outline-body">
              {onNodeSelect ? <button type="button" className="visual-outline-label" aria-pressed={selectedId === undefined ? undefined : selectedId === node.id} onClick={() => onNodeSelect(node.id)}>{node.label}</button> : <p className="visual-outline-label">{node.label}</p>}
              {node.detail ? (
                <p className="visual-outline-detail">{node.detail}</p>
              ) : null}
              <ul className="visual-outline-branches">
                {(outgoing.get(id) ?? []).map((edge, index) => {
                  const target = byId.get(edge.to)!;
                  const next = number.get(edge.to);
                  return (
                    <li key={index}>
                      {edge.label ? (
                        <span className="visual-outline-when" data-tone={edge.tone}>
                          {edge.label}
                        </span>
                      ) : null}
                      <span className="visual-outline-arrow" aria-hidden="true">
                        →
                      </span>
                      {next !== undefined ? (
                        onNodeSelect
                          ? <button type="button" className="visual-outline-goto" aria-label={target.label} aria-pressed={selectedId === undefined ? undefined : selectedId === target.id} onClick={() => onNodeSelect(target.id)}>{next}. {target.label}</button>
                          : <span className="visual-outline-goto">{next}. {target.label}</span>
                      ) : (
                        onNodeSelect ? <button type="button" className="visual-outline-outcome" data-tone={nodeTone(target)} aria-pressed={selectedId === undefined ? undefined : selectedId === target.id} onClick={() => onNodeSelect(target.id)}>{target.label}</button> : <span
                          className="visual-outline-outcome"
                          data-tone={nodeTone(target)}
                        >
                          <strong>{target.label}</strong>
                          {target.detail ? <span>{target.detail}</span> : null}
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

const FlowVisual: React.FC<{
  spec: FlowSpec;
  edgeGutter?: number;
  onNodeSelect?: (id: string) => void;
  selectedId?: string;
  nodeIcon?: LucideIcon;
}> = ({ spec, edgeGutter, onNodeSelect, selectedId, nodeIcon: NodeIcon = Workflow }) => {
  const [frameRef, available] = useAvailableWidth();
  const [hovered, setHovered] = React.useState<string | null>(null);
  const [focused, setFocused] = React.useState<string | null>(null);
  const interactive = Boolean(onNodeSelect);
  const NodeTag = interactive ? "button" : "div";
  const roomy = React.useMemo(() => layout(spec, false, edgeGutter, interactive), [spec, edgeGutter, interactive]);
  const narrow = available !== null && roomy.width > available;
  const compact = React.useMemo(
    () => (narrow ? layout(spec, true, edgeGutter, interactive) : null),
    [spec, narrow, edgeGutter, interactive],
  );
  const drawn = compact ?? roomy;
  const scale =
    available !== null && drawn.width > available
      ? Math.max(MIN_SCALE, available / drawn.width)
      : 1;
  // Still wider than the frame at the smallest readable scale: a tree that
  // scrolls sideways on a phone is hard to follow, an outline is not.
  const outline = available !== null && drawn.width * MIN_SCALE > available;
  const markerId = React.useId().replace(/:/g, "");
  const markerOf = (tone?: VisualTone) => tone ? `${markerId}-${tone}` : markerId;
  const edgeTones = [...new Set(spec.edges.map((edge) => edge.tone))];
  const active = focused ?? hovered ?? selectedId ?? null;
  const edgeActive = (edge: LaidEdge) => active === null ? undefined : edge.from === active || edge.to === active;

  return (
    <>
      <div className="visual-flow-scroll" ref={frameRef}>
        {outline ? (
          <FlowOutline spec={spec} onNodeSelect={onNodeSelect} selectedId={selectedId} />
        ) : (
          <div
            className="visual-flow-sizer"
            style={{ width: drawn.width * scale, height: drawn.height * scale }}
          >
            <div
              className="visual-flow"
              style={{
                width: drawn.width,
                height: drawn.height,
                transform: scale < 1 ? `scale(${scale})` : undefined,
              }}
              aria-hidden={!interactive || undefined}
            >
              <svg
                className="visual-flow-edges"
                aria-hidden="true"
                width={drawn.width}
                height={drawn.height}
              >
                <defs>
                  {edgeTones.map((tone) => (
                    <marker
                      key={tone ?? ""}
                      id={markerOf(tone)}
                      data-tone={tone}
                      viewBox="0 0 8 8"
                      refX="7"
                      refY="4"
                      markerWidth="7"
                      markerHeight="7"
                      orient="auto"
                    >
                      <path d="M 0 0 L 8 4 L 0 8 z" />
                    </marker>
                  ))}
                </defs>
                {drawn.edges.map((edge) => (
                  <path
                    key={edge.key}
                    d={edge.path}
                    data-related={edgeActive(edge)}
                    data-tone={edge.tone}
                    markerEnd={`url(#${markerOf(edge.tone)})`}
                  />
                ))}
              </svg>
              {drawn.nodes.map((node) => (
                <NodeTag
                  key={node.id}
                  className="visual-flow-node"
                  {...(onNodeSelect ? {
                    type: "button" as const,
                    "aria-label": node.label,
                    "aria-pressed": selectedId === undefined ? undefined : selectedId === node.id,
                    onClick: () => onNodeSelect(node.id),
                    onPointerEnter: () => setHovered(node.id),
                    onPointerLeave: () => setHovered(null),
                    onFocus: () => setFocused(node.id),
                    onBlur: () => setFocused(null),
                  } : {})}
                  data-kind={node.kind}
                  data-tone={nodeTone(node)}
                  style={{
                    left: node.x - node.width / 2,
                    top: node.y - node.height / 2,
                    width: node.width,
                    height: node.height,
                  }}
                >
                  {interactive && <span className="visual-flow-node-glyph" aria-hidden><NodeIcon className="size-3.5" /></span>}
                  <span className="visual-flow-label">{node.label}</span>
                  {node.detail ? (
                    <span className="visual-flow-detail">{node.detail}</span>
                  ) : null}
                </NodeTag>
              ))}
              {drawn.edges.map((edge) =>
                edge.label ? (
                  <span
                    key={`${edge.key}-label`}
                    className="visual-flow-edge-label"
                    data-related={edgeActive(edge)}
                    data-tone={edge.tone}
                    style={{
                      left: edge.labelAt.x,
                      top: edge.labelAt.y,
                      lineHeight: `${EDGE_LABEL_LINE}px`,
                      width: edge.labelWidth ? "max-content" : undefined,
                      maxWidth: edge.labelWidth,
                      overflow: edge.labelWidth ? "hidden" : undefined,
                      textOverflow: edge.labelWidth ? "ellipsis" : undefined,
                    }}
                  >
                    {edge.label}
                  </span>
                ) : null,
              )}
            </div>
          </div>
        )}
      </div>
      <ul className="sr-only">
        {summary(spec).map((line, index) => (
          <li key={index}>{line}</li>
        ))}
      </ul>
    </>
  );
};

export default FlowVisual;
