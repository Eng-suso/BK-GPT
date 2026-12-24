import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const api = "http://127.0.0.1:8000";
const flow = (start: string, end: string) => `<b:definitions xmlns:b="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:di="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" id="D" targetNamespace="https://delir.app/demo">
  <b:process id="P"><b:startEvent id="s" name="${start}"/><b:endEvent id="e" name="${end}"/></b:process>
  <di:BPMNDiagram id="DI"><di:BPMNPlane id="PL" bpmnElement="P"><di:BPMNShape id="s_di" bpmnElement="s"><dc:Bounds x="100" y="100" width="36" height="36"/></di:BPMNShape><di:BPMNShape id="e_di" bpmnElement="e"><dc:Bounds x="300" y="100" width="36" height="36"/></di:BPMNShape></di:BPMNPlane></di:BPMNDiagram></b:definitions>`;
const process = (id: string, name: string, xml: string) => ({
  id, name, process_area: "Acquisti", xml, owner: "Anna Bianchi", bpmn_model_id: `${id}-bpmn`, macro_processes: ["Dalla richiesta al pagamento"],
  project_id: "acquisti", project_name: "Acquisti", stage: "AS-IS", status: "Da validare", readiness: 80,
});
const processes = [
  process("richieste", "Richieste", flow("Fabbisogno", "Richiesta pronta")),
  process("ordini", "Ordini", flow("Richiesta pronta", "Ordine emesso")),
  process("ricezione", "Ricezione", flow("Ordine emesso", "Merce ricevuta")),
  process("fatture", "Fatture", flow("Merce ricevuta", "Fattura pagata")),
];
const macro = (id: string, name: string, parent: string | null, ids: string[]) => ({ id, client_id: "demo", parent_id: parent, level: parent ? 1 : 0, name, owner: "Marco Verdi", framework_code: null, process_ids: ids });
const macros = [macro("p2p", "Dalla richiesta al pagamento", null, ["richieste", "ordini", "ricezione"]), macro("contabile", "Ciclo contabile", "p2p", ["fatture"])];

test("from the macroprocess into a drawing, to the next one and back to the same point", async ({ page }, info) => {
  await page.addInitScript(() => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
  });
  await page.route(`${api}/**`, async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/v1/workspace/clients") return route.fulfill({ json: [{ id: "demo", name: "Rossi Spa", sector: "", status: "Attivo", projects: 1, next_activity: "", owner: "", contact: "", processes: [], documents: [] }] });
    if (path === "/v1/workspace/clients/demo/processes") return route.fulfill({ json: processes });
    if (path === "/v1/workspace/clients/demo/macro-processes") return route.fulfill({ json: macros });
    if (path.endsWith("/process-links")) return route.fulfill({ json: { processes: [], links: [], separate: [] } });
    if (path.endsWith("/map-layout")) return route.fulfill({ json: { views: {} } });
    if (path.endsWith("/processes/ricezione/split")) return route.fulfill({ json: {
      process_id: "ricezione", name: "Ricezione", plan_version: 1, recommended: "separate", decision: null, overview_xml: null,
      phases: ["Scarico", "Controllo"].map((name, index) => ({ id: `f${index}`, name, unit: name, steps: 9 })),
      proposal: ["Scarico", "Controllo"].map((name, index) => ({ name, unit: name, phase_ids: [`f${index}`] })),
    } });
    if (path.endsWith("/split")) return route.fulfill({ json: { process_id: path.split("/").at(-2), name: "", plan_version: 0, recommended: "single", phases: [], proposal: [], decision: null, overview_xml: null } });
    const model = processes.find(item => path.endsWith("/" + item.bpmn_model_id));
    if (model) return route.fulfill({ json: { id: model.bpmn_model_id, name: model.name, process_id: model.id, xml: model.xml } });
    if (path === "/v1/workspace/projects/acquisti") return route.fulfill({ json: {
      id: "acquisti", name: "Acquisti", client_id: "demo", client: "Rossi Spa", status: "In corso", phase: "AS-IS", progress: 0, processes: 4,
      objective: "", next_step: "", process_items: processes, milestones: [], open_issues: [], deliverables: [],
    } });
    return route.fulfill({ json: [] });
  });
  if (info.project.name === "chromium") await page.setViewportSize({ width: 1440, height: 800 });
  await page.goto("/clients/demo");
  await page.getByRole("list", { name: "Macroprocessi" }).getByRole("link", { name: /^Dalla richiesta al pagamento/ }).click({ timeout: 40_000 });
  await expect(page.getByRole("heading", { level: 1, name: "Dalla richiesta al pagamento" })).toBeVisible();

  // In ordine di lavoro, compresi quelli del macroprocesso contenuto, con chi consegna a chi.
  const members = page.getByRole("region", { name: "Processi in ordine di lavoro" }).getByRole("listitem");
  await expect(members).toHaveCount(4);
  await expect(members.nth(1)).toContainText("Riceve daRichieste");
  await expect(members.nth(2)).toContainText("Consegna aFatture");
  await expect(page.getByRole("list", { name: "Macroprocessi contenuti" }).getByRole("link", { name: /^Ciclo contabile/ })).toBeVisible();
  expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);

  // Il punto da ritrovare: la mappa ingrandita e la pagina scesa.
  const map = page.getByRole("region", { name: "Mappa del macroprocesso" });
  await map.getByRole("button", { name: "Ingrandisci" }).click();
  const link = members.nth(1).getByRole("link", { name: "Ordini" });
  await link.scrollIntoViewIfNeeded();
  const where = () => page.evaluate(() => [
    Math.round(document.querySelector('[data-process="ordini"]')!.getBoundingClientRect().top),
    document.querySelector<HTMLElement>(".board-layer")!.style.transform,
  ]);
  const before = await where();
  await link.click();

  const strip = page.getByRole("navigation", { name: "Processi di «Dalla richiesta al pagamento»" });
  await expect(strip.getByRole("link", { name: "Ordini" })).toHaveAttribute("aria-current", "page");
  await strip.getByRole("link", { name: "Ricezione" }).click();
  await expect(strip.getByRole("link", { name: "Ricezione" })).toHaveAttribute("aria-current", "page");
  await expect(page).toHaveURL(/processes\/ricezione\?view=canvas&macro=p2p/);

  // La proposta di dividere un processo grande c'e' anche per chi arriva da qui.
  await expect(page.getByText("Suddivisione consigliata: 2 processi")).toBeVisible();

  await page.getByRole("button", { name: "Torna a «Dalla richiesta al pagamento»" }).click();
  await expect(members.nth(2)).toHaveAttribute("data-selected", "true");
  await expect(members.nth(2).getByRole("link", { name: "Ricezione" })).toBeFocused();
  await expect.poll(where).toEqual(before);

  // Anche con il tasto Indietro del browser.
  await members.nth(1).getByRole("link", { name: "Ordini" }).click();
  await expect(strip).toBeVisible();
  await page.goBack();
  await expect(members.nth(1)).toHaveAttribute("data-selected", "true");
  await expect(members.nth(2)).not.toHaveAttribute("data-selected", "true");
  await expect(members.nth(1).getByRole("link", { name: "Ordini" })).toBeFocused();
  await expect.poll(where).toEqual(before);
});

test("an address of a macroprocess that is gone says so", async ({ page }) => {
  await page.addInitScript(() => { Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" }); localStorage.setItem("delir-language", "it"); });
  await page.route(`${api}/**`, route => route.fulfill({ json: [] }));
  await page.goto("/clients/demo/macro-processes/vecchio");
  await expect(page.getByText("Macroprocesso non trovato")).toBeVisible({ timeout: 40_000 });
});
