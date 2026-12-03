import { describe, expect, it } from "vitest";
import { parseVisual } from "./visualSpec";

const ok = (spec: object) => {
  const parsed = parseVisual(JSON.stringify(spec));
  if (!parsed.ok) throw new Error(parsed.reason);
  return parsed.spec;
};

describe("parseVisual", () => {
  it("accepts each of the six types", () => {
    expect(ok({ type: "cards", items: [{ title: "A" }] }).type).toBe("cards");
    expect(ok({ type: "steps", items: [{ title: "A" }, { title: "B" }] }).type).toBe("steps");
    expect(ok({ type: "stats", items: [{ value: 7, label: "Prezzo" }] }).type).toBe("stats");
    expect(
      ok({ type: "compare", columns: ["A", "B"], rows: [{ label: "x", values: ["1", 2] }] }).type,
    ).toBe("compare");
    expect(
      ok({
        type: "matrix",
        x: { label: "X", low: "b", high: "a" },
        y: { label: "Y", low: "b", high: "a" },
        quadrants: [{ title: "1" }, { title: "2" }, { title: "3" }, { title: "4" }],
      }).type,
    ).toBe("matrix");
    const flow = ok({
      type: "flow",
      nodes: [{ id: "a", label: "A", kind: "weird", tone: "pink" }, { id: "b", label: "B" }],
      edges: [{ from: "a", to: "b" }],
    });
    expect(flow.type === "flow" && flow.nodes[0]).toMatchObject({ kind: "step", tone: undefined });
  });

  it("refuses what cannot be drawn, with a reason", () => {
    expect(parseVisual("{nope")).toEqual({ ok: false, reason: "JSON non valido" });
    expect(parseVisual(JSON.stringify({ type: "pie" })).ok).toBe(false);
    const dangling = parseVisual(
      JSON.stringify({ type: "flow", nodes: [{ id: "a", label: "A" }, { id: "b", label: "B" }], edges: [{ from: "a", to: "z" }] }),
    );
    expect(dangling.ok).toBe(false);
    const shortRow = parseVisual(JSON.stringify({ type: "compare", columns: ["A", "B"], rows: [{ label: "x", values: ["1"] }] }));
    expect(shortRow.ok).toBe(false);
  });

  it("caps long lists instead of drawing a wall", () => {
    const many = Array.from({ length: 7 }, (_, i) => ({ title: `C${i}` }));
    expect(parseVisual(JSON.stringify({ type: "cards", items: many })).ok).toBe(false);
  });
});
