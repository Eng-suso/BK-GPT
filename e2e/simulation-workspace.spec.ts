import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const studio = "/projects/simulation-ui-project/processes/simulation-ui-process/simulation";
const xml = `<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_ui" targetNamespace="https://example.test/simulation">
<bpmn:process id="Process_ui" isExecutable="false"><bpmn:startEvent id="Start" /><bpmn:task id="A" name="Verifica documentazione" /><bpmn:task id="B" name="Approva richiesta" /><bpmn:endEvent id="End" /><bpmn:sequenceFlow id="F1" sourceRef="Start" targetRef="A" /><bpmn:sequenceFlow id="F2" sourceRef="A" targetRef="B" /><bpmn:sequenceFlow id="F3" sourceRef="B" targetRef="End" /></bpmn:process>
<bpmndi:BPMNDiagram id="Diagram_ui"><bpmndi:BPMNPlane id="Plane_ui" bpmnElement="Process_ui"><bpmndi:BPMNShape id="Start_di" bpmnElement="Start"><dc:Bounds x="80" y="120" width="36" height="36" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="A_di" bpmnElement="A"><dc:Bounds x="180" y="98" width="140" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="B_di" bpmnElement="B"><dc:Bounds x="400" y="98" width="140" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="End_di" bpmnElement="End"><dc:Bounds x="610" y="120" width="36" height="36" /></bpmndi:BPMNShape><bpmndi:BPMNEdge id="F1_di" bpmnElement="F1"><di:waypoint x="116" y="138" /><di:waypoint x="180" y="138" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F2_di" bpmnElement="F2"><di:waypoint x="320" y="138" /><di:waypoint x="400" y="138" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F3_di" bpmnElement="F3"><di:waypoint x="540" y="138" /><di:waypoint x="610" y="138" /></bpmndi:BPMNEdge></bpmndi:BPMNPlane></bpmndi:BPMNDiagram></bpmn:definitions>`;

const run = {
  id: 42, bpmn_model_id: "simulation-ui-model", process_id: "simulation-ui-process", scenario_name: "AS-IS · Gestione richieste",
  engine: "prosimos", status: "completed", request: {}, scenario: {}, result: {}, outputs: [], error: null,
  created_at: "2026-01-05T09:00:00Z", completed_at: "2026-01-05T09:01:00Z",
  summary: { casesCompleted: 3, cycle: { avg: 267, p50: 250, p90: 380, p95: 390 }, waiting: { avg: 90, p95: 140, share: 0.4 },
    processing: { avg: 177 }, cost: { total: 999, perCase: 333 }, throughputPerHour: 27,
    byActivity: [{ el: "A", name: "Verifica documentazione", wait: { avg: 90 } }, { el: "B", name: "Approva richiesta", wait: { avg: 40 } }],
    byResource: [], bottleneck: { el: "A", name: "Verifica documentazione" } },
};

const payload = {
  schemaVersion: 1, meta: { start: "2026-01-05T09:00:00Z", durationSec: 400, totalCases: 3, sampledCases: 3, bucketSec: 100 },
  elements: { A: { name: "Verifica documentazione" }, B: { name: "Approva richiesta" } },
  cases: [
    { id: "0", cycleSec: 150, events: [{ el: "A", enable: 0, start: 0, end: 50, res: "Analisti" }, { el: "B", enable: 50, start: 100, end: 150, res: "Approvatori" }] },
    { id: "1", cycleSec: 250, events: [{ el: "A", enable: 0, start: 50, end: 120, res: "Analisti" }, { el: "B", enable: 120, start: 200, end: 250, res: "Approvatori" }] },
    { id: "2", cycleSec: 400, events: [{ el: "A", enable: 0, start: 200, end: 400, res: "Analisti" }] },
  ],
  series: { t: [0, 100, 200, 300, 400], byElement: {
    A: { active: [1, 1, 1, 1, 0], queued: [2, 1, 0, 0, 0], done: [0, 1, 2, 2, 3] },
    B: { active: [0, 1, 1, 0, 0], queued: [0, 0, 0, 0, 0], done: [0, 0, 1, 2, 2] },
  }, byResource: { Analisti: { busy: [1, 1, 0.5, 0.5, 0] }, Approvatori: { busy: [0, 1, 1, 0, 0] } },
    global: { wip: [3, 2, 2, 1, 0], queued: [2, 1, 0, 0, 0], done: [0, 1, 1, 2, 3], throughputPerHour: [0, 36, 0, 36, 36], costAccrued: [0, 10, 20, 30, 999], avgCycleSec: [0, 150, 150, 200, 267] } },
  flows: { F2: { count: 2, attributed: true } },
};

async function fixture(page: Page): Promise<void> {
  await page.addInitScript(() => { Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" }); localStorage.setItem("delir-language", "it"); });
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    let data: unknown = [];
    if (path === "/v1/workspace/projects/simulation-ui-project") data = {
      id: "simulation-ui-project", client_id: "demo", client: "Azienda Demo", name: "Efficienza operativa", phase: "AS-IS", status: "In corso", progress: 50, processes: 1,
      next_step: "Confrontare gli scenari", milestones: [], open_issues: [], deliverables: [],
      process_items: [{ id: "simulation-ui-process", project_id: "simulation-ui-project", bpmn_model_id: "simulation-ui-model", name: "Gestione richieste e approvazioni", stage: "AS-IS", status: "Da validare", owner: "Team Operations", readiness: 85 }],
    };
    else if (path.endsWith("/simulation-runs")) data = [run, { ...run, id: 43, scenario_name: "TO-BE · Capacità aggiuntiva" }];
    else if (path.endsWith("/replay")) data = { run_id: Number(path.split("/").at(-2)), schema_version: 1, replay: payload };
    else if (path.endsWith("/model")) data = { run_id: Number(path.split("/").at(-2)), model: null };
    else if (path.endsWith("/simulation-template")) data = { tasks: [{ element_id: "A", name: "Verifica documentazione", type: "task" }, { element_id: "B", name: "Approva richiesta", type: "task" }], gateways: [] };
    else if (path.endsWith("/experiments")) data = { bottleneck_el: "A", bottleneck_name: "Verifica documentazione", factors: {}, experiments: [] };
    else if (path.endsWith("/simulation-provenance")) data = { has_discovery: false, elements: [] };
    else if (path.endsWith("/simulation-ui-model")) data = { id: "simulation-ui-model", process_id: "simulation-ui-process", name: "Modello demo", xml };
    await route.fulfill({ json: data });
  });
}

async function seek(page: Page, value: number): Promise<void> {
  await page.locator('input[type="range"]').evaluate((element, value) => {
    const input = element as HTMLInputElement;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, String(value));
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }, value);
  await expect(page.locator('input[type="range"]')).toHaveValue(String(value));
}

async function jump(page: Page, id: string): Promise<void> {
  await page.getByLabel("Vai a un elemento…", { exact: true }).selectOption(id);
}

async function openAnalysis(page: Page, name: string): Promise<void> {
  await page.locator(".sim-studio-tool-actions").getByRole("button").click();
  await page.getByRole("menuitem", { name, exact: true }).click();
}

async function expectDisclosureWithinWorkspace(page: Page, label: string): Promise<void> {
  const menu = page.getByRole("region", { name: label, exact: true });
  await expect(menu).toBeVisible();
  await expect.poll(async () => {
    const box = await menu.boundingBox();
    const workspace = await page.locator('[data-workspace-layer="workspace"]').boundingBox();
    return Boolean(box && workspace && box.x >= workspace.x && box.x + box.width <= workspace.x + workspace.width + 1);
  }).toBe(true);
}

test.beforeEach(async ({ page }) => { await fixture(page); });

test("crowded replay keeps the moving markers on the arrow", async ({ page }) => {
  const cases = Array.from({ length: 100 }, (_, i) => ({
    ...payload.cases[0],
    id: String(i),
    events: [payload.cases[0].events[0], { ...payload.cases[0].events[1], enable: 75 }],
  }));
  await page.route("http://127.0.0.1:8000/**/simulation-runs/42/replay", route => route.fulfill({
    json: { run_id: 42, schema_version: 1, replay: { ...payload, meta: { ...payload.meta, totalCases: 100, sampledCases: 100 }, cases } },
  }));
  await page.goto(`${studio}/workspace/42`);
  const markers = page.locator('.sim-token[data-flow="F2"]');
  await seek(page, 55);
  await expect(markers).toHaveCount(1);
  await expect(markers).toHaveAttribute("data-count", "100");
  await expect(markers).toHaveAttribute("cy", "138");
  const x = Number(await markers.getAttribute("cx"));
  expect(x).toBeGreaterThan(320);
  expect(x).toBeLessThan(400);
  await seek(page, 65);
  await expect.poll(async () => Number(await markers.getAttribute("cx"))).toBeGreaterThan(x);
  await expect(markers).toHaveAttribute("cy", "138");
  await seek(page, 100);
  await expect(page.locator(".sim-token")).toHaveCount(0);
});


