import { describe, expect, it } from "vitest";

import { briefParts, firstBrief, toBrief } from "./brief";

const wall =
  "Validare con lo sponsor evento iniziale e finale; selezionare 10-15 casi per variante; raccogliere le interviste di produzione, qualità e spedizioni";

describe("brief", () => {
  it("divide un paragrafo di azioni in voci", () => {
    expect(briefParts(wall)).toEqual([
      "Validare con lo sponsor evento iniziale e finale",
      "Selezionare 10-15 casi per variante",
      "Raccogliere le interviste di produzione, qualità e spedizioni",
    ]);
  });

  it("rispetta le righe scritte dall'agente e toglie i segni di elenco", () => {
    expect(briefParts("- Chiama lo sponsor\n2. Carica l'intervista\n")).toEqual(["Chiama lo sponsor", "Carica l'intervista"]);
  });

  it("conserva il numero che fa parte della voce", () => {
    expect(briefParts("12 fatture da raccogliere\n1) 3 interviste da fissare")).toEqual(["12 fatture da raccogliere", "3 interviste da fissare"]);
    expect(toBrief("2026 Report vendite.pdf").title).toBe("2026 Report vendite.pdf");
  });

  it("non spezza una frase corta che contiene un punto e virgola", () => {
    expect(briefParts("Chiama Rossi; poi Bianchi")).toEqual(["Chiama Rossi; poi Bianchi"]);
  });

  it("accorcia una voce lunga e conserva il testo intero", () => {
    const long = `Perimetro da chiudere: ${"dettaglio ".repeat(20)}`.trim();
    expect(toBrief(long)).toEqual({ title: "Perimetro da chiudere", detail: long });
    const flat = toBrief("parola ".repeat(40));
    expect(flat.title.length).toBeLessThanOrEqual(111);
    expect(flat.title.endsWith("…")).toBe(true);
  });

  it("regge un testo vuoto", () => {
    expect(firstBrief("")).toBe("");
  });
});
