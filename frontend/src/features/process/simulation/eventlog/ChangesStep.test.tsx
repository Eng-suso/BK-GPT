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

const { ChangesStep } = await import("./ChangesStep");
const { PerformersStep } = await import("./PerformersStep");

const LOG: EventLog = {
  id: "elog_1", process_id: "proc1", name: "ordini.csv", format: "csv", delimiter: ",", content_hash: "aa", byte_size: 10, stored_size: 10, row_count: 9,
  columns: [], status: "mapped", mapping: null, template: null, created_at: "2026-12-23T08:00:00Z", mapped_at: "2026-12-23T08:01:00Z",
};
const HOUR = 3600;
const sign = (kind: string, name = "", then = "") => ({ kind, name, then });
const added = { sign: sign("activity", "Collauda"), before: 0, after: 0.75, margin: [0.68, 0.81], supported: true, examples: ["O101", "O102"] };
const slower = { sign: sign("wait", "Spedisci"), before: 2 * HOUR, after: 5 * HOUR, margin: [2 * HOUR, 4 * HOUR], supported: true, examples: [] };
const longer = { sign: sign("duration"), before: 10 * HOUR, after: null, margin: null, supported: true, examples: [] };
const chance = { sign: sign("linked", "Articolo"), before: 2, after: 1.8, margin: [-0.5, 0.1], supported: false, examples: [] };
const before = { since: "2026-01-05", until: "2026-01-29", objects: 100 };
const after = { since: "2026-01-30", until: "2026-02-20", objects: 90 };
const found = (changes: unknown[], watched: number | null = 24 * HOUR) => ({ object_type: "Ordine", choices: ["Ordine", "Articolo"], objects: 190, cut_at_start: 0, recent: 4, watched, changes });
const spread = (hours: number) => ({ cases: 4, typical: hours * HOUR, average: hours * HOUR, p90: 2 * hours * HOUR });

let changes: unknown;
let refused: HttpError | null;
let kinds: Record<string, string>;
const performers = () => ({
  column: "persona", resource: true, saved: kinds, columns: ["persona", "tipo"], events: 10, other_values: 0,
  values: [{ name: "Anna", events: 7, kind: kinds.Anna ?? null, proposed: null }, { name: "renovate[bot]", events: 3, kind: kinds["renovate[bot]"] ?? null, proposed: "bot" }],
  kinds: Object.keys(kinds).length > 0
    ? [{ who: "person", events: 7, performers: 1, activities: [{ activity: "Apri", events: 5 }], waiting: spread(3), processing: null }, { who: "bot", events: 3, performers: 1, activities: [], waiting: null, processing: null }]
    : [{ who: "unknown", events: 10, performers: 2, activities: [], waiting: spread(3), processing: null }],
  handovers: [{ before: "person", after: "bot", times: 3, waiting: spread(1) }], step: "month",
  periods: [{ since: "2026-01-01", events: { person: 7, bot: 3 } }, { since: "2026-02-01", events: {} }], outside: 2,
});
const asked = (name: string) => http.mock.calls.map(([path]) => new URL(path as string, "http://x")).filter((url) => url.pathname.endsWith(name)).map((url) => Object.fromEntries(url.searchParams));

function show(step: React.ReactElement) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{step}</QueryClientProvider>);
}

beforeEach(async () => {
  await i18n.changeLanguage("it");
  changes = found([{ at: "2026-01-30T00:00:00+01:00", before, after, differences: [added, slower, longer], more: 2 }]);
  refused = null;
  kinds = { Gino: "person" };
  http.mockReset();
  http.mockImplementation((path: string, options?: { body: { performers: { kinds: Record<string, string> } } }) => {
    if (options) {
      if (refused) return Promise.reject(refused);
      kinds = options.body.performers.kinds;
      return Promise.resolve({ revision: 4, closed_by: [], rules: [] });
    }
    const url = new URL(path, "http://x");
    if (url.pathname.endsWith("/changes")) return Promise.resolve(changes);
    if (url.pathname.endsWith("/periods")) return refused ? Promise.reject(refused) : Promise.resolve({ object_type: "Ordine", first: before, second: after, first_rate: 4, second_rate: 4.25, recent: 4, watched: 24 * HOUR, differences: [added, chance], more: 0 });
    if (url.pathname.endsWith("/performers")) return Promise.resolve(performers());
    if (url.pathname.endsWith("/case")) return Promise.resolve({ case_id: url.searchParams.get("case_id"), events: [] });
    return Promise.resolve({ revision: 3, cases: 5, concluded: 4, closed_by: [], other_endings: [], steps: [], rules: [] });
  });
});

