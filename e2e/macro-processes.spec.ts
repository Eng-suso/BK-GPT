import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const api = "http://127.0.0.1:8000";
const processes = [["richiesta", "Registrare la richiesta", "Acquisti"], ["ordine", "Emettere l’ordine", "Acquisti"], ["fattura", "Registrare la fattura", "Amministrazione"]]
  .map(([id, name, area]) => ({ id, name, process_area: area, owner: area, project_id: "acquisti", bpmn_model_id: `${id}-bpmn`, stage: "AS-IS", status: "Bozza", readiness: 0, macro_processes: [] as string[], project_name: "Acquisti" }));

type Macro = { id: string; client_id: string; parent_id: string | null; level: number; name: string; owner: string; framework_code: null; process_ids: string[] };

test("the consultant builds a macroprocess, puts one inside another and orders the work", async ({ page }, info) => {
  let macros: Macro[] = [];
  const sent: unknown[] = [];
  // Come il backend: ogni processo dice i nomi dei macroprocessi in cui sta.
  const withMacros = () => processes.map(process => ({ ...process, macro_processes: macros.filter(macro => macro.process_ids.includes(process.id)).map(macro => macro.name) }));
  await page.addInitScript(() => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
  });
  await page.route(`${api}/**`, async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const one = macros.find(macro => path === `/v1/workspace/macro-processes/${macro.id}`);
    if (request.method() !== "GET" && path.includes("macro-processes")) sent.push(request.postDataJSON());
    if (one && request.method() === "DELETE") {
      macros = macros.filter(macro => macro !== one).map(macro => macro.parent_id === one.id ? { ...macro, parent_id: null, level: 0 } : macro);
      return route.fulfill({ status: 204 });
    }
    if (one) return route.fulfill({ json: Object.assign(one, request.postDataJSON()) });
    if (path === "/v1/workspace/clients/demo/macro-processes") {
      if (request.method() === "GET") return route.fulfill({ json: macros });
      const { position: _place, ...fields } = request.postDataJSON();
      const made = { id: `m${sent.length}`, client_id: "demo", framework_code: null, level: fields.parent_id ? 1 : 0, ...fields };
      macros.push(made);
      return route.fulfill({ status: 201, json: made });
    }
    if (path.endsWith("/map-layout")) return route.fulfill({ json: { views: {} } });
    if (path === "/v1/workspace/clients/demo/processes") return route.fulfill({ json: withMacros() });
    if (path === "/v1/workspace/projects/acquisti") return route.fulfill({ json: {
      id: "acquisti", client_id: "demo", client: "Rossi Spa", name: "Acquisti", phase: "AS-IS", status: "In corso", progress: 0, processes: 3,
      objective: "", next_step: "", process_items: processes, milestones: [], open_issues: [], deliverables: [],
    } });
    return route.fulfill({ json: [] });
  });
  if (info.project.name === "chromium") await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/projects/acquisti");
  const landscape = page.getByRole("region", { name: "Mappa dei processi aziendali" });
  await landscape.getByRole("tab", { name: "Macroprocessi", exact: true }).click({ timeout: 40_000 });
  const board = landscape.getByRole("region", { name: "Macroprocessi" });
  const box = (name: string) => board.getByRole("group", { name, exact: true });
  await expect(box("Processi autonomi")).toBeVisible();

  const dialog = page.getByRole("dialog");
  const add = async (name: string) => {
    await dialog.getByRole("combobox", { name: "Aggiungi un processo…" }).click();
    await page.getByRole("option", { name }).click();
    // Con la tastiera si resta sul menu, pronti ad aggiungerne un altro.
    await expect(dialog.getByRole("combobox", { name: "Aggiungi un processo…" })).toBeFocused();
    await expect(dialog.getByRole("combobox", { name: "Aggiungi un processo…" })).toHaveText("Aggiungi un processo…");
  };
  await landscape.getByRole("button", { name: "Nuovo macroprocesso" }).click();
  await dialog.getByRole("button", { name: "Crea macroprocesso" }).click();
  await expect(dialog.getByText("Scrivi il nome del macroprocesso.")).toBeVisible();
  await dialog.getByLabel("Nome").fill("Dalla richiesta al pagamento");
  await dialog.getByLabel("Responsabile").fill("Anna Bianchi");
  await expect(dialog.getByText("Scrivi il nome del macroprocesso.")).toHaveCount(0);
  await add("Emettere l’ordine");
  await add("Registrare la richiesta");
  await dialog.getByRole("button", { name: "Sposta su Registrare la richiesta" }).click();
  expect((await new AxeBuilder({ page }).include("[role=dialog]").analyze()).violations).toEqual([]);
  await page.screenshot({ path: info.outputPath("1-finestra.png"), animations: "disabled", scale: "css" });
  await dialog.getByRole("button", { name: "Crea macroprocesso" }).click();

  await expect(box("Dalla richiesta al pagamento")).toContainText("Anna Bianchi");
  const request = board.getByRole("button", { name: "Registrare la richiesta", exact: true });
  const order = board.getByRole("button", { name: "Emettere l’ordine", exact: true });
  await expect(request).toContainText("1 · Acquisti");
  await expect(order).toContainText("2 · Acquisti");
  expect((await request.boundingBox())!.y).toBeLessThan((await order.boundingBox())!.y);

  await landscape.getByRole("button", { name: "Nuovo macroprocesso" }).click();
  await dialog.getByLabel("Nome").fill("Controllo delle fatture");
  await dialog.getByLabel("Responsabile").fill("Marco Verdi");
  await dialog.getByRole("combobox", { name: "Fa parte di" }).click();
  await page.getByRole("option", { name: "Dalla richiesta al pagamento" }).click();
  await dialog.getByRole("button", { name: "Crea macroprocesso" }).click();
  // Anche vuoto si vede, e dice di che cosa fa parte.
  await expect(box("Controllo delle fatture")).toContainText("Marco Verdi · in «Dalla richiesta al pagamento»");
  expect((await new AxeBuilder({ page }).include(".board").analyze()).violations).toEqual([]);
  await board.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("2-lavagna.png"), animations: "disabled", scale: "css" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);

  // Si manda solo cio' che cambia; un macroprocesso non puo' stare dentro uno che contiene.
  const edit = board.getByRole("button", { name: "Modifica Dalla richiesta al pagamento" });
  await edit.press("Enter");
  await dialog.getByRole("combobox", { name: "Fa parte di" }).click();
  await expect(page.getByRole("option")).toHaveText(["Nessuno: sta da solo"]);
  await page.keyboard.press("Escape");
  await dialog.getByLabel("Responsabile").fill("Marco Verdi");
  await dialog.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(box("Dalla richiesta al pagamento")).toContainText("Marco Verdi");
  expect(sent.at(-1)).toEqual({ owner: "Marco Verdi" });

  await edit.press("Enter");
  await dialog.getByRole("button", { name: "Elimina macroprocesso" }).click();
  await expect(page.getByText("I processi restano.", { exact: false })).toBeVisible();
  await page.getByRole("dialog", { name: /Eliminare/ }).getByRole("button", { name: "Elimina macroprocesso" }).click();
  await expect(box("Dalla richiesta al pagamento")).toHaveCount(0);
  await expect(box("Controllo delle fatture")).toBeVisible();
});
