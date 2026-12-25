import { expect, test, type Page, type TestInfo } from "@playwright/test";

const api = "http://127.0.0.1:8000";
const projectId = "acquisti";
const HOUR = 3600;

const flow = (start: string, task: string, end: string) => `<b:definitions xmlns:b="http://www.omg.org/spec/BPMN/20100524/MODEL" id="D" targetNamespace="https://delir.app/demo">
  <b:process id="P"><b:startEvent id="s" name="${start}"/><b:userTask id="t" name="${task}"/><b:endEvent id="e" name="${end}"/>
  <b:sequenceFlow id="f1" sourceRef="s" targetRef="t"/><b:sequenceFlow id="f2" sourceRef="t" targetRef="e"/></b:process></b:definitions>`;
const process = (id: string, name: string, area: string, xml: string) => ({
  id, name, process_area: area, xml, owner: area, bpmn_model_id: `${id}-bpmn`, macro_processes: ["Dalla richiesta al pagamento"],
  project_id: projectId, project_name: "Acquisti", stage: "AS-IS", status: "Da validare", readiness: 80,
});
const processes = [
  process("richieste", "Richieste", "Operations", flow("Fabbisogno", "Compilare", "Richiesta pronta")),
  process("ordini", "Ordini", "Acquisti", flow("Richiesta pronta", "Ordinare", "Ordine emesso")),
  process("magazzino", "Ricezione", "Logistica", flow("Merce in arrivo", "Controllare", "Merce ricevuta")),
  process("fatture", "Fatture", "Amministrazione", flow("Merce ricevuta", "Registrare", "Fattura pagata")),
  process("audit", "Verifica fornitori", "Qualità", flow("Fattura pagata", "Verificare", "Fornitore valutato")),
];
const side = (missing = 0) => ({ cases: 1000, linked: 1000 - missing, missing, outside: 0, uncoded: 0 });
const link = (from: string, to: string, over = {}) => ({
  from_process_id: from, to_process_id: to, from_column: "Numero", to_column: "Rif. ordine", chosen: false, order: "clear", codes: 990,
  sent: side(10), received: side(), after: 940, during: 40, before: 10, wait: { cases: 940, typical: 50 * HOUR, average: 55 * HOUR, p90: 200 * HOUR }, through: null, ...over,
});

const saved = (from: string, to: string, state: string, origin = "name", missing: string[] = []) => ({ from_process_id: from, to_process_id: to, state, origin, goes_back: false, missing_events: missing });

async function open(page: Page, info: TestInfo, handoffs: ReturnType<typeof saved>[] = []) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  let separate: unknown[] = [];
  let contents: Record<string, unknown>[] = [];
  await page.addInitScript(() => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
  });
  await page.route(`${api}/**`, async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/v1/workspace/clients/demo/processes") return route.fulfill({ json: processes });
    if (path === "/v1/workspace/clients/demo/process-links") return route.fulfill({ json: {
      processes: processes.map(item => ({ process_id: item.id, state: item.id === "audit" ? "no_log" : "ready", name: item.name, columns: ["Numero", "Rif. ordine"], timezone: "Europe/Rome" })),
      links: [
        ...(separate.length ? [] : [link("richieste", "ordini")]),
        link("ordini", "magazzino"),
        link("fatture", "magazzino"),
        link("richieste", "magazzino", { through: "ordini" }),
      ],
      separate,
    } });
    if (path.endsWith("/process-handoffs")) return route.fulfill({ json: handoffs });
    if (path.includes("/process-handoffs/")) {
      const [from, to] = path.split("/").slice(-2);
      calls.push({ method: request.method(), path, body: request.postDataJSON() });
      handoffs = handoffs.filter(item => item.from_process_id !== from || item.to_process_id !== to);
      if (request.method() === "PUT") handoffs.push(saved(from, to, request.postDataJSON().state, from === "richieste" && to === "audit" ? "consultant" : "name"));
      return route.fulfill({ status: 204 });
    }
    if (path.includes("/handoff-contents")) {
      const [from, to] = path.split("/").slice(-2);
      if (request.method() === "GET") return route.fulfill({ json: contents });
      calls.push({ method: request.method(), path, body: request.postDataJSON() });
      contents = contents.filter(item => item.from_process_id !== from || item.to_process_id !== to);
      if (request.method() === "DELETE") return route.fulfill({ status: 204 });
      const saved = { ...request.postDataJSON(), from_process_id: from, to_process_id: to, updated_at: "2026-12-25T10:00:00Z" };
      contents.push(saved);
      return route.fulfill({ json: saved });
    }
    if (path.endsWith("/map-layout")) return route.fulfill({ json: { views: {} } });
    if (path.endsWith("/cases")) return route.fulfill({ json: { total: 10, cases: [
      { code: "po4501", from_case: "RIC-1", from_end: "2026-03-02T09:30:00Z", to_case: null, to_start: null },
    ] } });
    if (path.includes("/process-links/")) {
      calls.push({ method: request.method(), path, body: request.postDataJSON() });
      separate = [{ process_id: "richieste", other_process_id: "ordini" }];
      return route.fulfill({ status: 204 });
    }
    const model = processes.find(item => path.endsWith("/" + item.bpmn_model_id));
    if (model) return route.fulfill({ json: { id: model.bpmn_model_id, name: model.name, process_id: model.id, xml: model.xml } });
    if (path === `/v1/workspace/projects/${projectId}`) return route.fulfill({ json: {
      id: projectId, name: "Acquisti", client_id: "demo", client: "Azienda demo", status: "In corso", phase: "AS-IS", progress: 50, processes: processes.length,
      objective: "", next_step: "", process_items: processes, milestones: [], open_issues: [], deliverables: [],
    } });
    return route.fulfill({ json: [] });
  });
  if (info.project.name === "chromium") await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto(`/projects/${projectId}`);
  const landscape = page.getByRole("region", { name: "Mappa dei processi aziendali" });
  await expect(landscape.getByRole("tab", { name: "Interdipendenze" })).toBeVisible({ timeout: 40_000 });
  return { landscape, calls };
}