describe("ChangesStep", () => {
  it("dates a change, says what changed and opens the objects that show it", async () => {
    show(<ChangesStep log={LOG} onNext={vi.fn()} />);
    const table = await screen.findByRole("group", { name: "Differenze del 30 gen 2026" });
    expect(within(table).getByRole("row", { name: /^Attività «Collauda»/ })).toHaveTextContent(/0%75%\+75 puntitra \+68 e \+81/);
    expect(within(table).getByRole("row", { name: /^Attesa prima di «Spedisci»/ })).toHaveTextContent(/2h5h\+3htra \+2h e \+4h/);
    expect(within(table).getByRole("row", { name: /^Durata totale/ })).toHaveTextContent(/10holtre 1g–$/);
    expect(screen.getByText("2 altre differenze sostenute dai dati.")).toBeVisible();
    expect(screen.getByText(/ognuno osservato per 1g dall'inizio.*4 oggetti recenti esclusi/)).toBeVisible();
    await userEvent.click(within(table).getByRole("button", { name: "Esempi: Attività «Collauda»" }));
    expect(await screen.findByRole("button", { name: "O101", expanded: true })).toBeVisible();
    expect(asked("/case")).toEqual([{ case_id: "O101", object_type: "Ordine" }]);
  });

  it("compares the two periods of a change and keeps apart what may be chance", async () => {
    show(<ChangesStep log={LOG} onNext={vi.fn()} />);
    await userEvent.click(await screen.findByRole("button", { name: "Confronto tra i due periodi" }));
    expect(await screen.findByRole("group", { name: "Differenze sostenute dai dati" })).toHaveTextContent("Collauda");
    expect(asked("/periods")).toEqual([{ object_type: "Ordine", first_since: "2026-01-05", first_until: "2026-01-29", second_since: "2026-01-30", second_until: "2026-02-20" }]);
    await userEvent.click(screen.getByText("Differenze compatibili con il caso"));
    expect(screen.getByRole("group", { name: "Differenze compatibili con il caso" })).toHaveTextContent(/Articolomedia21,8−0,2tra −0,5 e \+0,1/);
  });

  it("asks for two periods in order, and says why a comparison is not possible", async () => {
    refused = new HttpError(422, "Servono almeno 30 ordini per periodo.");
    show(<ChangesStep log={LOG} onNext={vi.fn()} />);
    const first = await screen.findByRole("group", { name: "Primo periodo" });
    const second = screen.getByRole("group", { name: "Secondo periodo" });
    const ask = screen.getByRole("button", { name: "Confronta" });
    expect(ask).toBeDisabled();
    await userEvent.type(within(first).getByLabelText("Dal"), "2026-01-20");
    await userEvent.type(within(first).getByLabelText("Al"), "2026-01-10");
    expect(screen.getByRole("alert")).toHaveTextContent("La data finale precede quella iniziale.");
    await userEvent.clear(within(first).getByLabelText("Dal"));
    await userEvent.type(within(second).getByLabelText("Dal"), "2026-01-11");
    await userEvent.click(ask);
    expect(await screen.findByText("Confronto non riuscito")).toBeVisible();
    expect(asked("/periods")[0]).toEqual({ object_type: "Ordine", first_until: "2026-01-10", second_since: "2026-01-11" });
  });

  it("tells no change from too few objects", async () => {
    changes = found([]);
    show(<ChangesStep log={LOG} onNext={vi.fn()} />);
    expect(await screen.findByText("Nessun cambiamento rilevato")).toBeVisible();
    changes = found([], null);
    show(<ChangesStep log={LOG} onNext={vi.fn()} />);
    expect(await screen.findByText("Dati insufficienti per rilevare cambiamenti")).toBeVisible();
  });
});

describe("PerformersStep", () => {
  it("proposes a type from the name but applies it only when saved, without losing those of other logs", async () => {
    show(<PerformersStep log={LOG} onNext={vi.fn()} />);
    const bot = await screen.findByRole("combobox", { name: "Tipo di esecutore: renovate[bot]" });
    await waitFor(() => expect(bot).toBeEnabled());
    expect(bot).toHaveValue("");
    expect(screen.getByRole("button", { name: "Salva i tipi di esecutore" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Applica le proposte" }));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Tipo di esecutore: Anna" }), "Persona");
    await userEvent.click(screen.getByRole("button", { name: "Salva i tipi di esecutore" }));
    const work = await screen.findByRole("group", { name: "Lavoro per tipo di esecutore" });
    await waitFor(() => expect(within(work).getByRole("row", { name: /^Persona/ })).toHaveTextContent(/PersonaAttività principali: Apri \(5\)13h.*Non misurabile/));
    const [, options] = http.mock.calls.find(([, one]) => one) as [string, { body: Record<string, unknown> }];
    expect(options.body).toMatchObject({ revision: 3, closed_by: null, hours: null, performers: { column: null, kinds: { Gino: "person", Anna: "person", "renovate[bot]": "bot" } } });
    expect(screen.getByRole("group", { name: "Passaggi di consegna" })).toHaveTextContent("Persona → Bot3");
    expect(screen.getByRole("group", { name: "Andamento mensile" })).toHaveTextContent(/gen 20261070%730%3feb 20260––/);
    expect(screen.getByText("2 eventi con date lontane dal periodo del log: esclusi dall'andamento.")).toBeVisible();
  });

  it("tells when a colleague changed the choices in the meantime", async () => {
    refused = new HttpError(409, "cambiate");
    show(<PerformersStep log={LOG} onNext={vi.fn()} />);
    const anna = await screen.findByRole("combobox", { name: "Tipo di esecutore: Anna" });
    await waitFor(() => expect(anna).toBeEnabled());
    await userEvent.selectOptions(anna, "AI");
    await userEvent.click(screen.getByRole("button", { name: "Salva i tipi di esecutore" }));
    expect(await screen.findByText("Impostazioni non salvate")).toBeVisible();
    expect(screen.getByRole("button", { name: "Ricarica le regole" })).toBeVisible();
  });
});
