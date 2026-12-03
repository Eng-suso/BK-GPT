import { marked, type Token } from "marked";

import { VISUAL_LANGUAGE } from "./visualSpec";

/**
 * A chat answer, cut into the parts the bubble draws differently: prose that
 * goes through `renderMarkdown`, and visuals the agent wrote as a fenced
 * ```delir-visual block (the visual-output rule of the scope prompt asks for it).
 *
 * `complete` is false while the closing fence has not arrived yet: during
 * streaming the block grows token by token, and parsing half-written JSON
 * would flash an error on every chunk.
 */
export type ChatSegment =
  | { kind: "markdown"; source: string }
  | { kind: "visual"; source: string; complete: boolean; format: VisualFormat };

/** `mermaid` is the habit models fall back to: read, not shown as code. */
export type VisualFormat = "delir" | "mermaid";

function formatOf(token: Token): VisualFormat | null {
  if (token.type !== "code") return null;
  const lang = ((token as { lang?: string }).lang ?? "").trim().toLowerCase();
  if (lang === VISUAL_LANGUAGE) return "delir";
  if (lang === "mermaid") return "mermaid";
  return null;
}

/** The fence is closed when the raw block ends with the same fence it opened with. */
function fenceIsClosed(raw: string): boolean {
  const trimmed = raw.trimEnd();
  const opening = /^\s*(`{3,}|~{3,})/.exec(raw)?.[1];
  if (!opening) return false;
  const lines = trimmed.split("\n");
  if (lines.length < 2) return false;
  const last = lines[lines.length - 1].trim();
  return last.startsWith(opening[0]) && last.length >= opening.length && /^(`+|~+)$/.test(last);
}

export function splitChatContent(content: string | undefined | null): ChatSegment[] {
  const source = content ?? "";
  // Runs on every streamed token: only a visual fence is worth the lexer.
  if (!/(`{3,}|~{3,})[ \t]*(delir-visual|mermaid)\b/i.test(source)) return [{ kind: "markdown", source }];

  const segments: ChatSegment[] = [];
  let pending = "";
  for (const token of marked.lexer(source)) {
    const format = formatOf(token);
    if (format) {
      if (pending.trim()) segments.push({ kind: "markdown", source: pending });
      pending = "";
      const { text, raw } = token as Token & { text: string; raw: string };
      segments.push({ kind: "visual", source: text, complete: fenceIsClosed(raw), format });
    } else {
      pending += token.raw;
    }
  }
  if (pending.trim() || segments.length === 0) segments.push({ kind: "markdown", source: pending });
  return segments;
}
