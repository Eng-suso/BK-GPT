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

const { PerformanceStep } = await import("./PerformanceStep");

const LOG: EventLog = {
  id: "elog_1", process_id: "proc1", name: "ordini.json", format: "ocel-json", delimiter: null, content_hash: "aa", byte_size: 10, stored_size: 10, row_count: 9,
  columns: [], status: "mapped", mapping: null, template: null, created_at: "2026-12-23T08:00:00Z", mapped_at: "2026-12-23T08:01:00Z",
};
const HOUR = 3600;
const spread = (hours: number) => ({ cases: 4, typical: hours * HOUR, average: hours * HOUR, p90: 2 * hours * HOUR });
const type = (name: string, is_case: boolean) => ({
  name, is_case, objects: 5, concluded: 4, cut_at_start: is_case ? 1 : 0, closed_by: ["Incassa"], other_endings: [{ activity: "Annulla", cases: 1 }], steps: ["Ordina", "Incassa", "Annulla"],
  duration: spread(10), duration_basis: "measured", waiting: is_case ? spread(3) : null, waiting_basis: "derived", processing: is_case ? spread(2) : null,
  for_others: is_case ? spread(1) : null, waited_for_others: is_case ? 2 : 0,
});
const NAMES = ["Ordine", "Articolo"];
const OFFICE = { days: [0, 1, 2, 3, 4], opens: 540, closes: 1080 };
let saved: { revision: number; hours: typeof OFFICE | null; rules: { id: string; text: string; rule: { kind: string } }[] };
let timed = true;
const performance = (names: string[]) => ({
  types: names.map((name) => type(name, name === "Ordine")), always: ["Cliente"], choices: [...NAMES, "Cliente"], step: "week",
  flow: names.map((name) => ({ name, periods: [{ since: "2026-04-06T00:00:00Z", started: 3, concluded: 1, open: 2 }, { since: "2026-04-13T00:00:00Z", started: 2, concluded: 3, open: 1 }], outside: name === "Ordine" ? 3 : 0 })),
  meetings: [
    { activity: "Spedisci", events: 4, synchronization: spread(5), arrivals: [
      { object_type: "Ordine", pooling: null, last: 0, delay: null }, { object_type: "Articolo", pooling: spread(2), last: 3, delay: spread(4) }] },
    { activity: "Ordina", events: 4, synchronization: spread(0), arrivals: [] },
  ],
  work: { events: 20, repeated: 6, timed: 20, seconds: 8 * HOUR, repeated_seconds: HOUR },
  resources: [{ name: "Anna", events: 12, days: 3, busy: timed ? 6 * HOUR : null, overlapping: timed ? HOUR : null, utilization: saved.hours ? 0.25 : null, outside: saved.hours ? HOUR : null }],
  other_resources: 2, nobody: 1, hours: saved.hours,
});
const compliance = () => ({
  revision: saved.revision, cases: 5, concluded: 4, closed_by: ["Incassa"], other_endings: [], steps: [], endings: { Articolo: ["Spedisci"] },
  rules: saved.rules.map((one) => ({ ...one, counts: { violated: 1, respected: 3 }, reasons: { late: 1 }, problem: null })),
});
const saves = () => http.mock.calls.filter(([, options]) => options).map(([, options]) => (options as { body: Record<string, unknown> }).body);

function renderStep() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><PerformanceStep log={LOG} onNext={vi.fn()} /></QueryClientProvider>);
}

