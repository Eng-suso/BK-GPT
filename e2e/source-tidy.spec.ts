import { readFile } from "node:fs/promises";

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type TestInfo } from "@playwright/test";

const api = "http://127.0.0.1:8000";
const projectId = "officina";
const BASE = "/v1/workspace/sources/diario/tidy";

const source = {
  id: "diario", project_id: projectId, client_id: null, process_id: null, name: "diario-produzione-2026.xlsx", type: "Excel",
  meta: "", roles: ["process_evidence"], retention: "persistent", scopes: [], status: "approved", byte_size: 24_000, acquisition_status: "done",
};
const columns = [
  { key: "c1", title: "Data", kind: "date" }, { key: "c2", title: "Ordine", kind: "text" }, { key: "c3", title: "Chi", kind: "text" },
  { key: "c4", title: "Problema", kind: "text" }, { key: "c5", title: "Ore perse", kind: "number" }, { key: "color", title: "Colore", kind: "text" },
];
type Row = { id: number; number: number; values: Record<string, string>; origins: object; doubts: Record<string, string>; removed: boolean; edited: boolean };
const at = (ref: string, text: string) => [{ ref: `'settembre 2026'!${ref}`, text }];
const diary = (): Row[] => [
  { id: 1, values: { c1: "2026-09-07", c2: "4501", c3: "Rossi", c4: "manca il disegno, il cliente lo manda domani", c5: "2.5" }, doubts: {},
    origins: { c1: at("A3", "lun 7"), c2: at("B3", "Rossi chiama: manca il disegno per l'ordine 4501"), c5: at("D3", "2.5") } },
  { id: 2, values: { c1: "2026-09-09", c2: "4503", c3: "Bianchi", c4: "ordine urgente, passa davanti", color: "sfondo rosso" }, doubts: { c1: "date_completed" },
    origins: { c1: at("A6", "mer 9"), c4: at("C6", "Bianchi: ordine 4503 urgente, passa davanti") } },
  { id: 3, values: { c1: "2026-10-12", c2: "4510", c4: "tornato indietro, misure sbagliate", c5: "2" }, doubts: { c5: "number_missing" },
    origins: { c4: at("B2", "12/10 ordine 4510 tornato indietro, misure sbagliate, persa 1 ora"), c5: at("B2", "12/10 ordine 4510 tornato indietro, misure sbagliate, persa 1 ora") } },
  ...Array.from({ length: 30 }, (_, n) => ({
    id: 10 + n, values: { c1: "2026-11-02", c2: String(4600 + n), c3: "Verdi", c4: "attesa conferma del fornitore", c5: "1" }, doubts: {}, origins: { c2: at(`B${20 + n}`, String(4600 + n)) },
  })),
].map((row, index) => ({ ...row, number: index + 1, removed: false, edited: false }) as Row);

