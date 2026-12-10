import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { BpmnRecentChange } from "./BpmnRecentChange";

const change = {
  previousVersionId: 7,
  changes: {
    added: [
      { id: "M1", type: "messageFlow", name: "", connection: true },
      { id: "Pool_U", type: "participant", name: "UnipolSai", connection: false },
    ],
    changed: [{ id: "Review", type: "userTask", name: "Verifica ordine", connection: false }],
    removed: [{ id: "End", type: "endEvent", name: "Fine", connection: false }],
  },
};

describe("the summary of what the agent changed", () => {
  it("says it in business words, named elements first", () => {
    render(<BpmnRecentChange change={change} onShow={vi.fn()} onUndo={vi.fn()} onDismiss={vi.fn()} />);
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("L'agente ha modificato il disegno");
    expect(status).toHaveTextContent("2 aggiunti · 1 modificato · 1 rimosso");
    const items = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(items[0]).toContain("PoolUnipolSai");
    expect(items.at(-1)).toContain("Messaggio");
  });

  it("offers to show it and to undo it", async () => {
    const onShow = vi.fn();
    const onUndo = vi.fn();
    const onDismiss = vi.fn();
    render(<BpmnRecentChange change={change} onShow={onShow} onUndo={onUndo} onDismiss={onDismiss} />);
    await userEvent.click(screen.getByRole("button", { name: "Mostra sul canvas" }));
    await userEvent.click(screen.getByRole("button", { name: "Annulla la modifica" }));
    await userEvent.click(screen.getByRole("button", { name: "Chiudi il riepilogo" }));
    expect([onShow, onUndo, onDismiss].map((fn) => fn.mock.calls.length)).toEqual([1, 1, 1]);
  });

  it("does not offer undo without a previous version", () => {
    render(<BpmnRecentChange change={{ ...change, previousVersionId: null }} onShow={vi.fn()} onUndo={vi.fn()} onDismiss={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Annulla la modifica" })).toBeNull();
  });
});
