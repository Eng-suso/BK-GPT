import { describe, expect, it } from "vitest";

import { automaticMapping, looksLikeEventLog } from "./eventLogIntake";

const file = (name: string, text: string) => new File([text], name);

describe("un event log caricato dalle Fonti", () => {
  it("si riconosce da caso, attività e momento, con qualunque separatore", async () => {
    expect(await looksLikeEventLog(file("erp.csv", "case_id;activity;end\n1;Paga;2026-01-05T09:00:00"))).toBe(true);
    expect(await looksLikeEventLog(file("erp.csv", '\uFEFF"case:concept:name","concept:name","time:timestamp"\r\n1,Paga,x'))).toBe(true);
    expect(await looksLikeEventLog(file("processo.xes", "<log/>"))).toBe(true);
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
});
