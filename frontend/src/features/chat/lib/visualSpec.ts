/**
 * The visual blocks an agent answer can carry.
 *
 * The agent writes a fenced ```delir-visual block holding one JSON object; the
 * chat draws it with DeliR components (see `components/visuals`). The shapes
 * here mirror `backend/agents/visual_output.py`: the backend validates the same
 * contract to count broken blocks, the frontend validates it to never draw one.
 *
 * Not every answer is a process: `flow` is one type among six, and the prompt
 * asks the agent to pick the one that fits the content.
 */

export type VisualTone = "neutral" | "blue" | "green" | "violet" | "amber" | "red";

export interface FlowNode {
  id: string;
  label: string;
  detail?: string;
  kind: "start" | "question" | "step" | "outcome";
  tone?: VisualTone;
}

export interface FlowEdge {
  from: string;
  to: string;
  label?: string;
  tone?: VisualTone;
}

interface VisualBase {
  title?: string;
  caption?: string;
}

export interface FlowVisual extends VisualBase {
  type: "flow";
  direction?: "down" | "right";
  nodes: FlowNode[];
  edges: FlowEdge[];
}

export interface CardsVisual extends VisualBase {
  type: "cards";
  items: { title: string; subtitle?: string; points?: string[]; tone?: VisualTone }[];
}

export interface StepsVisual extends VisualBase {
  type: "steps";
  items: { title: string; detail?: string; tag?: string }[];
}

export interface MatrixVisual extends VisualBase {
  type: "matrix";
  x: { label: string; low: string; high: string };
  y: { label: string; low: string; high: string };
  /** Top-left, top-right, bottom-left, bottom-right. */
  quadrants: { title: string; detail?: string; tone?: VisualTone }[];
}

export interface CompareVisual extends VisualBase {
  type: "compare";
  columns: string[];
  rows: { label: string; values: string[] }[];
  highlight?: number;
}

export interface StatsVisual extends VisualBase {
  type: "stats";
  items: { value: string; label: string; detail?: string; tone?: VisualTone }[];
}

export type VisualSpec = FlowVisual | CardsVisual | StepsVisual | MatrixVisual | CompareVisual | StatsVisual;

export const VISUAL_LANGUAGE = "delir-visual";

export const VISUAL_LIMITS = {
  flowNodes: 16,
  cards: 6,
  steps: 8,
  compareColumns: 4,
  compareRows: 10,
  stats: 6,
  points: 6,
} as const;

const TONES = new Set<VisualTone>(["neutral", "blue", "green", "violet", "amber", "red"]);
const NODE_KINDS = new Set<FlowNode["kind"]>(["start", "question", "step", "outcome"]);

type Raw = Record<string, unknown>;

class SpecError extends Error {}

function isObject(value: unknown): value is Raw {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown, field: string): string {
  if (typeof value !== "string" || !value.trim()) throw new SpecError(`${field}: testo mancante`);
  return value.trim();
}

function optionalText(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value.trim() : undefined;
}

function tone(value: unknown): VisualTone | undefined {
  return typeof value === "string" && TONES.has(value as VisualTone) ? (value as VisualTone) : undefined;
}

function list(value: unknown, field: string, max: number, min = 1): unknown[] {
  if (!Array.isArray(value) || value.length < min) throw new SpecError(`${field}: servono almeno ${min} voci`);
  if (value.length > max) throw new SpecError(`${field}: al massimo ${max} voci`);
  return value;
}

function objects(value: unknown, field: string, max: number, min = 1): Raw[] {
  return list(value, field, max, min).map((item, index) => {
    if (!isObject(item)) throw new SpecError(`${field}[${index}]: non e' un oggetto`);
    return item;
  });
}

function points(value: unknown): string[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const clean = value.filter((p): p is string => typeof p === "string" && Boolean(p.trim())).map((p) => p.trim());
  return clean.length ? clean.slice(0, VISUAL_LIMITS.points) : undefined;
}

