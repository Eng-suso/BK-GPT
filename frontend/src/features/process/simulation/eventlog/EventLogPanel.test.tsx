import { gzipSync } from "node:zlib";
import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/lib/i18n";
import { HttpError } from "@/lib/http";

import { SimulationSectionContext, type SimulationSectionValue } from "../useSimulationSection";

const http = vi.fn();

vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return {
    ...actual,
    http: (path: string, options?: unknown) => http(path, options),
    httpUpload: (path: string, body: FormData, onProgress?: (share: number) => void) => http(path, { method: "POST", body, onProgress }),
  };
});

const { EventLogPanel } = await import("./EventLogPanel");

const SECTION = {
  projectId: "p2p",
  processId: "acquisti",
  project: { id: "p2p", clientId: "acme" },
  process: { id: "acquisti", bpmnModelId: "acquisti-bpmn", name: "Acquisti" },
  runs: [],
} as unknown as SimulationSectionValue;

const COLUMNS = ["Ordine", "Attivita", "Fine", "Utente"];
const LOG = {
  id: "elog_1",
  process_id: "acquisti",
  name: "erp.csv",
  format: "csv",
  delimiter: ";",
  content_hash: "aa",
  byte_size: 120, stored_size: 120,
  row_count: 3,
  columns: COLUMNS,
  status: "uploaded",
  mapping: null,
  template: null,
  created_at: "2026-10-07T10:00:00Z",
  mapped_at: null,
};
const PREVIEW = {
  format: "csv",
  delimiter: ";",
  columns: COLUMNS,
  row_count: 3,
  sample_rows: [["PO-1", "Ricevi richiesta", "2026-01-05T09:10:00", "anna"]],
};
const MAPPING = {
  case_id: ["Ordine"],
  activity: ["Attivita"],
  start: null,
  end: "Fine",
  enable: null,
  timestamp: null,
  lifecycle: null,
  resource: "Utente",
  role: null,
  cost: null,
  case_attributes: [],
  event_attributes: [],
  timestamps: { pattern: null, timezone: "Europe/Rome" },
  numbers: { decimal: ".", thousands: "" },
};
const ANALYSIS = {
  event_log: { ...LOG, status: "mapped", mapping: MAPPING, mapped_at: "2026-10-07T10:01:00Z" },
  quality: {
    rows_read: 3,
    rows_excluded: 1,
    events: 2,
    cases: 1,
    activities: 2,
    resources: 1,
    period_start: "2026-01-05T09:00:00+01:00",
    period_end: "2026-01-05T11:00:00+01:00",
    events_without_start: 2,
    issues: [{ code: "missing_case_id", message: "Righe senza identificativo del caso: escluse.", count: 1, rows: [4], excludes_rows: true }],
  },
  activities: {
    bpmn_version_id: 3,
    confirmed: false,
    matches: [
      { activity: "Ricevi richiesta", events: 1, element_id: "T1", reason: "same_name" },
      { activity: "Approva", events: 1, element_id: null, reason: "none" },
    ],
    unmatched_activities: ["Approva"],
    unobserved_elements: [{ element_id: "T2", name: "Approvazione ordine" }],
  },
  resources: {
    confirmed: false,
    matches: [{ resource: "anna", events: 2, model_resource_id: null, reason: "none" }],
    unmatched_resources: ["anna"],
    unobserved_model_resources: [{ resource_id: "lane-1", name: "Ufficio acquisti" }],
    events_without_resource: 0,
  },
  summary: {
    casesCompleted: 1,
    cycle: { avg: 7200, p50: 7200, p90: 7200 },
    waiting: { avg: 0 },
    processing: { avg: 7200 },
    throughputPerHour: 0.5,
    cost: null,
    timing: "complete_only",
  },
};
const MODEL = {
  resources: [{ id: "lane-1", name: "Ufficio acquisti", kind: "lane", bpmn_id: "Lane_1", task_ids: ["T1"] }],
  tasks: [
    { element_id: "T1", name: "Ricevi richiesta", type: "task" },
    { element_id: "T2", name: "Approvazione ordine", type: "task" },
  ],
  gateways: [],
};

const MB = 1024 * 1024;
const LIMITS = { table: 200 * MB, xlsx: 25 * MB, xlsx_rows: 300_000, xes: 200 * MB, ocel: 200 * MB, linked: 200 * MB, events: 1_600_000 };

function routes(overrides: Record<string, unknown> = {}) {
  http.mockImplementation(async (path: string, options?: { method?: string }) => {
    const method = options?.method ?? "GET";
    const key = `${method} ${path.split("?")[0]}`;
    if (key in overrides) return overrides[key];
    switch (key) {
      case "GET /v1/workspace/processes/acquisti/event-logs": return [LOG];
      case "GET /v1/workspace/event-logs/elog_1/preview": return PREVIEW;
      case "GET /v1/workspace/event-logs/elog_1/validation": return {
        referenceCases: 1, simulatedCases: [1], replications: 1, runIds: [7], basis: "first_observed_start_and_between_activities", initialActivities: ["T1"],
        kpis: Object.fromEntries(["cycle", "p50", "p90", "between", "processing", "throughput"].map((key) => [key, { real: 100, mean: 105, ci95Half: null, min: 105, max: 105, bias: 5, mae: 5 }])),
        distances: { cycleW1: { mean: 0, ci95Half: null, min: 0, max: 0 }, ngd: { mean: 0, ci95Half: null, min: 0, max: 0 } },
        pooledCycle: { p50: 1, p90: 1 },
        firstWaitSimulated: null, quality: { rowsExcluded: 0, eventsWithoutStart: 0 },
        provenance: { eventLogId: "elog_1", runs: [{ runId: 7, seed: 1, engine: "Prosimos", engineVersion: "1", startDate: "2026-11-23T00:00:00+00:00", warmupCases: 0 }] },
      };
      case "GET /v1/workspace/projects/p2p/event-logs": return [LOG];
      case "GET /v1/workspace/event-log-templates": return [];
      case "GET /v1/workspace/event-log-limits": return LIMITS;
      case "POST /v1/workspace/bpmn-models/acquisti-bpmn/simulation-template": return MODEL;
      case "POST /v1/workspace/event-logs/elog_1/mapping": return ANALYSIS;
      default: throw new Error(`unexpected ${key}`);
    }
  });
}

function renderPanel(section: SimulationSectionValue = SECTION, onDecorations?: (items: unknown) => void) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>
      <SimulationSectionContext.Provider value={section}>{children}</SimulationSectionContext.Provider>
    </QueryClientProvider>
  );
  return render(<EventLogPanel onDecorations={onDecorations} />, { wrapper });
}