/** Il backend della prova: la coda finisce alla seconda lettura, le correzioni restano. Con `tidied` la tabella c'e' gia'. */
async function open(page: Page, info: TestInfo, { tidied = false } = {}) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  let status = tidied ? "done" : "none";
  let reads = 0;
  let rows: Row[] = tidied ? diary() : [];
  await page.addInitScript(() => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
  });
  await page.route(`${api}/**`, async route => {
    const request = route.request();
    const { pathname, searchParams } = new URL(request.url());
    if (pathname.startsWith(BASE)) {
      const rest = pathname.slice(BASE.length);
      const body = request.method() === "GET" ? null : request.postDataJSON();
      if (body) calls.push({ method: request.method(), path: rest, body });
      const doubtful = () => rows.filter(row => !row.removed && Object.keys(row.doubts).length);
      if (rest === "/export") return route.fulfill({ contentType: "application/octet-stream", body: "PK-tabella" });
      if (rest === "" && body) status = "pending";
      if (rest === "") {
        if (!body && status === "pending" && (reads += 1) > 1) [status, rows] = ["done", diary()];
        const doubts: Record<string, number> = {};
        doubtful().forEach(row => Object.values(row.doubts).forEach(doubt => { doubts[doubt] = (doubts[doubt] ?? 0) + 1; }));
        return route.fulfill({ status: body ? 202 : 200, json: {
          available: true, status, paused: false, error: null, titles: [], columns: status === "done" ? columns : [], rows: rows.filter(row => !row.removed).length,
          removed: rows.filter(row => row.removed).length, to_check: doubtful().length, doubts, edited: 0, unplaced: rows.length ? 2 : 0, left_out: 0, updated_at: null,
        } });
      }
      if (rest === "/unplaced") return route.fulfill({ json: { total: 2, cells: [...at("A1", "Diario produzione"), ...at("C6#commento", "sentire il commerciale")] } });
      if (rest === "/rows" && !body) {
        const only = searchParams.get("only");
        const found = only === "to_check" ? doubtful() : rows.filter(row => row.removed === (only === "removed"));
        const from = Number(searchParams.get("offset"));
        return route.fulfill({ json: { total: found.length, rows: found.slice(from, from + Number(searchParams.get("limit"))) } });
      }
      const row = rows.find(one => one.id === Number(rest.split("/")[2]));
      if (rest.endsWith("/removed")) row!.removed = body.removed;
      else if (row) Object.assign(row, { values: { ...row.values, ...body.values }, doubts: {}, edited: true });
      else if (rest === "/confirm") rows.forEach(one => { one.doubts = Object.fromEntries(Object.entries(one.doubts).filter(([, doubt]) => doubt !== body.doubt)); });
      return route.fulfill({ status: 204 });
    }
    if (pathname === `/v1/workspace/projects/${projectId}/sources`) return route.fulfill({ json: [source] });
    if (pathname === `/v1/workspace/projects/${projectId}`) return route.fulfill({ json: {
      id: projectId, name: "Produzione", client_id: "demo", client: "Azienda demo", status: "In corso", phase: "AS-IS", progress: 50, processes: 0,
      objective: "", next_step: "", process_items: [], milestones: [], open_issues: [], deliverables: [],
    } });
    return route.fulfill({ json: [] });
  });
  if (info.project.name === "chromium") await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto(`/projects/${projectId}?tab=sources`);
  await page.getByRole("button", { name: /diario-produzione/ }).first().click({ timeout: 40_000 });
  return { card: page.getByRole("dialog", { name: /diario-produzione/ }), calls };
}

async function accessible(page: Page) {
  const found = await new AxeBuilder({ page }).include('[role="dialog"]').withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(found.violations.map(one => `${one.id}: ${one.nodes.map(node => node.html).join(" | ")}`)).toEqual([]);
}

const shooting = (page: Page, info: TestInfo) => (name: string) =>
  page.screenshot({ path: info.outputPath(`${name}.png`), animations: "disabled" });

// Tre prove e non una: su webkit il percorso intero arrivava al limite di tempo.
test("a diary becomes a table with the columns that were asked for", async ({ page }, info) => {
  const shot = shooting(page, info);
  const { card, calls } = await open(page, info);
  await card.getByRole("button", { name: "Riordina in tabella" }).click();
  const ask = page.getByRole("dialog", { name: "Riordina in tabella" });
  await ask.getByRole("button", { name: "Aggiungi colonna" }).click();
  await ask.getByRole("textbox").fill("Ore perse");
  await shot("riordina-richiesta");
  await ask.getByRole("button", { name: "Riordina", exact: true }).click();
  await expect(card.getByText("33 righe")).toBeVisible({ timeout: 15_000 });
  await expect(card.getByText("2 da verificare")).toBeVisible();
  await card.getByRole("button", { name: "Apri tabella" }).scrollIntoViewIfNeeded();
  await shot("riordina-scheda");

  await card.getByRole("button", { name: "Apri tabella" }).click();
  const table = page.getByRole("dialog", { name: "Tabella ordinata" });
  await expect(table.getByText("07/09/2026")).toBeVisible();
  await expect(table.getByText("sfondo rosso")).toBeAttached();
  await accessible(page);
  await shot("riordina-tabella");
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await table.getByRole("button", { name: "2", exact: true }).click();
  await expect(table.getByText("4629")).toBeVisible();
  expect(calls).toEqual([{ method: "POST", path: "", body: { titles: ["Ore perse"] } }]);
});

