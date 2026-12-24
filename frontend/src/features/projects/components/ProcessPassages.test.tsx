import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ProjectProcess } from "@/contracts/workspace";
import { i18n } from "@/lib/i18n";
import type { Passage, ProcessLink, ProcessLog, SetAside } from "../processLinks";
import type { SavedHandoff } from "../savedHandoffs";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (...call: unknown[]) => http(...call) };
});
const { PassageList } = await import("./ProcessPassages");

const HOUR = 3600;
const process = (id: string, name: string) => ({ id, name, projectId: "p1", bpmnModelId: id, owner: "", readiness: 0, stage: "AS-IS", status: "Bozza" }) as ProjectProcess;
const buy = process("buy", "Acquisti");
const store = process("store", "Magazzino");
const bills = process("bills", "Fatture");
const ready = (id: string, columns: string[]): ProcessLog => ({ process_id: id, state: "ready", name: id, columns, timezone: "UTC" });
const logs = new Map([["buy", ready("buy", ["ID ordine", "Fornitore"])], ["store", ready("store", ["Consegna", "Rif. ordine"])]]);
const side = (over = {}) => ({ cases: 1200, linked: 1180, missing: 0, outside: 0, uncoded: 0, ...over });
const link: ProcessLink = {
  from_process_id: "buy", to_process_id: "store", from_column: "ID ordine", to_column: "Rif. ordine", chosen: false, order: "clear", codes: 1180,
  sent: side({ missing: 15, outside: 5 }), received: side({ missing: 20 }), after: 1100, during: 73, before: 7,
  wait: { cases: 1100, typical: 50 * HOUR, average: 60 * HOUR, p90: 9 * 24 * HOUR }, through: null,
};
const confirmed: Passage = { from: buy, to: store, events: ["Ordine emesso"], state: "confirmed", reason: null, link, missing: [], saved: null };

const saved = (state: SavedHandoff["state"]): SavedHandoff => ({ from_process_id: "buy", to_process_id: "store", state, origin: "name", goes_back: false, missing_events: [] });

function show(passage: Passage, known = logs, setAside: SetAside = [], rejected: SetAside = []) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><PassageList clientId="acme" passages={[passage]} indirect={0} setAside={setAside} rejected={rejected} logs={known} processes={[buy, store, bills]} drawn={[passage]} /></MemoryRouter></QueryClientProvider>);
  return userEvent.setup();
}

beforeEach(async () => { http.mockReset(); await i18n.changeLanguage("it"); });

