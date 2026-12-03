import { marked, type Token } from "marked";

/**
 * A chat answer, cut into the parts the bubble draws differently: prose that
 * goes through `renderMarkdown`, and diagrams the agent wrote as a fenced
 * ```mermaid block (the visual-output rule of the scope prompt asks for it).
 *
 * `complete` is false while the closing fence has not arrived yet: during
 * streaming the block grows token by token, and drawing a half-written
 * diagram would flash a parse error on every chunk.
 */
export type ChatSegment =
  | { kind: "markdown"; source: string }
  | { kind: "diagram"; source: string; complete: boolean };

const DIAGRAM_LANGUAGES = new Set(["mermaid"]);

function isDiagram(token: Token): token is Token & { type: "code"; lang?: string; text: string; raw: string } {
  return token.type === "code" && DIAGRAM_LANGUAGES.has(((token as { lang?: string }).lang ?? "").trim().toLowerCase());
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
  if (!/```|~~~/.test(source)) return [{ kind: "markdown", source }];

  const segments: ChatSegment[] = [];
  let pending = "";
  for (const token of marked.lexer(source)) {
    if (isDiagram(token)) {
      if (pending.trim()) segments.push({ kind: "markdown", source: pending });
      pending = "";
      segments.push({ kind: "diagram", source: token.text, complete: fenceIsClosed(token.raw) });
    } else {
      pending += token.raw;
    }
  }
  if (pending.trim() || segments.length === 0) segments.push({ kind: "markdown", source: pending });
  return segments;
}
