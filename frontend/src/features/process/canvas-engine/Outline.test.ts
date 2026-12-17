import { describe, expect, it, vi } from "vitest";

import { DeliROutline } from "./Outline";
import type { CanvasElement } from "./types";

function outlineFor(element: Partial<CanvasElement>) {
  const provider = new DeliROutline({ registerProvider: vi.fn() });
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  const handled = provider.updateOutline(element as CanvasElement, path);
  return { handled, d: path.getAttribute("d") };
}

describe("DeliROutline", () => {
  it("draws a rounded outline around a task", () => {
    const { handled, d } = outlineFor({ type: "bpmn:Task", width: 100, height: 80 });
    expect(handled).toBe(true);
    expect(d).toMatch(/^M12,-2H88Q/);
  });

  it("draws nothing for an element without size instead of a NaN path", () => {
    const { handled, d } = outlineFor({ type: "bpmn:Process" });
    expect(handled).toBe(true);
    expect(d).toBeNull();
  });
});