test("dashboard and process share the clock and never label final KPIs as current", async ({ page }) => {
  await page.goto(`${studio}/workspace/42`);
  await expect(page.locator("[data-process-tile]")).toBeVisible({ timeout: 20_000 });
  const cycle = page.locator(".sim-kpi-cycle");
  await expect(cycle).toContainText("—");
  await expect(page.locator(".sim-kpi-cost .sim-kpi-trend span")).toHaveCount(0);
  await seek(page, 200);
  await expect(page.locator(".sim-kpi").filter({ hasText: "Costo totale" })).toContainText("20");
  await expect(page.locator(".sim-kpi-cost .sim-kpi-trend span")).toHaveCount(3);
  await seek(page, 100);
  await expect(page.locator(".sim-kpi-cost .sim-kpi-trend span")).toHaveCount(2);
  await seek(page, 200);
  const costWidget = page.locator('[data-widget-id="default-4"]');
  await jump(page, "default-4");
  await costWidget.getByText("Visualizza dati", { exact: true }).click();
  await expect(costWidget.locator("tbody tr")).toHaveCount(3);
  await expect(costWidget.locator("tbody")).not.toContainText("999");
  await openAnalysis(page, "Scenario");
  await expect(page.locator('input[type="range"]')).toHaveValue("200");
  await page.getByRole("button", { name: "Chiudi pannello", exact: true }).click();
  await expect(page.locator('input[type="range"]')).toHaveValue("200");
  await page.getByRole("button", { name: "Metriche", exact: true }).click();
  await page.locator('[data-workspace-layer="playback"] input[type="range"]').dispatchEvent("pointerdown");
  await expect(page.getByRole("region", { name: "Metriche", exact: true })).toBeVisible();
  await page.locator(".sim-final-results > summary").click();
  await expect(page.locator(".sim-final-results")).toContainText("333");
  await page.getByRole("combobox", { name: "Scegli una run" }).click();
  await page.getByRole("option", { name: /TO-BE/ }).click();
  await expect(page.locator('input[type="range"]')).toHaveValue("0");
});

test("widget edits, duplication, keyboard reordering and sections persist after reload", async ({ page }) => {
  await page.goto(`${studio}/dashboard/42`);
  await page.getByRole("button", { name: "Modifica canvas", exact: true }).click();
  await jump(page, "default-4");
  await page.getByRole("button", { name: "Configura Costo totale", exact: true }).click();
  const inspector = page.getByRole("complementary", { name: "Impostazioni del riquadro" });
  await expect(inspector.getByLabel("Indicatore", { exact: true })).toBeFocused();
  await inspector.getByLabel("Titolo", { exact: true }).fill("Costi del run");
  await inspector.getByLabel("Larghezza").selectOption("full");
  await expect(page.locator('[data-widget-id="default-4"]')).toHaveClass(/is-full/);
  await inspector.getByRole("button", { name: "Duplica widget", exact: true }).click();
  await inspector.getByLabel("Titolo", { exact: true }).fill("Costi confronto");
  await inspector.getByRole("button", { name: "Sposta widget prima" }).click();
  await page.getByRole("button", { name: "Organizza tela", exact: true }).click();
  await expectDisclosureWithinWorkspace(page, "Organizza tela");
  await page.getByRole("button", { name: "Aggiungi sezione", exact: true }).click();
  await page.getByRole("button", { name: "Aggiungi sezione", exact: true }).press("Escape");
  await expect(page.getByRole("region", { name: "Organizza tela", exact: true })).toBeHidden();
  await inspector.getByText("Avanzate", { exact: true }).click();
  await inspector.getByLabel("Sezione", { exact: true }).selectOption({ label: "Sezione 2" });
  await page.getByRole("button", { name: "Salva layout", exact: true }).click();
  await expect(page.getByRole("button", { name: "Modifica canvas", exact: true })).toBeVisible();
  await page.reload();
  await page.getByLabel("Vai a un elemento…", { exact: true }).selectOption({ label: "Costi del run" });
  await expect(page.getByRole("heading", { name: "Costi del run", exact: true })).toBeVisible();
  await page.getByLabel("Vai a un elemento…", { exact: true }).selectOption({ label: "Costi confronto" });
  await expect(page.getByRole("heading", { name: "Costi confronto", exact: true })).toBeVisible();
  await expect(page.locator(".sim-widget-section")).toHaveCount(2);
  await expect(page.locator(".sim-widget").filter({ hasText: "Costi del run" })).toHaveClass(/is-full/);
});

test("Markdown formulas follow the playhead and invalid input remains editable", async ({ page }) => {
  await page.goto(`${studio}/dashboard/42`);
  await page.getByRole("button", { name: "Aggiungi analisi", exact: true }).click();
  const palette = page.getByRole("complementary", { name: "Indicatori", exact: true });
  await palette.getByRole("button", { name: /Testo e Markdown/ }).click();
  await palette.getByRole("button", { name: "Chiudi raccolta elementi", exact: true }).click();
  await page.getByRole("button", { name: "Configura Casi completati", exact: true }).click();
  await page.getByLabel("Testo Markdown", { exact: true }).fill("Casi completati: **${metric}**");
  await page.getByLabel("Vai a un elemento…", { exact: true }).selectOption({ label: "Casi completati" });
  await seek(page, 300);
  await expect(page.locator(".sim-note strong")).toHaveText("2");
  await page.getByText("Avanzate", { exact: true }).click();
  await page.getByLabel("Formula", { exact: true }).fill("metric * 2");
  await expect(page.locator(".sim-note strong")).toHaveText("4");
  await page.getByLabel("Formula", { exact: true }).fill("metric / 0");
  await expect(page.getByLabel("Formula", { exact: true })).toHaveAttribute("aria-invalid", "true");
  await page.getByLabel("Formula", { exact: true }).fill("");
  await page.getByLabel("Testo Markdown", { exact: true }).fill("${metric / 0}");
  await expect(page.getByLabel("Testo Markdown", { exact: true })).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByLabel("Testo Markdown", { exact: true })).toHaveValue("${metric / 0}");
  await page.getByLabel("Testo Markdown", { exact: true }).fill("**Nota operativa** ![Immagine](https://example.invalid/pixel.svg)");
  await expect(page.getByLabel("Testo Markdown", { exact: true })).toHaveAttribute("aria-invalid", "false");
  await expect(page.locator(".sim-note img")).toHaveCount(0);
  await expect(page.locator(".sim-note strong")).toHaveText("Nota operativa");
  await page.getByRole("button", { name: "Annulla", exact: true }).click();
  await expect(page.locator(".sim-widget")).toHaveCount(6);
});

test("activity filters have explicit scope and can be cleared", async ({ page }) => {
  await page.goto(`${studio}/dashboard/42`);
  await page.getByLabel("Attività", { exact: true }).selectOption("B");
  await expect(page.locator('[data-widget-id="default-2"]')).toContainText("Attività selezionata");
  await expect(page.locator(".sim-kpi-summary-head")).toContainText("Tutto il processo");
  await expect(page.locator(".sim-kpi-strip")).not.toContainText("Tutto il processo");
  await page.getByRole("button", { name: "Rimuovi filtro", exact: true }).click();
  await expect(page.getByLabel("Attività", { exact: true })).toHaveValue("all");
});

test("corrupt saved layouts and blocked storage fail visibly without losing drafts", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("delir:simulation:dashboard:simulation-ui-project:simulation-ui-process", '{"version":99}'));
  await page.goto(`${studio}/dashboard/42`);
  await expect(page.getByRole("alert")).toContainText("layout salvato");
  await page.getByRole("button", { name: "Modifica canvas", exact: true }).click();
  await jump(page, "default-4");
  await page.getByRole("button", { name: "Configura Costo totale", exact: true }).click();
  await page.getByLabel("Titolo", { exact: true }).fill("Bozza da conservare");
  await page.evaluate(() => { Storage.prototype.setItem = () => { throw new DOMException("Blocked", "QuotaExceededError"); }; });
  await page.getByRole("button", { name: "Salva layout", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("non è stato salvato");
  await expect(page.getByLabel("Titolo", { exact: true })).toHaveValue("Bozza da conservare");
});

test("dashboard is accessible and visually stable at desktop and mobile widths", async ({ page, isMobile }, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  await page.goto(`${studio}/dashboard/42`);
  await seek(page, 300);
  await expect(page.getByRole("heading", { name: "Processo", exact: true })).toBeVisible();
  await expect(page.locator(".sim-workspace-nav")).toHaveCount(0);
  await expect(page.locator("[data-process-tile]")).toBeVisible();
  if (isMobile) expect((await page.locator(".sim-scene-viewport").boundingBox())!.height).toBeGreaterThan(220);
  await expect(page.locator('[data-widget-id="default-0"]')).toBeVisible();
  const scan = await new AxeBuilder({ page }).include("main").withTags(["wcag2a", "wcag2aa", "wcag22aa"]).analyze();
  expect(scan.violations).toEqual([]);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
  expect(overflow).toBe(false);
  await page.screenshot({ path: testInfo.outputPath("dashboard.png"), animations: "disabled" });
  await page.getByRole("button", { name: "Modifica canvas", exact: true }).click();
  await jump(page, "default-4");
  await page.getByRole("button", { name: "Configura Costo totale", exact: true }).click();
  const editScan = await new AxeBuilder({ page }).include("main").withTags(["wcag2a", "wcag2aa", "wcag22aa"]).analyze();
  expect(editScan.violations).toEqual([]);
  await expect(page.getByLabel("Indicatore", { exact: true })).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)).toBe(false);
  await page.screenshot({ path: testInfo.outputPath("dashboard-editor.png"), animations: "disabled" });
  expect(errors).toEqual([]);
});

