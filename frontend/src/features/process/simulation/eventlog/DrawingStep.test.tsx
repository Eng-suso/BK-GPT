import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HttpError } from "@/lib/http";
import { i18n } from "@/lib/i18n";

import type { EventLog, EventLogSplit } from "./eventLogTypes";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string, options?: unknown) => http(path, options) };
});
vi.mock("../useSimulationSection", () => ({
  useSimulationSection: () => ({ projectId: "p1", processId: "proc1", process: { id: "proc1", name: "Acquisti" } }),
}));

const { DrawingStep } = await import("./DrawingStep");

const LOG: EventLog = {
  id: "elog_1", process_id: "proc1", name: "acquisti.csv", format: "csv", delimiter: ",", content_hash: "aa", byte_size: 10, stored_size: 10, row_count: 400,
  columns: ["Ordine", "Tipo"], status: "mapped", mapping: null, template: null, created_at: "2026-12-23T08:00:00Z", mapped_at: "2026-12-23T08:01:00Z",
};

let made: { value: string | null; name: string }[] = [];

function split(path: string): EventLogSplit {
  const query = new URL(path, "http://x").searchParams;
  const column = query.get("column");
  const group = (value: string | null, cases: number) => ({
    value, cases, events: cases * 3, steps: ["Ordina", "Paga"], left_out: [{ activity: "Annulla", cases: 2 }],
    processes: made.filter((item) => item.value === value).map((item, index) => ({ id: `new_${value}_${index}`, name: item.name })),
  });
  return {
    columns: [{ name: "Tipo", groups: 2 }, { name: "Sede", groups: 3 }], column, detail: (query.get("detail") ?? "balanced") as EventLogSplit["detail"],
    groups: column ? [group("Merci", 80), group("Servizi", 40)] : [group(null, 122)],
    other_groups: 0, ungrouped_cases: column ? 2 : 0,
  };
}

function renderStep() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><DrawingStep log={LOG} onNext={vi.fn()} /></MemoryRouter></QueryClientProvider>);
}

describe("DrawingStep", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("it");
    made = [];
    http.mockReset();
    http.mockImplementation((path: string, options?: { body: { name: string; value: string | null } }) => {
      if (!options) return Promise.resolve(split(path));
      made.push(options.body);
      return Promise.resolve({ process: { id: "new", name: options.body.name }, event_log: { ...LOG, id: "elog_2" } });
    });
  });

  it("splits by more than one column", async () => {
    const user = userEvent.setup();
    renderStep();
    await screen.findByRole("option", { name: "Tipo (2 gruppi)" });
    expect(screen.queryByLabelText("Dimensione aggiuntiva")).toBeNull();
    await user.selectOptions(screen.getByLabelText("Segmentazione"), "Tipo");
    await user.selectOptions(await screen.findByLabelText("Dimensione aggiuntiva"), "Sede");
    await waitFor(() => expect(http).toHaveBeenCalledWith(expect.stringContaining("column=Tipo&also=Sede"), undefined));
    await user.click((await screen.findAllByRole("button", { name: /Crea il processo per/ }))[0]!);
    await waitFor(() => expect(made).toMatchObject([{ column: "Tipo", also: ["Sede"], value: "Merci" }]));

    await user.selectOptions(screen.getByLabelText("Segmentazione"), "");
    expect(screen.queryByLabelText("Dimensione aggiuntiva")).toBeNull();
  });

  it("creates one process per group, one after the other", async () => {
    const user = userEvent.setup();
    renderStep();
    await screen.findByRole("option", { name: "Tipo (2 gruppi)" });
    await user.selectOptions(screen.getByLabelText("Segmentazione"), "Tipo");
    await user.click(await screen.findByRole("button", { name: "Crea tutti (2)" }));

    expect(await screen.findByRole("link", { name: "Apri il disegno di Acquisti – Merci" })).toHaveAttribute("href", "/projects/p1/processes/new_Merci_0?view=canvas");
    expect(await screen.findByRole("link", { name: "Apri il disegno di Acquisti – Servizi" })).toBeInTheDocument();
    expect(made).toEqual([
      { name: "Acquisti – Merci", column: "Tipo", value: "Merci", detail: "balanced" },
      { name: "Acquisti – Servizi", column: "Tipo", value: "Servizi", detail: "balanced" },
    ]);
    expect(screen.queryByRole("button", { name: /Crea/ })).not.toBeInTheDocument();
  });

  it("says which cases and steps are left out", async () => {
    const user = userEvent.setup();
    renderStep();
    await screen.findByRole("option", { name: "Tipo (2 gruppi)" });
    await user.selectOptions(screen.getByLabelText("Segmentazione"), "Tipo");
    expect(await screen.findByText(/2 casi non assegnati: valore di «Tipo»/)).toBeInTheDocument();
    expect(within(screen.getByRole("row", { name: /Merci/ })).getByText("1 non rappresentata")).toBeInTheDocument();
    expect(screen.getAllByText(/Annulla \(2\)/)).toHaveLength(2);
  });

  it("stops at the group that failed and says which one", async () => {
    const user = userEvent.setup();
    http.mockImplementation((path: string, options?: unknown) =>
      options ? Promise.reject(new HttpError(422, "Troppi processi", null)) : Promise.resolve(split(path)));
    renderStep();
    await user.click(await screen.findByRole("button", { name: "Crea il processo per Tutti i casi" }));
    expect(await screen.findByText("Il processo «Acquisti – Tutti i casi» non è stato creato")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Crea il processo per Tutti i casi" })).toBeEnabled();
  });
});
