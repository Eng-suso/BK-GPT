import { describe, expect, it } from "vitest";
import { splitChatContent } from "./visualSegments";

const SPEC = '{"type":"steps","items":[{"title":"Analisi"},{"title":"Disegno"}]}';

describe("splitChatContent", () => {
  it("keeps an answer without visuals as a single prose segment", () => {
    expect(splitChatContent("Ciao **mondo**")).toEqual([{ kind: "markdown", source: "Ciao **mondo**" }]);
    expect(splitChatContent(undefined)).toEqual([{ kind: "markdown", source: "" }]);
  });

  it("cuts prose, a closed visual block and the prose after it", () => {
    const segments = splitChatContent(`Prima.\n\n\`\`\`delir-visual\n${SPEC}\n\`\`\`\n\nDopo.`);
    expect(segments.map((s) => s.kind)).toEqual(["markdown", "visual", "markdown"]);
    expect(segments[1]).toEqual({ kind: "visual", source: SPEC, complete: true, format: "delir" });
    expect(segments[2].source.trim()).toBe("Dopo.");
  });

  it("marks a block still being streamed as incomplete", () => {
    const segments = splitChatContent(`Ecco:\n\n\`\`\`delir-visual\n{"type":"steps",`);
    expect(segments.at(-1)).toMatchObject({ kind: "visual", complete: false });
  });

  it("reads a mermaid block as a visual, not as code", () => {
    const segments = splitChatContent("```mermaid\nflowchart TD\n A-->B\n```");
    expect(segments[0]).toMatchObject({ kind: "visual", format: "mermaid", complete: true });
  });

  it("leaves other code blocks to the markdown renderer", () => {
    const segments = splitChatContent("```python\nprint(1)\n```");
    expect(segments).toHaveLength(1);
    expect(segments[0].kind).toBe("markdown");
  });
});
