import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import "@/lib/i18n";
import { ObjectColumns } from "./LogObjects";

describe("ObjectColumns", () => {
  it("proposes a name the server accepts, however long the heading is", async () => {
    const heading = "Documento di fatturazione emesso dal fornitore per la consegna parziale";
    const onChange = vi.fn();
    render(<ObjectColumns items={[]} columns={[heading]} onChange={onChange} />);
    await userEvent.setup().selectOptions(screen.getByRole("combobox"), heading);
    expect(onChange).toHaveBeenCalledWith([{ column: heading, name: heading.slice(0, 64) }]);
  });
});
