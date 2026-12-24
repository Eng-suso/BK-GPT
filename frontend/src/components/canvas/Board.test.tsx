import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { i18n } from "@/lib/i18n";
import { Board } from "./Board";
import { groupKey, HEAD, itemKey, PAD } from "./boardLayout";

const groups = [
  { id: "acquisti", label: "Acquisti", tone: "blue", note: "1" },
  { id: "logistica", label: "Logistica", tone: "green", note: "0" },
];
const order = { key: itemKey("acquisti", "ordine"), id: "ordine", groupId: "acquisti", title: "Emettere l'ordine", note: "Ufficio ordini", tone: "blue", href: "/ordine" };
const saved = {
  [groupKey("acquisti")]: { x: 0, y: 0, w: 260, h: 140 },
  [groupKey("logistica")]: { x: 400, y: 0, w: 260, h: 140 },
  [order.key]: { x: PAD, y: HEAD, w: 232, h: 72 },
};

function mount(overrides: Partial<React.ComponentProps<typeof Board>> = {}) {
  const spies = { onLayoutChange: vi.fn(), onRenameGroup: vi.fn(), onRenameItem: vi.fn(), onMoveItem: vi.fn(), onSelectItem: vi.fn() };
  render(
    <MemoryRouter>
      <Board name="prova" label="Aree aziendali" groups={groups} items={[order]} links={[]} saved={saved} {...spies} {...overrides} />
    </MemoryRouter>,
  );
  return spies;
}

/** Trascina dal centro di un riquadro: jsdom non misura, ma le distanze bastano. */
function drag(element: HTMLElement, dx: number, dy: number) {
  fireEvent.pointerDown(element, { button: 0, clientX: 0, clientY: 0, pointerId: 1 });
  fireEvent.pointerMove(element, { clientX: dx, clientY: dy, pointerId: 1 });
  fireEvent.pointerUp(element, { clientX: dx, clientY: dy, pointerId: 1 });
}

describe("Board", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("it");
    HTMLElement.prototype.setPointerCapture ??= () => {};
    vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  });

  it("moves a group with everything inside it", () => {
    const { onLayoutChange, onMoveItem } = mount();
    drag(screen.getByRole("button", { name: "Acquisti" }), 50, 200);
    const boxes = onLayoutChange.mock.calls[0][0];
    expect(boxes[groupKey("acquisti")]).toMatchObject({ x: 50, y: 200 });
    expect(boxes[order.key]).toMatchObject({ x: PAD + 50, y: HEAD + 200 });
    expect(onMoveItem).not.toHaveBeenCalled();
  });

  it("shows who answers for a group and opens its card, not the one of the unplaced", async () => {
    const onEditGroup = vi.fn();
    const answered = { ...groups[0], detail: "Fa parte di Dalla richiesta al pagamento · Anna Bianchi" };
    mount({ onEditGroup, groups: [answered, { ...groups[1], id: "", label: "Senza gruppo" }], saved: undefined });
    expect(screen.getByText(answered.detail)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Modifica Acquisti" }));
    expect(onEditGroup).toHaveBeenCalledWith(answered);
    expect(screen.queryByRole("button", { name: "Modifica Senza gruppo" })).not.toBeInTheDocument();
  });

  it("reclassifies a process dropped on another group", () => {
    const { onLayoutChange, onMoveItem } = mount();
    drag(screen.getByRole("button", { name: order.title }), 400, 0);
    expect(onMoveItem).toHaveBeenCalledWith(order, groups[1]);
    const boxes = onLayoutChange.mock.calls[0][0];
    expect(boxes[itemKey("logistica", "ordine")]).toMatchObject({ x: PAD + 400 });
    expect(boxes[order.key]).toBeUndefined();
  });

  it("keeps a process in its group when it is dropped nowhere", () => {
    const { onLayoutChange, onMoveItem } = mount();
    drag(screen.getByRole("button", { name: order.title }), -900, 900);
    expect(onMoveItem).not.toHaveBeenCalled();
    expect(onLayoutChange.mock.calls[0][0][order.key].x).toBe(PAD);
  });

  it("treats a still press as a choice, not as a move", async () => {
    const { onLayoutChange, onSelectItem } = mount();
    await userEvent.click(screen.getByRole("button", { name: order.title }));
    expect(onSelectItem).toHaveBeenCalledWith(order);
    expect(onLayoutChange).not.toHaveBeenCalled();
  });

  it("renames in place, and Escape leaves the name as it was", async () => {
    const { onRenameGroup } = mount();
    await userEvent.click(screen.getByRole("button", { name: "Rinomina Acquisti" }));
    await userEvent.keyboard("Spese{Escape}");
    expect(onRenameGroup).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Rinomina Acquisti" }));
    await userEvent.keyboard("Spese{Enter}");
    expect(onRenameGroup).toHaveBeenCalledExactlyOnceWith(groups[0], "Spese");
  });

  it("does from the keyboard what the mouse does", async () => {
    const { onLayoutChange, onRenameItem } = mount();
    screen.getByRole("button", { name: "Ridimensiona Acquisti" }).focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(onLayoutChange.mock.calls[0][0][groupKey("acquisti")].w).toBe(276);
    screen.getByRole("button", { name: order.title }).focus();
    await userEvent.keyboard("{F2}Ordinare{Enter}");
    expect(onRenameItem).toHaveBeenCalledWith(order, "Ordinare");
  });

  it("opens full screen and comes back", async () => {
    mount();
    await userEvent.click(screen.getByRole("button", { name: "Apri a tutto schermo" }));
    expect(screen.getByRole("dialog", { name: "Aree aziendali" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Torna alla pagina" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("stays full screen when a rename is cancelled or the focus changes", async () => {
    const props = { name: "prova", label: "Aree aziendali", groups, items: [order], links: [], saved, onLayoutChange: vi.fn(), onRenameGroup: vi.fn() };
    const ui = (focusKey: string) => <MemoryRouter><Board {...props} focusKey={focusKey} /></MemoryRouter>;
    const { rerender } = render(ui("a"));
    await userEvent.click(screen.getByRole("button", { name: "Apri a tutto schermo" }));
    await userEvent.dblClick(screen.getByRole("button", { name: "Acquisti" }));
    await userEvent.keyboard("Spese{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Acquisti" })).toBeInTheDocument();
    expect(props.onRenameGroup).not.toHaveBeenCalled();
    rerender(ui("b"));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("keeps the view still after a drop", () => {
    mount();
    const layer = document.querySelector<HTMLElement>(".board-layer")!;
    const before = layer.style.transform;
    drag(screen.getByRole("button", { name: "Logistica" }), 400, 0);
    expect(layer.style.transform).toBe(before);
  });

  it("reads the handoffs aloud", () => {
    mount({ links: [{ from: groupKey("acquisti"), to: groupKey("logistica"), label: "Ordine emesso" }] });
    expect(screen.getByText("Acquisti consegna a Logistica: Ordine emesso")).toBeInTheDocument();
  });
});
