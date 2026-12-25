import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import { i18n } from "@/lib/i18n";

vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (...call: unknown[]) => http(...call) };
});
const { ProcessBoard } = await import("./ProcessBoard");

const box = { x: 0, y: 0, w: 200, h: 60 };
const orders = { id: "orders", name: "Ordini", projectId: "p1", bpmnModelId: "orders", owner: "", processArea: "Acquisti", macroProcesses: ["Ciclo passivo"] } as ProjectProcess;
const macro: MacroProcess = { id: "m1", client_id: "acme", parent_id: null, level: 0, name: "Ciclo passivo", owner: "", framework_code: null, process_ids: ["orders"] };

function show(board: Partial<React.ComponentProps<typeof ProcessBoard>>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><ProcessBoard clientId="acme" view="inside" label="Mappa" processes={[orders]} grouping={null} passages={[]} hrefOf={() => "/"} {...board} /></MemoryRouter></QueryClientProvider>);
}

beforeEach(async () => {
  http.mockReset();
  http.mockResolvedValue({ views: { inside: { "i:m1|orders": box, "i:m2|orders": box } } });
  await i18n.changeLanguage("it");
});

describe("ProcessBoard", () => {
  it("puts one macroprocess back in order without touching the others", async () => {
    show({ insideId: "m1" });
    await userEvent.setup().click(await screen.findByRole("button", { name: i18n.t("common:board.reset") }));
    await waitFor(() => expect(http.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(true));
    const [, init] = http.mock.calls.find(([, one]) => one?.method === "PUT")!;
    expect(JSON.stringify(init)).toContain("i:m2|orders");
    expect(JSON.stringify(init)).not.toContain("i:m1|orders");
  });

  it("has nothing to put back when only another macroprocess was moved", async () => {
    show({ insideId: "m3" });
    expect(await screen.findByRole("button", { name: i18n.t("common:board.reset") })).toBeDisabled();
  });

  it("opens the page of a macroprocess from its group", async () => {
    show({ view: "macro", grouping: "macro", macros: [macro] });
    expect(await screen.findByRole("link", { name: "Apri Ciclo passivo" })).toHaveAttribute("href", "/clients/acme/macro-processes/m1");
  });
});