test("the arrows of the map say what the data shows", async ({ page }, info) => {
  const { landscape, calls } = await open(page, info);
  // Fra le aree: due viste nei dati, una smentita, una da verificare.
  const edges = (tone: string) => landscape.locator(`.board-link[data-tone='${tone}']`);
  await expect(edges("green")).toHaveCount(2);
  await expect(edges("red")).toHaveCount(1);
  await expect(landscape.locator(".board-link")).toHaveCount(4);
  await expect(landscape.getByText("Smentito dai dati", { exact: true })).toBeVisible();

  await landscape.getByRole("tab", { name: "Interdipendenze" }).click();
  const list = page.getByRole("region", { name: "Collegamenti fra processi" });
  await expect(list.getByRole("listitem").filter({ hasText: "Richieste" }).first()).toContainText("Confermato dai dati");
  await expect(list).toContainText("Frecce con la prova nei dati: 2 su 4.");
  await expect(list).toContainText("Un altro collegamento passa da un processo in mezzo");
  await expect(list.locator("li", { hasText: "Trovato nei dati" })).toContainText("Nessuno l’aveva disegnato");
  await expect(list.locator("li", { hasText: "Smentito dai dati" })).toContainText("di solito Fatture comincia prima di Ricezione");
  await expect(list.getByRole("link", { name: "Carica i dati di Verifica fornitori" })).toBeVisible();

  await list.getByRole("button", { name: "Vedi i casi e il codice: Richieste → Ordini" }).click();
  await list.getByRole("button", { name: /Finiti in Richieste, mai arrivati a Ordini/ }).click();
  await expect(list.getByRole("rowheader", { name: "PO4501" })).toBeVisible();
  // Niente esce dallo schermo, nemmeno sul telefono.
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await page.screenshot({ path: info.outputPath("frecce.png"), fullPage: true, animations: "disabled", scale: "css" });

  await list.getByRole("button", { name: "Cambia codice" }).click();
  await list.getByRole("button", { name: "Non sono collegati" }).click();
  await expect(list.locator("li", { hasText: "Hai indicato che i due processi non sono collegati." })).toContainText("Smentito dai dati");
  expect(calls).toEqual([{ method: "PUT", path: "/v1/workspace/clients/demo/process-links/richieste/ordini", body: {} }]);
});

test("the consultant confirms, rejects and restores a link, and it stays", async ({ page }, info) => {
  const { landscape, calls } = await open(page, info, [
    saved("audit", "richieste", "suggested", "split"),
    saved("ordini", "fatture", "suggested", "name", ["Ordine chiuso"]),
  ]);
  await landscape.getByRole("tab", { name: "Interdipendenze" }).click();
  const list = page.getByRole("region", { name: "Collegamenti fra processi" });
  await expect(list.locator("li", { hasText: "Ricavato dalla suddivisione del processo." })).toContainText("Da verificare");
  await expect(list.locator("li", { hasText: "Evento «Ordine chiuso» non più presente nei disegni" })).toContainText("Da verificare");

  await list.getByRole("button", { name: "Conferma: Fatture → Verifica fornitori" }).click();
  await expect(list.locator("li", { hasText: "Fattura pagata" })).toContainText("Confermato dal consulente");
  await expect(landscape.locator(".board-link[data-tone='blue']")).toHaveCount(1);
  await list.getByRole("button", { name: "Rifiuta: Ordini → Fatture" }).click();
  await expect(list).toContainText("Collegamento rifiutato: Ordini → Fatture.");
  expect(calls.map(({ method, body }) => [method, body])).toEqual([["PUT", { state: "confirmed" }], ["PUT", { state: "rejected" }]]);

  await page.reload();
  await landscape.getByRole("tab", { name: "Interdipendenze" }).click();
  await expect(list.locator("li", { hasText: "Fattura pagata" })).toContainText("Confermato dal consulente");
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await page.screenshot({ path: info.outputPath("collegamenti.png"), fullPage: true, animations: "disabled", scale: "css" });
  await list.getByRole("button", { name: "Ripristina: Ordini → Fatture" }).click();
  await expect(list).not.toContainText("Collegamento rifiutato");
});

