import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HttpError } from "@/lib/http";
import { i18n } from "@/lib/i18n";

import { CONFORMANCE } from "./conformanceFixture";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string) => http(path) };
});

const { DocumentsStep } = await import("./DocumentsStep");

const DAY = 86_400;
const STEPS = ["Ordine", "Registra fattura", "Paga fattura", "Annulla fattura"];
const outcome = (name: string, cases: number, firsts: number, seconds: number) => ({ outcome: name, cases, firsts, seconds });

function answer(path: string) {
  const asked = new URLSearchParams(path.split("?")[1]);
  const steps = asked.getAll("step");
  const [first, second] = steps.length ? steps : ["Registra fattura", "Paga fattura"];
  return {
    cases: 100,
    steps: STEPS,
    kinds: [first, second].map((step, index) => ({ step, cancelled_by: index === 0 ? asked.getAll("cancelled_by")[0] || null : null, recorded: 100, cancelled: index === 0 ? 1 : 0, stray_cancellations: 0 })),
    pairs: [{
      first, second, firsts: 100, seconds: 99,
      outcomes: [outcome("only", 90, 90, 90), outcome("more_second", 3, 3, 6), outcome("no_second", 5, 5, 0), outcome("recent", 2, 2, 0)],
      wait: { cases: 90, typical: 40 * DAY, average: 42 * DAY, p90: 80 * DAY },
      early: 0, early_cases: 0, repeated_cases: 0,
      balance: asked.get("amount") ? { cases: 95, balanced: 80, over: Number(asked.get("tolerance_percent")) >= 2 ? 0 : 6, under: 4, ahead: 3, unknown: 2 } : null,
    }],
    references: ["Numero"],
    reference: asked.get("reference"),
    amounts: ["Importo"],
    flat_amounts: ["Valore ordine"],
    copies: 3,
    amount: asked.get("amount"),
  };
}

function renderStep() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><DocumentsStep log={CONFORMANCE.event_log} onNext={vi.fn()} /></QueryClientProvider>);
  return userEvent.setup();
}

const calls = () => http.mock.calls.map(([path]) => path as string);