test("canvas analytics follow the shared clock, move with the keyboard and survive replay updates", async ({ page, isMobile }, testInfo) => {
  await page.goto(`${studio}/replay/42`);
  await page.getByLabel("Attività", { exact: true }).selectOption("A");
  await page.getByRole("button", { name: "Navigazione", exact: true }).click();
  await page.getByRole("button", { name: "Aggiungi analisi alla tela", exact: true }).click();
  await page.getByRole("button", { name: "Navigazione", exact: true }).click();
  const widget = page.locator("[data-canvas-widget]");
  await expect(widget).toHaveCount(1);
  await expect(widget.locator(".sim-widget-kpi strong")).toHaveText("2");
  await seek(page, 300);
  await expect(widget.locator(".sim-widget-kpi strong")).toHaveText("0");
  await widget.getByRole("button", { name: /^Configura/ }).click();
  const inspector = page.locator(".sim-studio-widget-host");
  await inspector.getByLabel("Indicatore", { exact: true }).selectOption("activityDone");
  await expect(widget.locator(".sim-widget-kpi strong")).toHaveText("2");
  await inspector.getByLabel("Titolo", { exact: true }).fill("Verifiche concluse");
  await page.getByRole("button", { name: "Chiudi pannello", exact: true }).click();
  const handle = widget.getByRole("button", { name: "Sposta analisi sulla tela" });
  await handle.focus();
  await handle.press("ArrowLeft");
  if (!isMobile) {
    await handle.scrollIntoViewIfNeeded();
    // Chiudere il pannello riadatta l'inquadratura: si misura quando la maniglia e' ferma.
    let previous = "";
    await expect(async () => {
      const current = JSON.stringify(await handle.boundingBox());
      const still = current === previous;
      previous = current;
      expect(still).toBe(true);
    }).toPass({ intervals: [250] });
    const box = (await handle.boundingBox())!;
    const scale = await widget.evaluate(el => { const scene = el.closest(".sim-scene-object") as HTMLElement; return scene.getBoundingClientRect().width / scene.offsetWidth; });
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 30, box.y + box.height / 2 - 40, { steps: 5 });
    await page.mouse.up();
    const moved = await widget.evaluate(el => new DOMMatrix(getComputedStyle(el).transform).toFloat64Array().slice(12, 14));
    expect(moved[0]).toBeCloseTo(-10 + 30 / scale, 1);
    expect(moved[1]).toBeCloseTo(110 - 40 / scale, 1);
  }
  const position = await widget.evaluate(element => { const m = new DOMMatrix(getComputedStyle(element).transform); return { x: m.e, y: m.f }; });
  await expect(handle).toBeFocused();
  await seek(page, 200);
  const storedPosition = await widget.evaluate(element => { const m = new DOMMatrix(getComputedStyle(element).transform); return { x: m.e, y: m.f }; });
  expect(storedPosition.x).toBeCloseTo(position.x, 1);
  expect(storedPosition.y).toBeCloseTo(position.y, 1);
  await page.getByRole("button", { name: "Navigazione", exact: true }).click();
  await expectDisclosureWithinWorkspace(page, "Navigazione");
  await page.getByRole("button", { name: "Grafici", exact: true }).click();
  await expect(widget).toHaveCount(0);
  await page.getByRole("button", { name: "Grafici", exact: true }).click();
  await expect(widget).toContainText("Verifiche concluse");
  await page.getByRole("button", { name: "Navigazione", exact: true }).click();
  await page.reload();
  await expect(widget).toContainText("Verifiche concluse");
  const restoredPosition = await widget.evaluate(element => { const m = new DOMMatrix(getComputedStyle(element).transform); return { x: m.e, y: m.f }; });
  expect(restoredPosition.x).toBeCloseTo(position.x, 1);
  expect(restoredPosition.y).toBeCloseTo(position.y, 1);
  await seek(page, 300);
  await expect(widget.locator(".sim-widget-kpi strong")).toHaveText("2");
  const scan = await new AxeBuilder({ page }).include("main").withTags(["wcag2a", "wcag2aa", "wcag22aa"]).analyze();
  expect(scan.violations).toEqual([]);
  await widget.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("canvas-analytics.png"), animations: "disabled" });
});

test("all chart types render and circular charts expose categories without hover", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  // A zero-valued first category must retain its color in the legend.
  await page.route("http://127.0.0.1:8000/**/replay", async (route) => route.fulfill({ json: {
    run_id: 42, schema_version: 1, replay: { ...payload, series: { ...payload.series, byResource: {
      Approvatori: payload.series.byResource.Approvatori, Analisti: payload.series.byResource.Analisti,
    } } },
  } }));
  await page.goto(`${studio}/dashboard/42`);
  await seek(page, 300);
  await page.getByRole("button", { name: "Modifica canvas", exact: true }).click();
  await jump(page, "default-3");
  await page.getByRole("button", { name: "Configura Utilizzo delle risorse", exact: true }).click();
  const inspector = page.getByRole("complementary", { name: "Impostazioni del riquadro" });
  const widget = page.locator('[data-widget-id="default-3"]');
  const view = (name: string) => inspector.getByRole("radio", { name, exact: true }).click();
  await inspector.getByLabel("Obiettivo", { exact: true }).fill("80");
  await expect(widget.locator(".sim-goal-verdict")).toContainText("80%");
  for (const [kind, name] of [["column", "Colonne"], ["bar", "Classifica"], ["pie", "Torta"], ["donut", "Anello"], ["gauge", "Verso l’obiettivo"], ["kpi", "Solo il numero"], ["table", "Tabella"]]) {
    await view(name);
    await expect(widget).toBeVisible();
    await expect(widget.locator(".sim-widget-empty")).toHaveCount(0);
    if (["pie", "donut"].includes(kind)) {
      await expect(widget.locator(".sim-widget-legend li")).toHaveCount(2);
      await expect(widget.locator(".sim-widget-legend")).toContainText("Analisti");
      await expect(widget.locator(".sim-widget-legend")).toContainText("50%");
      const slice = await widget.locator(".recharts-pie-sector path").first().evaluate((element) => getComputedStyle(element).fill);
      const swatch = await widget.locator(".sim-widget-legend li").filter({ hasText: "Analisti" }).locator("span").first().evaluate((element) => getComputedStyle(element).backgroundColor);
      expect(slice).toBe(swatch);
    }
    if (kind === "table") await expect(widget.locator("tbody")).toContainText("Approvatori");
  }
  await inspector.getByRole("radio", { name: "Anello", exact: true }).click();
  await inspector.getByText("Avanzate", { exact: true }).click();
  await inspector.getByLabel("Mostra etichette e categorie", { exact: true }).uncheck();
  await expect(widget.locator(".sim-widget-legend")).toHaveCount(0);
  await inspector.getByLabel("Mostra etichette e categorie", { exact: true }).check();
  await expect(widget.locator(".sim-widget-legend li")).toHaveCount(2);
  expect(errors).toEqual([]);
});


test("consultant investigates an activity through contextual tools without losing the canvas", async ({ page, isMobile }, testInfo) => {
  test.setTimeout(120_000);
  await page.goto(`${studio}/workspace/42`);
  await seek(page, 100);
  await page.getByLabel("Attività", { exact: true }).selectOption("A");
  const process = page.locator("[data-process-tile]");
  const viewer = process.locator(".djs-container");
  await expect(viewer).toBeVisible();
  await viewer.evaluate((element) => element.setAttribute("data-session-marker", "same-viewer"));
  const tools = page.locator(".sim-studio-tools");
  for (const name of ["Scenario", "Risultati", "Heatmap", "Confronto", "Insight"]) {
    await openAnalysis(page, name);
    if (name === "Confronto") await expect(page.locator(".sim-comparison-bar")).toBeVisible();
    else await expect(page.getByRole("complementary", { name: "Dettagli e impostazioni", exact: true })).toBeVisible();
    await expect(viewer).toHaveAttribute("data-session-marker", "same-viewer");
    if (name === "Confronto") await expect(page.locator(".sim-final-transport")).toBeVisible();
    else await expect(page.locator('input[type="range"]')).toHaveValue("100");
    await expect(page.getByLabel("Attività", { exact: true })).toHaveValue("A");
    await expect(page.locator("[data-process-tile]")).toHaveCount(1);
    await expect(page.locator(".sim-kpi")).toHaveCount(6);
    if (name === "Insight") {
      await page.locator(".sim-current-insights > summary").click();
      await expect(page.locator(".sim-current-insights")).toContainText("Verifica documentazione");
    }
    if (name !== "Confronto") {
      await page.getByRole("button", { name: "Chiudi pannello", exact: true }).click();
      await expect(page.locator(".sim-studio-dock")).toBeHidden();
      await expect(tools.locator(".sim-studio-tool-actions").getByRole("button")).toBeFocused();
    }
    await tools.getByRole("radio", { name: "Osserva", exact: true }).click();
    await expect(page.locator('input[type="range"]')).toHaveValue("100");
  }
  await seek(page, 50);
  await expect(process.locator(".sim-token[data-flow]")).not.toHaveCount(0);
  await seek(page, 100);
  if (!isMobile) await page.setViewportSize({ width: 1600, height: 1000 });
  await page.locator(".sim-dashboard-workspace").evaluate((element) => { element.scrollTop = 0; });
  await page.screenshot({ path: testInfo.outputPath("unified-workspace.png"), animations: "disabled" });
  await openAnalysis(page, "Heatmap");
  await expect(page.locator(".sim-studio-dock")).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("unified-heatmap.png"), animations: "disabled" });
});

