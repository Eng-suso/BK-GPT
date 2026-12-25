import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import "@/lib/i18n";
import { HttpError } from "@/lib/http";

const http = vi.fn();
const toastError = vi.fn();
vi.mock("@/lib/http", async (original) => ({ ...(await original<typeof import("@/lib/http")>()), http: (...args: unknown[]) => http(...args) }));
vi.mock("sonner", () => ({ toast: { error: (...args: unknown[]) => toastError(...args) } }));

const { ObjectModelPanel } = await import("./ObjectModelPanel");

const URL = "/v1/workspace/projects/p-1/object-model";
const side = (object: string, other: string, more = {}) => ({ object, other, quantity: null, disputed: false, stated: [], decision_id: null, ...more });
const thing = (key: string, more = {}) => ({
  key, name: key, other_names: [], statement_ids: [], decision_id: null, items: [], data_type: null, data_type_decision_id: null, name_decision_id: null, joined: [], ...more,
});
const MODEL = {
  objects: [thing("ordine"), thing("fattura", { items: [{ kind: "state", name: "bloccata", detail: "ricevuta", statement_ids: [], decision_id: "d-9" }] }), thing("consegna")],
  links: [
    [side("ordine", "consegna"), side("consegna", "ordine")],
    [side("ordine", "fattura", { quantity: "one", disputed: true, stated: [{ quantity: "one", statement_id: "s1" }, { quantity: "many", statement_id: "s2" }], decision_id: "d-1" }), side("fattura", "ordine")],
  ],
  statements: [
    { id: "s1", text: "Una fattura per ordine.", quote: "Una fattura per ordine, una sola.", quote_verified: true, source: "giulia.md", said_by: "Giulia" },
    { id: "s2", text: "Le fatture per ordine sono spesso due.", quote: "", quote_verified: false, source: "paolo.md", said_by: "" },
  ],
  removed: [], unread: 0,
};
const LOG = {
  event_log_id: "l-1", name: "ordini.csv", process_id: "x", process_name: "Acquisti", unreadable: null,
  types: [{ type: "Ordine", objects: 20 }, { type: "DDT", objects: 3 }], matches: [{ key: "ordine", type: "Ordine", objects: 20, chosen: false }],
  checks: [{ object: "ordine", other: "fattura", finding: "broken", objects: 20, without: 1, several: 1, most: 2, broken: 2, examples: ["ORD-3"] }],
  undeclared: [{ type: "DDT", objects: 3 }],
};

let model: Record<string, unknown>;
let logs: unknown[];
let answers: Record<string, () => unknown>;

const show = () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ObjectModelPanel projectId="p-1" /></QueryClientProvider>);
};
const sent = () => http.mock.calls.filter(([, options]) => options?.method).map(([path, options]) => [path.replace(URL, ""), options.method, options.body]);

beforeEach(() => {
  vi.clearAllMocks();
  model = MODEL;
  logs = [];
  answers = {};
  http.mockImplementation(async (path: string, options?: { method?: string }) => {
    const answer = answers[`${options?.method ?? "GET"} ${path.replace(URL, "")}`];
    if (answer) return answer();
    if (options?.method) return undefined;
    return path.endsWith("/comparison") ? { logs } : model;
  });
});

