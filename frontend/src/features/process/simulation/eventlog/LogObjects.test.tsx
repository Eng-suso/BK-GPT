import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import "@/lib/i18n";
import type { LogObject } from "./eventLogTypes";
import { LogObjects, ObjectColumns } from "./LogObjects";

describe("ObjectColumns", () => {
  it("proposes a name the server accepts, however long the heading is", async () => {
    const heading = "Documento di fatturazione emesso dal fornitore per la consegna parziale";
    const onChange = vi.fn();
    render(<ObjectColumns items={[]} columns={[heading]} onChange={onChange} />);
    await userEvent.setup().selectOptions(screen.getByRole("combobox"), heading);
    expect(onChange).toHaveBeenCalledWith([{ column: heading, name: heading.slice(0, 64) }]);
  });
});

describe("LogObjects", () => {
  const log = { events: 10, left_out: 0 };
  const objects: LogObject[] = [
    { ...log, name: "Ordine", is_case: true, objects: 2, mixed_cases: { Fattura: 2 } },
    { ...log, name: "Fattura", is_case: false, objects: 5, mixed_cases: {} },
  ];

  it("separates the paths of an object that some cases have more than once, and joins them again", async () => {
    const onSeparate = vi.fn();
    const { rerender } = render(<LogObjects objects={objects} separate="" pending={false} onSeparate={onSeparate} />);
    await userEvent.click(screen.getByRole("button", { name: /Fattura/ }));
    expect(onSeparate).toHaveBeenLastCalledWith("Fattura");
    rerender(<LogObjects objects={objects} separate="Fattura" pending={false} onSeparate={onSeparate} />);
    await userEvent.click(screen.getByRole("button"));
    expect(onSeparate).toHaveBeenLastCalledWith("");
  });
});