test("process placement, sizing and undo are saved with the analytical layout", async ({ page }) => {
  await page.goto(`${studio}/workspace/42`);
  await page.getByRole("button", { name: "Modifica canvas", exact: true }).click();
  const object = page.locator('[data-scene-object="__process__"]');
  const viewer = object.locator(".djs-container");
  await viewer.evaluate(el => el.setAttribute("data-session-marker", "same-viewer"));
  const handle = page.getByRole("button", { name: "Sposta Processo sulla tela", exact: true });
  await handle.press("ArrowRight");
  await expect(object).toHaveCSS("left", "20px");
  await page.getByRole("button", { name: "Annulla modifica al layout", exact: true }).click();
  await expect(object).toHaveCSS("left", "0px");
  await page.getByRole("button", { name: "Ripristina modifica al layout", exact: true }).click();
  await expect(object).toHaveCSS("left", "20px");
  await page.getByRole("button", { name: "Ridimensiona Processo sulla tela", exact: true }).press("ArrowRight");
  await expect(object).toHaveCSS("width", "920px");
  await expect(viewer).toHaveAttribute("data-session-marker", "same-viewer");
  await page.getByRole("button", { name: "Salva layout", exact: true }).click();
  await expect(page.getByRole("button", { name: "Modifica canvas", exact: true })).toBeVisible();
  await page.reload();
  await expect(object).toHaveCSS("left", "20px");
  await expect(object).toHaveCSS("width", "920px");
});



test("changing run retains the tool while resetting clock and activity scope", async ({ page }) => {
  await page.goto(`${studio}/workspace/42`);
  await seek(page, 200);
  await page.getByLabel("Attivit\u00e0", { exact: true }).selectOption("A");
  await openAnalysis(page, "Risultati");
  await expect(page).toHaveURL(/panel=overview/);
  await page.locator(".sim-studio-tools").getByRole("radio", { name: "Intera esecuzione", exact: true }).click();
  await page.getByRole("combobox", { name: "Scegli una run" }).click();
  await page.getByRole("option", { name: /TO-BE/ }).click();
  await expect(page).toHaveURL(/workspace\/43.*panel=overview/);
  await expect(page.locator(".sim-final-transport")).toBeVisible();
  await expect(page.getByLabel("Attivit\u00e0", { exact: true })).toHaveValue("all");
  await expect(page.locator(".sim-studio-dock")).toContainText("TO-BE");
  await expect(page.locator("[data-process-tile]")).toHaveCount(1);
  await page.getByRole("button", { name: "Riprendi osservazione", exact: true }).click();
  await expect(page.locator('input[type="range"]')).toHaveValue("0");
});

for (const state of ["pending", "failed", "no-artifact"] as const) {
  test(`${state} run keeps the process and scenario controls reachable`, async ({ page }) => {
    if (state === "no-artifact") await page.route("http://127.0.0.1:8000/**/replay", (route) => route.fulfill({ status: 404, json: { detail: "No artifact" } }));
    else await page.route("http://127.0.0.1:8000/**/simulation-runs", (route) => route.fulfill({ json: [{ ...run, status: state, error: state === "failed" ? "Simulation failed" : null }] }));
    await page.goto(`${studio}/workspace/42`);
    await expect(page.locator(".simulation-bpmn-view .djs-container")).toHaveCount(1);
    await openAnalysis(page, "Scenario");
    await expect(page.getByRole("complementary", { name: "Dettagli e impostazioni", exact: true })).toBeVisible();
    await expect(page.locator(".sim-config-body")).toBeVisible();
    await expect(page.locator(".simulation-bpmn-view .djs-container")).toHaveCount(1);
  });
}


const complexXml = (() => {
  const nodes = ["Start", "A", "Gateway", "C", "B", "D", "E", "End"];
  const names = ["Ricevi richiesta", "Verifica documentazione", "Completa?", "Richiedi integrazione", "Approva richiesta", "Controlla disponibilità", "Emetti ordine", "Ordine emesso"];
  const positions = [[80, 130], [180, 108], [380, 125], [490, 108], [180, 320], [380, 320], [580, 320], [790, 342]];
  const tags = nodes.map((id, i) => `<bpmn:${i === 0 ? "startEvent" : i === 7 ? "endEvent" : i === 2 ? "exclusiveGateway" : "task"} id="${id}" name="${names[i]}"/>`).join("");
  const flows = [[0,1],[1,2],[2,3],[3,1],[2,4],[4,5],[5,6],[6,7]].map(([from,to], i) => `<bpmn:sequenceFlow id="Flow_${i}" sourceRef="${nodes[from]}" targetRef="${nodes[to]}"/>`).join("");
  const shapes = nodes.map((id, i) => `<bpmndi:BPMNShape id="${id}_di" bpmnElement="${id}"><dc:Bounds x="${positions[i][0]}" y="${positions[i][1]}" width="${i === 0 || i === 7 ? 36 : i === 2 ? 50 : 140}" height="${i === 0 || i === 7 ? 36 : i === 2 ? 50 : 80}"/></bpmndi:BPMNShape>`).join("");
  return `<?xml version="1.0" encoding="UTF-8"?><bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definition_complex" targetNamespace="https://example.test/simulation"><bpmn:process id="Process_complex" isExecutable="false"><bpmn:laneSet id="Lanes"><bpmn:lane id="Operations" name="Operations"><bpmn:flowNodeRef>Start</bpmn:flowNodeRef><bpmn:flowNodeRef>A</bpmn:flowNodeRef><bpmn:flowNodeRef>Gateway</bpmn:flowNodeRef><bpmn:flowNodeRef>C</bpmn:flowNodeRef></bpmn:lane><bpmn:lane id="Finance" name="Finance"><bpmn:flowNodeRef>B</bpmn:flowNodeRef><bpmn:flowNodeRef>D</bpmn:flowNodeRef><bpmn:flowNodeRef>E</bpmn:flowNodeRef><bpmn:flowNodeRef>End</bpmn:flowNodeRef></bpmn:lane></bpmn:laneSet>${tags}${flows}</bpmn:process><bpmndi:BPMNDiagram id="Diagram_complex"><bpmndi:BPMNPlane id="Plane_complex" bpmnElement="Process_complex"><bpmndi:BPMNShape id="Operations_di" bpmnElement="Operations" isHorizontal="true"><dc:Bounds x="30" y="70" width="860" height="210"/></bpmndi:BPMNShape><bpmndi:BPMNShape id="Finance_di" bpmnElement="Finance" isHorizontal="true"><dc:Bounds x="30" y="280" width="860" height="210"/></bpmndi:BPMNShape>${shapes}${[[0,1],[1,2],[2,3],[3,1],[2,4],[4,5],[5,6],[6,7]].map(([from,to],i) => `<bpmndi:BPMNEdge id="Flow_${i}_di" bpmnElement="Flow_${i}"><di:waypoint x="${positions[from][0] + 36}" y="${positions[from][1]+40}"/><di:waypoint x="${positions[to][0]}" y="${positions[to][1]+40}"/></bpmndi:BPMNEdge>`).join("")}</bpmndi:BPMNPlane></bpmndi:BPMNDiagram></bpmn:definitions>`;
})();

test("a consultant observes a lane-based process and opens details without reflowing it", async ({ page, isMobile }, testInfo) => {
  await page.route("http://127.0.0.1:8000/**/simulation-ui-model", route => route.fulfill({ json: { id: "simulation-ui-model", process_id: "simulation-ui-process", name: "Acquisti", xml: complexXml } }));
  if (!isMobile) await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto(`${studio}/workspace/42`);
  await seek(page, 100);
  const process = page.locator('[data-scene-object="__process__"]');
  const viewer = process.locator(".djs-container");
  await expect(viewer.locator('[data-element-id="Operations"]')).toBeVisible();
  await expect(viewer.locator('[data-element-id="Gateway"]')).toBeVisible();
  await seek(page, 50);
  await expect(process.locator(".sim-token[data-flow]")).not.toHaveCount(0);
  await seek(page, 100);
  await viewer.evaluate(el => el.setAttribute("data-session-marker", "same-lanes"));
  const size = await process.boundingBox();
  await openAnalysis(page, "Scenario");
  await expect(viewer).toHaveAttribute("data-session-marker", "same-lanes");
  if (isMobile) await expect(process).toBeHidden();
  else {
    expect((await process.boundingBox())!.width).toBeCloseTo(size!.width, 1);
    expect((await process.boundingBox())!.height).toBeCloseTo(size!.height, 1);
  }
  await page.getByRole("button", { name: "Chiudi pannello", exact: true }).click();
  await expect(page.locator(".sim-studio-dock")).toBeHidden();
  await expect(process).toBeVisible();
  expect((await process.boundingBox())!.width).toBeCloseTo(size!.width, 1);
  expect((await process.boundingBox())!.height).toBeCloseTo(size!.height, 1);
  await expect(page.locator('input[type="range"]')).toHaveValue("100");
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)).toBe(false);
  await page.screenshot({ path: testInfo.outputPath("analytical-canvas-lanes.png"), animations: "disabled" });
});