const activityKpis = (el: string | null, name: string, wait: number, processing: number) => ({
  el, name, count: 4, wait: { avg: wait, p95: wait }, processing: { avg: processing, p95: processing },
});
const TIMED_ANALYSIS = {
  ...ANALYSIS,
  summary: {
    ...ANALYSIS.summary,
    cycle: { avg: 7200, p50: 7000, p90: 9000 },
    waiting: { avg: 1800 },
    processing: { avg: 5400 },
    timing: "start_and_end",
    firstEnableObserved: true,
    enablementObserved: true,
    byActivity: [activityKpis("T1", "Ricevi richiesta", 600, 1800), activityKpis(null, "Approva", 1200, 3600)],
  },
};
const RUN = {
  id: 7,
  scenario_name: "Baseline",
  status: "completed",
  created_at: "2026-10-07T12:00:00Z",
  summary: {
    casesCompleted: 200,
    cycle: { avg: 7560, p50: 7200, p90: 9900, p95: 11000 },
    waiting: { avg: 2000 },
    processing: { avg: 5560 },
    cost: { total: 400, perCase: 2 },
    throughputPerHour: 0.6,
    byActivity: [activityKpis("T1", "Ricevi richiesta", 700, 2700), activityKpis("T2", "Approvazione ordine", 900, 2860)],
  },
};

function calls(method: string, path: string) {
  return http.mock.calls.filter(([p, o]) => p.split("?")[0] === path && ((o as { method?: string } | undefined)?.method ?? "GET") === method);
}

afterEach(() => {
  http.mockReset();
});

