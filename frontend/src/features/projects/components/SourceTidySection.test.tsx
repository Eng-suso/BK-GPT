import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import "@/lib/i18n";
import type { ProjectSource } from "@/contracts/workspace";
import { HttpError } from "@/lib/http";

const http = vi.fn();
const httpBlob = vi.fn();
const saveBlob = vi.fn();
vi.mock("@/lib/http", async () => ({ ...(await vi.importActual<typeof import("@/lib/http")>("@/lib/http")), http: (...args: unknown[]) => http(...args), httpBlob: (...args: unknown[]) => httpBlob(...args) }));
vi.mock("@/lib/saveBlob", () => ({ saveBlob: (...args: unknown[]) => saveBlob(...args) }));

const { SourceTidySection } = await import("./SourceTidySection");

const NONE = { available: true, status: "none", paused: false, error: null, titles: [], columns: [], rows: 0, removed: 0, to_check: 0, doubts: {}, edited: 0, unplaced: 0, left_out: 0, updated_at: null };
const DONE = {
  ...NONE, status: "done", rows: 1, to_check: 1, doubts: { date_completed: 1, not_a_number: 1 }, unplaced: 1,
  columns: [{ key: "c1", title: "Data", kind: "date" }, { key: "c2", title: "Problema", kind: "text" }, { key: "c3", title: "Ore perse", kind: "number" }],
};
const ROW = {
  id: 9, number: 1, values: { c1: "2026-09-07", c2: "manca il disegno", c3: "due" }, doubts: { c1: "date_completed", c3: "not_a_number" },
  origins: { c1: [{ ref: "settembre!A3", text: "lun 7" }], c2: [{ ref: "settembre!B3", text: "Rossi: manca il disegno" }] }, removed: false, edited: false,
};
const BASE = "/v1/workspace/sources/s1/tidy";
let state: object;

function show(source: Partial<ProjectSource> = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><SourceTidySection source={{ id: "s1", name: "diario.xlsx", ...source } as ProjectSource} /></QueryClientProvider>);
  return userEvent.setup();
}
const sent = () => http.mock.calls.filter(([, options]) => options).map(([path, options]) => [options.method, path.replace(BASE, ""), options.body]);

beforeEach(() => {
  state = NONE;
  saveBlob.mockReset();
  httpBlob.mockReset().mockResolvedValue(new Blob());
  http.mockReset().mockImplementation(async (path: string, options?: unknown) => {
    if (options) return null;
    if (path === BASE) return state;
    if (path.startsWith(`${BASE}/unplaced`)) return { total: 1, cells: [{ ref: "settembre!A1", text: "Diario produzione" }] };
    return path.includes("only=removed") ? { total: 0, rows: [] } : { total: 1, rows: [ROW] };
  });
});