for (const missingReplay of [false, true]) test(`comparison uses the selected B summary and preserves observation clock (missing replay: ${missingReplay})`, async ({ page, isMobile }, testInfo) => {
  const variant = { ...run, id: 43, scenario_name: "TO-BE · Capacità aggiuntiva", summary: { ...run.summary, casesCompleted: 8, cycle: { avg: 120, p50: 110, p90: 150, p95: 160 }, cost: { total: 400, perCase: 50 }, throughputPerHour: 0.0032 } };
  await page.route("http://127.0.0.1:8000/**/simulation-runs", route => route.fulfill({ json: [run, variant] }));
  await page.route("http://127.0.0.1:8000/**/43/replay", route => missingReplay ? route.fulfill({ status: 404, json: { detail: "No replay" } }) : route.fulfill({ json: { run_id: 43, schema_version: 1, replay: { ...payload, series: { ...payload.series, global: { ...payload.series.global, done: [0,2,4,6,8], costAccrued: [0,100,200,300,400] } } } } }));
  await page.goto(`${studio}/workspace/42`);
  await seek(page, 200);
  const viewer = page.locator("[data-process-tile] .djs-container");
  await viewer.evaluate(el => el.setAttribute("data-session-marker", "same-comparison"));
  await openAnalysis(page, "Confronto");
  await page.locator(".sim-comparison-bar").getByRole("combobox").last().click();
  await page.getByRole("option", { name: /TO-BE/ }).click();
  await expect(page.locator(".sim-kpi-cycle")).toContainText("2 min");
  await expect(page.locator(".sim-kpi").filter({ hasText: "Costo totale" })).toContainText("400");
  await expect(page.locator(".sim-kpi-throughput")).toContainText("0,54 a settimana");
  await expect(page.locator(".sim-kpi-summary-head")).toContainText("#43");
  await expect(page.locator(".sim-kpi-trend")).toHaveCount(0);
  await expect(viewer).toHaveAttribute("data-session-marker", "same-comparison");
  if (!isMobile) {
    expect((await page.locator(".sim-scene-viewport").boundingBox())!.height).toBeGreaterThan(260);
    await page.locator(".sim-scene-viewport").scrollIntoViewIfNeeded();
    await expect(viewer.locator('[data-element-id="A"]')).toBeInViewport();
  }
  await expect(page.locator(".sim-studio-dock")).toBeVisible();
  await expect(page.locator(".sim-token")).toHaveCount(0);
  if (missingReplay) await expect(page.locator(".sim-widget-empty").first()).toContainText("Replay non disponibile");
  await page.locator(".sim-comparison-details > summary").click();
  await expect(page.locator(".sim-comparison-details")).toContainText("0,0032 all’ora");
  await page.locator(".sim-comparison-details > summary").click();
  await page.screenshot({ path: testInfo.outputPath("analytical-canvas-comparison.png"), animations: "disabled" });
  await page.getByRole("button", { name: "Riprendi osservazione", exact: true }).click();
  await expect(page.locator('input[type="range"]')).toHaveValue("200");
  await expect(page.locator(".sim-kpi").filter({ hasText: "Costo totale" })).toContainText("20");
  await expect(viewer).toHaveAttribute("data-session-marker", "same-comparison");
});


test("pointer placement commits one scene edit in world coordinates at a non-default zoom", async ({ page, isMobile }) => {
  test.skip(isMobile, "Keyboard and touch targets are covered by the mobile journeys.");
  await page.goto(`${studio}/workspace/42`);
  await page.getByRole("button", { name: "Modifica canvas", exact: true }).click();
  const object = page.locator('[data-scene-object="__process__"]');
  const handle = page.getByRole("button", { name: "Sposta Processo sulla tela", exact: true });
  await page.locator(".sim-scene-controls").getByRole("button", { name: "Zoom indietro", exact: true }).click();
  const scale = await object.evaluate(el => el.getBoundingClientRect().width / (el as HTMLElement).offsetWidth);
  const box = (await handle.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 48, box.y + box.height / 2 + 32, { steps: 4 });
  await page.mouse.up();
  const moved = await object.evaluate(el => ({ x: parseFloat((el as HTMLElement).style.left), y: parseFloat((el as HTMLElement).style.top) }));
  expect(moved.x).toBeCloseTo(48 / scale, 1);
  expect(moved.y).toBeCloseTo(32 / scale, 1);
  await page.getByRole("button", { name: "Annulla modifica al layout", exact: true }).click();
  await expect(object).toHaveCSS("left", "0px");
  await expect(object).toHaveCSS("top", "0px");
  await expect(page.getByRole("button", { name: "Annulla modifica al layout", exact: true })).toBeDisabled();
});


