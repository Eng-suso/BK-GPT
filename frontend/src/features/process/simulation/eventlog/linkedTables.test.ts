import { describe, expect, it } from "vitest";

import type { TableRelations } from "./eventLogTypes";
import { acceptRelation, changeTable, linkedIssues, needsLine, newDraft, openRelations, savedDraft, toLinkedTables, withProven } from "./linkedTables";

const table = (file: string, ...columns: string[]) => ({ file, sheet: null, columns, sample_rows: [] });
const key = (certain: boolean, ...columns: string[]) => ({ columns, certain, repeated: 0, conflicting: 0, examples: [], without_code: 0 });
const relation = (target: number, doubt: TableRelations["relations"][number]["doubt"], ...columns: string[]) => ({ columns, target, rows: 10, missing_rows: 0, examples: [], many: true, doubt });

const DRAFT = newDraft([table("ordini_2026.csv", "numero"), table("righe.csv", "ordine", "riga"), table("prelievi.csv", "ordine", "riga", "chi")]);
const FOUND: TableRelations[] = [
  { file: "ordini_2026.csv", key: key(true, "numero"), relations: [] },
  { file: "righe.csv", key: key(true, "ordine", "riga"), relations: [relation(0, null, "ordine")] },
  { file: "prelievi.csv", key: key(false, "chi"), relations: [relation(0, null, "ordine"), relation(1, null, "ordine", "riga"), relation(0, "several", "chi"), relation(1, "several", "chi")] },
];

describe("i collegamenti trovati nei dati", () => {
  it("compila solo quello che è dimostrato", () => {
    const [orders, lines, picked] = withProven(DRAFT, FOUND).tables;
    expect([orders.type, orders.id, orders.line]).toEqual(["Ordini 2026", "numero", ""]);
    expect([lines.type, lines.id, lines.line]).toEqual(["Righe", "ordine", "riga"]);
    expect([picked.type, picked.id]).toEqual(["", ""]);
    expect(picked.links).toEqual([{ column: "ordine", line: "", name: "Ordini 2026", target: 0 }, { column: "ordine", line: "riga", name: "Righe", target: 1 }]);
    expect(openRelations(picked, FOUND[2]).map((group) => group.map((one) => one.target))).toEqual([[0, 1]]);
  });

  it("non cambia quello che il consulente ha già scelto", () => {
    const chosen = changeTable(DRAFT, 0, { type: "Ordine", id: "altro" });
    const filled = withProven(chosen, FOUND);
    expect([filled.tables[0].type, filled.tables[0].id]).toEqual(["Ordine", "altro"]);
    expect(filled.tables[1].links[0].name).toBe("Ordine");
  });

  it("il collegamento segue il nome del suo oggetto, anche passando dal vuoto", () => {
    const renamed = changeTable(changeTable(withProven(DRAFT, FOUND), 0, { type: "" }), 0, { type: "Ordine" });
    expect(renamed.tables[1].links[0].name).toBe("Ordine");
    // Con un altro nome scritto a mano è un altro oggetto.
    const apart = changeTable(renamed, 1, { links: [{ ...renamed.tables[1].links[0], name: "Commessa" }] });
    expect(changeTable(apart, 0, { type: "Ordini" }).tables[1].links[0].name).toBe("Commessa");
  });

  it("un collegamento scelto prende anche il codice dell'altra tabella", () => {
    const linked = acceptRelation(DRAFT, 2, FOUND[2].relations[1], FOUND);
    expect([linked.tables[1].type, linked.tables[1].id, linked.tables[1].line]).toEqual(["Righe", "ordine", "riga"]);
    expect(acceptRelation(linked, 2, FOUND[2].relations[1], FOUND)).toBe(linked);
  });

  it("chiede il numero di riga da tutte e due le parti", () => {
    const linked = withProven(DRAFT, FOUND);
    const half = changeTable(linked, 1, { line: "" });
    expect(needsLine(half.tables[2].links[1], half)).toBe(true);
    expect(linkedIssues(half)).toContainEqual({ file: "prelievi.csv", missing: "linkLine", column: "ordine" });
    expect(linkedIssues(linked).some((issue) => issue.missing === "linkLine")).toBe(false);
  });

  it("due Excel con un foglio dello stesso nome restano due oggetti, ognuno con i suoi collegamenti", () => {
    const sheet = (file: string, name: string, ...columns: string[]) => ({ ...table(file, ...columns), sheet: name });
    const draft = newDraft([sheet("nord.xlsx", "GENNAIO", "ordine"), sheet("nord.xlsx", "consegne", "rif"), sheet("sud.xlsx", "GENNAIO", "ordine"), sheet("sud.xlsx", "consegne", "rif")]);
    const about = (target: number, ...links: TableRelations["relations"]) => ({ file: "", key: key(true, target < 0 ? "ordine" : "rif"), relations: links });
    const filled = withProven(draft, [about(-1), about(0, relation(0, null, "rif")), about(-1), about(2, relation(2, null, "rif"))]);
    expect(filled.tables.map((one) => one.type)).toEqual(["GENNAIO", "Consegne", "GENNAIO (sud)", "Consegne (sud)"]);
    expect(filled.tables[3].links[0]).toMatchObject({ name: "GENNAIO (sud)", target: 2 });
    // Anche se il consulente dà alle due lo stesso nome e poi lo cambia.
    const same = changeTable(filled, 2, { type: "GENNAIO" });
    const touched = changeTable(same, 3, { links: [...same.tables[3].links] });
    expect(changeTable(touched, 2, { type: "Ordine sud" }).tables[3].links[0].name).toBe("Ordine sud");
  });

  it("si salva e si riapre uguale", () => {
    const linked = changeTable(withProven(DRAFT, FOUND), 0, { events: [{ column: "numero", activity: "Crea", activityColumn: "" }] });
    const choices = toLinkedTables(linked);
    expect(choices.tables[2].links).toEqual([{ column: "ordine", line: null, type: "Ordini 2026" }, { column: "ordine", line: "riga", type: "Righe" }]);
    expect(toLinkedTables(savedDraft({ tables: DRAFT.tables.map(({ file, sheet, columns, sample_rows }) => ({ file, sheet, columns, sample_rows })), choices }))).toEqual(choices);
  });
});
