import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HttpError } from "@/lib/http";
import { i18n } from "@/lib/i18n";

import type { EventLog } from "./eventLogTypes";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string, options?: unknown) => http(path, options) };
});

const { AnomaliesStep } = await import("./AnomaliesStep");

const LOG: EventLog = {
  id: "elog_1", process_id: "proc1", name: "ordini.csv", format: "csv", delimiter: ",", content_hash: "aa", byte_size: 10, stored_size: 10, row_count: 9,
  columns: [], status: "mapped", mapping: null, template: null, created_at: "2026-12-26T08:00:00Z", mapped_at: "2026-12-26T08:01:00Z",
};
const DAY = 86_400;
const reason = { kind: "missing", name: "Controlla", other: "Apri", seen: 3, among: 1200, value: null, usual: null, row: 7 };
const waited = { kind: "wait", name: "Spedisci", other: "", seen: 1, among: 1190, value: 20 * DAY, usual: 2 * DAY, row: 9 };
const factor = (kind: string, name: string, value = "") => ({ kind, name, value, above: null });
const abroad = factor("value", "origine", "estero");
const association = { factor: abroad, having: 100, having_outcome: 80, others: 300, others_outcome: 30, difference: 0.7, margin: [0.6, 0.78], role: "possible", other: null, adjusted: 0.66, same: [], examples: ["O1", "O2"] };

let anomalies: Record<string, unknown>;
let associations: Record<string, unknown>;
let refused: HttpError | null;
const asked = (name: string) => http.mock.calls.map(([path]) => new URL(path as string, "http://x")).filter((url) => url.pathname.endsWith(name)).map((url) => Object.fromEntries(url.searchParams));

function show(onNext = () => undefined) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AnomaliesStep log={LOG} onNext={onNext} /></QueryClientProvider>);
}

beforeEach(async () => {
  await i18n.changeLanguage("it");
  refused = null;
  anomalies = {
    object_type: "Ordine", choices: ["Ordine", "Articolo"], objects: 1200, concluded: 1190, closed_by: ["Chiudi"], steps: ["Apri", "Reclamo"], flagged: 41,
    kinds: [{ kind: "missing", objects: 40 }, { kind: "wait", objects: 2 }], total: 41, found: [{ object: "O9", reasons: [reason, waited] }],
  };
  associations = {
    object_type: "Ordine", choices: ["Ordine", "Articolo"], outcome: { kind: "duration", seconds: 12 * DAY, activity: null }, objects: 400, with_outcome: 110, unknown: 3, looked_at: 25,
    found: [association, { ...association, factor: factor("value", "magazzino", "nord"), role: "explained", other: abroad, adjusted: 0.01, difference: 0.3 }, { ...association, factor: factor("activity", "Reclamo"), role: "after", adjusted: null }],
  };
  http.mockReset();
  http.mockImplementation((path: string) => {
    const url = new URL(path, "http://x");
    if (url.pathname.endsWith("/anomalies")) return refused ? Promise.reject(refused) : Promise.resolve(anomalies);
    if (url.pathname.endsWith("/associations")) return Promise.resolve(associations);
    if (url.pathname.endsWith("/case")) return Promise.resolve({ case_id: url.searchParams.get("case_id"), events: [{ activity: "Apri", start: null, end: "2026-01-05T08:00:00Z", person: null, row: 7, details: {} }] });
    return Promise.resolve({ revision: 3, cases: 5, concluded: 4, closed_by: [], other_endings: [], steps: [], rules: [{ id: "r1", text: "", rule: { kind: "completed_within", step: null, other: null, within_days: 5, times: null, when: null }, counts: {}, reasons: {}, problem: null }] });
  });
});

