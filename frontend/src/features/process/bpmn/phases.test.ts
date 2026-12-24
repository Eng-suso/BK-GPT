import { describe, expect, it } from "vitest";
import { phasedProcess } from "../canvas-engine/phasedProcess.fixture";
import { readPlainProcess } from "../handover/plainProcess";
import { dependencyScope, readReviewGraph } from "../review/reviewModel";
import { applyProvenanceMarkers, splitTraceability } from "./provenance";
import { BpmnDocument } from "../canvas-engine/BpmnDocument";
import type { BpmnModeler } from "./types";

describe("a process divided into phases, read step by step", () => {
  it("lists the steps inside the phases, in order, and not the phases", () => {
    const plain = readPlainProcess(phasedProcess);
    expect(plain.steps.map(({ name, actor, phase }) => ({ name, actor, phase }))).toEqual([
      { name: "Compilare la richiesta", actor: "Richiedente", phase: "Fase 1: Richiesta" },
      { name: "Approvare la richiesta", actor: "Responsabile", phase: "Fase 2: Approvazione" },
    ]);
    expect(plain.starts).toEqual(["Serve un bene"]);
    expect(plain.ends).toEqual(["Bene ordinato"]);
    expect(plain.steps[0].next).toEqual([{ kind: "step", number: 2, label: "" }]);
    expect(plain.steps[1].next).toEqual([{ kind: "end", name: "Bene ordinato", label: "" }]);
  });

  it("keeps a phase closed when its borders no longer match the overview", () => {
    const broken = phasedProcess.replace('targetRef="ask" phase:continues="f1"', 'targetRef="ask" phase:continues="lost"');
    expect(readPlainProcess(broken).steps.map(step => step.name)).toContain("Fase 1: Richiesta");
  });

  it("follows dependencies across the border of a phase", () => {
    const scope = dependencyScope(readReviewGraph(phasedProcess), "approve");
    expect(scope.upstream.map(node => node.id)).toEqual(["ask"]);
  });
});

describe("evidence inside a closed phase", () => {
  it("finds the step and marks the phase that needs attention", () => {
    const marked = phasedProcess.replace('<bpmn:userTask id="ask"', '<bpmn:userTask xmlns:delir="https://delir.app/schema/bpmn/1.0" delir:provenance="unverified" id="ask"');
    const markers: string[] = [];
    const modeler = { get: (name: string) => name === "elementRegistry" ? { getAll: () => [{ id: "phase_1", type: "bpmn:SubProcess" }] } : { addMarker: (id: string, marker: string) => markers.push(`${id} ${marker}`), removeMarker: () => {} } } as unknown as BpmnModeler;
    const index = applyProvenanceMarkers(modeler, new BpmnDocument(marked).offSheet());
    expect(index.get("steps:ask")).toEqual(["ask"]);
    expect(markers).toEqual(["phase_1 delir-provenance-unverified"]);
  });

  it("never shows the compiler's own notes as the consultant's", () => {
    expect(splitTraceability('Da rivedere\nDeliR phase context:\n{"label": "x"}').notes).toBe("Da rivedere");
  });
});
