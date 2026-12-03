import type { FlowEdge, FlowNode, FlowVisual, VisualTone } from "./visualSpec";
import { VISUAL_LIMITS } from "./visualSpec";

/**
 * A Mermaid flowchart, read back as a DeliR flow.
 *
 * Models have a strong habit of answering with ```mermaid even when the
 * prompt asks for ```delir-visual. Rather than showing the consultant code,
 * the common subset (`flowchart`/`graph`, node shapes, labelled arrows) is
 * translated: the drawing then looks like every other DeliR visual. Anything
 * outside that subset returns null and the bubble shows the quiet note.
 */

const OUTCOME_TONES: VisualTone[] = ["green", "blue", "violet", "amber"];

// id followed by a shape: A["x"], A[x], A{x}, A(x), A([x]), A((x)), A[(x)], A{{x}}, A>x]
const NODE = /^([A-Za-z0-9_]+)\s*(\[\[|\[\(|\(\[|\(\(|\{\{|\[|\{|\(|>)(.*?)(\]\]|\)\]|\]\)|\)\)|\}\}|\]|\}|\))$/;
const ARROW =
  /\s*(?:--\s*"?([^"|>-][^|>]*?)"?\s*-->|-->\s*\|"?([^|]*?)"?\||==>\s*\|"?([^|]*?)"?\||-\.->\s*\|"?([^|]*?)"?\||-->|==>|-\.->|---|--[xo])\s*/;
const SKIP = /^(classDef|class|style|linkStyle|click|subgraph|end|direction|%%)\b/;

function clean(value: string): string {
  return value
    .replace(/^"|"$/g, "")
    .replace(/#quot;/g, '"')
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * `Title<br/>detail` on a box is a title and its detail; any other `<br/>`
 * (three lines, or inside a question) is just where the model wrapped.
 */
function splitLabel(raw: string, question: boolean): { label: string; detail?: string } {
  const parts = raw.trim().replace(/^"|"$/g, "").split(/<br\s*\/?>/i).map(clean).filter(Boolean);
  if (!question && parts.length === 2) return { label: parts[0], detail: parts[1] };
  return { label: parts.join(" ") };
}

export function mermaidToFlow(source: string): FlowVisual | null {
  const lines = source
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  const header = /^(flowchart|graph)\s*(TD|TB|LR|RL|BT)?\s*;?$/i.exec(lines[0] ?? "");
  if (!header) return null;

  const nodes = new Map<string, { label: string; detail?: string; question: boolean }>();
  const edges: FlowEdge[] = [];

  const ref = (token: string): string | null => {
    const text = token.trim().replace(/;$/, "");
    if (!text) return null;
    const shaped = NODE.exec(text);
    if (shaped) {
      const [, id, open, body] = shaped;
      const question = open === "{" || open === "{{";
      const { label, detail } = splitLabel(body, question);
      nodes.set(id, { label: label || id, detail, question });
      return id;
    }
    if (/^[A-Za-z0-9_]+$/.test(text)) {
      if (!nodes.has(text)) nodes.set(text, { label: text, question: false });
      return text;
    }
    return null;
  };

  for (const line of lines.slice(1)) {
    if (SKIP.test(line)) continue;
    const parts: string[] = [];
    const labels: (string | undefined)[] = [];
    let rest = line;
    for (let match = ARROW.exec(rest); match; match = ARROW.exec(rest)) {
      parts.push(rest.slice(0, match.index));
      labels.push(match.slice(1).find((group) => group !== undefined));
      rest = rest.slice(match.index + match[0].length);
    }
    parts.push(rest);
    const ids = parts.map(ref);
    if (ids.some((id) => id === null)) return null;
    for (let i = 0; i + 1 < ids.length; i += 1) {
      const label = labels[i] ? clean(labels[i]!) : undefined;
      edges.push({ from: ids[i]!, to: ids[i + 1]!, ...(label ? { label } : {}) });
    }
  }

  if (nodes.size < 2 || nodes.size > VISUAL_LIMITS.flowNodes || edges.length === 0) return null;

  const hasIncoming = new Set(edges.map((edge) => edge.to));
  const hasOutgoing = new Set(edges.map((edge) => edge.from));
  let outcomeIndex = 0;
  const flowNodes: FlowNode[] = [...nodes.entries()].map(([id, node]) => {
    let kind: FlowNode["kind"] = "step";
    let tone: VisualTone | undefined;
    if (node.question) kind = "question";
    else if (!hasIncoming.has(id)) kind = "start";
    else if (!hasOutgoing.has(id)) {
      kind = "outcome";
      tone = OUTCOME_TONES[outcomeIndex++ % OUTCOME_TONES.length];
    }
    return { id, label: node.label, ...(node.detail ? { detail: node.detail } : {}), kind, ...(tone ? { tone } : {}) };
  });

  const direction = header[2]?.toUpperCase();
  return {
    type: "flow",
    direction: direction === "LR" || direction === "RL" ? "right" : "down",
    nodes: flowNodes,
    edges,
  };
}