describe("AnomaliesStep", () => {
  it("dice quanto è raro ogni segnale, e apre l'evento che lo mostra", async () => {
    show();
    const row = await screen.findByRole("button", { name: /O9/ });
    expect(row).toHaveTextContent("Manca «Controlla» dopo «Apri»: 3 su 1200 oggetti");
    expect(row).toHaveTextContent(/Attesa prima di «Spedisci»: 20g, di solito 2g. Così lunga in 1 su 1190 oggetti/);
    expect(screen.getByText(/10 oggetti ancora aperti/)).toBeInTheDocument();
    await userEvent.click(row);
    await waitFor(() => expect(document.querySelector("[data-proof]")).toHaveTextContent("Apri"));
    expect(asked("/case")[0]).toMatchObject({ case_id: "O9", object_type: "Ordine" });
  });

  it("filtra per segnale, cambia pagina e riparte dalla prima", async () => {
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Successivi" }));
    await waitFor(() => expect(asked("/anomalies").at(-1)).toMatchObject({ offset: "20", limit: "20" }));
    await userEvent.selectOptions(screen.getByLabelText("Segnale"), "wait");
    await waitFor(() => expect(asked("/anomalies").at(-1)).toMatchObject({ kind: "wait", offset: "0" }));
    await userEvent.selectOptions(screen.getByLabelText("Oggetto"), "Articolo");
    await waitFor(() => expect(asked("/anomalies").at(-1)).toEqual({ object_type: "Articolo", offset: "0", limit: "20" }));
    expect(asked("/associations").at(-1)).toMatchObject({ object_type: "Articolo" });
  });

  it("separa le possibili cause da ciò che ha un'altra spiegazione, senza parlare di cause accertate", async () => {
    show();
    const possible = await screen.findByRole("group", { name: "Possibili cause" });
    expect(within(possible).getByRole("row", { name: /^origine: estero/ })).toHaveTextContent("80%80 su 10010%30 su 300+70 punti");
    const others = screen.getByRole("group", { name: "Altre caratteristiche associate" });
    expect(within(others).getByRole("row", { name: /^magazzino: nord/ })).toHaveTextContent("Spiegata da: origine: estero");
    expect(within(others).getByRole("row", { name: /^Attività «Reclamo»/ })).toHaveTextContent("Successiva all'esito");
    expect(screen.getByText(/Associazione non significa causa/)).toBeInTheDocument();
    await userEvent.click(within(possible).getByRole("button", { name: "Esempi: origine: estero" }));
    await waitFor(() => expect(asked("/case").at(-1)).toMatchObject({ case_id: "O1" }));
  });

  it("mostra le prime dieci righe, le altre a richiesta", async () => {
    associations = { ...associations, found: Array.from({ length: 13 }, (_, n) => ({ ...association, factor: factor("performer", `P${n}`) })) };
    show();
    const possible = await screen.findByRole("group", { name: "Possibili cause" });
    expect(within(possible).getAllByRole("row")).toHaveLength(11);
    await userEvent.click(screen.getByRole("button", { name: "Mostra tutte (13)" }));
    expect(within(possible).getAllByRole("row")).toHaveLength(14);
  });

  it("propone il limite del log e chiede l'esito scelto", async () => {
    show();
    const days = await screen.findByLabelText("Limite in giorni");
    await waitFor(() => expect(days).toHaveValue(12));
    await userEvent.clear(days);
    expect(screen.getByRole("button", { name: "Analizza" })).toBeDisabled();
    await userEvent.type(days, "3");
    await userEvent.click(screen.getByRole("button", { name: "Analizza" }));
    await waitFor(() => expect(asked("/associations").at(-1)).toEqual({ outcome: "duration", days: "3" }));
    await userEvent.selectOptions(screen.getByLabelText("Esito"), "activity");
    expect(screen.getByRole("button", { name: "Analizza" })).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Attività"), "Reclamo");
    await userEvent.click(screen.getByRole("button", { name: "Analizza" }));
    await waitFor(() => expect(asked("/associations").at(-1)).toEqual({ outcome: "activity", activity: "Reclamo" }));
    await userEvent.selectOptions(screen.getByLabelText("Esito"), "rule");
    await userEvent.selectOptions(screen.getByLabelText("Regola"), "r1");
    await userEvent.click(screen.getByRole("button", { name: "Analizza" }));
    await waitFor(() => expect(asked("/associations").at(-1)).toEqual({ outcome: "rule", rule_id: "r1" }));
  });

  it("dice quando non c'è niente da segnalare, e quando non riesce", async () => {
    anomalies = { ...anomalies, flagged: 0, total: 0, kinds: [], found: [], concluded: 1200 };
    associations = { ...associations, found: [] };
    show();
    expect(await screen.findByText("Nessun oggetto anomalo")).toBeInTheDocument();
    expect(await screen.findByText("Nessuna associazione sostenuta dai dati")).toBeInTheDocument();
    expect(screen.getByText("25 caratteristiche esaminate.")).toBeInTheDocument();
  });

  it("un errore si vede e si riprova", async () => {
    refused = new HttpError(409, "Il log non è mappato.", "Il log non è mappato.");
    show();
    expect(await screen.findByText("Rilevazione delle anomalie non riuscita")).toBeInTheDocument();
    refused = null;
    await userEvent.click(screen.getByRole("button", { name: "Riprova" }));
    expect(await screen.findByRole("button", { name: /O9/ })).toBeInTheDocument();
  });
});
