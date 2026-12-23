import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { i18n, loadProcessTranslations } from "@/lib/i18n";

import { SharedDashboardApp } from "./SharedDashboardApp";

describe("SharedDashboardApp", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("it");
    await loadProcessTranslations();
  });

  it.each([
    [429, "alert", "Il cruscotto è stato aperto troppe volte"],
    [404, "status", "Chiedi al tuo consulente un link nuovo"],
    [500, "alert", "Controlla la connessione e riprova"],
  ])("una risposta %i dice al cliente cosa fare", async (status, role, text) => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status })));
    window.location.hash = `#codice-${status}`;
    render(<SharedDashboardApp />);
    expect(await screen.findByRole(role)).toHaveTextContent(text);
  });
});