describe("ObjectModelPanel", () => {
  it("mostra le frasi discordi, ognuna con la sua quantità e la sua fonte", async () => {
    show();
    const region = await screen.findByRole("region", { name: "Relazioni" });
    expect(within(region).getAllByRole("heading", { level: 4 }).map((one) => one.textContent)).toEqual(["Ordine – Fattura", "Ordine – Consegna"]);
    expect(within(region).getByText("Fonti discordanti")).toBeInTheDocument();
    expect(within(region).getByText("Una fattura per ordine.")).toHaveTextContent("Esattamente 1: Una fattura per ordine.");
    expect(within(region).getByText("Le fatture per ordine sono spesso due.")).toHaveTextContent("Anche più di 1:");
    expect(within(region).getByText("giulia.md · Giulia")).toBeInTheDocument();
    expect(screen.queryByLabelText("Tipo di oggetto nei dati")).not.toBeInTheDocument();
  });

  it("conta i contrasti con i dati e propone i tipi che le fonti non dicono", async () => {
    logs = [LOG];
    show();
    expect(await screen.findByText("In contrasto con i dati")).toBeInTheDocument();
    expect(screen.getByText(/Ordine: 20 nei dati · fattura: da 0 a 2 · 1 senza fattura · 1 con più di 1 fattura · Esempi: ORD-3 · ordini\.csv/)).toBeInTheDocument();
    expect(screen.getByText(/1 scostamento dai dati · 1 dichiarazione discordante/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Aggiungi oggetto: DDT" }));
    expect(sent()).toEqual([["/decisions", "POST", { adds: true, fact: { kind: "object", object: "DDT" } }]]);
  });

  it("togliere un dettaglio dice quale scelta si aveva davanti", async () => {
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Rimuovi bloccata" }));
    expect(sent()).toEqual([["/decisions", "POST", { fact: { kind: "state", object: "fattura", name: "bloccata" }, accepted: false, replaces: "d-9" }]]);
  });

  it("se un collega è arrivato prima lo dice e rilegge il modello", async () => {
    const detail = "Un collega ha appena cambiato questo punto.";
    answers["POST /decisions"] = () => { throw new HttpError(409, "409", { error: { message: detail } }); };
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Rimuovi Ordine" }));
    await waitFor(() => expect(toastError).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(http.mock.calls.filter(([path, options]) => path === URL && !options).length).toBeGreaterThan(1));
  });

  it("legge le fonti a gruppi finché ne restano, e si ferma se un gruppo non avanza", async () => {
    model = { ...MODEL, unread: 90 };
    const left = [50, 10, 10];
    answers["POST /read"] = () => ({ read: left.length > 1 ? 40 : 0, unread: left.shift() });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Analizza 90 affermazioni" }));
    await waitFor(() => expect(sent()).toHaveLength(3));
    await waitFor(() => expect(screen.getByRole("button", { name: "Analizza 90 affermazioni" })).toBeEnabled());
  });

  it("una relazione si toglie intera, e finché si salva le tendine aspettano", async () => {
    let done = () => {};
    answers["POST /decisions"] = () => new Promise<void>((resolve) => { done = resolve; });
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Rimuovi Ordine – Fattura" }));
    expect(sent()).toEqual([["/decisions", "POST", { fact: { kind: "link", object: "ordine", name: "fattura" }, accepted: false, replaces: "d-1" }]]);
    const select = screen.getByRole("combobox", { name: "Numero di consegna per ogni ordine" });
    expect(select).toBeDisabled();
    done();
    await waitFor(() => expect(select).toBeEnabled());
  });

  it("con fonti discordi chiede di scegliere, e cambiare nome dice quale nome si aveva davanti", async () => {
    model = { ...MODEL, objects: [thing("ordine", { name_decision_id: "d-7" }), ...MODEL.objects.slice(1)], links: [[{ ...MODEL.links[1][0], quantity: null }, MODEL.links[1][1]]] };
    show();
    expect(await screen.findByRole("combobox", { name: "Numero di fattura per ogni ordine" })).toHaveTextContent("Da scegliere");
    await userEvent.click(screen.getByRole("button", { name: "Modifica Ordine" }));
    await userEvent.type(screen.getByLabelText(/Nome/), " di acquisto");
    await userEvent.click(screen.getByRole("button", { name: "Salva" }));
    await waitFor(() => expect(sent()).toEqual([["/decisions", "POST", { replaces: "d-7", fact: { kind: "same", object: "ordine", name: "ordine di acquisto" } }]]));
  });

  it("un confronto fallito non nasconde il modello", async () => {
    answers["GET /comparison"] = () => { throw new HttpError(500, "500", undefined); };
    show();
    expect(await screen.findByText("Confronto con i dati non riuscito")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Ordine" })).toBeInTheDocument();
  });

  it("una relazione con sé stesso non si aggiunge; una regola si scrive a parole", async () => {
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Aggiungi relazione" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText(/Per ogni/), "Ordine");
    await userEvent.type(within(dialog).getByLabelText(/Oggetto collegato/), "ordine");
    expect(within(dialog).getByRole("button", { name: "Aggiungi" })).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText(/Oggetto collegato/), " aperto");
    await userEvent.click(within(dialog).getByRole("button", { name: "Aggiungi" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(sent()).toEqual([["/decisions", "POST", { adds: true, fact: { kind: "link", object: "Ordine", name: "ordine aperto" } }]]);
  });
});
