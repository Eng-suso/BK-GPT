import { describe, expect, it } from "vitest";

import { diffCanvasModels, hasCanvasChanges } from "./canvasChanges";

const wrap = (body: string, collaboration = "") => `<?xml version="1.0"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" id="D">
${collaboration}
<bpmn:process id="P">${body}</bpmn:process>
<bpmndi:BPMNDiagram id="DI"><bpmndi:BPMNPlane id="Plane" bpmnElement="P"/></bpmndi:BPMNDiagram>
</bpmn:definitions>`;

const BASE = wrap(`
  <bpmn:startEvent id="Start" name="Richiesta"/>
  <bpmn:task id="Review" name="Verifica richiesta"><bpmn:incoming>F1</bpmn:incoming></bpmn:task>
  <bpmn:endEvent id="End" name="Fine"/>
  <bpmn:sequenceFlow id="F1" sourceRef="Start" targetRef="Review"/>
  <bpmn:sequenceFlow id="F2" sourceRef="Review" targetRef="End"/>`);

describe("what the agent changed on the canvas", () => {
  it("names added pools and messages, renamed steps and removed ones", () => {
    const after = wrap(`
  <bpmn:startEvent id="Start" name="Richiesta"/>
  <bpmn:task id="Review" name="Verifica ordine"/>
  <bpmn:sequenceFlow id="F1" sourceRef="Start" targetRef="Review"/>`,
    `<bpmn:collaboration id="C"><bpmn:participant id="Pool_U" name="UnipolSai"/>
     <bpmn:messageFlow id="M1" sourceRef="Review" targetRef="Pool_U"/></bpmn:collaboration>`);

    const changes = diffCanvasModels(BASE, after);

    expect(changes?.added.map(item => [item.id, item.connection])).toEqual([["Pool_U", false], ["M1", true]]);
    expect(changes?.changed.map(item => item.name)).toEqual(["Verifica ordine"]);
    expect(changes?.removed.map(item => item.id)).toEqual(["End", "F2"]);
  });

  it("does not count geometry or derived references as a change", () => {
    const relaid = BASE.replace('<bpmndi:BPMNPlane id="Plane" bpmnElement="P"/>',
      '<bpmndi:BPMNPlane id="Plane" bpmnElement="P"><bpmndi:BPMNShape id="S" bpmnElement="Start"/></bpmndi:BPMNPlane>')
      .replace("<bpmn:incoming>F1</bpmn:incoming>", "");
    expect(hasCanvasChanges(diffCanvasModels(BASE, relaid))).toBe(false);
  });

  it("counts a timer added to an event as a change of that event", () => {
    const timed = BASE.replace('<bpmn:startEvent id="Start" name="Richiesta"/>',
      '<bpmn:startEvent id="Start" name="Richiesta"><bpmn:timerEventDefinition id="T"/></bpmn:startEvent>');
    const changes = diffCanvasModels(BASE, timed);
    expect(changes?.changed.map(item => item.id)).toEqual(["Start"]);
    expect(changes?.added).toEqual([]);
  });

  it("gives no summary for a document it cannot read", () => {
    expect(diffCanvasModels(BASE, "<not-xml")).toBeNull();
  });
});
