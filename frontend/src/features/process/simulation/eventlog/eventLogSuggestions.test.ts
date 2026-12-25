import { describe, expect, it } from "vitest";
import { detectDateFormat, detectNumberFormat, suggestColumns } from "./eventLogSuggestions";

describe("event log import suggestions", () => {
  it("prefills recognizable business and XES columns without guessing unknown ones", () => {
    expect(suggestColumns(["Ordine", "Attività", "Fine", "Utente"]).caseId).toEqual(["Ordine"]);
    expect(suggestColumns(["case:concept:name", "concept:name", "time:timestamp", "lifecycle:transition"]).timeShape).toBe("transition");
    expect(suggestColumns(["Ordine", "Attività", "Data e ora", "Addetto"])).toMatchObject({ timestamp: "Data e ora", resource: "Addetto" });
    expect(suggestColumns(["pratica", "passo", "quando"])).toMatchObject({ caseId: ["pratica"], activity: ["passo"], timestamp: "quando", timeShape: "transition" });
    expect(suggestColumns(["Codice", "Descrizione", "Data"]).caseId).toEqual([]);
  });

  it("prefills the linked document when the file names one", () => {
    expect(suggestColumns(["Ordine", "Fattura", "Passo", "Momento"])).toMatchObject({ caseId: ["Ordine"], objects: [{ column: "Fattura", name: "Fattura" }], timestamp: "Momento" });
    expect(suggestColumns(["Ordine", "Fattura", "Consegna", "Passo"]).objects).toEqual([]);
    expect(suggestColumns(["Ordine", "Passo"]).objects).toEqual([]);
  });

  it("detects clear date formats and requests a choice for ambiguous dates", () => {
    expect(detectDateFormat(["23/11/2026 14:30", "24/11/2026 15:00"])).toEqual({ pattern: "%d/%m/%Y %H:%M", ambiguous: false });
    expect(detectDateFormat(["11/23/2026 14:30"])).toEqual({ pattern: "%m/%d/%Y %H:%M", ambiguous: false });
    expect(detectDateFormat(["03/04/2026 14:30"])).toEqual({ pattern: "", ambiguous: true });
    expect(detectDateFormat(["2026-11-23T14:30:00Z"])).toEqual({ pattern: "", ambiguous: false });
  });

  it("recognizes Italian and English numeric separators", () => {
    expect(detectNumberFormat(["1.200,50", "300,00"])).toEqual({ decimal: ",", thousands: "." });
    expect(detectNumberFormat(["1,200.50"])).toEqual({ decimal: ".", thousands: "," });
  });
});