test("headers move process and charts directly at nondefault zoom with one undoable edit", async ({ page, isMobile }) => {
  test.skip(isMobile, "Mouse header dragging is covered on desktop; touch and keyboard placement have separate journeys.");
  await page.goto(`${studio}/workspace/42`);
  const process = page.locator('[data-scene-object="__process__"]');
  const header = process.locator(".sim-process-tile-header");
  await header.click();
  await expect(page.getByRole("button", { name: "Salva layout", exact: true })).toHaveCount(0);
  const moveHeader = async (selector: string) => {
    const object = page.locator(selector);
    const heading = object.locator(".sim-widget-heading,.sim-process-tile-header");
    const box = (await heading.boundingBox())!;
    const scale = await object.evaluate(el => el.getBoundingClientRect().width / (el as HTMLElement).offsetWidth);
    const before = await object.evaluate(el => ({ x: parseFloat((el as HTMLElement).style.left), y: parseFloat((el as HTMLElement).style.top) }));
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 48, box.y + box.height / 2 + 36, { steps: 5 });
    await page.mouse.up();
    const after = await object.evaluate(el => ({ x: parseFloat((el as HTMLElement).style.left), y: parseFloat((el as HTMLElement).style.top) }));
    expect(after.x - before.x).toBeCloseTo(48 / scale, 1);
    expect(after.y - before.y).toBeCloseTo(36 / scale, 1);
    return { before, after };
  };
  await moveHeader('[data-scene-object="__process__"]');
  await expect(page.getByRole("button", { name: "Salva layout", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Annulla modifica al layout", exact: true }).click();
  await expect(process).toHaveCSS("left", "0px");
  await expect(page.getByRole("button", { name: "Annulla modifica al layout", exact: true })).toBeDisabled();
  await jump(page, "default-0");
  await page.getByRole("button", { name: "Zoom indietro", exact: true }).click();
  const chart = await moveHeader('[data-scene-object="default-0"]');
  await page.getByRole("button", { name: "Salva layout", exact: true }).click();
  await expect(page.getByRole("button", { name: "Modifica canvas", exact: true })).toBeVisible();
  await page.reload();
  const restored = await page.locator('[data-scene-object="default-0"]').evaluate(el => parseFloat((el as HTMLElement).style.left));
  expect(restored).toBeCloseTo(chart.after.x, 1);
});

test("palette adds consecutive visible KPIs and notes with keyboard configuration and cancel", async ({ page }, testInfo) => {
  await page.goto(`${studio}/workspace/42`);
  await page.getByRole("button", { name: "Aggiungi analisi", exact: true }).click();
  const palette = page.getByRole("complementary", { name: "Indicatori", exact: true });
  await palette.getByRole("button", { name: /^Costo totale/ }).press("Enter");
  const added = page.locator('[data-scene-object]:not(.is-process)').filter({ has: page.locator('[data-widget-id]:not([data-widget-id^="default-"])') });
  await expect(added).toHaveCount(1);
  await expect(added.first()).toBeInViewport({ ratio: 0.9 });
  await palette.getByRole("button", { name: /^Casi in coda (?!per)/ }).click();
  await expect(added).toHaveCount(2);
  await expect(added.last()).toBeInViewport({ ratio: 0.9 });
  const rects = await added.evaluateAll(elements => elements.map(el => ({ x: parseFloat((el as HTMLElement).style.left), y: parseFloat((el as HTMLElement).style.top) })));
  expect(rects[0]).not.toEqual(rects[1]);
  await palette.getByRole("button", { name: /^Nota di analisi/ }).click();
  await expect(added).toHaveCount(3);
  await expect(added.last()).toBeInViewport({ ratio: 0.9 });
  await expect(added.last()).toContainText("Prossima azione");
  await palette.getByRole("button", { name: "Chiudi raccolta elementi", exact: true }).press("Escape");
  await expect(page.getByRole("button", { name: "Aggiungi analisi", exact: true })).toBeFocused();
  await page.getByRole("button", { name: "Configura Nota di analisi", exact: true }).click();
  await expect(page.getByLabel("Testo Markdown", { exact: true })).toBeFocused();
  await page.getByLabel("Titolo", { exact: true }).fill("Ipotesi di miglioramento");
  await page.getByRole("button", { name: "Chiudi pannello", exact: true }).click();
  const violations = await new AxeBuilder({ page }).include(".sim-studio").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(violations.violations).toEqual([]);
  await page.getByRole("button", { name: "Aggiungi analisi", exact: true }).click();
  await page.screenshot({ path: testInfo.outputPath("canvas-authoring.png"), animations: "disabled" });
  const paletteScan = await new AxeBuilder({ page }).include(".sim-studio").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(paletteScan.violations).toEqual([]);
  await page.getByRole("button", { name: "Annulla", exact: true }).click();
  await expect(page.locator(".sim-widget")).toHaveCount(6);
  await expect(palette).toHaveCount(0);
});

test("dragging a palette preset places it at the drop point in scene coordinates", async ({ page, isMobile }) => {
  test.skip(isMobile, "Native HTML drag/drop uses a mouse; click-to-add covers touch devices.");
  await page.goto(`${studio}/workspace/42`);
  await page.getByRole("button", { name: "Zoom indietro", exact: true }).click();
  await page.getByRole("button", { name: "Aggiungi analisi", exact: true }).click();
  const viewport = page.getByRole("region", { name: "Tela di processo e analisi", exact: true });
  const camera = await page.locator(".sim-scene-world").evaluate(el => { const matrix = new DOMMatrix(getComputedStyle(el).transform); return { x: matrix.e, y: matrix.f, scale: matrix.a }; });
  const box = (await viewport.boundingBox())!;
  const point = { x: Math.min(480, box.width - 40), y: Math.min(160, box.height - 40) };
  await page.getByRole("complementary", { name: "Indicatori", exact: true }).getByRole("button", { name: /^Costo totale/ }).dragTo(viewport, { targetPosition: point });
  const widget = page.locator('[data-widget-id]:not([data-widget-id^="default-"])');
  await expect(widget).toHaveCount(1);
  const rect = await widget.evaluate(el => { const scene = el.closest("[data-scene-object]") as HTMLElement; return { x: parseFloat(scene.style.left), y: parseFloat(scene.style.top) }; });
  expect(Math.abs(rect.x - (point.x - camera.x) / camera.scale)).toBeLessThan(2 / camera.scale);
  expect(Math.abs(rect.y - (point.y - camera.y) / camera.scale)).toBeLessThan(2 / camera.scale);
  await expect(widget).toBeInViewport({ ratio: 0.9 });
  await page.getByRole("button", { name: "Salva layout", exact: true }).click();
  await expect(page.getByRole("button", { name: "Modifica canvas", exact: true })).toBeVisible();
  await page.reload();
  await expect(widget).toHaveCount(1);
});


test("results panels have dedicated space and readable metrics on desktop and phone", async ({ page, isMobile }, testInfo) => {
  await page.route("http://127.0.0.1:8000/**/simulation-runs", route => route.fulfill({ json: [{ ...run, result: {
    OverallScenarioStatistics: [{ KPI: "cycle_time", Average: 267, "Trace Ocurrences": 3 }, { KPI: "waiting_time", Average: 90 }, { KPI: "processing_time", Average: 177 }],
    ResourceUtilization: [{ "Resource ID": "Analisti", "Resource name": "Analisti", "Utilization": 0.8 }],
    IndividualTaskStatistics: [{ Name: "Verifica documentazione", Count: 3, "Waiting Time": 90, "Processing Time": 177, "Cycle Time": 267 }],
  } }, { ...run, id: 43, scenario_name: "TO-BE · Capacità aggiuntiva" }] }));
  if (!isMobile) await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto(`${studio}/workspace/42`);
  await openAnalysis(page, "Risultati");
  const dock = page.locator(".sim-studio-dock");
  const board = page.locator(".sim-studio-board");
  const metrics = dock.locator(".sim-snapshot-kpis");
  await expect(metrics.locator("strong")).toHaveCount(6);
  const positions = await page.evaluate(() => {
    const box = (selector: string) => { const r = document.querySelector(selector)!.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; };
    return { board: box(".sim-studio-board"), dock: box(".sim-studio-dock") };
  });
  if (isMobile) expect(positions.dock.top).toBeGreaterThanOrEqual(positions.board.bottom);
  else expect(positions.dock.left).toBeGreaterThanOrEqual(positions.board.right);
  expect(await metrics.locator("strong").evaluateAll(elements => elements.every(element => element.scrollWidth <= element.clientWidth))).toBe(true);
  expect(await metrics.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
  await expect(page.getByRole("button", { name: "Aggiungi analisi", exact: true })).toBeVisible();
  await metrics.scrollIntoViewIfNeeded();
  const scan = await new AxeBuilder({ page }).include(".sim-studio").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(scan.violations).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath("satin-results.png"), animations: "disabled" });
});

test("multiple alternatives compare against one reference and preserve the replay session", async ({ page, isMobile }, testInfo) => {
  const names = ["TO-BE · Capacità", "TO-BE · Automazione", "TO-BE · Turni", "TO-BE · Priorità", "TO-BE · Calendario"];
  await page.route("http://127.0.0.1:8000/**/simulation-runs", route => route.fulfill({ json: [run, ...names.map((name, index) => ({ ...run, id: 43 + index, scenario_name: name, summary: { ...run.summary, cycle: { ...run.summary.cycle, avg: 200 - index * 10 }, cost: { total: 1200 + index * 100, perCase: 400 + index * 10 } } }))] }));
  if (!isMobile) await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto(`${studio}/workspace/42`);
  await seek(page, 200);
  await openAnalysis(page, "Confronto");
  await page.getByRole("combobox", { name: "Scenario A", exact: true }).click();
  await page.getByRole("option", { name: /AS-IS/ }).click();
  await expect(page.getByRole("combobox", { name: "Scenario A", exact: true })).toContainText("AS-IS");
  await page.getByRole("combobox", { name: "Scenario B", exact: true }).click();
  await page.getByRole("option", { name: /TO-BE · Capacità/ }).click();
  await expect(page.getByRole("combobox", { name: "Scenario B", exact: true })).toContainText("TO-BE · Capacità");
  await page.locator(".sim-multi-comparison > summary").click();
  const matrix = page.getByRole("region", { name: "Matrice di confronto degli scenari", exact: true });
  await page.getByRole("checkbox", { name: "TO-BE · Automazione · #44", exact: true }).click();
  await expect(page.getByRole("checkbox", { name: "TO-BE · Automazione · #44", exact: true })).toBeChecked();
  await page.getByRole("checkbox", { name: "TO-BE · Turni · #45", exact: true }).click();
  await expect(page.getByRole("checkbox", { name: "TO-BE · Turni · #45", exact: true })).toBeChecked();
  await expect(matrix.locator("thead th")).toHaveCount(5);
  const cycle = matrix.locator("tbody tr").filter({ hasText: "Tempo di attraversamento medio" });
  await expect(cycle.locator("td").nth(0)).toContainText("4 min");
  await expect(cycle.locator("td").nth(1)).toContainText("3 min");
  await expect(cycle.locator("td").nth(2)).toContainText("Migliora");
  await expect(matrix.locator("tbody tr").filter({ hasText: "Costo medio per caso" })).toContainText("Peggiora");
  await page.getByRole("checkbox", { name: "TO-BE · Priorità · #46", exact: true }).click();
  await expect(page.getByRole("checkbox", { name: "TO-BE · Priorità · #46", exact: true })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: "TO-BE · Calendario · #47", exact: true })).toBeDisabled();
  await matrix.locator("thead th").filter({ hasText: "TO-BE · Turni" }).getByRole("button", { name: "Osserva nel canvas", exact: true }).click();
  await expect(page).toHaveURL(/b=45/);
  await expect(page).toHaveURL(/compareMode=b/);
  await expect(matrix.locator("thead th")).toHaveCount(6);
  const scan = await new AxeBuilder({ page }).include(".sim-studio").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(scan.violations).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath("scenario-matrix.png"), animations: "disabled" });
  await page.locator(".sim-studio-tools").getByRole("radio", { name: "Osserva", exact: true }).click();
  await expect(page.locator('input[type="range"]')).toHaveValue("200");
});

test("different model versions do not paint unmatched activities as comparable", async ({ page }) => {
  await page.route("http://127.0.0.1:8000/**/simulation-runs", route => route.fulfill({ json: [run, { ...run, id: 43, bpmn_model_id: "different-model", scenario_name: "TO-BE · Modello diverso" }] }));
  await page.goto(`${studio}/workspace/42?view=compare&a=42&b=43`);
  await expect(page.locator(".sim-comparison-bar > .sim-comparison-compatibility")).toContainText("mappatura");
  await expect(page.locator(".sim-delta-better,.sim-delta-worse,.sim-heat-1,.sim-heat-2,.sim-heat-3,.sim-heat-4,.sim-heat-5")).toHaveCount(0);
});


test("inspecting a matrix alternative preserves an implicit reference and labels unavailable data", async ({ page }) => {
  await page.route("http://127.0.0.1:8000/**/simulation-runs", route => route.fulfill({ json: [run,
    { ...run, id: 43, scenario_name: "TO-BE · Riferimento" },
    { ...run, id: 44, scenario_name: "TO-BE · Alternativa", summary: { ...run.summary, byResource: [] } },
  ] }));
  await page.goto(`${studio}/workspace/42?view=compare&panel=compare`);
  await expect(page.getByRole("combobox", { name: "Scenario A", exact: true })).toContainText("Riferimento");
  await page.locator(".sim-multi-comparison > summary").click();
  await page.getByRole("checkbox", { name: "TO-BE · Alternativa · #44", exact: true }).click();
  const matrix = page.getByRole("region", { name: "Matrice di confronto degli scenari", exact: true });
  await expect(matrix.locator("thead th")).toHaveCount(4);
  await expect(matrix.locator("tbody tr").filter({ hasText: "Risorsa con utilizzo massimo" }).locator("td").last()).toContainText("Dati non disponibili");
  await matrix.locator("thead th").filter({ hasText: "TO-BE · Alternativa" }).getByRole("button", { name: "Osserva nel canvas", exact: true }).click();
  await expect(page).toHaveURL(/a=43/);
  await expect(page).toHaveURL(/b=44/);
  await expect(page.getByRole("combobox", { name: "Scenario A", exact: true })).toContainText("Riferimento");
  await expect(matrix.locator("thead th")).toHaveCount(4);
});


