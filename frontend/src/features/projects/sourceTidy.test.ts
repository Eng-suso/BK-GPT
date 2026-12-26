import { describe, expect, it } from "vitest";

import { isDate, isSheet, readTyped, showValue, tidyFileName } from "./sourceTidy";

describe("i valori della tabella ordinata", () => {
  it.each([
    ["2,5", "it", "2.5"], ["2.5", "it", "2.5"], ["1.200", "it", "1200"], ["1.200,50", "it", "1200.50"], ["-3", "it", "-3"],
    ["1,200.5", "en", "1200.5"], ["2.5", "en", "2.5"], ["1,200", "en", "1200"], [" 7 ", "it", "7"],
    ["due", "it", null], ["1.2.3", "it", null], ["1e9", "it", null], ["", "it", null], ["2,5,1", "it", null], ["2,5", "en", null],
    ["9".repeat(16), "it", null], ["=1+1", "it", null],
  ] as const)("«%s» in %s si legge %s", (text, lang, read) => expect(readTyped(text, lang)).toBe(read));

  it("si mostrano nella lingua di chi legge, e cio' che non e' una data o un numero resta com'e'", () => {
    expect(showValue("2026-09-07", "date", "it")).toBe("07/09/2026");
    expect(showValue("lun 7", "date", "it")).toBe("lun 7");
    expect(showValue("2.5", "number", "it")).toBe("2,5");
    expect(showValue("2.5", "number", "en")).toBe("2.5");
    expect(showValue("v. 2.5", "text", "it")).toBe("v. 2.5");
    expect(isDate("2026-02-30")).toBe(false);
  });

  it("riconosce i fogli e da' un nome al file scaricato", () => {
    expect(["a.xlsx", "B.CSV", "a.docx", "xlsx"].map(isSheet)).toEqual([true, true, false, false]);
    expect(tidyFileName("diario v1.2.xlsx", "it")).toBe("diario v1.2-riordinato.xlsx");
  });
});