describe("DocumentsStep", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("it");
    http.mockReset();
    http.mockImplementation(async (path: string) => {
      if (path.includes("/documents/cases")) return { total: 1, cases: [{ case_id: "PO-7", rows: [4, 5] }] };
      if (path.includes("/case?")) {
        return { case_id: "PO-7", events: [4, 5].map((row) => ({ activity: "Paga fattura", start: null, end: "2026-01-03T09:00:00Z", person: null, row, details: {} })) };
      }
      return answer(path);
    });
  });

  it("answers without choosing anything, the costly problems first", async () => {
    renderStep();
    expect(await screen.findByRole("heading", { name: "Da «Registra fattura» a «Paga fattura»" })).toBeInTheDocument();
    expect(screen.getByText("90 di 100")).toBeInTheDocument();
    const found = screen.getAllByRole("button", { expanded: false }).map((button) => within(button).getByRole("strong").textContent);
    expect(found).toEqual(["Più «Paga fattura» che «Registra fattura»", "«Registra fattura» senza «Paga fattura»", "«Registra fattura» ancora in attesa"]);
    expect(screen.getByText("Sono segnali da verificare con il cliente, non errori accertati.")).toBeInTheDocument();
  });

  it("opens the cases behind a number, down to the rows that prove it", async () => {
    const user = renderStep();
    await user.click(await screen.findByRole("button", { name: /Più «Paga fattura» che/ }));
    await user.click(await screen.findByRole("button", { name: "PO-7" }));
    expect(await screen.findAllByText("Evento determinante")).toHaveLength(2);
    expect(calls().find((path) => path.includes("/documents/cases"))).toContain("pair=0&finding=more_second");
  });

  it("uses the document number of the file with one click", async () => {
    const user = renderStep();
    await user.click(await screen.findByRole("button", { name: "Usa «Numero»" }));
    await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Usa «Numero»" })).toBeNull());
    expect(calls().at(-1)).toContain("reference=Numero");
  });

  it("starts the open list again when the choices change", async () => {
    http.mockImplementation(async (path: string) => (path.includes("/documents/cases") ? { total: 45, cases: [{ case_id: "PO-7", rows: [4] }] } : answer(path)));
    const user = renderStep();
    await user.click(await screen.findByRole("button", { name: /Più «Paga fattura» che/ }));
    await user.click(await screen.findByRole("button", { name: "Successivi" }));
    await vi.waitFor(() => expect(calls().at(-1)).toContain("offset=20"));
    await user.click(screen.getByRole("button", { name: "Usa «Numero»" }));
    await vi.waitFor(() => expect(calls().at(-1)).toMatch(/reference=Numero.*offset=0/));
  });

  it("never says it is late when the file does not show how long it takes", async () => {
    http.mockImplementation(async (path: string) => {
      const found = answer(path);
      return { ...found, pairs: [{ ...found.pairs[0], outcomes: [outcome("no_second", 5, 5, 0)], wait: null }] };
    });
    renderStep();
    expect(await screen.findByText(/può ancora arrivare/)).toBeInTheDocument();
    expect(screen.queryByText(/È già passato/)).toBeNull();
  });

  it("asks again only when every document has its step", async () => {
    const user = renderStep();
    await user.click(await screen.findByText("Cambia i documenti"));
    const before = calls().length;
    await user.click(screen.getByRole("button", { name: "Aggiungi un documento" }));
    expect(calls()).toHaveLength(before);
    // Un passo gia' usato non si sceglie due volte.
    const third = screen.getByLabelText("Documento 3");
    expect(within(third).queryByRole("option", { name: "Paga fattura" })).toBeNull();
    await user.selectOptions(third, "Ordine");
    await vi.waitFor(() => expect(calls().at(-1)).toContain("step=Ordine"));
  });

  it("says why when the documents cannot be read, and tries again", async () => {
    http.mockRejectedValue(new HttpError(409, "Prima conferma le colonne."));
    renderStep();
    expect(await screen.findByText("Prima conferma le colonne.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Riprova" })).toBeInTheDocument();
  });

  it("asks which steps are documents when their names do not say it", async () => {
    http.mockResolvedValue({ cases: 3, steps: ["Apri", "Chiudi"], kinds: [], pairs: [], references: [], reference: null, amounts: [], flat_amounts: [], amount: null, copies: 0 });
    renderStep();
    expect(await screen.findByText(/non riconosco documenti/)).toBeInTheDocument();
    expect(screen.getByLabelText("Documento 1")).toBeVisible();
  });

  it("stays open while the choices are not finished: the document number comes after the steps", async () => {
    http.mockImplementation(async (path: string) => (path.includes("step=") ? answer(path) : { cases: 100, steps: STEPS, kinds: [], pairs: [], references: [], reference: null, amounts: [], flat_amounts: [], amount: null, copies: 0 }));
    const user = renderStep();
    await user.selectOptions(await screen.findByLabelText("Documento 1"), "Registra fattura");
    await user.selectOptions(screen.getByLabelText("Documento 2"), "Paga fattura");
    expect(await screen.findByLabelText("Numero del documento")).toBeVisible();
  });

  it("compares the totals within the tolerance the client accepts", async () => {
    const user = renderStep();
    await user.selectOptions(await screen.findByLabelText("Importo o quantità"), "Valore ordine");
    expect(await screen.findByText("«Valore ordine»: stesso valore su tutti i documenti del caso")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Importo o quantità"), "Nessun confronto");
    await waitFor(() => expect(screen.queryByLabelText("Tolleranza (%)")).toBeNull());
    await user.selectOptions(screen.getByLabelText("Importo o quantità"), "Importo");

    expect(await screen.findByText("80 di 95 casi")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Totale «Paga fattura» superiore a «Registra fattura»/ })).toHaveTextContent("6 casi");
    expect(screen.getByText(/2 casi non confrontabili/)).toBeInTheDocument();

    await user.type(screen.getByLabelText("Tolleranza (%)"), "2.5{Enter}");
    await waitFor(() => expect(screen.queryByRole("button", { name: /superiore a/ })).toBeNull());
    expect(calls().at(-1)).toContain("amount=Importo&tolerance_percent=2.5&tolerance_value=0");
    // Le registrazioni ripetute si contano una volta solo se lo decide il consulente.
    await user.click(screen.getByRole("checkbox", { name: "Conteggio unico dei documenti ripetuti" }));
    await waitFor(() => expect(calls().at(-1)).toContain("once=true"));
  });
});