test("the chain of a process tells each handoff with its proof", async ({ page }, info) => {
  await open(page, info);
  await page.goto(`/projects/${projectId}?tab=architecture`);
  await expect(page.getByRole("heading", { name: "Architettura dei processi" })).toBeVisible({ timeout: 40_000 });
  await page.getByRole("button", { name: "Apri catena", exact: true }).first().click();
  await expect(page.getByText("Confermato dai dati", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Catena di lavoro" }).locator(".board-link[data-tone='green']")).toHaveCount(1);
  await expect(page.getByText(/1000 casi di Ordini su 1000 arrivano da Richieste/)).toBeVisible();
  await page.screenshot({ path: info.outputPath("catena.png"), fullPage: true, animations: "disabled", scale: "css" });
});

test("the consultant adds a link nobody suggested, and removes it", async ({ page }, info) => {
  const { landscape, calls } = await open(page, info);
  await landscape.getByRole("tab", { name: "Interdipendenze" }).click();
  const list = page.getByRole("region", { name: "Collegamenti fra processi" });
  await list.getByRole("button", { name: "Aggiungi collegamento" }).click();
  await list.getByLabel("Processo di partenza").selectOption("Richieste");
  await list.getByLabel("Processo di arrivo").selectOption("Verifica fornitori");
  await list.getByRole("button", { name: "Aggiungi", exact: true }).click();
  const row = list.locator("li", { hasText: "Indicato dal consulente." });
  await expect(row).toContainText("Confermato dal consulente");
  await page.reload();
  await landscape.getByRole("tab", { name: "Interdipendenze" }).click();
  await list.getByRole("button", { name: "Rimuovi: Richieste → Verifica fornitori" }).click();
  await expect(row).toHaveCount(0);
  expect(calls.map(({ method }) => method)).toEqual(["PUT", "DELETE"]);
});

test("the consultant says what passes between two offices", async ({ page }, info) => {
  const { landscape, calls } = await open(page, info);
  await landscape.getByRole("tab", { name: "Interdipendenze" }).click();
  const list = page.getByRole("region", { name: "Collegamenti fra processi" });
  await list.getByRole("button", { name: "Descrivi il passaggio: Richieste → Ordini" }).click();
  const dialog = page.getByRole("dialog", { name: "Contenuto del passaggio" });
  await dialog.getByLabel("Passaggi incompleti (%)").fill("130");
  await dialog.getByLabel(/Informazione trasferita/).fill("Richiesta d’acquisto con codice articolo e quantità");
  await dialog.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(dialog.getByRole("alert")).toHaveText("I passaggi incompleti sono un numero intero da 0 a 100.");
  expect(calls).toEqual([]);
  await dialog.getByLabel("Passaggi incompleti (%)").fill("30");
  await dialog.getByLabel("Mezzo").fill("Email");
  await dialog.getByLabel("Attesa tipica").fill("1,5");
  await dialog.getByRole("combobox", { name: "Unità dell’attesa" }).click();
  await page.getByRole("option", { name: "giorni" }).click();
  await dialog.getByLabel("Note").fill("Manca spesso il codice articolo");
  await page.screenshot({ path: info.outputPath("contenuto-finestra.png"), animations: "disabled", scale: "css" });
  await dialog.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(dialog).toHaveCount(0);
  expect(calls).toEqual([{ method: "PUT", path: "/v1/workspace/clients/demo/handoff-contents/richieste/ordini", body: {
    what: "Richiesta d’acquisto con codice articolo e quantità", channel: "Email", wait_minutes: 2160, incomplete_percent: 30, note: "Manca spesso il codice articolo",
  } }]);
  await page.reload();
  await landscape.getByRole("tab", { name: "Interdipendenze" }).click();
  await expect(list.locator("li", { hasText: "Richiesta d’acquisto con codice articolo" })).toContainText("1g 12h");
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await list.locator("li", { hasText: "Richiesta d’acquisto con codice articolo" }).screenshot({ path: info.outputPath("contenuto-elenco.png"), animations: "disabled", scale: "css" });
});
