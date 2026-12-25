import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HttpError } from "@/lib/http";
import { i18n } from "@/lib/i18n";

import type { EventLog, LogObject } from "./eventLogTypes";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string, options?: unknown) => http(path, options) };
});
vi.mock("../useSimulationSection", () => ({
  useSimulationSection: () => ({ projectId: "p1", processId: "proc1", process: { id: "proc1", name: "Vendite" } }),
}));
// Il canvas vero non disegna in jsdom: qui conta che cosa riceve.
vi.mock("../../review/ReviewCanvas", () => ({
  ReviewCanvas: ({ xml, nodes, selected, documents, onSelect }: { xml: string; nodes: { id: string; name: string }[]; selected: { name: string } | null; documents: string[]; onSelect: (id: string) => void }) => (
    <div role="region" aria-label="canvas" data-xml={xml} data-selected={selected?.name ?? ""} data-shared={documents.join(",")}>
      {nodes.map((node) => <button key={node.id} type="button" onClick={() => onSelect(node.id)}>nodo {node.name}</button>)}
    </div>
  ),
}));

const { LifecyclesStep } = await import("./LifecyclesStep");

const LOG: EventLog = {
  id: "elog_1", process_id: "proc1", name: "ordini.json", format: "ocel-json", delimiter: null, content_hash: "aa", byte_size: 10, stored_size: 10, row_count: 9,
  columns: [], status: "mapped", mapping: null, template: null, created_at: "2026-12-23T08:00:00Z", mapped_at: "2026-12-23T08:01:00Z",
};
const object = (name: string): LogObject => ({ name, is_case: name === "Ordine", objects: 2, events: 4, left_out: 0, mixed_cases: {} });
const OBJECTS = ["Ordine", "Articolo", "Fornitore"].map(object);
const touch = (object_type: string, most = 1) => ({ object_type, events: 2, several: most - 1, most });
let made: { object_type: string }[] = [];
const overview = (together = 2) => ({
  types: ["Ordine", "Articolo"].map((name, index) => ({
    name, is_case: index === 0, objects: 2 + index, events: 4 + index, activities: 2, mixed: index === 0 ? { Articolo: 1 } : {},
    processes: made.filter((one) => one.object_type === name).map(() => ({ id: "new", name: `Vendite – ${name}` })),
  })),
  activities: [
    { name: "Ordina", events: 2, together, touches: together ? [touch("Articolo", 2), touch("Ordine")] : [touch("Ordine")] },
    { name: "Preleva", events: 3, together: 0, touches: [touch("Articolo")] },
  ],
});
const drawing = (type: string, detail: string) => ({
  object_type: type, detail, objects: 4, bpmn_xml: `<${type}/>`,
  steps: [{ activity: "Ordina", element_id: "T1", objects: 4 }, { activity: "Preleva", element_id: null, objects: 1 }],
});

function renderStep() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><LifecyclesStep log={LOG} objects={OBJECTS} onNext={vi.fn()} /></MemoryRouter></QueryClientProvider>);
}

describe("LifecyclesStep", () => {
  let answer: () => unknown;
  beforeEach(async () => {
    await i18n.changeLanguage("it");
    made = [];
    answer = overview;
    http.mockReset();
    http.mockImplementation((path: string, options?: { body: { object_type: string } }) => {
      if (options) {
        made.push(options.body);
        return Promise.resolve({ process: { id: "new", name: "x" }, event_log: { ...LOG, id: "elog_2" } });
      }
      const query = new URL(path, "http://x").searchParams;
      if (path.includes("/drawing")) return Promise.resolve(drawing(query.get("object_type")!, query.get("detail")!));
      return Promise.resolve(answer());
    });
  });

  it("goes from the overview to a lifecycle, and through a shared activity to the other object", async () => {
    const user = userEvent.setup();
    renderStep();
    const row = await screen.findByRole("row", { name: /^Ordina/ });
    expect(row).toHaveTextContent("Ordine 1");
    expect(row).toHaveTextContent("Articolo fino a 2");
    expect(screen.getByText(/ricavati da una colonna dell'evento: «Fornitore»\.$/)).toBeVisible();
    expect(screen.getByText("1 altra attività riguarda un solo tipo di oggetto.")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Apri il ciclo di vita di Ordine" }));
    expect(screen.getByRole("heading", { name: "Ciclo di vita: Ordine" })).toHaveFocus();
    expect(screen.getByText("1 oggetto «Ordine» con più oggetti «Articolo» nella stessa attività")).toBeVisible();
    const canvas = await screen.findByRole("region", { name: "canvas" });
    expect(canvas).toHaveAttribute("data-shared", "T1");
    expect(screen.getByRole("row", { name: /^Preleva/ })).toHaveTextContent("Esclusa dal modello");

    await user.click(screen.getByRole("button", { name: /^Apri il ciclo di vita di Articolo su Ordina/ }));
    expect(screen.getByRole("heading", { name: "Ciclo di vita: Articolo" })).toHaveFocus();
    await waitFor(() => expect(screen.getByRole("region", { name: "canvas" })).toHaveAttribute("data-selected", "Ordina"));

    await user.click(screen.getByRole("button", { name: "Tutti i cicli di vita" }));
    expect(screen.getByRole("heading", { name: "Oggetti e modelli" })).toHaveFocus();
  });

  it("marks the same activity on the canvas and in the table", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.click(await screen.findByRole("button", { name: "Apri il ciclo di vita di Ordine" }));
    await user.click(await screen.findByRole("button", { name: "nodo Ordina" }));
    const step = within(screen.getByRole("row", { name: /^Ordina/ })).getByRole("button", { name: "Ordina" });
    expect(step).toHaveAttribute("aria-pressed", "true");
    await user.click(step);
    expect(screen.getByRole("region", { name: "canvas" })).toHaveAttribute("data-selected", "");
  });

  it("creates the process of a lifecycle with the chosen detail, and then opens it", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.click(await screen.findByRole("button", { name: "Apri il ciclo di vita di Articolo" }));
    await user.selectOptions(screen.getByLabelText("Livello di dettaglio"), "essential");
    await user.click(await screen.findByRole("button", { name: "Crea il processo" }));
    expect(made).toEqual([{ name: "Vendite – Articolo", object_type: "Articolo", detail: "essential" }]);
    expect(await screen.findByRole("link", { name: "Apri il disegno di Vendite – Articolo" })).toHaveAttribute("href", expect.stringContaining("new?view=canvas"));
  });

  it("says when nothing is shared, and why something is missing", async () => {
    answer = () => overview(0);
    renderStep();
    expect(await screen.findByText("Nessun evento riguarda oggetti di tipo diverso.")).toBeVisible();
  });

  it("offers to try again when the analysis fails", async () => {
    const user = userEvent.setup();
    http.mockRejectedValueOnce(new HttpError(409, "Il log non è mappato."));
    renderStep();
    expect(await screen.findByText("Il log non è mappato.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Riprova" }));
    expect(await screen.findByRole("row", { name: /^Ordina/ })).toBeVisible();
  });
});
