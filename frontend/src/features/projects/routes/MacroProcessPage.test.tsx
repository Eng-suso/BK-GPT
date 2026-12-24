import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { i18n } from "@/lib/i18n";
import { projectKeys } from "../api";

vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (...call: unknown[]) => http(...call) };
});
const { MacroProcessPage } = await import("./MacroProcessPage");

const macro = { id: "m1", client_id: "acme", parent_id: null, level: 0, name: "Ciclo passivo", owner: "Marco Verdi", framework_code: null, process_ids: [] };
let macros: unknown[];
let processes: () => Promise<unknown>;

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/clients/acme/macro-processes/m1"]}><Routes>
    <Route path="/clients/:clientId/macro-processes/:macroId" element={<MacroProcessPage />} />
    <Route path="/clients/:clientId" element={<p>Pagina del cliente</p>} />
  </Routes></MemoryRouter></QueryClientProvider>);
  return client;
}

beforeEach(async () => {
  macros = [macro];
  processes = () => Promise.resolve([]);
  http.mockReset();
  http.mockImplementation((path: string, init?: { method?: string }) => {
    if (init?.method === "DELETE") { macros = []; return Promise.resolve(null); }
    if (path.endsWith("/macro-processes")) return Promise.resolve(macros);
    if (path.endsWith("/processes")) return processes();
    if (path.endsWith("/process-links")) return Promise.resolve({ processes: [], links: [], separate: [] });
    return Promise.resolve([]);
  });
  await i18n.changeLanguage("it");
});

describe("MacroProcessPage", () => {
  it("keeps the page when a later refresh fails", async () => {
    const client = show();
    expect(await screen.findByRole("heading", { level: 1, name: "Ciclo passivo" })).toBeVisible();
    processes = () => Promise.reject(new Error("offline"));
    await act(() => client.invalidateQueries({ queryKey: projectKeys.clientProcesses("acme") }));
    await waitFor(() => expect(client.getQueryState(projectKeys.clientProcesses("acme"))?.status).toBe("error"));
    expect(screen.getByRole("heading", { level: 1, name: "Ciclo passivo" })).toBeVisible();
  });

  it("says when the first reading fails", async () => {
    processes = () => Promise.reject(new Error("offline"));
    show();
    expect(await screen.findByText("Impossibile leggere il macroprocesso.")).toBeVisible();
  });

  it("goes to the client once deleted, without waiting for the lists", async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Modifica" }));
    await user.click(await screen.findByRole("button", { name: "Elimina macroprocesso" }));
    // Gli elenchi tardano: la pagina non deve intanto dirsi «non trovata».
    processes = () => new Promise(() => {});
    await user.click((await screen.findAllByRole("button", { name: "Elimina macroprocesso" })).at(-1)!);
    expect(await screen.findByText("Pagina del cliente")).toBeVisible();
    expect(screen.queryByText("Macroprocesso non trovato")).toBeNull();
  });
});