describe("PassageList", () => {
  it("says how many cases pass and how long they wait", () => {
    show(confirmed);
    expect(screen.getByText("Confermato dai dati")).toBeVisible();
    expect(screen.getByText(/1180 casi di Magazzino su 1200 arrivano da Acquisti\. Di solito si aspettano 2g 2h .* più di 9g\./)).toBeVisible();
  });

  it("opens the cases that never arrived, with the code and the hour of the file", async () => {
    http.mockResolvedValue({ total: 15, cases: [{ code: "po4501", from_case: "ORD-1", from_end: "2026-03-02T09:30:00Z", to_case: null, to_start: null }] });
    const user = show(confirmed);
    await user.click(screen.getByRole("button", { name: /Vedi i casi e il codice/ }));
    expect(screen.getByText(/Codice riconosciuto dai valori: «ID ordine» in Acquisti, «Rif\. ordine» in Magazzino/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: /15 ?Finiti in Acquisti, mai arrivati a Magazzino/ }));
    const row = (await screen.findByRole("rowheader", { name: "PO4501" })).closest("tr")!;
    expect(within(row).getByText(/2 mar 2026.*09:30/)).toBeVisible();
    expect(screen.queryByRole("columnheader", { name: /Magazzino/ })).toBeNull();
    expect(http.mock.calls[0][0]).toBe("/v1/workspace/clients/acme/process-links/buy/store/cases?finding=not_arrived&offset=0&limit=10");
    await user.click(screen.getByRole("button", { name: "Successivi" }));
    await waitFor(() => expect(http.mock.calls.at(-1)![0]).toContain("offset=10"));
  });

  it("does not repeat the code when it is already the name of the case", async () => {
    http.mockResolvedValue({ total: 1, cases: [{ code: "po4501", from_case: "PO4501", from_end: "2026-03-02T09:30:00Z", to_case: "PO4501", to_start: "2026-03-01T09:30:00Z" }] });
    const user = show(confirmed);
    await user.click(screen.getByRole("button", { name: /Vedi i casi e il codice/ }));
    await user.click(screen.getByRole("button", { name: /Magazzino parte prima di Acquisti/ }));
    expect(await screen.findByRole("columnheader", { name: "Caso in Magazzino" })).toBeVisible();
    expect(screen.queryByRole("columnheader", { name: "Codice" })).toBeNull();
  });

  it("saves the shared code in the order of the arrow, even when the data goes the other way", async () => {
    http.mockResolvedValue(undefined);
    const reversed: Passage = { ...confirmed, from: store, to: buy, state: "contradicted", reason: "reversed" };
    const user = show(reversed);
    expect(screen.getByText(/I dati vanno nel verso opposto: di solito Acquisti comincia prima di Magazzino/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Vedi i casi e il codice/ }));
    expect(screen.getByRole("button", { name: /Finiti in Acquisti, mai arrivati a Magazzino/ })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Cambia codice" }));
    expect(screen.getByLabelText("Colonna in Magazzino")).toHaveValue("Rif. ordine");
    await user.selectOptions(screen.getByLabelText("Colonna in Magazzino"), "Consegna");
    await user.click(screen.getByRole("button", { name: "Usa queste colonne" }));
    expect(http).toHaveBeenCalledWith("/v1/workspace/clients/acme/process-links/store/buy", { method: "PUT", body: { column: "Consegna", other_column: "ID ordine" } });
  });

  it("asks for the code when none is recognised, and lets the consultant say there is no link", async () => {
    http.mockRejectedValueOnce(new Error("rete")).mockResolvedValue(undefined);
    const user = show({ ...confirmed, state: "unverified", reason: "no_code", link: null });
    await user.click(screen.getByRole("button", { name: /Indica il codice comune/ }));
    expect(screen.getByRole("button", { name: "Usa queste colonne" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Non sono collegati" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("La scelta non è stata salvata");
    await user.click(screen.getByRole("button", { name: "Non sono collegati" }));
    expect(http).toHaveBeenLastCalledWith("/v1/workspace/clients/acme/process-links/buy/store", { method: "PUT", body: {} });
  });

  it("can go back to the automatic code after a correction", async () => {
    http.mockResolvedValue(undefined);
    const user = show({ ...confirmed, state: "contradicted", reason: "separate", link: null });
    await user.click(screen.getByRole("button", { name: /Indica il codice comune/ }));
    await user.click(screen.getByRole("button", { name: "Torna al riconoscimento automatico" }));
    expect(http).toHaveBeenCalledWith("/v1/workspace/clients/acme/process-links/buy/store", { method: "DELETE" });
  });

  it("asks to finish the data when the file is there but not read yet", () => {
    show({ ...confirmed, state: "unverified", reason: "no_data", link: null, missing: [store] }, new Map([...logs, ["store", { ...logs.get("store")!, state: "not_mapped" as const }]]));
    expect(screen.getByRole("link", { name: "Completa i dati di Magazzino" })).toBeVisible();
  });

  it("puts back a found arrow that was removed", async () => {
    http.mockResolvedValue(undefined);
    const user = show(confirmed, logs, [[buy, process("pay", "Pagamenti")]]);
    expect(screen.getByText(/Hai indicato che Acquisti e Pagamenti non sono collegati/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Torna al riconoscimento automatico: Acquisti, Pagamenti/ }));
    expect(http).toHaveBeenCalledWith("/v1/workspace/clients/acme/process-links/buy/pay", { method: "DELETE" });
  });

  it("links to the upload of the process that has no data", () => {
    show({ ...confirmed, state: "unverified", reason: "no_data", link: null, missing: [store] }, new Map([...logs, ["store", { ...logs.get("store")!, state: "no_log" as const }]]));
    expect(screen.getByRole("link", { name: "Carica i dati di Magazzino" })).toHaveAttribute("href", "/projects/p1/processes/store/simulation/workspace?panel=eventLog");
  });

  it("lets the consultant confirm a link that has no data, and take it back", async () => {
    http.mockRejectedValueOnce(new Error("rete")).mockResolvedValue(undefined);
    const bare: Passage = { ...confirmed, state: "unverified", reason: "no_data", link: null, missing: [store] };
    const user = show(bare);
    await user.click(screen.getByRole("button", { name: "Conferma: Acquisti → Magazzino" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("La scelta non è stata salvata");
    await user.click(screen.getByRole("button", { name: "Conferma: Acquisti → Magazzino" }));
    expect(http).toHaveBeenLastCalledWith("/v1/workspace/clients/acme/process-handoffs/buy/store", { method: "PUT", body: { state: "confirmed" } });
  });

  it("shows a confirmation as the consultant's word and undoes it", async () => {
    http.mockResolvedValue(undefined);
    const user = show({ ...confirmed, state: "agreed", reason: "no_code", link: null, saved: saved("confirmed") });
    expect(screen.getByText("Confermato dal consulente")).toBeVisible();
    expect(screen.getByText(/Confermati dal consulente: 1\./)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Annulla conferma: Acquisti → Magazzino" }));
    expect(http).toHaveBeenCalledWith("/v1/workspace/clients/acme/process-handoffs/buy/store", { method: "DELETE" });
  });

  it("rejects a link, moves the focus to the list, and restores one", async () => {
    http.mockResolvedValue(undefined);
    const user = show(confirmed, logs, [], [[store, process("pay", "Pagamenti")]]);
    await user.click(screen.getByRole("button", { name: "Rifiuta: Acquisti → Magazzino" }));
    expect(http).toHaveBeenLastCalledWith("/v1/workspace/clients/acme/process-handoffs/buy/store", { method: "PUT", body: { state: "rejected" } });
    await waitFor(() => expect(screen.getByRole("heading", { name: "Collegamenti fra processi" })).toHaveFocus());
    expect(screen.getByText(/Collegamento rifiutato: Magazzino → Pagamenti/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Ripristina: Magazzino → Pagamenti" }));
    expect(http).toHaveBeenLastCalledWith("/v1/workspace/clients/acme/process-handoffs/store/pay", { method: "DELETE" });
  });

  it("says why a confirmed link needs confirming again, and where a split one comes from", () => {
    show({ ...confirmed, events: [], state: "unverified", reason: "no_code", link: null, saved: { ...saved("suggested"), missing_events: ["Ordine emesso"] } });
    expect(screen.getByText("Evento «Ordine emesso» non più presente nei disegni: collegamento da confermare di nuovo.")).toBeVisible();
    show({ ...confirmed, events: [], state: "unverified", reason: "no_code", link: null, saved: { ...saved("suggested"), origin: "split" } });
    expect(screen.getByText("Ricavato dalla suddivisione del processo.")).toBeVisible();
  });

  it("reads in English too", async () => {
    await i18n.changeLanguage("en");
    show(confirmed);
    expect(screen.getByText(/1,180 of 1,200 cases in Magazzino come from Acquisti/)).toBeVisible();
  });

  it("adds a link nobody suggested, without offering one that is already there", async () => {
    http.mockResolvedValue(undefined);
    const user = show(confirmed);
    await user.click(screen.getByRole("button", { name: "Aggiungi collegamento" }));
    const target = screen.getByRole("combobox", { name: "Processo di arrivo" });
    expect(target).toBeDisabled();
    await user.selectOptions(screen.getByRole("combobox", { name: "Processo di partenza" }), "Acquisti");
    expect(within(target).getAllByRole("option").map(option => option.textContent)).toEqual(["Seleziona un processo", "Fatture"]);
    await user.selectOptions(target, "Fatture");
    await user.click(screen.getByRole("button", { name: "Aggiungi" }));
    await waitFor(() => expect(http).toHaveBeenCalledWith("/v1/workspace/clients/acme/process-handoffs/buy/bills", { method: "PUT", body: { state: "confirmed" } }));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Collegamenti fra processi" })).toHaveFocus());
  });

  it("removes a link that only the consultant put there", async () => {
    http.mockResolvedValue(undefined);
    const user = show({ ...confirmed, events: [], link: null, state: "agreed", reason: "no_data", saved: { ...saved("confirmed"), origin: "consultant" } });
    expect(screen.getByText("Indicato dal consulente.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Rifiuta|conferma/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Rimuovi: Acquisti → Magazzino" }));
    await waitFor(() => expect(http).toHaveBeenCalledWith("/v1/workspace/clients/acme/process-handoffs/buy/store", { method: "DELETE" }));
  });
});