function flow(raw: Raw): FlowVisual {
  const nodes = objects(raw.nodes, "nodes", VISUAL_LIMITS.flowNodes, 2).map((node, index) => ({
    id: text(node.id, `nodes[${index}].id`),
    label: text(node.label, `nodes[${index}].label`),
    detail: optionalText(node.detail),
    kind: NODE_KINDS.has(node.kind as FlowNode["kind"]) ? (node.kind as FlowNode["kind"]) : "step",
    tone: tone(node.tone),
  }));
  const ids = new Set(nodes.map((node) => node.id));
  if (ids.size !== nodes.length) throw new SpecError("nodes: id ripetuti");
  const edges = objects(raw.edges, "edges", VISUAL_LIMITS.flowNodes * 2).map((edge, index) => {
    const from = text(edge.from, `edges[${index}].from`);
    const to = text(edge.to, `edges[${index}].to`);
    if (!ids.has(from) || !ids.has(to)) throw new SpecError(`edges[${index}]: collega un nodo che non esiste`);
    return { from, to, label: optionalText(edge.label) };
  });
  return { type: "flow", direction: raw.direction === "right" ? "right" : "down", nodes, edges };
}

function parse(raw: Raw): VisualSpec {
  const base = { title: optionalText(raw.title), caption: optionalText(raw.caption) };
  switch (raw.type) {
    case "flow":
      return { ...flow(raw), ...base };
    case "cards":
      return {
        type: "cards",
        ...base,
        items: objects(raw.items, "items", VISUAL_LIMITS.cards).map((item, index) => ({
          title: text(item.title, `items[${index}].title`),
          subtitle: optionalText(item.subtitle),
          points: points(item.points),
          tone: tone(item.tone),
        })),
      };
    case "steps":
      return {
        type: "steps",
        ...base,
        items: objects(raw.items, "items", VISUAL_LIMITS.steps, 2).map((item, index) => ({
          title: text(item.title, `items[${index}].title`),
          detail: optionalText(item.detail),
          tag: optionalText(item.tag),
        })),
      };
    case "matrix": {
      const axis = (value: unknown, field: string) => {
        if (!isObject(value)) throw new SpecError(`${field}: asse mancante`);
        return {
          label: text(value.label, `${field}.label`),
          low: text(value.low, `${field}.low`),
          high: text(value.high, `${field}.high`),
        };
      };
      const quadrants = objects(raw.quadrants, "quadrants", 4, 4).map((item, index) => ({
        title: text(item.title, `quadrants[${index}].title`),
        detail: optionalText(item.detail),
        tone: tone(item.tone),
      }));
      return { type: "matrix", ...base, x: axis(raw.x, "x"), y: axis(raw.y, "y"), quadrants };
    }
    case "compare": {
      const columns = list(raw.columns, "columns", VISUAL_LIMITS.compareColumns, 2).map((c, i) =>
        text(c, `columns[${i}]`),
      );
      const rows = objects(raw.rows, "rows", VISUAL_LIMITS.compareRows).map((row, index) => {
        const values = list(row.values, `rows[${index}].values`, columns.length, columns.length);
        return {
          label: text(row.label, `rows[${index}].label`),
          values: values.map((v) => (typeof v === "string" || typeof v === "number" ? String(v) : "")),
        };
      });
      const highlight =
        typeof raw.highlight === "number" && raw.highlight >= 0 && raw.highlight < columns.length
          ? raw.highlight
          : undefined;
      return { type: "compare", ...base, columns, rows, highlight };
    }
    case "stats":
      return {
        type: "stats",
        ...base,
        items: objects(raw.items, "items", VISUAL_LIMITS.stats).map((item, index) => ({
          value: typeof item.value === "number" ? String(item.value) : text(item.value, `items[${index}].value`),
          label: text(item.label, `items[${index}].label`),
          detail: optionalText(item.detail),
          tone: tone(item.tone),
        })),
      };
    default:
      throw new SpecError("type: tipo di schema sconosciuto");
  }
}

export type ParsedVisual = { ok: true; spec: VisualSpec } | { ok: false; reason: string };

export function parseVisual(source: string): ParsedVisual {
  let raw: unknown;
  try {
    raw = JSON.parse(source);
  } catch {
    return { ok: false, reason: "JSON non valido" };
  }
  if (!isObject(raw)) return { ok: false, reason: "non e' un oggetto" };
  try {
    return { ok: true, spec: parse(raw) };
  } catch (error) {
    return { ok: false, reason: error instanceof SpecError ? error.message : "schema non valido" };
  }
}