for (const size of [{ width: 1440, height: 900 }, { width: 1920, height: 1080 }]) test(`desktop hierarchy reserves the stage and preserves camera and clock at ${size.width}`, async ({ page, isMobile, browserName }) => {
  test.setTimeout(90_000);
  test.skip(isMobile, "Desktop-specific workspace geometry");
  await page.setViewportSize(size);
  await page.goto(`${studio}/workspace/42`);
  const viewport = page.locator(".sim-scene-viewport");
  await expect(viewport).toBeVisible();
  const process = page.locator('[data-scene-object="__process__"]');
  await expect(process).toBeInViewport({ ratio: 0.99 });
  const geometry = await viewport.boundingBox();
  expect(geometry!.y).toBeLessThan(210);
  expect(geometry!.height).toBeGreaterThan(size.height * 0.65);
  await expect(page.locator('[data-scene-object="default-0"]')).toBeInViewport({ ratio: 0.99 });
  await expect(page.locator('[data-scene-object="default-5"]')).toBeInViewport({ ratio: 0.99 });
  await expect(page.locator(".sim-kpi-strip")).toBeHidden();
  await page.getByRole("button", { name: "Metriche", exact: true }).click();
  await expect(page.locator(".sim-kpi-strip")).toBeVisible();
  await page.getByRole("button", { name: "Organizza tela", exact: true }).click();
  await expect(page.locator(".sim-kpi-strip")).toBeHidden();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Organizza tela", exact: true })).toBeFocused();
  await seek(page, 100);
  await page.screenshot({ path: `.tmp/canvas-hierarchy-initial-${size.width}-${browserName}.png`, animations: "disabled" });
  await viewport.focus();
  const world = page.locator(".sim-scene-world");
  const camera = await world.getAttribute("style");
  const rect = await page.locator('[data-widget-id="default-0"] .sim-widget-chart').boundingBox();
  await page.mouse.move(rect!.x + rect!.width / 2, rect!.y + rect!.height / 2);
  await page.keyboard.down("Space");
  await page.mouse.down();
  await page.mouse.move(rect!.x + rect!.width / 2 + 70, rect!.y + rect!.height / 2 + 35, { steps: 5 });
  await page.mouse.up();
  await page.keyboard.up("Space");
  await expect(world).not.toHaveAttribute("style", camera!);
  const panned = await world.getAttribute("style");
  await openAnalysis(page, "Risultati");
  await expect(page.locator('input[type="range"]')).toHaveValue("100");
  await expect(world).toHaveAttribute("style", panned!);
  await page.getByRole("button", { name: "Chiudi pannello", exact: true }).click();
  await expect(world).toHaveAttribute("style", panned!);
  await page.getByRole("button", { name: "Centra processo", exact: true }).click();
  await expect(process).toBeInViewport({ ratio: 0.99 });
  await openAnalysis(page, "Confronto");
  await page.locator(".sim-multi-comparison > summary").click();
  const stageAfter = await viewport.boundingBox();
  expect(stageAfter!.y).toBeLessThan(210);
  expect(stageAfter!.height).toBeGreaterThan(size.height * 0.65);
  await page.screenshot({ path: `.tmp/canvas-hierarchy-compare-${size.width}-${browserName}.png`, animations: "disabled" });
  await page.getByRole("button", { name: "Riprendi osservazione", exact: true }).click();
  await expect(page.locator('input[type="range"]')).toHaveValue("100");
  const scan = await new AxeBuilder({ page }).include(".sim-studio").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(scan.violations).toEqual([]);
  await page.screenshot({ path: `.tmp/canvas-hierarchy-${size.width}-${browserName}.png`, animations: "disabled" });
});


test("desktop containers and canvas objects resize quietly without changing the clock or camera", async ({ page, isMobile }) => {
  test.skip(isMobile, "Desktop workspace splitters");
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto(`${studio}/workspace/42`);
  await seek(page, 100);
  const objects = page.locator(".sim-scene-object");
  await expect(objects.locator('[data-slot="canvas-resize-handle"]')).toHaveCount(7);
  const process = page.locator('[data-scene-object="__process__"]');
  const viewer = process.locator(".djs-container");
  await viewer.evaluate(element => element.setAttribute("data-resize-marker", "same-viewer"));
  await process.getByRole("button", { name: "Ridimensiona Processo sulla tela", exact: true }).press("ArrowRight");
  await expect(process).toHaveCSS("width", "920px");
  await expect(process).toHaveCSS("outline-style", "none");
  await expect(page.getByRole("button", { name: "Salva layout", exact: true })).toBeVisible();
  await jump(page, "default-0");
  const chart = page.locator('[data-scene-object="default-0"]');
  const handle = chart.getByRole("button", { name: "Ridimensiona Casi in corso sulla tela", exact: true });
  await handle.press("ArrowDown");
  await expect(chart).toHaveCSS("height", "310px");
  const before = await chart.boundingBox();
  const grip = await handle.boundingBox();
  await page.mouse.move(grip!.x + grip!.width / 2, grip!.y + grip!.height / 2);
  await page.mouse.down();
  await page.mouse.move(grip!.x + grip!.width / 2 + 40, grip!.y + grip!.height / 2, { steps: 5 });
  await page.mouse.up();
  expect((await chart.boundingBox())!.width).toBeGreaterThan(before!.width);
  await expect(chart).toHaveCSS("outline-style", "none");
  const world = page.locator(".sim-scene-world");
  const camera = await world.getAttribute("style");
  await openAnalysis(page, "Heatmap");
  const dock = page.locator(".sim-studio-dock");
  const splitter = page.getByRole("separator", { name: "Ridimensiona pannello di dettagli", exact: true });
  await expect(splitter).toHaveAttribute("aria-valuenow", "320");
  await splitter.press("ArrowLeft");
  await expect(dock).toHaveCSS("width", "340px");
  const divider = await splitter.boundingBox();
  await page.mouse.move(divider!.x + divider!.width / 2, divider!.y + divider!.height / 2);
  await page.mouse.down();
  await page.mouse.move(divider!.x + divider!.width / 2 - 60, divider!.y + divider!.height / 2, { steps: 5 });
  await page.mouse.up();
  await expect(dock).toHaveCSS("width", "400px");
  const stage = page.locator(".sim-studio-board");
  const stageBefore = await stage.boundingBox();
  const resizeStage = page.getByRole("button", { name: "Ridimensiona area canvas", exact: true });
  await resizeStage.press("ArrowUp");
  await resizeStage.press("ArrowLeft");
  const stageAfter = await stage.boundingBox();
  expect(stageAfter!.width).toBeCloseTo(stageBefore!.width - 20, 0);
  expect(stageAfter!.height).toBeCloseTo(stageBefore!.height - 20, 0);
  await expect(world).toHaveAttribute("style", camera!);
  await expect(page.locator('input[type="range"]')).toHaveValue("100");
  await expect(viewer).toHaveAttribute("data-resize-marker", "same-viewer");
  expect(await dock.locator(".sim-studio-dock-body").evaluate(element => getComputedStyle(element).getPropertyValue("scrollbar-color") || getComputedStyle(element, "::-webkit-scrollbar-track").backgroundColor)).toMatch(/transparent|rgba\(0, 0, 0, 0\)/);
  const scan = await new AxeBuilder({ page }).include(".sim-studio").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(scan.violations).toEqual([]);
  await page.screenshot({ path: ".tmp/canvas-resize-containers.png", animations: "disabled" });
  await resizeStage.press("Home");
  expect((await stage.boundingBox())!.height).toBeCloseTo(stageBefore!.height, 0);
  await splitter.press("End");
  const controls = page.locator(".sim-scene-controls > .sim-scene-navigation");
  const left = await controls.nth(0).boundingBox();
  const right = await controls.nth(1).boundingBox();
  expect(left!.x + left!.width).toBeLessThanOrEqual(right!.x);
  await expect(world).toHaveAttribute("style", camera!);
});


