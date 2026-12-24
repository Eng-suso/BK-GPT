import { expect, it } from "vitest";
import { flowsAcrossPhases } from "./phases";

const phase = (id: string, entry: string, exit: string) => `
  <bpmn:subProcess id="${id}" name="${id}">
    <bpmn:startEvent id="s_${id}"/><bpmn:task id="t_${id}"/><bpmn:endEvent id="e_${id}" phase:continues="${exit}"/>
    <bpmn:sequenceFlow id="i_${id}" sourceRef="s_${id}" targetRef="t_${id}" phase:continues="${entry}"/>
    <bpmn:sequenceFlow id="o_${id}" sourceRef="t_${id}" targetRef="e_${id}"/>
  </bpmn:subProcess>`;

it("segue ogni salto anche quando passa da una strada comune", () => {
  const xml = `<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:phase="https://delir.app/schema/bpmn/phases">
    <bpmn:process id="p">${phase("a", "ca", "ab")}${phase("b", "ab", "bc")}${phase("c", "bc", "ca")}
      <bpmn:exclusiveGateway id="road"/>
      ${["a:ab", "b:bc", "c:ca"].map(item => item.split(":")).map(([from, flow]) => `<bpmn:sequenceFlow id="in_${from}" sourceRef="${from}" targetRef="road" phase:continues="${flow}"/>`).join("")}
      ${["b:ab", "c:bc", "a:ca"].map(item => item.split(":")).map(([to, flow]) => `<bpmn:sequenceFlow id="out_${to}" sourceRef="road" targetRef="${to}" phase:continues="${flow}"/>`).join("")}
    </bpmn:process></bpmn:definitions>`;
  const { flows, borders } = flowsAcrossPhases(new DOMParser().parseFromString(xml, "text/xml"));
  expect(flows.map(flow => `${flow.source}>${flow.target}`).sort()).toEqual(["t_a>t_b", "t_b>t_c", "t_c>t_a"]);
  expect(borders.has("road")).toBe(true);
});