describe("la tabella ordinata nella scheda della fonte", () => {
  it("compare solo per i fogli", () => {
    show({ name: "intervista.docx" });
    expect(screen.queryByText("Tabella ordinata")).not.toBeInTheDocument();
    expect(http).not.toHaveBeenCalled();
  });

  it("un file ancora in lettura si chiede solo quando e' stato letto", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const card = (acquisitionStatus: "pending" | "done") => (
      <QueryClientProvider client={client}><SourceTidySection source={{ id: "s1", name: "diario.xlsx", acquisitionStatus } as ProjectSource} /></QueryClientProvider>
    );
    const { rerender } = render(card("pending"));
    expect(http).not.toHaveBeenCalled();
    rerender(card("done"));
    expect(await screen.findByRole("button", { name: "Riordina in tabella" })).toBeInTheDocument();
  });

  it("chiede il riordino con le colonne volute, dopo averle controllate", async () => {
    const user = show();
    await user.click(await screen.findByRole("button", { name: "Riordina in tabella" }));
    const dialog = screen.getByRole("dialog", { name: "Riordina in tabella" });
    for (const title of ["  Ordine ", "ordine"]) {
      await user.click(within(dialog).getByRole("button", { name: "Aggiungi colonna" }));
      await user.type(within(dialog).getAllByRole("textbox").at(-1)!, title);
    }
    await user.click(within(dialog).getByRole("button", { name: "Riordina" }));
    expect(within(dialog).getByText("Due colonne hanno lo stesso titolo.")).toBeInTheDocument();
    expect(sent()).toEqual([]);
    await user.type(within(dialog).getAllByRole("textbox").at(-1)!, " cliente");
    await user.click(within(dialog).getByRole("button", { name: "Riordina" }));
    await waitFor(() => expect(sent()).toEqual([["POST", "", { titles: ["Ordine", "ordine cliente"] }]]));
  });

  it("dice a che punto e', e perche' non e' riuscito", async () => {
    state = { ...NONE, status: "pending" };
    show();
    expect(await screen.findByText(/Riordino in corso/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("un riordino non riuscito dice il motivo e si puo' richiedere", async () => {
    state = { ...NONE, status: "failed", error: "Il file non contiene celle con un testo." };
    show();
    expect(await screen.findByText("Il file non contiene celle con un testo.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Riordina in tabella" })).toBeInTheDocument();
  });

  it("rifare la tabella avvisa di quante correzioni si perdono", async () => {
    state = { ...DONE, edited: 2, removed: 1 };
    const user = show();
    await user.click(await screen.findByRole("button", { name: "Riordina di nuovo" }));
    expect(screen.getByText(/comprese 3 righe corrette o rimosse/)).toBeInTheDocument();
  });

  it("scarica il file, e se non riesce lo dice", async () => {
    state = DONE;
    const user = show();
    await user.click(await screen.findByRole("button", { name: "Scarica Excel" }));
    expect(httpBlob).toHaveBeenCalledWith(`${BASE}/export?language=it`);
    expect(saveBlob).toHaveBeenCalledWith(expect.any(Blob), "diario-riordinato.xlsx");
    httpBlob.mockRejectedValue(new HttpError(500, "guasto", null));
    await user.click(screen.getByRole("button", { name: "Scarica Excel" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});

describe("la finestra della tabella", () => {
  const openTable = async () => {
    state = DONE;
    const user = show();
    await user.click(await screen.findByRole("button", { name: "Apri tabella" }));
    await screen.findByText("07/09/2026", {}, { timeout: 5_000 });
    return user;
  };

  it("corregge una riga: il numero si controlla, cio' che non si e' toccato e non si legge resta da verificare", async () => {
    const user = await openTable();
    expect(screen.getByText("Mese o anno dedotti")).toBeInTheDocument();
    await user.click(screen.getByText("manca il disegno"));
    const dialog = await screen.findByRole("dialog", { name: "Riga 1" });
    expect(within(dialog).getByText("settembre!B3")).toBeInTheDocument();
    const save = within(dialog).getByRole("button", { name: "Salva modifiche" });
    const hours = within(dialog).getByLabelText("Ore perse");
    await user.type(hours, " ore");
    await user.click(save);
    expect(within(dialog).getByText("Ore perse: indicare un numero.")).toBeInTheDocument();
    expect(hours).toHaveAttribute("aria-invalid", "true");
    expect(sent()).toEqual([]);
    await user.clear(hours);
    await user.type(hours, "due");
    await user.click(save);
    await waitFor(() => expect(sent()).toEqual([["PUT", "/rows/9", { values: { c1: "2026-09-07", c2: "manca il disegno" } }]]));
  });

  it("aggiunge una riga solo se ha un valore, e i numeri partono nella forma del backend", async () => {
    const user = await openTable();
    await user.click(screen.getByRole("button", { name: "Aggiungi riga" }));
    const dialog = await screen.findByRole("dialog", { name: "Aggiungi riga" });
    await user.click(within(dialog).getByRole("button", { name: "Salva modifiche" }));
    expect(within(dialog).getByText("Compilare almeno una colonna.")).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Ore perse"), "1.200,5");
    await user.click(within(dialog).getByRole("button", { name: "Salva modifiche" }));
    await waitFor(() => expect(sent()).toEqual([["POST", "/rows", { values: { c1: "", c2: "", c3: "1200.5" } }]]));
  });

  it("un rifiuto del backend lascia aperta la finestra con quello che si era scritto", async () => {
    const user = await openTable();
    await user.click(screen.getByText("manca il disegno"));
    const dialog = await screen.findByRole("dialog", { name: "Riga 1" });
    http.mockImplementationOnce(() => Promise.reject(new HttpError(404, "x", { error: { message: "Riga non trovata: la tabella è stata rifatta." } })));
    await user.type(within(dialog).getByLabelText("Problema"), " urgente");
    await user.click(within(dialog).getByRole("button", { name: "Salva modifiche" }));
    expect(await within(dialog).findByText(/la tabella è stata rifatta/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Problema")).toHaveValue("manca il disegno urgente");
  });

  it("quando l'ultima pagina si svuota torna a quella che c'e' ancora", async () => {
    let left = 26;
    http.mockImplementation(async (path: string, options?: unknown) => {
      if (options) return void (left = 25);
      if (path === BASE) return { ...DONE, rows: left };
      const from = Number(new URLSearchParams(path.split("?")[1]).get("offset"));
      return { total: left, rows: from < left ? [{ ...ROW, id: from + 1, values: { ...ROW.values, c2: `da riga ${from}` } }] : [] };
    });
    const user = show();
    await user.click(await screen.findByRole("button", { name: "Apri tabella" }));
    await user.click(await screen.findByRole("button", { name: "2" }));
    await user.click(await screen.findByText("da riga 25"));
    const dialog = await screen.findByRole("dialog", { name: "Riga 1" });
    await user.click(within(dialog).getByRole("button", { name: "Rimuovi riga" }));
    expect(await screen.findByText("da riga 0")).toBeInTheDocument();
    expect(screen.queryByText("Nessuna riga in tabella.")).not.toBeInTheDocument();
  });

  it("rinomina le colonne senza titoli vuoti o doppi", async () => {
    const user = await openTable();
    await user.click(screen.getByRole("button", { name: "Colonne" }));
    const dialog = await screen.findByRole("dialog", { name: "Colonne" });
    const second = within(dialog).getByLabelText(/Colonna 2/);
    await user.clear(second);
    await user.click(within(dialog).getByRole("button", { name: "Salva modifiche" }));
    expect(within(dialog).getByText("Tutte le colonne devono avere un titolo.")).toBeInTheDocument();
    await user.type(second, "Fatto");
    await user.click(within(dialog).getByRole("button", { name: "Salva modifiche" }));
    await waitFor(() => expect(sent()[0]).toEqual(["PUT", "/columns", { columns: [{ key: "c1", title: "Data" }, { key: "c2", title: "Fatto" }, { key: "c3", title: "Ore perse" }] }]));
  });
});
