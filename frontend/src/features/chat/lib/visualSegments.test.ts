import { describe, expect, it } from "vitest";
import { splitChatContent } from "./diagramSegments";

const FLOW = "flowchart TD\n  A[Gap di risorse] --> B{Interne simili?}";

describe("splitChatContent", () => {
  it("keeps an answer without diagrams as a single prose segment", () => {
    expect(splitChatContent("Ciao **mondo**")).toEqual([{ kind: "markdown", source: "Ciao **mondo**" }]);
    expect(splitChatContent(undefined)).toEqual([{ kind: "markdown", source: "" }]);
  });

  it("cuts prose, a closed mermaid block and the prose after it", () => {
    const segments = splitChatContent(`Prima.\n\n\`\`\`mermaid\n${FLOW}\n\`\`\`\n\nDopo.`);
    expect(segments.map((s) => s.kind)).toEqual(["markdown", "diagram", "markdown"]);
    expect(segments[1]).toEqual({ kind: "diagram", source: FLOW, complete: true });
    expect(segments[2].source.trim()).toBe("Dopo.");
  });

  it("marks a block still being streamed as incomplete", () => {
    const segments = splitChatContent(`Ecco lo schema:\n\n\`\`\`mermaid\n${FLOW}`);
    expect(segments.at(-1)).toMatchObject({ kind: "diagram", complete: false });
  });

  it("leaves other code blocks to the markdown renderer", () => {
    const segments = splitChatContent("```python\nprint(1)\n```");
    expect(segments).toHaveLength(1);
    expect(segments[0].kind).toBe("markdown");
  });
});
