import { describe, expect, it } from "vitest";
import { BpmnDocument } from "./BpmnDocument";
import { phasedProcess } from "./phasedProcess.fixture";
import type { CanvasElement } from "./types";

/** Gli elementi come il canvas li tiene in memoria dopo l'apertura di un foglio. */
function drawnElements(document: BpmnDocument): CanvasElement[] {
  const root = { id: document.rootId, type: document.rootType } as CanvasElement;
  const byId = new Map<string, CanvasElement>([[root.id, root]]);
  for (const record of document.records)
    byId.set(record.id, { ...record, parent: undefined } as unknown as CanvasElement);
  for (const record of document.records) {
    const element = byId.get(record.id)!;
    element.parent = byId.get(record.parentId ?? "") ?? root;
    if (record.waypoints) { element.source = byId.get(record.sourceId!); element.target = byId.get(record.targetId!); }
  }
  return [...byId.values()].filter(element => element !== root);
}
const open = (xml: string, sheet: string | null = null) => {
  const document = new BpmnDocument(xml, sheet), elements = drawnElements(document);
  document.setBaseline(elements);
  return { document, elements };
};
const planes = (xml: string) => Array.from(new DOMParser().parseFromString(xml, "application/xml").getElementsByTagNameNS("http://www.omg.org/spec/BPMN/20100524/DI", "BPMNPlane")).map(plane => plane.getAttribute("bpmnElement"));

describe("the sheets of a process divided into phases", () => {
  it("opens on the overview and shows the phases, not what is inside them", () => {
    const { document } = open(phasedProcess);
    expect(document.sheet).toBeNull();
    expect(document.records.map(record => record.id)).toEqual(expect.arrayContaining(["phase_1", "phase_2"]));
    expect(document.records.some(record => record.id === "ask")).toBe(false);
  });

  it("opens a phase on its own sheet, with its roles and a way back", () => {
    const { document } = open(phasedProcess, "phase_1");
    expect(document.records.find(record => record.id === "ask")?.parentId).toBe("role_1");
    expect(document.records.some(record => record.id === "phase_1")).toBe(false);
    expect(document.sheets.trail("phase_1")).toEqual([{ id: "phase_1", name: "Fase 1: Richiesta" }]);
    expect(document.sheets.siblings("phase_1").map(sheet => sheet.id)).toEqual(["phase_1", "phase_2"]);
    expect(document.sheets.siblings(null).map(sheet => sheet.id)).toEqual(["phase_1", "phase_2"]);
  });

  it("tells which sheet an element is on", () => {
    const { sheets } = new BpmnDocument(phasedProcess);
    expect([sheets.of("ask"), sheets.of("phase_1"), sheets.of("missing")]).toEqual(["phase_1", null, undefined]);
  });

  it("falls back to the overview when the phase is gone", () => {
    expect(open(phasedProcess, "phase_9").document.sheet).toBeNull();
  });

  it.each([null, "phase_1", "phase_2"])("writes back exactly the same document from sheet %s, however many times", (sheet) => {
    let xml = phasedProcess;
    for (let round = 0; round < 5; round++) {
      const { document, elements } = open(xml, sheet);
      xml = document.serialize(elements);
    }
    expect(xml).toBe(phasedProcess);
  });

  it("saves an edit made inside a phase and leaves every other sheet as it was", () => {
    const { document, elements } = open(phasedProcess, "phase_1");
    elements.find(element => element.id === "ask")!.x += 40;
    const saved = document.serialize(elements);
    expect(planes(saved)).toEqual(planes(phasedProcess));
    expect(saved.match(/phase:continues=/g)).toHaveLength(phasedProcess.match(/phase:continues=/g)!.length);
    // Riaprire quello che si e' salvato e salvarlo di nuovo non cambia piu' niente.
    const again = open(saved, "phase_1");
    expect(again.document.records.find(record => record.id === "ask")?.x).toBe(open(phasedProcess, "phase_1").document.records.find(record => record.id === "ask")!.x + 40);
    expect(again.document.serialize(again.elements)).toBe(saved);
    const overview = open(saved).document.records.map(({ id, x, y }) => ({ id, x, y }));
    expect(overview).toEqual(open(phasedProcess).document.records.map(({ id, x, y }) => ({ id, x, y })));
  });

  it("puts a step added inside a phase in that phase", () => {
    const { document, elements } = open(phasedProcess, "phase_1");
    const lane = elements.find(element => element.id === "role_1")!;
    elements.push({ id: "added", type: "bpmn:Task", businessObject: { id: "added", $type: "bpmn:Task", name: "Nuovo", $attrs: {}, get: () => undefined }, x: 300, y: 100, width: 160, height: 88, parent: lane });
    const saved = new DOMParser().parseFromString(document.serialize(elements), "application/xml");
    expect(saved.getElementById("added")?.parentElement?.id).toBe("phase_1");
    expect(saved.getElementById("role_1")?.textContent).toContain("added");
    expect(open(document.serialize(elements), "phase_1").document.records.some(record => record.id === "added")).toBe(true);
  });

  it("deletes a phase together with its sheet", () => {
    const { document, elements } = open(phasedProcess);
    const saved = document.serialize(elements.filter(element => element.id !== "phase_2" && element.source?.id !== "phase_2" && element.target?.id !== "phase_2"));
    expect(planes(saved)).toEqual(["process", "phase_1"]);
    expect(saved).not.toContain('"approve"');
  });

  it("gives an empty subprocess a sheet to draw on", () => {
    const empty = phasedProcess.replace(/<bpmn:subProcess id="phase_2"[\s\S]*?<\/bpmn:subProcess>/, '<bpmn:subProcess id="phase_2" name="Vuota"/>').replace(/<bpmndi:BPMNDiagram id="phase_2_diagram"[\s\S]*?<\/bpmndi:BPMNDiagram>/, "");
    const { document, elements } = open(empty, "phase_2");
    expect(document.sheet).toBe("phase_2");
    expect(document.records).toEqual([]);
    elements.push({ id: "first", type: "bpmn:Task", businessObject: { id: "first", $type: "bpmn:Task", name: "Primo", $attrs: {}, get: () => undefined }, x: 100, y: 100, width: 160, height: 88, parent: { id: "phase_2", type: "bpmn:Process" } as CanvasElement });
    const saved = document.serialize(elements);
    expect(planes(saved)).toEqual(["process", "phase_1", "phase_2"]);
    expect(open(saved, "phase_2").document.records.map(record => record.id)).toEqual(["first"]);
  });
});
