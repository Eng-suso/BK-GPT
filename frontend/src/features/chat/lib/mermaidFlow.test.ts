import { describe, expect, it } from "vitest";
import { mermaidToFlow } from "./mermaidFlow";

// Written by the model in a real chat turn (2026-12-03), despite the prompt
// asking for a delir-visual block.
const FROM_THE_MODEL = `flowchart TD
    Gap["Identificazione del resource gap<br/>Quali risorse mancano?"]
    Q1{"Le risorse interne<br/>sono simili a<br/>quelle necessarie?"}
    Int["Sviluppo interno"]
    Q2{"Il mercato offre<br/>risorse negoziabili<br/>e trasferibili?"}
    Con["Contratto"]
    Q3{"Le competenze sono<br/>complesse, tacite,<br/>difficili da separare?"}
    All["Alleanza"]
    Acq["Acquisizione"]

    Gap --> Q1
    Q1 -->|Sì| Int
    Q1 -->|No| Q2
    Q2 -->|Sì| Con
    Q2 -->|No| Q3
    Q3 -->|No| All
    Q3 -->|Sì| Acq

    style Int fill:#e8f5e9,stroke:#2e7d32
    style Con fill:#e3f2fd,stroke:#1565c0`;

describe("mermaidToFlow", () => {
  it("reads a real model flowchart as a DeliR flow", () => {
    const flow = mermaidToFlow(FROM_THE_MODEL)!;
    expect(flow.direction).toBe("down");
    expect(flow.nodes).toHaveLength(8);
    expect(flow.nodes[0]).toEqual({
      id: "Gap",
      kind: "start",
      label: "Identificazione del resource gap",
      detail: "Quali risorse mancano?",
    });
    expect(flow.nodes[1]).toMatchObject({ kind: "question", label: "Le risorse interne sono simili a quelle necessarie?" });
    expect(flow.nodes.filter((n) => n.kind === "outcome").map((n) => n.label)).toEqual([
      "Sviluppo interno",
      "Contratto",
      "Alleanza",
      "Acquisizione",
    ]);
    expect(flow.edges[1]).toEqual({ from: "Q1", to: "Int", label: "Sì" });
  });

  it("reads chained arrows, inline shapes and -- text --> labels", () => {
    const flow = mermaidToFlow('graph LR\n  A([Inizio]) --> B[Analisi] -- "ok" --> C((Fine))')!;
    expect(flow.direction).toBe("right");
    expect(flow.edges).toEqual([
      { from: "A", to: "B" },
      { from: "B", to: "C", label: "ok" },
    ]);
  });

  it("gives up on what it cannot read", () => {
    expect(mermaidToFlow("sequenceDiagram\n  A->>B: ciao")).toBeNull();
    expect(mermaidToFlow("flowchart TD\n  A")).toBeNull();
  });
});