describe("EventLogPanel", () => {
  it("uploads a file with automatic separator detection and opens the wizard", async () => {
    routes({
      "GET /v1/workspace/processes/acquisti/event-logs": [],
      "POST /v1/workspace/processes/acquisti/event-logs": { ...LOG, created: true, preview: PREVIEW },
    });
    const user = userEvent.setup();
    renderPanel();

    expect(await screen.findByText("Nessun event log")).toBeInTheDocument();
    await user.upload(screen.getByLabelText("File dell'event log"), new File(["a;b"], "erp.csv", { type: "text/csv" }));

    await waitFor(() => expect(calls("POST", "/v1/workspace/processes/acquisti/event-logs")).toHaveLength(1));
    const body = (calls("POST", "/v1/workspace/processes/acquisti/event-logs")[0][1] as { body: FormData }).body;
    expect(body.get("delimiter")).toBeNull();
    expect((body.get("file") as File).name).toBe("erp.csv");
  });

  it("maps the columns, applies the mapping and shows quality and KPIs", async () => {
    routes();
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    expect(await screen.findByRole("region", { name: "Righe dell'event log" })).toHaveTextContent("PO-1");

    const caseId = screen.getByRole("group", { name: "Identificativo del caso" });
    expect(caseId).toHaveTextContent("Ordine");
    const activity = screen.getByRole("group", { name: "Attività" });
    expect(activity).toHaveTextContent("Attivita");
    expect(screen.getByLabelText("Fine (o completamento)")).toHaveValue("Fine");
    await user.click(screen.getByRole("button", { name: "Avanti" }));
    await user.click(screen.getByRole("button", { name: "Applica il mapping" }));

    await waitFor(() => expect(calls("POST", "/v1/workspace/event-logs/elog_1/mapping")).toHaveLength(1));
    const sent = (calls("POST", "/v1/workspace/event-logs/elog_1/mapping")[0][1] as { body: Record<string, unknown> }).body;
    expect(sent.mapping).toEqual(MAPPING);
    expect(sent.template_id).toBeUndefined();

    expect(await screen.findByText(/righe senza identificativo del caso/)).toBeInTheDocument();
    expect(screen.getByText(/orari di inizio disponibili non bastano/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Vedi i motivi" }));
    expect(screen.getByRole("heading", { name: "Qualità dei dati" })).toHaveFocus();
    // Attesa e lavorazione non si sanno: mai "0", anche se l'analisi salvata lo dice ancora.
    expect(screen.getAllByText("Non misurabile")).toHaveLength(2);
    expect(screen.getByText("Non nel log")).toBeInTheDocument();
  });

  it("says on how many cases the times are measured when only some activities have a start", async () => {
    routes({
      "POST /v1/workspace/event-logs/elog_1/mapping": {
        ...ANALYSIS,
        summary: { ...ANALYSIS.summary, casesCompleted: 12, waiting: { avg: 600 }, processing: { avg: 1200 }, timing: "mixed", timedCases: 9 },
      },
    });
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.click(await screen.findByRole("button", { name: "Avanti" }));
    await user.click(screen.getByRole("button", { name: "Applica il mapping" }));

    expect(await screen.findAllByText("su 9 casi di 12")).toHaveLength(2);
    expect(screen.queryByText("Non misurabile")).toBeNull();
  });

  it("lets the consultant keep one of each repeated event, and go back", async () => {
    const withIssue = (code: string) => ({ ...ANALYSIS, quality: { ...ANALYSIS.quality, issues: [{ code, message: "", count: 2, rows: [3], excludes_rows: code === "merged_duplicate" }] } });
    const overrides: Record<string, unknown> = { "POST /v1/workspace/event-logs/elog_1/mapping": withIssue("possible_duplicate") };
    routes(overrides);
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.click(await screen.findByRole("button", { name: "Avanti" }));
    await user.click(screen.getByRole("button", { name: "Applica il mapping" }));

    const sent = () => calls("POST", "/v1/workspace/event-logs/elog_1/mapping").map(([, o]) => (o as { body: { mapping: unknown } }).body.mapping);
    overrides["POST /v1/workspace/event-logs/elog_1/mapping"] = withIssue("merged_duplicate");
    await user.click(await screen.findByRole("button", { name: "Sono copie: tienine una" }));
    await user.click(await screen.findByRole("button", { name: "Sono distinte: tienile tutte" }));

    await waitFor(() => expect(sent()).toHaveLength(3));
    expect(sent()).toEqual([MAPPING, { ...MAPPING, merge_repeated: true }, MAPPING]);
  });

  it("keeps identical rows until the consultant says they are copies", async () => {
    const withIssue = (code: string) => ({ ...ANALYSIS, quality: { ...ANALYSIS.quality, issues: [{ code, message: "", count: 2, rows: [3], excludes_rows: code === "duplicate_event" }] } });
    const overrides: Record<string, unknown> = { "POST /v1/workspace/event-logs/elog_1/mapping": withIssue("kept_identical") };
    routes(overrides);
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.click(await screen.findByRole("button", { name: "Avanti" }));
    await user.click(screen.getByRole("button", { name: "Applica il mapping" }));

    const sent = () => calls("POST", "/v1/workspace/event-logs/elog_1/mapping").map(([, o]) => (o as { body: { mapping: unknown } }).body.mapping);
    overrides["POST /v1/workspace/event-logs/elog_1/mapping"] = withIssue("duplicate_event");
    await user.click(await screen.findByRole("button", { name: "Escludi le copie" }));
    await user.click(await screen.findByRole("button", { name: "Mantieni tutte le righe" }));

    await waitFor(() => expect(sent()).toHaveLength(3));
    expect(sent()).toEqual([MAPPING, { ...MAPPING, keep_identical: false }, MAPPING]);
  });

  it("lets the consultant count a value such as NONE as a person, and take it back", async () => {
    const withIssue = (code: string) => ({ ...ANALYSIS, quality: { ...ANALYSIS.quality, issues: [{ code, message: "", count: 2, rows: [3], excludes_rows: false }] } });
    const overrides: Record<string, unknown> = { "POST /v1/workspace/event-logs/elog_1/mapping": withIssue("nobody") };
    routes(overrides);
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.click(await screen.findByRole("button", { name: "Avanti" }));
    await user.click(screen.getByRole("button", { name: "Applica il mapping" }));

    overrides["POST /v1/workspace/event-logs/elog_1/mapping"] = withIssue("nobody_kept");
    await user.click(await screen.findByRole("button", { name: "Conta il valore come persona" }));
    await user.click(await screen.findByRole("button", { name: "Escludi il valore dalle persone" }));

    const sent = () => calls("POST", "/v1/workspace/event-logs/elog_1/mapping").map(([, o]) => (o as { body: { mapping: unknown } }).body.mapping);
    await waitFor(() => expect(sent()).toHaveLength(3));
    expect(sent()).toEqual([MAPPING, { ...MAPPING, nobody: [] }, MAPPING]);
  });

  it("lets the consultant choose the period and leave out the cases cut at the edges", async () => {
    const issues = ["date_outside_period", "cut_at_end"].map((code) => ({ code, message: "", count: 2, rows: [3], excludes_rows: false }));
    routes({
      "GET /v1/workspace/processes/acquisti/event-logs": [ANALYSIS.event_log],
      "GET /v1/workspace/event-logs/elog_1/analysis": { ...ANALYSIS, quality: { ...ANALYSIS.quality, issues, usual_start: "2025-12-31T23:30:00Z", usual_end: "2026-01-09T17:00:00Z" } },
      "POST /v1/workspace/event-logs/elog_1/mapping": ANALYSIS,
    });
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));

    // Il giorno e' quello del fuso del log: in UTC sarebbe ancora il 31 dicembre.
    expect(await screen.findByLabelText("Dal giorno")).toHaveValue("2026-01-01");
    await user.click(screen.getByRole("button", { name: "Togli i casi tagliati" }));
    await waitFor(() => expect(calls("POST", "/v1/workspace/event-logs/elog_1/mapping")).toHaveLength(1));
    expect((calls("POST", "/v1/workspace/event-logs/elog_1/mapping")[0][1] as { body: { mapping: unknown } }).body.mapping).toMatchObject({ drop_cut_cases: true });
  });

  it("lets the consultant go back when the chosen period leaves no case", async () => {
    const empty = { ...ANALYSIS, event_log: { ...ANALYSIS.event_log, mapping: { ...MAPPING, period: { since: "2030-01-01", until: null } } }, summary: null, quality: { ...ANALYSIS.quality, events: 0, cases: 0, period_start: null, period_end: null } };
    routes({
      "GET /v1/workspace/processes/acquisti/event-logs": [empty.event_log],
      "GET /v1/workspace/event-logs/elog_1/analysis": empty,
      "POST /v1/workspace/event-logs/elog_1/mapping": ANALYSIS,
    });
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.click(await screen.findByRole("button", { name: "Torna a tutte le date" }));
    await waitFor(() => expect(calls("POST", "/v1/workspace/event-logs/elog_1/mapping")).toHaveLength(1));
    expect((calls("POST", "/v1/workspace/event-logs/elog_1/mapping")[0][1] as { body: { mapping: unknown } }).body.mapping).toEqual(MAPPING);
  });

  it("does not apply an incomplete mapping and says what is missing", async () => {
    routes({ "GET /v1/workspace/processes/acquisti/event-logs": [{ ...LOG, columns: ["A", "B", "C", "D"] }] });
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.click(await screen.findByRole("button", { name: "Avanti" }));

    expect(screen.getByRole("button", { name: "Applica il mapping" })).toBeDisabled();
    expect(screen.getByText("la colonna dell'identificativo del caso")).toBeInTheDocument();
    expect(calls("POST", "/v1/workspace/event-logs/elog_1/mapping")).toHaveLength(0);
  });

  it("sends the related objects and shows how many events each one touches", async () => {
    routes({ "POST /v1/workspace/event-logs/elog_1/mapping": { ...ANALYSIS, objects: [
      { name: "Ordine", is_case: true, columns: ["Ordine"], objects: 3, events: 6, left_out: 0, copied: 0, copies: 0, mixed_cases: { Fattura: 1 } },
      { name: "Fattura", is_case: false, columns: ["Fattura"], objects: 2, events: 4, left_out: 2, copied: 0, copies: 0, mixed_cases: {} },
    ] } });
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.click(await screen.findByText("Altri dati utili, se presenti nel file"));
    await user.selectOptions(screen.getByRole("combobox", { name: "Aggiungi un oggetto collegato" }), "Utente");
    const rename = async (value: string) => {
      const name = within(screen.getByRole("group", { name: "Oggetti collegati" })).getByRole("textbox", { name: "Nome" });
      await user.clear(name);
      await user.type(name, value);
      await user.click(screen.getByRole("button", { name: "Avanti" }));
    };
    // Il caso è già un oggetto con quel nome.
    await rename("Ordine");
    expect(screen.getByText("nomi diversi per oggetti diversi e per il caso")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Applica il mapping" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Indietro" }));
    await user.click(screen.getByText("Altri dati utili, se presenti nel file"));
    await rename("Fattura");
    await user.click(screen.getByRole("button", { name: "Applica il mapping" }));

    const objects = await screen.findByRole("region", { name: "Oggetti collegati" });
    expect(within(objects).getByRole("row", { name: "Fattura 2 4 2" })).toBeInTheDocument();
    expect(within(objects).getByText("1 caso con più oggetti «Fattura» nella stessa attività")).toBeInTheDocument();
    const [, sent] = calls("POST", "/v1/workspace/event-logs/elog_1/mapping")[0]!;
    expect((sent as { body: { mapping: { objects: unknown } } }).body.mapping.objects).toEqual([{ column: "Utente", name: "Fattura" }]);
  });

  it("stops when a colleague has changed the columns, and starts again from theirs", async () => {
    const mine = { ...ANALYSIS.event_log };
    const theirs = { ...mine, mapping: { ...MAPPING, resource: null }, mapped_at: "2026-10-07T11:00:00Z" };
    const overrides: Record<string, unknown> = { "GET /v1/workspace/processes/acquisti/event-logs": [mine] };
    routes(overrides);
    const answer = http.getMockImplementation()!;
    http.mockImplementation(async (path: string, options?: { method?: string; body?: { seen_mapped_at: string | null } }) => {
      if (options?.method === "POST" && path.endsWith("/mapping") && options.body!.seen_mapped_at !== theirs.mapped_at) {
        overrides["GET /v1/workspace/processes/acquisti/event-logs"] = [theirs];
        throw new HttpError(409, "conflict", { ok: false, error: { code: "conflict", message: "Un collega ha cambiato le colonne." } });
      }
      return answer(path, options);
    });
    const user = userEvent.setup();
    renderPanel();
    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Sezione del registro" }), "columns");
    const people = () => screen.getByRole("combobox", { name: /^Risorsa/ });
    expect(people()).toHaveValue("Utente");
    await user.selectOptions(people(), "Ordine");
    await user.click(await screen.findByRole("button", { name: "Avanti" }));
    await user.click(screen.getByRole("button", { name: "Applica il mapping" }));

    await user.click(await screen.findByRole("button", { name: "Ricarica il log" }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Sezione del registro" }), "columns");
    await waitFor(() => expect(people()).toHaveValue(""));
    await user.click(await screen.findByRole("button", { name: "Avanti" }));
    await user.click(screen.getByRole("button", { name: "Applica il mapping" }));

    await waitFor(() => expect(calls("POST", "/v1/workspace/event-logs/elog_1/mapping")).toHaveLength(2));
    const sent = calls("POST", "/v1/workspace/event-logs/elog_1/mapping").map(([, o]) => (o as { body: { seen_mapped_at: string } }).body.seen_mapped_at);
    expect(sent).toEqual([mine.mapped_at, theirs.mapped_at]);
  });

  it("sends the activity and resource matches decided by the consultant", async () => {
    routes({
      "GET /v1/workspace/processes/acquisti/event-logs": [ANALYSIS.event_log],
      "GET /v1/workspace/event-logs/elog_1/analysis": ANALYSIS,
    });
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.selectOptions(await screen.findByRole("combobox", { name: "Sezione del registro" }), "activities");
    await user.selectOptions(await screen.findByLabelText("Elemento del BPMN per Approva"), "T2");
    await user.click(screen.getByRole("button", { name: "Conferma l'abbinamento" }));

    await waitFor(() => expect(calls("POST", "/v1/workspace/event-logs/elog_1/mapping")).toHaveLength(1));
    let sent = (calls("POST", "/v1/workspace/event-logs/elog_1/mapping")[0][1] as { body: Record<string, unknown> }).body;
    expect(sent.activity_matches).toEqual({ "Ricevi richiesta": "T1", Approva: "T2" });
    expect(sent.mapping).toEqual(MAPPING);

    await user.selectOptions(await screen.findByRole("combobox", { name: "Sezione del registro" }), "resources");
    await user.selectOptions(await screen.findByLabelText("Risorsa del modello per anna"), "lane-1");
    await user.click(screen.getByRole("button", { name: "Conferma l'abbinamento" }));

    await waitFor(() => expect(calls("POST", "/v1/workspace/event-logs/elog_1/mapping")).toHaveLength(2));
    sent = (calls("POST", "/v1/workspace/event-logs/elog_1/mapping")[1][1] as { body: Record<string, unknown> }).body;
    expect(sent.resource_matches).toEqual({ anna: "lane-1" });
  });

  it("compares the real log with a completed run and paints the gaps on the process", async () => {
    routes({
      "GET /v1/workspace/processes/acquisti/event-logs": [ANALYSIS.event_log],
      "GET /v1/workspace/event-logs/elog_1/analysis": {
        ...TIMED_ANALYSIS,
        summary: { ...TIMED_ANALYSIS.summary, firstEnableObserved: false, enablementObserved: false },
      },
    });
    const onDecorations = vi.fn();
    const user = userEvent.setup();
    renderPanel({ ...SECTION, runs: [RUN], activeRunId: 7 } as unknown as SimulationSectionValue, onDecorations);

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.selectOptions(await screen.findByRole("combobox", { name: "Sezione del registro" }), "compare");

    expect(await screen.findByText("Confronto con il log reale")).toBeInTheDocument();

    expect(screen.getByText("Questa simulazione è vicina al log reale")).toBeInTheDocument();
    const process = screen.getAllByRole("table").find((table) => within(table).queryByRole("row", { name: /Costo medio per caso/ }))!;
    expect(within(within(process).getByRole("row", { name: /Tempo di attraversamento medio/ })).getByText("+5%")).toBeInTheDocument();
    expect(within(process).getByRole("row", { name: /Costo medio per caso/ })).toHaveTextContent("il log non ha costi");
    expect(screen.getByText(/Nella simulazione un caso dura in tutto/)).toBeInTheDocument();

    const activities = screen.getByRole("table", { name: /Tempo di lavoro e attesa medi per attività/ });
    expect(within(activities).getByRole("row", { name: /Ricevi richiesta/ })).toHaveTextContent("+50%");
    expect(within(activities).getByRole("row", { name: /Ricevi richiesta/ })).toHaveTextContent("il log non registra l'attesa prima di questa attività");
    expect(screen.getByText(/1 attività del log non è nel modello/).closest("section")).toHaveTextContent("Approva");
    expect(screen.getByText("1 attività simulata non compare mai nel log")).toBeInTheDocument();

    expect(onDecorations).toHaveBeenLastCalledWith(null);
    await user.click(screen.getByRole("button", { name: "Mostra sul processo" }));
    expect(onDecorations).toHaveBeenLastCalledWith({
      items: [{ elementId: "T1", markers: ["sim-fidelity-far"], badge: "+50%", badgeTone: "danger" }],
      legend: { label: "simulation.eventLog.compare.legend", levels: "simulation.eventLog.compare.fidelity" },
    });
  });

  it("requests one aggregate report for the selected replication group", async () => {
    routes({
      "GET /v1/workspace/processes/acquisti/event-logs": [ANALYSIS.event_log],
      "GET /v1/workspace/event-logs/elog_1/analysis": TIMED_ANALYSIS,
    });
    const first = { ...RUN, request: { replication_group: "batch-a", replication_index: 1 } };
    const second = { ...RUN, id: 8, request: { replication_group: "batch-a", replication_index: 2 } };
    const user = userEvent.setup();
    renderPanel({ ...SECTION, runs: [first, second], activeRunId: 8 } as unknown as SimulationSectionValue);

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.selectOptions(await screen.findByRole("combobox", { name: "Sezione del registro" }), "compare");
    await waitFor(() => expect(calls("GET", "/v1/workspace/event-logs/elog_1/validation")).toHaveLength(2));
    expect(http.mock.calls.some(([path]) => path.includes("run_ids=7&run_ids=8"))).toBe(true);
  });

  it("flags legacy runs without a fixed start and hides their misleading aggregate KPIs", async () => {
    routes({
      "GET /v1/workspace/processes/acquisti/event-logs": [ANALYSIS.event_log],
      "GET /v1/workspace/event-logs/elog_1/analysis": TIMED_ANALYSIS,
      "GET /v1/workspace/event-logs/elog_1/validation": {
        referenceCases: 1000, replications: 2, simulatedCases: [1000, 1000],
        firstWaitSimulated: null, quality: { rowsExcluded: 0, eventsWithoutStart: 0 },
        provenance: { eventLogId: "elog_1", runs: [{ runId: 7, seed: 1, engine: "Prosimos", engineVersion: "1", startDate: null, warmupCases: 0 }] },
      },
    });
    const user = userEvent.setup();
    renderPanel({ ...SECTION, runs: [{ ...RUN, request: { start_date: null } }], activeRunId: 7 } as unknown as SimulationSectionValue);

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.selectOptions(await screen.findByRole("combobox", { name: "Sezione del registro" }), "compare");
    expect((await screen.findAllByText("Simulazioni senza data di inizio")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("row", { name: /Tempo di attraversamento medio/ })).not.toBeInTheDocument();
  });

  it("asks for a run when there is nothing to compare yet", async () => {
    routes({
      "GET /v1/workspace/processes/acquisti/event-logs": [ANALYSIS.event_log],
      "GET /v1/workspace/event-logs/elog_1/analysis": TIMED_ANALYSIS,
    });
    const openPanel = vi.fn();
    const user = userEvent.setup();
    renderPanel({ ...SECTION, openPanel } as unknown as SimulationSectionValue);

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.selectOptions(await screen.findByRole("combobox", { name: "Sezione del registro" }), "compare");
    expect(await screen.findByText("Nessun run completato da confrontare")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Scenario" }));
    expect(openPanel).toHaveBeenCalledWith("scenario");
  });

  it("asks before deleting a log and deletes it only on confirm", async () => {
    routes({ "DELETE /v1/workspace/event-logs/elog_1": undefined });
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole("button", { name: "Elimina erp.csv" }));
    const dialog = await screen.findByRole("dialog", { name: "Eliminare erp.csv?" });
    expect(calls("DELETE", "/v1/workspace/event-logs/elog_1")).toHaveLength(0);

    await user.click(within(dialog).getByRole("button", { name: "Elimina il log" }));
    await waitFor(() => expect(calls("DELETE", "/v1/workspace/event-logs/elog_1")).toHaveLength(1));
  });

  it("says when the report of a mapped log cannot be read and offers to remap", async () => {
    routes({ "GET /v1/workspace/processes/acquisti/event-logs": [ANALYSIS.event_log] });
    const listAndPreview = http.getMockImplementation()!;
    http.mockImplementation(async (path: string, options?: { method?: string }) => {
      if (path === "/v1/workspace/event-logs/elog_1/analysis") throw new HttpError(500, "500 Internal Server Error");
      return listAndPreview(path, options);
    });
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Non riesco a leggere il report");
    await user.click(screen.getByRole("button", { name: "Rivedi le colonne" }));
    expect(await screen.findByRole("region", { name: "Righe dell'event log" })).toBeInTheDocument();
  });

  it("follows a large file while it is analysed and then shows the results", async () => {
    // I browser recenti restituiscono una Promise, che un effetto di React non deve restituire a sua volta.
    const scrollIntoView = vi.fn(() => Promise.resolve());
    Object.defineProperty(Element.prototype, "scrollIntoView", { value: scrollIntoView, configurable: true });
    let logs: unknown[] = [LOG];
    routes({ "GET /v1/workspace/event-logs/elog_1/analysis": ANALYSIS });
    const others = http.getMockImplementation()!;
    const job = (stage: string, share: number) => ({ ...LOG, job: { status: "running", stage, share, error: null } });
    http.mockImplementation(async (path: string, options?: { method?: string }) => {
      if (path.endsWith("/processes/acquisti/event-logs")) return logs;
      if (path.endsWith("/mapping")) {
        logs = [job("checking", 0.42)];
        return job("waiting", 0);
      }
      return others(path, options);
    });
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    await user.selectOptions(await screen.findByRole("combobox", { name: "Sezione del registro" }), "formats");
    await user.click(await screen.findByRole("button", { name: "Applica il mapping" }));

    expect(await screen.findByRole("progressbar", { name: /Controllo 3 righe/ })).toHaveAttribute("aria-valuenow", "42");
    expect(screen.getByText(/Puoi chiudere questa pagina/)).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Qualità e KPI" })).toBeDisabled();

    logs = [ANALYSIS.event_log];
    expect(await screen.findByRole("region", { name: "Qualità e KPI" }, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    expect(scrollIntoView).toHaveBeenCalled();
    Reflect.deleteProperty(Element.prototype, "scrollIntoView");
  });

  it("says why an analysis stopped and lets the consultant run it again", async () => {
    const error = "L'analisi si è interrotta prima di finire. Riprova.";
    routes({ "GET /v1/workspace/processes/acquisti/event-logs": [{ ...LOG, job: { status: "failed", stage: "waiting", share: 0, error } }] });
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole("button", { name: /^erp\.csv.*analisi interrotta/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(error);
    expect(screen.getByRole("option", { name: "Formati" })).toBeEnabled();
  });

  it("stops a file over the limit before sending it", async () => {
    routes();
    const user = userEvent.setup();
    renderPanel();
    const file = new File(["<log/>"], "erp.xes");
    Object.defineProperty(file, "size", { value: 201 * MB });
    await waitFor(() => expect(calls("GET", "/v1/workspace/event-log-limits")).toHaveLength(1));
    await user.upload(await screen.findByLabelText("File dell'event log"), file);

    expect(await screen.findByRole("alert")).toHaveTextContent("supera il limite di 200 MB");
    expect(calls("POST", "/v1/workspace/processes/acquisti/event-logs")).toHaveLength(0);
  });

  describe("log a oggetti OCEL 2.0", () => {
    const columns = ["ocel:activity", "ocel:timestamp", "resource", "Ordine", "Ordine · importo", "Fattura"];
    const log = { ...LOG, name: "acquisti.json", format: "ocel-json", delimiter: null, columns };
    const preview = {
      format: "ocel-json", delimiter: null, columns, row_count: 3,
      sample_rows: [["Crea ordine", "2026-01-05T09:10:00+00:00", "anna", "PO-1", "500", ""]],
      object_types: [{ name: "Ordine", objects: 2, events: 5 }, { name: "Fattura", objects: 3, events: 9 }, { name: "Listino", objects: 7, events: 0 }],
    };
    const mapped = { ...ANALYSIS, event_log: { ...ANALYSIS.event_log, ...log, status: "mapped", mapped_at: "2026-10-07T10:01:00Z" } };
    const open = async () => {
      routes({
        "GET /v1/workspace/processes/acquisti/event-logs": [log],
        "GET /v1/workspace/event-logs/elog_1/preview": preview,
        "POST /v1/workspace/event-logs/elog_1/mapping": mapped,
      });
      renderPanel();
      await userEvent.click(await screen.findByRole("button", { name: /^acquisti.json/ }));
    };

    it("chiede solo il tipo di oggetto e manda attività e momento dello standard", async () => {
      await open();
      const analyse = await screen.findByRole("button", { name: "Avvia analisi" });
      const type = await screen.findByRole("radio", { name: "Ordine" });
      expect(analyse).toBeDisabled();
      expect(screen.getByRole("radio", { name: "Listino" })).toBeDisabled();
      expect(screen.queryByRole("button", { name: "Formati" })).toBeNull();
      expect(screen.queryByText(/Separatore/)).toBeNull();
      await userEvent.click(type);
      await userEvent.click(analyse);
      await waitFor(() => expect(http).toHaveBeenCalledWith("/v1/workspace/event-logs/elog_1/mapping", expect.anything()));
      const sent = http.mock.calls.find(([path]) => String(path).endsWith("/mapping"))![1].body.mapping;
      expect(sent).toMatchObject({ case_id: ["Ordine"], activity: ["ocel:activity"], timestamp: "ocel:timestamp", end: null, resource: "resource" });
      expect(await screen.findByText("Esportazione OCEL 2.0")).toBeInTheDocument();
    });

    it("non propone come oggetti da aggiungere quelli che il file ha già", async () => {
      await open();
      await screen.findByRole("radio", { name: "Ordine" });
      await userEvent.click(screen.getByText("Altri dati utili, se presenti nel file"));
      const add = screen.getByRole("combobox", { name: "Aggiungi un oggetto collegato" });
      expect(within(add).queryByRole("option", { name: "Fattura" })).toBeNull();
      expect(within(add).getByRole("option", { name: "resource" })).toBeInTheDocument();
    });
  });

  describe("più tabelle collegate", () => {
    const TABLES = [
      { file: "ordini.csv", columns: ["numero", "creato"], sample_rows: [["O1", "05/01/2026"], ["O2", "06/01/2026"]] },
      { file: "fatture.csv", columns: ["fattura", "ordine", "emessa"], sample_rows: [["F1", "O1", "31/01/2026"]] },
    ];
    const LINKED = { ...LOG, id: "elog_9", name: "ordini e un'altra tabella.zip", format: "linked-tables", delimiter: null, columns: ["ocel:activity", "ocel:timestamp"] };
    const linkedPreview = { format: "linked-tables", delimiter: null, columns: LINKED.columns, row_count: 3, sample_rows: [], object_types: [{ name: "Ordine", objects: 2, events: 3 }] };
    const file = (name: string) => new File(["a,b\n1,2\n"], name, { type: "text/csv" });
    const KEY_OF = { certain: true, repeated: 0, conflicting: 0, examples: [], without_code: 0 };
    const NOTHING = TABLES.map((table) => ({ file: table.file, sheet: null, key: null, relations: [] }));
    const TO_ORDERS = { columns: ["ordine"], target: 0, rows: 40, missing_rows: 1, examples: ["O99"], many: true, doubt: null };
    const PROVEN = [
      { file: "ordini.csv", sheet: null, key: { ...KEY_OF, columns: ["numero"], repeated: 3, conflicting: 2, examples: ["O7"] }, relations: [] },
      { file: "fatture.csv", sheet: null, key: { ...KEY_OF, columns: ["fattura"] }, relations: [TO_ORDERS] },
    ];
    const cardOf = (name: string) => within(screen.getByText(name, { selector: "strong" }).closest("details")!);
    const pick = async (relations: unknown) => {
      routes({
        "POST /v1/workspace/event-log-tables/columns": TABLES,
        "POST /v1/workspace/event-log-tables/relations": relations,
        "POST /v1/workspace/processes/acquisti/event-log-tables": { ...LINKED, created: true, preview: linkedPreview },
      });
      const user = userEvent.setup();
      renderPanel();
      await user.upload(await screen.findByLabelText("File dell'event log"), [file("ordini.csv"), file("fatture.csv")]);
      await screen.findByRole("button", { name: "Collega e continua" });
      return user;
    };

    it("compila i collegamenti dimostrati dai dati, con la prova, e seguono il nome dell'oggetto", async () => {
      const user = await pick(PROVEN);
      const orders = cardOf("ordini.csv");
      await waitFor(() => expect(orders.getByLabelText("Codice dell'oggetto")).toHaveValue("numero"));
      expect(orders.getByText("3 righe con un codice già presente. 2 di queste hanno dati diversi: O7.")).toBeInTheDocument();
      await user.click(screen.getByText("fatture.csv", { selector: "strong" }));
      const invoices = cardOf("fatture.csv");
      expect(invoices.getByLabelText("Oggetto descritto da ogni riga")).toHaveValue("Fatture");
      expect(invoices.getByText("Codice trovato in ordini.csv per 39 righe su 40. Codici assenti: O99. Più righe per lo stesso oggetto.")).toBeInTheDocument();
      await user.clear(orders.getByLabelText("Oggetto descritto da ogni riga"));
      await user.type(orders.getByLabelText("Oggetto descritto da ogni riga"), "Ordine");
      expect(invoices.getByLabelText("Nome")).toHaveValue("Ordine");
      expect(screen.queryByText("Collegamenti da confermare")).toBeNull();
    });

    it("un collegamento dubbio resta fuori finché il consulente non lo sceglie", async () => {
      const user = await pick([PROVEN[0], { ...PROVEN[1], relations: [{ ...TO_ORDERS, doubt: "small_numbers" }] }]);
      const invoices = cardOf("fatture.csv");
      expect(await invoices.findByText(/1 collegamento da confermare/)).toBeInTheDocument();
      expect(invoices.queryByLabelText("Nome")).toBeNull();
      await user.click(screen.getByText("fatture.csv", { selector: "strong" }));
      expect(invoices.getByText("Numeri progressivi, comuni a più tabelle.")).toBeInTheDocument();
      await user.click(invoices.getByRole("button", { name: "Collega «ordine» a ordini.csv" }));
      expect(invoices.getByLabelText("Nome")).toHaveValue("Ordini");
      expect(invoices.queryByText("Collegamenti da confermare")).toBeNull();
    });

    it("se la ricerca non riesce si collega a mano", async () => {
      await pick(new HttpError(503, "occupato"));
      expect(await screen.findByText("Collegamenti non ricercati nei dati")).toBeInTheDocument();
      expect(cardOf("ordini.csv").getByLabelText("Codice dell'oggetto")).toHaveValue("");
    });

    it("manda le scelte del consulente e apre il log ricavato", async () => {
      routes({
        "POST /v1/workspace/event-log-tables/columns": TABLES,
        "POST /v1/workspace/event-log-tables/relations": NOTHING,
        "POST /v1/workspace/processes/acquisti/event-log-tables": { ...LINKED, created: true, preview: linkedPreview },
        "GET /v1/workspace/processes/acquisti/event-logs": [LINKED],
        "GET /v1/workspace/event-logs/elog_9/preview": linkedPreview,
      });
      const user = userEvent.setup();
      renderPanel();
      await user.upload(await screen.findByLabelText("File dell'event log"), [file("ordini.csv"), file("fatture.csv")]);
      const save = await screen.findByRole("button", { name: "Collega e continua" });
      expect(save).toBeDisabled();
      expect(screen.getByText(/almeno una data di un evento/)).toBeInTheDocument();

      const card = (name: string) => within(screen.getByText(name, { selector: "strong" }).closest("details")!);
      await user.type(card("ordini.csv").getByLabelText("Oggetto descritto da ogni riga"), "Ordine");
      await user.selectOptions(card("ordini.csv").getByLabelText("Codice dell'oggetto"), "numero");
      await user.selectOptions(card("ordini.csv").getByLabelText("Aggiungi una data"), "creato");
      await user.type(card("ordini.csv").getByLabelText("Attività"), "Crea ordine");
      // 05/01/2026 è gennaio o maggio: lo dice il consulente.
      expect(screen.getByText("ordini.csv: formato di «creato»")).toBeInTheDocument();
      await user.selectOptions(card("ordini.csv").getByLabelText("Formato di «creato»"), "%d/%m/%Y");

      await user.click(screen.getByText("fatture.csv", { selector: "strong" }));
      await user.selectOptions(card("fatture.csv").getByLabelText("Aggiungi un oggetto collegato"), "ordine");
      await user.clear(card("fatture.csv").getByLabelText("Nome"));
      await user.type(card("fatture.csv").getByLabelText("Nome"), "ordine");
      expect(screen.getByText(/di cui si conosce solo il codice: ordine/)).toBeInTheDocument();
      await user.clear(card("fatture.csv").getByLabelText("Nome"));
      await user.type(card("fatture.csv").getByLabelText("Nome"), "Ordine");
      await user.selectOptions(card("fatture.csv").getByLabelText("Aggiungi una data"), "emessa");
      await user.type(card("fatture.csv").getByLabelText("Attività"), "Emetti fattura");
      await user.click(save);

      expect(await screen.findByText("ordini e un'altra tabella.zip")).toBeInTheDocument();
      const sent = calls("POST", "/v1/workspace/processes/acquisti/event-log-tables")[0][1] as { body: FormData };
      expect(sent.body.getAll("files")).toHaveLength(2);
      expect(JSON.parse(sent.body.get("choices") as string)).toEqual({
        tables: [
          { file: "ordini.csv", sheet: null, type: "Ordine", id: "numero", line: null, links: [], events: [{ column: "creato", activity: "Crea ordine", activity_column: null }], resource: null, attributes: [], dates: { creato: "%d/%m/%Y" } },
          { file: "fatture.csv", sheet: null, type: null, id: null, line: null, links: [{ column: "ordine", line: null, type: "Ordine" }], events: [{ column: "emessa", activity: "Emetti fattura", activity_column: null }], resource: null, attributes: [], dates: { emessa: "%d/%m/%Y" } },
        ],
        timezone: "Europe/Rome",
        numbers: { decimal: ".", thousands: "" },
      });
    });

    it("riparte dai collegamenti salvati e non rispedisce i file", async () => {
      const choices = {
        tables: [{ file: "ordini.csv", sheet: null, type: "Ordine", id: "numero", line: null, links: [], events: [{ column: "creato", activity: "Crea ordine", activity_column: null }], resource: null, attributes: [], dates: { creato: "%d/%m/%Y" } }],
        timezone: "UTC", numbers: { decimal: ",", thousands: "." },
      };
      routes({
        "GET /v1/workspace/processes/acquisti/event-logs": [LINKED],
        "GET /v1/workspace/event-logs/elog_9/preview": linkedPreview,
        "GET /v1/workspace/event-logs/elog_9/tables/relations": [PROVEN[0]],
        "GET /v1/workspace/event-logs/elog_9/tables": { tables: [TABLES[0]], choices },
        "POST /v1/workspace/event-logs/elog_9/tables": { ...LINKED, created: false, preview: linkedPreview },
      });
      const user = userEvent.setup();
      renderPanel();
      await user.click(await screen.findByRole("button", { name: /^ordini e un'altra/ }));
      await user.click(await screen.findByRole("button", { name: "Rivedi i collegamenti" }));
      expect(await screen.findByLabelText("Attività")).toHaveValue("Crea ordine");
      await user.click(screen.getByRole("button", { name: "Collega e continua" }));
      await waitFor(() => expect(calls("POST", "/v1/workspace/event-logs/elog_9/tables")).toHaveLength(1));
      expect((calls("POST", "/v1/workspace/event-logs/elog_9/tables")[0][1] as { body: unknown }).body).toEqual(choices);
    });

    it("ferma i file che non sono tabelle prima di spedirli", async () => {
      routes();
      renderPanel();
      await userEvent.setup().upload(await screen.findByLabelText("File dell'event log"), [file("ordini.csv"), file("log.xes")]);
      expect(await screen.findByText(/servono solo tabelle CSV o Excel/)).toBeInTheDocument();
      expect(calls("POST", "/v1/workspace/event-log-tables/columns")).toHaveLength(0);
    });
  });

  describe("un Excel", () => {
    const excel = (name = "erp.xlsx") => new File(["PK"], name);
    const SHEETS = [
      { file: "erp.xlsx", sheet: "Ordini", columns: ["Ordine", "Creato"], sample_rows: [["O1", "2026-01-05"]] },
      { file: "erp.xlsx", sheet: "Note", columns: ["Voce", "Testo"], sample_rows: [["a", "b"]] },
    ];
    const SAVED = { ...LOG, id: "elog_4", name: "erp.xlsx", format: "xlsx", delimiter: null, sheet: "Ordini", byte_size: 5 * MB, stored_size: 5 * MB };
    const post = "POST /v1/workspace/processes/acquisti/event-logs";
    const saved = { [post]: { ...SAVED, created: true, preview: PREVIEW }, "GET /v1/workspace/processes/acquisti/event-logs": [SAVED], "GET /v1/workspace/event-logs/elog_4/preview": { ...PREVIEW, format: "xlsx", delimiter: null } };

    it("con un foglio solo si carica come un CSV", async () => {
      routes({ ...saved, "POST /v1/workspace/event-log-tables/columns": [{ ...SHEETS[0], sheet: null }] });
      renderPanel();
      await userEvent.setup().upload(await screen.findByLabelText("File dell'event log"), excel());
      expect(await screen.findByRole("heading", { name: "Colonne" })).toBeInTheDocument();
      const { body } = calls("POST", "/v1/workspace/processes/acquisti/event-logs")[0][1] as { body: FormData };
      expect(body.get("sheet")).toBeNull();
      expect(screen.getByText("File di 5 MB.")).toBeInTheDocument();
      expect(screen.queryByText(/Separatore/)).not.toBeInTheDocument();
    });

    it("con più fogli il consulente sceglie quello con gli eventi", async () => {
      routes({ ...saved, "POST /v1/workspace/event-log-tables/columns": SHEETS });
      const user = userEvent.setup();
      renderPanel();
      await user.upload(await screen.findByLabelText("File dell'event log"), excel());
      expect(await screen.findByText("2 fogli con dati")).toBeInTheDocument();
      expect(calls("POST", "/v1/workspace/processes/acquisti/event-logs")).toHaveLength(0);
      await user.click(screen.getByRole("button", { name: "Analizza il foglio Ordini" }));
      await waitFor(() => expect(calls("POST", "/v1/workspace/processes/acquisti/event-logs")).toHaveLength(1));
      expect((calls("POST", "/v1/workspace/processes/acquisti/event-logs")[0][1] as { body: FormData }).body.get("sheet")).toBe("Ordini");
    });

    it("oppure collega i fogli, lasciando fuori quelli che non servono", async () => {
      routes({
        "POST /v1/workspace/event-log-tables/columns": SHEETS,
        "POST /v1/workspace/event-log-tables/relations": SHEETS.map(({ file, sheet }) => ({ file, sheet, key: null, relations: [] })),
        "POST /v1/workspace/processes/acquisti/event-log-tables": { ...SAVED, format: "linked-tables", created: true, preview: PREVIEW },
      });
      const user = userEvent.setup();
      renderPanel();
      await user.upload(await screen.findByLabelText("File dell'event log"), excel());
      await user.click(await screen.findByRole("button", { name: "Collega i fogli" }));
      const card = (await screen.findByText("erp.xlsx · Ordini", { selector: "strong" })).closest("details")!;
      await user.type(within(card).getByLabelText("Oggetto descritto da ogni riga"), "Ordine");
      await user.selectOptions(within(card).getByLabelText("Codice dell'oggetto"), "Ordine");
      await user.selectOptions(within(card).getByLabelText("Aggiungi una data"), "Creato");
      await user.type(within(card).getByLabelText("Attività"), "Crea ordine");
      expect(screen.getByRole("button", { name: "Collega e continua" })).toBeDisabled();
      const notes = screen.getByText("erp.xlsx · Note", { selector: "strong" });
      await user.click(notes);
      await user.click(within(notes.closest("details")!).getByLabelText("Includi nel log"));
      await user.click(screen.getByRole("button", { name: "Collega e continua" }));
      await waitFor(() => expect(calls("POST", "/v1/workspace/processes/acquisti/event-log-tables")).toHaveLength(1));
      const { body } = calls("POST", "/v1/workspace/processes/acquisti/event-log-tables")[0][1] as { body: FormData };
      expect(body.getAll("files")).toHaveLength(1);
      expect(JSON.parse(body.get("choices") as string).tables).toMatchObject([{ file: "erp.xlsx", sheet: "Ordini" }]);
    });

    it("un file scelto dopo non lascia a schermo i fogli di quello prima", async () => {
      routes({ ...saved, "POST /v1/workspace/event-log-tables/columns": SHEETS });
      const user = userEvent.setup();
      renderPanel();
      const input = await screen.findByLabelText("File dell'event log");
      await user.upload(input, excel());
      expect(await screen.findByText("2 fogli con dati")).toBeInTheDocument();
      routes({ "POST /v1/workspace/event-log-tables/columns": [{ ...SHEETS[0], file: "altro.xlsx", sheet: null }] });
      await user.upload(input, excel("altro.xlsx"));
      expect(await screen.findByText("Il file non è stato caricato")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Analizza il foglio/ })).not.toBeInTheDocument();
    });

    it("compresso si apre per sceglierne il foglio", async () => {
      const bytes = new Uint8Array(gzipSync("PK"));
      // jsdom non ha `File.stream`.
      const packed = Object.assign(new File([bytes], "erp.xlsx.gz"), { stream: () => new Response(bytes).body });
      routes({ ...saved, "POST /v1/workspace/event-log-tables/columns": SHEETS });
      renderPanel();
      await userEvent.setup().upload(await screen.findByLabelText("File dell'event log"), packed);
      expect(await screen.findByText("2 fogli con dati")).toBeInTheDocument();
      const sent = (calls("POST", "/v1/workspace/event-log-tables/columns")[0][1] as { body: FormData }).body.get("files") as File;
      expect([sent.name, sent.size]).toEqual(["erp.xlsx", 2]);
    });

    it("due fogli dello stesso file si distinguono nell'elenco", async () => {
      routes({ "GET /v1/workspace/processes/acquisti/event-logs": [SAVED, { ...SAVED, id: "elog_9", sheet: "2025" }] });
      renderPanel();
      expect(await screen.findByRole("button", { name: "Elimina erp.xlsx · Ordini" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Elimina erp.xlsx · 2025" })).toBeInTheDocument();
    });
  });

  it("dice quanto pesa il file e quanto occupa conservato", async () => {
    routes({ "GET /v1/workspace/processes/acquisti/event-logs": [{ ...LOG, byte_size: 729 * MB, stored_size: 14.4 * MB }] });
    renderPanel();
    await userEvent.setup().click(await screen.findByRole("button", { name: /^erp\.csv/ }));
    expect(await screen.findByText("File di 729 MB, conservato in 14,4 MB. Il contenuto è identico all'originale.")).toBeInTheDocument();
  });

  it("usa in questo processo il log di un altro processo del progetto", async () => {
    const other = { ...LOG, id: "elog_5", process_id: "fatture", name: "fatture.json", format: "ocel-json", content_hash: "bb" };
    routes({
      "GET /v1/workspace/projects/p2p/event-logs": [LOG, other, { ...other, id: "elog_6", process_id: "resi" }],
      "GET /v1/workspace/clients/acme/processes": [],
      "POST /v1/workspace/processes/acquisti/event-logs/shared": { ...other, id: "elog_7", process_id: "acquisti" },
    });
    renderPanel();
    await userEvent.setup().click(await screen.findByRole("button", { name: "Usa «fatture.json» in questo processo" }));
    await waitFor(() => expect(calls("POST", "/v1/workspace/processes/acquisti/event-logs/shared")).toHaveLength(1));
    expect((calls("POST", "/v1/workspace/processes/acquisti/event-logs/shared")[0][1] as { body: unknown }).body).toEqual({ event_log_id: "elog_5" });
    // Anche l'elenco del progetto, che vedono gli altri processi, si rilegge.
    await waitFor(() => expect(calls("GET", "/v1/workspace/projects/p2p/event-logs").length).toBeGreaterThan(1));
  });
});
