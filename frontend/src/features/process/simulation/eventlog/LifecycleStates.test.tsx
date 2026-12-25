import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import "@/lib/i18n";
import { LifecycleStates } from "./LifecycleStates";

const states = [
  { value: "complete", rows: 1200, phase: "complete" as const },
  { value: "In attesa cliente", rows: 40, phase: null },
];

describe("LifecycleStates", () => {
  it("mostra gli stati senza significato e manda solo le scelte del consulente", async () => {
    const onApply = vi.fn();
    render(<LifecycleStates states={states} chosen={[{ value: "Chiusa", phase: "complete" }]} pending={false} onApply={onApply} />);
    expect(screen.getByText("1 stato senza significato: righe escluse dai risultati")).toBeVisible();
    const apply = screen.getByRole("button", { name: "Aggiorna l'analisi" });
    expect(apply).toBeDisabled();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Significato di In attesa cliente" }), "Sospesa");
    await userEvent.click(apply);
    expect(onApply).toHaveBeenCalledWith([{ value: "Chiusa", phase: "complete" }, { value: "In attesa cliente", phase: "suspend" }]);
  });
});
