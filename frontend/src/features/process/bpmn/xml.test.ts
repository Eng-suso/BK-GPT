import { describe, expect, it, vi } from "vitest";
import { fetchBpmnModel } from "../api";
import { assertBpmnXml, loadInitialModel } from "./xml";
vi.mock("../api", () => ({ fetchBpmnModel: vi.fn() }));
describe("loading the stored diagram", () => {
  it("does not disguise an unavailable model as an empty process", async () => {
    vi.mocked(fetchBpmnModel).mockRejectedValueOnce(new Error("Server unavailable"));
    await expect(loadInitialModel("model", "Process")).rejects.toThrow("Server unavailable");
  });
  it("uses the stored XML and starts empty only when a successful response has no diagram", async () => {
    vi.mocked(fetchBpmnModel).mockResolvedValueOnce({ xml: "<definitions />", versionId: 4 } as Awaited<ReturnType<typeof fetchBpmnModel>>);
    expect(await loadInitialModel("model", "Process")).toEqual({ xml: "<definitions />", versionId: 4 });
    vi.mocked(fetchBpmnModel).mockResolvedValueOnce({ xml: null, versionId: null } as Awaited<ReturnType<typeof fetchBpmnModel>>);
    const fresh = await loadInitialModel("new-model", "New process");
    expect(fresh.xml).toContain("bpmn:process");
    expect(fresh.versionId).toBeNull();
  });
});

describe("checking an imported file", () => {
  const bpmn = '<?xml version="1.0"?><bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL"></bpmn:definitions>';
  it("accepts BPMN XML whatever the file is called", () => {
    expect(() => assertBpmnXml(bpmn)).not.toThrow();
    expect(() => assertBpmnXml("\n<definitions xmlns=\"x\"/>")).not.toThrow();
  });
  it("explains how to convert a compressed project such as Bizagi .bpm", () => {
    expect(() => assertBpmnXml("PK\u0003\u0004binary")).toThrow(/esportalo come BPMN 2.0/);
  });
  it("refuses XML or text that is not a BPMN diagram", () => {
    expect(() => assertBpmnXml("<html><body/></html>")).toThrow(/non contiene un diagramma BPMN/);
    expect(() => assertBpmnXml("plain text")).toThrow(/non contiene un diagramma BPMN/);
  });
});