test("values to check are confirmed by reason or corrected in their row", async ({ page }, info) => {
  const shot = shooting(page, info);
  const { card, calls } = await open(page, info, { tidied: true });
  await card.getByRole("button", { name: "Apri tabella" }).click();
  const table = page.getByRole("dialog", { name: "Tabella ordinata" });

  // Da verificare: una data confermata per motivo, un numero corretto nella sua riga.
  await table.getByRole("combobox", { name: "Righe mostrate" }).click();
  await page.getByRole("option", { name: "Da verificare (2)" }).click();
  await expect(table.getByText("Numero non presente nella cella", { exact: true })).toBeVisible();
  await shot("riordina-verifica");
  await table.getByRole("button", { name: "Conferma tutti: Mese o anno dedotti" }).click();
  await expect(table.getByText("4503")).toBeHidden();
  await table.getByText("4510").click();
  const row = page.getByRole("dialog", { name: "Riga 3" });
  await row.getByLabel("Ore perse").fill("1,5");
  await row.getByLabel("Ore perse").scrollIntoViewIfNeeded();
  await accessible(page);
  await shot("riordina-riga");
  await row.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(table.getByText("Nessun valore da verificare.")).toBeVisible();
  expect(calls).toEqual([
    { method: "POST", path: "/confirm", body: { doubt: "date_completed" } },
    { method: "PUT", path: "/rows/3", body: { values: { c1: "2026-10-12", c2: "4510", c3: "", c4: "tornato indietro, misure sbagliate", c5: "1.5", color: "" } } },
  ]);
});

test("cells left out are listed and the table is downloaded", async ({ page }, info) => {
  const { card } = await open(page, info, { tidied: true });
  await card.getByRole("button", { name: "Apri tabella" }).click();
  const table = page.getByRole("dialog", { name: "Tabella ordinata" });
  await table.getByRole("combobox", { name: "Righe mostrate" }).click();
  await page.getByRole("option", { name: "Celle non riportate (2)" }).click();
  await expect(table.getByText("sentire il commerciale")).toBeVisible();
  const [file] = await Promise.all([page.waitForEvent("download"), table.getByRole("button", { name: "Scarica Excel" }).click()]);
  expect(file.suggestedFilename()).toBe("diario-produzione-2026-riordinato.xlsx");
  expect(await readFile(await file.path(), "utf8")).toBe("PK-tabella");
});

test("a removed row can be restored, all from the keyboard", async ({ page }, info) => {
  const { card, calls } = await open(page, info);
  await card.getByRole("button", { name: "Riordina in tabella" }).click();
  await page.getByRole("button", { name: "Riordina", exact: true }).click();
  await card.getByRole("button", { name: "Apri tabella" }).click({ timeout: 15_000 });
  const table = page.getByRole("dialog", { name: "Tabella ordinata" });
  const first = table.getByRole("row").filter({ hasText: "4501" });
  await first.focus();
  await page.keyboard.press("Enter");
  await page.getByRole("dialog", { name: "Riga 1" }).getByRole("button", { name: "Rimuovi riga" }).press("Enter");
  await expect(first).toBeHidden();
  await table.getByRole("combobox", { name: "Righe mostrate" }).click();
  await page.getByRole("option", { name: "Rimosse (1)" }).click();
  await table.getByRole("button", { name: /^Ripristina: / }).press("Enter");
  await expect(table.getByText("Nessuna riga rimossa.")).toBeVisible();
  expect(calls.slice(1)).toEqual([
    { method: "PUT", path: "/rows/1/removed", body: { removed: true } }, { method: "PUT", path: "/rows/1/removed", body: { removed: false } },
  ]);
});