test("embedded process navigates independently and keeps clicks and workspace gestures", async ({ page, isMobile }) => {
  test.skip(isMobile, "Desktop pointer and wheel gestures");
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto(`${studio}/workspace/42?view=compare&panel=compare`);
  const process = page.locator('[data-scene-object="__process__"]');
  const diagram = process.locator(".simulation-bpmn-view");
  const inner = diagram.locator(".viewport");
  await expect(inner).toBeVisible();
  // Test under a transformed parent: inner navigation must use local coordinates.
  await page.getByRole("button", { name: "Centra processo", exact: true }).click();
  await page.getByRole("button", { name: "Zoom indietro", exact: true }).click();
  const world = page.locator(".sim-scene-world");
  const worldBefore = await world.getAttribute("style");
  const layoutBefore = await process.getAttribute("style");
  const initial = await inner.getAttribute("transform");
  const task = diagram.locator('.djs-shape[data-element-id="A"]');
  const taskBefore = await task.boundingBox();
  await page.mouse.move(taskBefore!.x + 30, taskBefore!.y + 25);
  await page.mouse.down();
  await page.mouse.move(taskBefore!.x + 90, taskBefore!.y + 55, { steps: 6 });
  await page.mouse.up();
  await expect(inner).not.toHaveAttribute("transform", initial!);
  const taskAfter = await task.boundingBox();
  expect(taskAfter!.x - taskBefore!.x).toBeCloseTo(60, 0);
  expect(taskAfter!.y - taskBefore!.y).toBeCloseTo(30, 0);
  await expect(world).toHaveAttribute("style", worldBefore!);
  await expect(process).toHaveAttribute("style", layoutBefore!);
  await expect(page).toHaveURL(/panel=compare/); // Dragging must not open the activity inspector.
  const afterDrag = await inner.getAttribute("transform");
  await page.mouse.move(taskAfter!.x + 30, taskAfter!.y + 25);
  await page.mouse.wheel(25, 40);
  await expect(inner).not.toHaveAttribute("transform", afterDrag!);
  await expect(world).toHaveAttribute("style", worldBefore!);
  const afterWheel = await inner.getAttribute("transform");
  await page.keyboard.down("Control");
  await page.mouse.wheel(0, -80);
  await page.keyboard.up("Control");
  await expect(inner).not.toHaveAttribute("transform", afterWheel!);
  await expect(world).toHaveAttribute("style", worldBefore!);
  await task.click();
  await expect(page).toHaveURL(/panel=activity/);
  const diagramRegion = diagram.getByRole("region");
  const beforeKeyboard = await inner.getAttribute("transform");
  await diagramRegion.press("ArrowRight");
  await expect(inner).not.toHaveAttribute("transform", beforeKeyboard!);
  await diagramRegion.press("Home");
  await expect(world).toHaveAttribute("style", worldBefore!);
  const afterSelection = await inner.getAttribute("transform");
  const selectedBox = await task.boundingBox();
  await page.mouse.move(selectedBox!.x + 30, selectedBox!.y + 25);
  await page.keyboard.down("Space");
  await page.mouse.down();
  await page.mouse.move(selectedBox!.x + 90, selectedBox!.y + 55, { steps: 6 });
  await page.mouse.up();
  await page.keyboard.up("Space");
  await expect(world).not.toHaveAttribute("style", worldBefore!);
  await expect(inner).toHaveAttribute("transform", afterSelection!);
  await expect(page.getByRole("button", { name: "Salva layout", exact: true })).toHaveCount(0);
});

test("activity inspector shows simulated parameters with origin and confidence", async ({ page }, testInfo) => {
  const request = {
    default_task_duration_seconds: 900, resource_name: "Operatore", resource_amount: 1, default_cost_per_hour: 35,
    resources: [{ id: "res-a", name: "Analisti", amount: 3, cost_per_hour: 40 }, { id: "res-b", name: "Approvatori", amount: 1, cost_per_hour: 90 }],
    tasks: [
      { element_id: "A", mean_seconds: 2520, distribution: "expon", resource_id: "res-a" },
      { element_id: "B", mean_seconds: 900, distribution: "norm", resource_id: "res-b" },
    ],
  };
  const declared = (id: string, name: string, step: string) => ({
    element_id: id, kind: "activity", name, parameter: "duration", confidence: "high", open_questions: 0, hint_ref: null,
    evidence: [], provenance: { origin: "declared", confidence: "high", sources: [{ kind: "interview", id: `steps:${step}`, label: name }] },
  });
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/simulation-runs")) return route.fulfill({ json: [{ ...run, request }] });
    if (path.endsWith("/simulation-provenance")) return route.fulfill({ json: { has_discovery: true, elements: [declared("A", "Verifica documentazione", "s1"), declared("B", "Approva richiesta", "s2")] } });
    return route.fallback();
  });
  await page.goto(`${studio}/workspace/42?panel=activity`);
  await page.getByLabel("Attività", { exact: true }).selectOption("A");
  const params = page.getByRole("region", { name: "Parametri simulati", exact: true });
  await expect(params).toBeVisible();
  await expect(params).toContainText("Esponenziale");
  await expect(params).toContainText("Analisti × 3");
  await expect(params).toContainText("inserito");
  await expect(params).toContainText("confidenza alta");
  await expect(params).toContainText("intervista Verifica documentazione");
  await params.scrollIntoViewIfNeeded();
  await params.screenshot({ path: testInfo.outputPath("activity-inspector-manual.png"), animations: "disabled" });

  await page.getByLabel("Attività", { exact: true }).selectOption("B");
  await expect(params).toContainText("Normale");
  await expect(params).toContainText("dev. std 1 min 30 s: 10% della media, assunzione fissa");
  await expect(params).toContainText("standard, lun–ven 9–17");
  await expect(params).toContainText("durata di default dello scenario");
  await expect(params).toContainText("stimato");
  await expect(params).toContainText("confidenza media");
  const axe = await new AxeBuilder({ page }).include(".sim-activity-params").analyze();
  expect(axe.violations).toEqual([]);
  await params.scrollIntoViewIfNeeded();
  await params.screenshot({ path: testInfo.outputPath("activity-inspector-estimated.png"), animations: "disabled" });
});

test("activity inspector never shows an origin when provenance fails", async ({ page }) => {
  const request = { default_task_duration_seconds: 900, resource_name: "Operatore", resource_amount: 1, default_cost_per_hour: 35,
    tasks: [{ element_id: "A", mean_seconds: 2520, distribution: "expon" }] };
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/simulation-runs")) return route.fulfill({ json: [{ ...run, request }] });
    if (path.endsWith("/simulation-provenance")) return route.fulfill({ status: 500, json: { detail: "boom" } });
    return route.fallback();
  });
  await page.goto(`${studio}/workspace/42?panel=activity`);
  await page.getByLabel("Attività", { exact: true }).selectOption("A");
  const params = page.getByRole("region", { name: "Parametri simulati", exact: true });
  await expect(params).toContainText("Esponenziale");
  await expect(params.getByRole("alert")).toContainText("Provenienza non disponibile", { timeout: 20_000 });
  await expect(params).not.toContainText("inserito");
  await expect(params).not.toContainText("confidenza");
});

test("activity inspector reads the model the run simulated, assignment by assignment", async ({ page }, testInfo) => {
  const model = {
    schema_version: 1,
    arrival: { interarrival: { kind: "exponential", mean: 1800, minimum: 0, maximum: 18000 }, calendar_id: "delir-calendar-standard" },
    calendars: [
      { id: "delir-calendar-standard", name: "Standard office calendar", periods: [{ from_day: "MONDAY", to_day: "FRIDAY", begin: "09:00:00.000", end: "17:00:00.000" }] },
      { id: "night", name: "Notte", periods: [{ from_day: "MONDAY", to_day: "FRIDAY", begin: "22:00:00", end: "23:59:59" }] },
    ],
    pools: [{ id: "p", name: "Ufficio", resources: [
      { id: "ops", name: "Analisti", cost_per_hour: 40, amount: 3, calendar_id: "delir-calendar-standard" },
      { id: "night-ops", name: "Turno notte", cost_per_hour: 55, amount: 1, calendar_id: "night" },
    ] }],
    activities: [
      { element_id: "A", name: "Verifica documentazione", assignments: [
        { resource_id: "ops", duration: { kind: "lognormal", mean: 600, variance: 90000, minimum: 60, maximum: 3600 },
          provenance: { origin: "observed", confidence: "high", sources: [{ kind: "event_log", id: "log-7", label: "Export SAP" }] } },
        { resource_id: "night-ops", duration: { kind: "uniform", minimum: 300, maximum: 900 }, provenance: null },
      ] },
      { element_id: "B", name: "Approva richiesta", assignments: [
        { resource_id: "ops", duration: { kind: "normal", mean: 900, std: 90, minimum: 630, maximum: 1170 }, provenance: null },
      ] },
    ],
    gateways: [],
  };
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/simulation-runs/42/model")) return route.fulfill({ json: { run_id: 42, model } });
    return route.fallback();
  });
  await page.goto(`${studio}/workspace/42?panel=activity`);
  await page.getByLabel("Attività", { exact: true }).selectOption("A");
  const params = page.getByRole("region", { name: "Parametri simulati", exact: true });
  await expect(params).toContainText("Risorsa 1 di 2");
  await expect(params).toContainText("Analisti × 3");
  await expect(params).toContainText("Lognormale");
  await expect(params).toContainText("dev. std 5 min");
  await expect(params).toContainText("osservato");
  await expect(params).toContainText("event log Export SAP");
  await expect(params).toContainText("Risorsa 2 di 2");
  await expect(params).toContainText("Turno notte × 1");
  await expect(params).toContainText("Notte · lun–ven 22:00–23:59");
  await expect(params).toContainText("Uniforme");
  await expect(params).toContainText("fra 5 min e 15 min");
  await expect(params).not.toContainText("valori letti dalla richiesta");
  const axe = await new AxeBuilder({ page }).include(".sim-activity-params").analyze();
  expect(axe.violations).toEqual([]);
  await params.scrollIntoViewIfNeeded();
  await params.screenshot({ path: testInfo.outputPath("activity-inspector-model.png"), animations: "disabled" });
});
