import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "./eventLogApi";
import { automaticMapping, intakeEventLog, looksLikeEventLog } from "./eventLogIntake";

const file = (name: string, text: string) => new File([text], name);

vi.mock("./eventLogApi", async (original) => ({ ...await original<typeof api>(), uploadEventLog: vi.fn(), fetchEventLogLimits: vi.fn(async () => undefined), fetchEventLogPreview: vi.fn(), applyEventLogMapping: vi.fn() }));

afterEach(() => vi.resetAllMocks());

describe("un event log caricato dalle Fonti", () => {
  it("si riconosce da caso, attività e momento, con qualunque separatore", async () => {
    expect(await looksLikeEventLog(file("erp.csv", "case_id;activity;end\n1;Paga;2026-01-05T09:00:00"))).toBe(true);
    expect(await looksLikeEventLog(file("erp.csv", '\uFEFF"case:concept:name","concept:name","time:timestamp"\r\n1,Paga,x'))).toBe(true);
    expect(await looksLikeEventLog(file("processo.xes", "<log/>"))).toBe(true);
    // Compressa, una tabella non è fra i documenti che si leggono: può essere solo un log.
    expect(await looksLikeEventLog(file("ordini.csv.gz", "\u001f"))).toBe(true);
  });

  it("una tabella qualunque o un documento restano documenti", async () => {
    expect(await looksLikeEventLog(file("fornitori.csv", "Codice;Ragione sociale;Città\n1;Rossi;Milano"))).toBe(false);
    expect(await looksLikeEventLog(file("note.txt", "Riunione con l'ufficio acquisti"))).toBe(false);
    expect(await looksLikeEventLog(file("activity.pdf", "case_id;activity;end"))).toBe(false);
  });

  it("si prepara da solo solo se le date hanno un significato unico", () => {
    const columns = ["case_id", "activity", "start", "end", "user"];
    expect(automaticMapping(columns, [["1", "Paga", "23/11/2026 09:00", "23/11/2026 09:20", "anna"]]))
      .toMatchObject({ case_id: ["case_id"], activity: ["activity"], start: "start", end: "end", resource: "user", timestamps: { pattern: "%d/%m/%Y %H:%M" } });
    // 5 novembre o 11 maggio? Lo dice il consulente.
    expect(automaticMapping(columns, [["1", "Paga", "05/11/2026 09:00", "05/11/2026 09:20", "anna"]])).toBeNull();
    // Il giorno oltre il 12 sta solo nella colonna di inizio: basta a decidere.
    expect(automaticMapping(columns, [["1", "Paga", "28/11/2026 09:00", "01/12/2026 09:20", "anna"]])?.timestamps.pattern).toBe("%d/%m/%Y %H:%M");
    expect(automaticMapping(["a", "b"], [["1", "2"]])).toBeNull();
  });

  const uploaded = (extra: object = {}) => ({ id: "elog_1", status: "uploaded", format: "csv", job: null, row_count: 2000, columns: COLUMNS,
    preview: { columns: COLUMNS, sample_rows: [["1", "Paga", "02/03/2026 09:00"]], row_count: 2000 }, ...extra }) as never;
  const COLUMNS = ["case_id", "activity", "end"];
  const page = (day: string) => ({ columns: COLUMNS, sample_rows: [["9", "Paga", day]] }) as never;

  it("con date ambigue all'inizio legge anche più avanti nel file, e solo allora", async () => {
    vi.mocked(api.uploadEventLog).mockResolvedValue(uploaded());
    vi.mocked(api.fetchEventLogPreview).mockResolvedValue(page("16/03/2026 09:00"));
    vi.mocked(api.applyEventLogMapping).mockResolvedValue({ event_log: { id: "elog_1" } } as never);

    await intakeEventLog("p1", file("erp.csv", "x"), () => undefined);
    expect(vi.mocked(api.fetchEventLogPreview).mock.calls.map((call) => call[2])).toEqual([450, 950, 1450, 1950]);
    expect(vi.mocked(api.applyEventLogMapping).mock.calls[0][1].mapping?.timestamps.pattern).toBe("%d/%m/%Y %H:%M");
  });

  it("se nessuna riga lo chiarisce il file resta caricato, senza indovinare", async () => {
    vi.mocked(api.uploadEventLog).mockResolvedValue(uploaded());
    vi.mocked(api.fetchEventLogPreview).mockResolvedValue(page("05/03/2026 09:00"));
    expect((await intakeEventLog("p1", file("erp.csv", "x"), () => undefined)).analysis).toBeNull();
    expect(api.applyEventLogMapping).not.toHaveBeenCalled();
  });

  it("se la rilettura fallisce non è un errore di caricamento", async () => {
    vi.mocked(api.uploadEventLog).mockResolvedValue(uploaded());
    vi.mocked(api.fetchEventLogPreview).mockRejectedValue(new Error("rete"));
    expect(await intakeEventLog("p1", file("erp.csv", "x"), () => undefined)).toMatchObject({ log: { id: "elog_1" }, analysis: null });
  });

  it("lo stesso file già analizzato tiene le scelte del consulente", async () => {
    vi.mocked(api.uploadEventLog).mockResolvedValue(uploaded({ status: "mapped" }));
    await intakeEventLog("p1", file("erp.csv", "x"), () => undefined);
    expect(api.applyEventLogMapping).not.toHaveBeenCalled();
  });

  it("riconosce i log a oggetti dal nome del file, anche compressi, e lascia scegliere l'oggetto", async () => {
    for (const name of ["a.json", "a.xmlocel", "a.sqlite3", "a.json.gz"]) expect(await looksLikeEventLog(file(name, "x"))).toBe(true);
    const log = { id: "elog_1", status: "uploaded", format: "ocel-json", preview: { columns: [], sample_rows: [] } };
    vi.mocked(api.uploadEventLog).mockResolvedValue(log as never);
    expect(await intakeEventLog("acquisti", file("a.json", "{}"), () => undefined)).toEqual({ log, analysis: null });
    expect(api.applyEventLogMapping).not.toHaveBeenCalled();
  });

  it("manda un file già compresso com'è, con il nome di quello che contiene", async () => {
    const body = await api.eventLogUploadForm(file("acquisti.json.gz", "compresso"));
    expect(body.get("compression")).toBe("gzip");
    expect((body.get("file") as File).name).toBe("acquisti.json");
  });
});