describe("PerformanceStep", () => {
  let refused: HttpError | null;
  beforeEach(async () => {
    await i18n.changeLanguage("it");
    saved = { revision: 3, hours: null, rules: [] };
    timed = true;
    refused = null;
    http.mockReset();
    http.mockImplementation((path: string, options?: { body: { hours: typeof OFFICE | null; rules: typeof saved.rules } }) => {
      if (options) {
        if (refused) return Promise.reject(refused);
        const { hours, rules } = options.body;
        saved = { revision: saved.revision + 1, hours: hours === null ? saved.hours : hours.days.length > 0 ? hours : null, rules };
        return Promise.resolve({ revision: saved.revision, closed_by: [], endings: {}, rules });
      }
      const url = new URL(path, "http://x");
      if (url.pathname.endsWith("/performance")) return Promise.resolve(performance(url.searchParams.getAll("types").length ? url.searchParams.getAll("types") : NAMES));
      if (url.pathname.endsWith("/delays")) {
        return Promise.resolve({ objects: 4, alone: 1, unclear: 0, pairs: spread(6), reversed: 0, missing: 2, whole: spread(9), slowest: [{ one: "O1", other: "A7", seconds: 12 * HOUR }] });
      }
      if (url.pathname.endsWith("/words")) return Promise.resolve({ steps: ["Ordina"], columns: [], people: true, objects: [] });
      if (url.pathname.endsWith("/case")) return Promise.resolve({ case_id: url.searchParams.get("case_id"), events: [] });
      return Promise.resolve(compliance());
    });
  });

  it("says of every time whether it is measured, derived or not measurable", async () => {
    renderStep();
    const table = await screen.findByRole("group", { name: "Tempi per oggetto" });
    const [order, article] = ["Ordine", "Articolo"].map((name) => within(table).getByRole("row", { name: new RegExp(`^${name}`) }));
    expect(order).toHaveTextContent(/4su 5/);
    expect(order).toHaveTextContent(/10.*Misurato.*3.*Dedotto.*2.*Misurato.*Dedotto50% degli oggetti/);
    expect(within(article!).getAllByText("Non misurabile")).toHaveLength(3);
    expect(screen.getByText(/1 oggetto iniziato prima del periodo del log: durata rilevata solo in parte\./)).toBeVisible();
    expect(screen.getByText(/gli eventi condivisi vi compaiono più volte \(6 ripetizioni\)/)).toBeVisible();
    expect(screen.getByText(/attivi per tutto il periodo: «Cliente»\./)).toBeVisible();
    expect(screen.getByText("3 oggetti con data di avvio fuori dal periodo del log: esclusi dagli avviati.")).toBeVisible();
    // «Ordina» non fa attendere nessuno: non si elenca.
    const shared = screen.getByRole("group", { name: "Attese tra oggetti" });
    expect(within(shared).getByRole("row", { name: /^Spedisci/ })).toHaveTextContent(/Articolo75% degli eventi, ritardo mediano 4/);
    expect(within(shared).queryByRole("row", { name: /^Ordina/ })).toBeNull();
  });

  it("does not blame the start times when no object is concluded", async () => {
    http.mockImplementation((path: string) => {
      const found = performance(["Ordine"]);
      const open = { ...found.types[0]!, concluded: 0, duration: null, waiting: null, processing: null, for_others: null };
      return Promise.resolve(path.includes("/performance") ? { ...found, types: [open] } : compliance());
    });
    renderStep();
    const table = await screen.findByRole("group", { name: "Tempi per oggetto" });
    expect(within(table).queryByText("Non misurabile")).toBeNull();
    expect(screen.queryByText(/attesa e lavorazione non sono separabili/)).toBeNull();
  });

  it("analyses the chosen objects, never none", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.click(await screen.findByRole("checkbox", { name: "Articolo" }));
    await waitFor(() => expect(http.mock.calls.some(([path]) => path.endsWith("performance?types=Ordine"))).toBe(true));
    await waitFor(() => expect(screen.queryByRole("group", { name: "Attese tra oggetti" })).toBeNull());
    expect(screen.getByRole("checkbox", { name: "Ordine" })).toBeDisabled();
  });

  it("asks for the working hours before speaking of utilisation, and keeps the rules when it saves them", async () => {
    const user = userEvent.setup();
    saved.rules = [{ id: "r1", text: "", rule: { kind: "must_happen", step: "Incassa", other: null, within_days: null, times: null, when: null } as never }];
    renderStep();
    const anna = async () => within(await screen.findByRole("group", { name: "Utilizzo delle risorse" })).getByRole("row", { name: /^Anna/ });
    expect(await anna()).toHaveTextContent(/in parallelo: 1.*Non misurabileNon misurabile/);
    expect(screen.getByText(/che il log non contiene/)).toBeVisible();
    await user.click(screen.getByRole("checkbox", { name: "ven" }));
    await user.click(screen.getByRole("button", { name: "Salva orario" }));
    await waitFor(async () => expect(await anna()).toHaveTextContent("25%"));
    expect(saves()[0]).toMatchObject({ revision: 3, closed_by: null, endings: null, hours: { ...OFFICE, days: [0, 1, 2, 3] }, rules: [{ id: "r1" }] });
    await user.click(await screen.findByRole("button", { name: "Rimuovi orario" }));
    await waitFor(async () => expect(await anna()).toHaveTextContent("Non misurabile"));
  });

  it("changes what concludes one object and leaves the others as they are", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.click(await screen.findByText("Attività conclusive degli oggetti"));
    await user.selectOptions(screen.getByLabelText("Attività conclusiva di «Articolo»"), "Annulla");
    await waitFor(() => expect(saves()[0]).toMatchObject({ closed_by: null, endings: { Articolo: ["Annulla"] }, hours: null }));
  });

  it("adds a maximum duration as a rule of the process", async () => {
    const user = userEvent.setup();
    renderStep();
    expect(await screen.findByText("Nessuno SLA configurato.")).toBeVisible();
    const form = screen.getByRole("button", { name: "Aggiungi SLA" }).closest("form")!;
    await user.selectOptions(within(form).getByLabelText("Oggetto"), "Articolo");
    await user.type(within(form).getByLabelText("Durata massima (giorni)"), "2");
    await user.click(within(form).getByRole("button", { name: "Aggiungi SLA" }));
    expect(await screen.findByText("Articolo: Durata massima di 2 giorni.")).toBeVisible();
    expect(saves()[0]).toMatchObject({ rules: [{ rule: { kind: "completed_within", within_days: 2, step: null, object_type: "Articolo" } }] });
    expect(within(form).getByLabelText("Durata massima (giorni)")).toHaveValue(null);
  });

  it("measures the time between two linked objects and opens both", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.selectOptions(await screen.findByLabelText("Oggetto di partenza"), "Ordine");
    await user.selectOptions(screen.getByLabelText("Attività iniziale"), "Ordina");
    await user.selectOptions(screen.getByLabelText("Oggetto collegato"), "Articolo");
    await user.selectOptions(screen.getByLabelText("Attività finale"), "Incassa");
    expect(await screen.findByText("Esclusi: 2 coppie senza attività finale; 1 oggetto senza collegamenti.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: /^O1 → A7/ }));
    expect(await screen.findByRole("region", { name: "Sequenza eventi di Ordine O1" })).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "Sequenza eventi di Articolo A7" })).toBeInTheDocument();
  });

  it("without start times says that busy hours cannot be measured", async () => {
    timed = false;
    renderStep();
    expect(await screen.findByText("Senza l'ora di inizio delle attività, le ore occupate non sono misurabili.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Salva orario" })).toBeNull();
  });

  it("a colleague saved first: nothing is overwritten and the settings can be reloaded", async () => {
    const user = userEvent.setup();
    renderStep();
    refused = new HttpError(409, "Un collega ha cambiato le regole", null);
    await user.click(await screen.findByRole("button", { name: "Salva orario" }));
    expect(await screen.findByText("Impostazioni non salvate")).toBeVisible();
    refused = null;
    await user.click(screen.getByRole("button", { name: "Ricarica le regole" }));
    await waitFor(() => expect(screen.queryByText("Impostazioni non salvate")).toBeNull());
  });
});
