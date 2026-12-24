import { expect, test } from "@playwright/test";

import { macrosOf } from "./fixtures/macroProcesses";

const api = "http://127.0.0.1:8000";
const projectId = "architect-acquisti";
const financeId = "architect-finance";
const reviewId = "approvazioni";
const modelId = "approvazioni-bpmn";
const scope = `/projects/${projectId}`;
const revision = "a".repeat(64);

type Node = { id: string; tag: string; label: string; x: number; y: number };
type Edge = { from: string; to: string; label?: string };
const start: Node = { id: "ingresso", tag: "startEvent", label: "Richiesta completa", x: 65, y: 122 };
const first: Node = { id: "prima", tag: "userTask", label: "Prima firma", x: 170, y: 100 };
const second: Node = { id: "seconda", tag: "userTask", label: "Seconda firma", x: 410, y: 100 };
const end: Node = { id: "uscita", tag: "endEvent", label: "Richiesta approvata", x: 625, y: 122 };
const gateway: Node = { id: "soglia", tag: "exclusiveGateway", label: "Serve seconda firma?", x: 340, y: 115 };
const supplierReady: Node = { ...start, id: "fornitore", label: "Fornitore verificato", y: 193 };
const dimensions = (node: Node) => node.tag.endsWith("Event") ? [36, 36] : node.tag.endsWith("Gateway") ? [50, 50] : [120, 80];

function bpmn(nodes: Node[], edges: Edge[]) {
  const flows = edges.map(({ from, to, label }, index) => `<b:sequenceFlow id="f${index}" sourceRef="${from}" targetRef="${to}"${label ? ` name="${label}"` : ""}/>`);
  const shapes = nodes.map(node => {
    const [width, height] = dimensions(node);
    return `<bpmndi:BPMNShape id="${node.id}_di" bpmnElement="${node.id}"><dc:Bounds x="${node.x}" y="${node.y}" width="${width}" height="${height}"/></bpmndi:BPMNShape>`;
  });
  const routes = edges.map(({ from, to, label }, index) => {
    const source = nodes.find(node => node.id === from)!;
    const target = nodes.find(node => node.id === to)!;
    const [width, height] = dimensions(source);
    const y = source.y + height / 2;
    const mid = label === "No" ? [[source.x + width / 2, 220], [target.x + 18, 220], [target.x + 18, target.y + 36]] : [[target.x, target.y + dimensions(target)[1] / 2]];
    const fromPoint = label === "No" ? [source.x + width / 2, source.y + height] : [source.x + width, y];
    return `<bpmndi:BPMNEdge id="f${index}_di" bpmnElement="f${index}">${[fromPoint, ...mid].map(([x, p]) => `<di:waypoint x="${x}" y="${p}"/>`).join("")}</bpmndi:BPMNEdge>`;
  });
  return `<b:definitions xmlns:b="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="D" targetNamespace="https://delir.app/demo">
  <b:process id="P">${nodes.map(node => `<b:${node.tag} id="${node.id}" name="${node.label}"/>`).join("")}${flows.join("")}</b:process>
  <bpmndi:BPMNDiagram id="diagram"><bpmndi:BPMNPlane id="plane" bpmnElement="P">${shapes.join("")}${routes.join("")}</bpmndi:BPMNPlane></bpmndi:BPMNDiagram></b:definitions>`;
}

const asIs = bpmn([start, supplierReady, first, second, end], [{ from: start.id, to: first.id }, { from: supplierReady.id, to: first.id }, { from: first.id, to: second.id }, { from: second.id, to: end.id }]);
const proposal = bpmn([start, supplierReady, first, gateway, { ...second, x: 455 }, end], [
  { from: start.id, to: first.id }, { from: supplierReady.id, to: first.id }, { from: first.id, to: gateway.id }, { from: gateway.id, to: second.id, label: "Sì" },
  { from: gateway.id, to: end.id, label: "No" }, { from: second.id, to: end.id },
]);
const downstream = bpmn([{ ...start, label: end.label }, { ...first, label: "Emettere ordine" }, { ...end, label: "Ordine emesso" }], [
  { from: start.id, to: first.id }, { from: first.id, to: end.id },
]);
const upstream = bpmn([{ ...start, label: "Fabbisogno del reparto" }, { ...first, label: "Verificare richiesta" }, { ...end, label: start.label }], [
  { from: start.id, to: first.id }, { from: first.id, to: end.id },
]);
const supplier = bpmn([{ ...start, label: "Nuovo fornitore" }, { ...first, label: "Verificare anagrafica" }, { ...end, label: supplierReady.label }], [
  { from: start.id, to: first.id }, { from: first.id, to: end.id },
]);
const receiving = bpmn([{ ...start, label: "Ordine emesso" }, { ...first, label: "Controllare la consegna" }, { ...end, label: "Merce ricevuta" }], [
  { from: start.id, to: first.id }, { from: first.id, to: end.id },
]);
const invoicing = bpmn([{ ...start, label: "Ordine emesso" }, { ...first, label: "Verificare la fattura" }, { ...end, label: "Fattura registrata" }], [
  { from: start.id, to: first.id }, { from: first.id, to: end.id },
]);
const access = bpmn([{ ...start, label: "Richiesta di accesso" }, { ...first, label: "Abilitare le credenziali" }, { ...end, label: "Accesso abilitato" }], [
  { from: start.id, to: first.id }, { from: first.id, to: end.id },
]);
const tasks = [first, second].map(node => ({ element_id: node.id, name: node.label, type: node.tag }));
const template = { tasks, resources: [], gateways: [] };
const taskDraft = { meanMinutes: 20, distribution: "fixed", resourceId: "buyer", assignmentSource: "manual" };
const draft = {
  scenarioName: "Processo attuale", totalCases: 400, arrivalIntervalMinutes: 30, defaultTaskMinutes: 20,
  resources: [{ id: "buyer", name: "Ufficio acquisti", costPerHour: 40, amount: 2, parametersConfirmed: true }],
  tasks: { prima: taskDraft, seconda: taskDraft }, gateways: {},
};
const scenario = (id: number, name: string, label: string) => ({
  id, kind: id === 1 ? "baseline" : "alternative", name, label, revision: 1, conflicts: [], created_at: "", updated_at: "",
  draft: id === 1 ? draft : { ...draft, tasks: { ...draft.tasks, seconda: { ...taskDraft, meanMinutes: 13 } } },
  patch: id === 1 ? [] : [{ op: "set", path: ["tasks", "seconda", "meanMinutes"], value: 13 }],
});
const run = (id: number, scenarioId: number, name: string, hours: number, cost: number) => ({
  id, bpmn_model_id: modelId, process_id: reviewId, scenario_name: name, engine: "prosimos", status: "completed",
  request: { workspace_scenario: { id: scenarioId, revision: 1, baseline_revision: 1 } }, scenario: {}, result: {}, outputs: [],
  error: null, created_at: "2026-10-10T09:00:00Z", completed_at: "2026-10-10T09:01:00Z",
  summary: {
    casesCompleted: 400, cycle: { avg: hours * 3600, p50: hours * 3600, p90: hours * 3600, p95: hours * 3600 },
    waiting: { avg: (hours - 20) * 3600, p95: 15 * 3600, share: 0.25 }, processing: { avg: 20 * 3600 },
    cost: { total: 400 * cost, perCase: cost }, throughputPerHour: 2,
    byActivity: [], byResource: [], bottleneck: null,
  },
});
const comparisonPlan = { revision: 1, discovery: [], actions: [], baseline: null, alternative: null, volume: null, investment: null, recurring: null, feedback_enabled: false };
const processes = [
  { id: reviewId, name: "Approvare la richiesta", owner: "Ufficio Acquisti", process_area: "Acquisti", bpmn_model_id: modelId, macro_processes: ["Dalla richiesta al pagamento"] },
  { id: "ordini", name: "Emettere l’ordine", owner: "Ufficio Ordini", process_area: "Acquisti", bpmn_model_id: "ordini-bpmn", macro_processes: ["Dalla richiesta al pagamento"] },
  { id: "richieste", name: "Registrare la richiesta", owner: "Servizi interni", process_area: "Operations", bpmn_model_id: "richieste-bpmn", macro_processes: ["Dalla richiesta al pagamento"] },
  { id: "fornitori", name: "Verificare il fornitore", owner: "Anagrafica fornitori", process_area: "Acquisti", bpmn_model_id: "fornitori-bpmn", macro_processes: ["Dalla richiesta al pagamento", "Qualifica fornitori"] },
  { id: "ricezione", name: "Registrare la ricezione", owner: "Magazzino", process_area: "Logistica", bpmn_model_id: "ricezione-bpmn", macro_processes: ["Dalla richiesta al pagamento"] },
].map(item => ({ ...item, project_id: projectId, project_name: "Acquisti indiretti", stage: "AS-IS", status: "Da validare", readiness: 80 }));
const otherProcesses = [
  { id: "fattura", name: "Registrare la fattura", owner: "Contabilità fornitori", process_area: "Amministrazione", bpmn_model_id: "fattura-bpmn", macro_processes: ["Dalla richiesta al pagamento"] },
  { id: "accessi", name: "Gestire gli accessi", owner: "IT Operations", process_area: "Tecnologia", bpmn_model_id: "accessi-bpmn", macro_processes: [] },
].map(item => ({ ...item, project_id: financeId, project_name: "Organizzazione interna", stage: "AS-IS", status: "Da validare", readiness: 80 }));
const diagrams = new Map([[reviewId, asIs], ["ordini", downstream], ["richieste", upstream], ["fornitori", supplier], ["ricezione", receiving], ["fattura", invoicing], ["accessi", access]]);

test("the project map connects saved flows, a To-Be proposal and the simulation pilot", async ({ page }, info) => {
  test.setTimeout(115_000);
  let saved: unknown;
  const layout: Record<string, unknown> = {};
  const portfolio = [...processes, ...otherProcesses];
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.addInitScript(() => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
  });
  await page.route(`${api}/**`, async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/v1/workspace/clients/demo/processes") return route.fulfill({ json: portfolio });
    if (path === "/v1/workspace/clients/demo/macro-processes") return route.fulfill({ json: macrosOf(portfolio) });
    if (path.endsWith("/map-layout")) {
      if (request.method() === "PUT") {
        const { view, boxes } = request.postDataJSON();
        layout[view] = boxes;
      }
      return route.fulfill({ json: { views: layout } });
    }
    if (path.endsWith("/process-groups/rename")) {
      const { current, label } = request.postDataJSON();
      for (const process of portfolio) if (process.process_area === current) process.process_area = label;
      return route.fulfill({ json: { changed: 1 } });
    }
    if (path === "/v1/workspace/clients/demo/process-links") return route.fulfill({ json: {
      processes: portfolio.map(item => ({ process_id: item.id, state: "no_log", name: null, columns: [], timezone: null })), links: [], separate: [],
    } });
    if (path === "/v1/workspace/processes/accessi" && request.method() === "PATCH") {
      const item = portfolio.find(process => process.id === "accessi")!;
      Object.assign(item, request.postDataJSON());
      return route.fulfill({ json: item });
    }
    const model = portfolio.find(item => path.endsWith("/" + item.bpmn_model_id));
    if (model) return route.fulfill({ json: { id: model.bpmn_model_id, name: model.name, process_id: model.id, xml: diagrams.get(model.id) } });
    if (path === `/v1/workspace/projects/${projectId}`) return route.fulfill({ json: {
      id: projectId, name: "Acquisti indiretti", client_id: "demo", client: "Azienda demo", status: "In corso", phase: "AS-IS", progress: 50, processes: processes.length,
      objective: "Ridurre l’attesa di approvazione preservando i controlli di spesa.", next_step: "Confrontare le alternative",
      process_items: processes, milestones: [], open_issues: [], deliverables: [],
    } });
    if (path.endsWith("/impact-review")) return route.fulfill({ json: {
      process_id: reviewId, base_revision: revision, xml: asIs, plan: null, actions: [{
        id: "una-firma", node_id: "seconda", node_name: "Seconda firma", kind: "candidate",
        title: "Una sola firma per gli acquisti standard", detail: "Fino a 5.000 €, una richiesta standard va a Ordini dopo la prima firma. Sopra soglia o in presenza di eccezioni, resta la seconda firma.",
        base_revision: revision, proposal_xml: proposal, created_at: "2026-12-22T09:00:00Z", created_by: "Consulente demo",
      }],
    } });
    if (path.endsWith("/simulation-template")) return route.fulfill({ json: template });
    if (path.endsWith("/simulation-provenance")) return route.fulfill({ json: { has_discovery: false, elements: [] } });
    if (path.endsWith("/simulation-scenarios")) return route.fulfill({ json: {
      bpmn_model_id: modelId, seed: 4242, baseline: scenario(1, "Processo attuale", "AS-IS"),
      alternatives: [scenario(2, "Seconda firma più rapida", "A")],
    } });
    if (path.endsWith("/simulation-runs")) return route.fulfill({ json: [
      run(41, 1, "Processo attuale", 36, 45), run(42, 2, "Seconda firma più rapida", 30, 43),
    ] });
    if (path.endsWith("/replay")) return route.fulfill({ json: {
      run_id: Number(path.split("/").at(-2)), schema_version: 1,
      replay: {
        schemaVersion: 1, meta: { start: "2026-10-10T09:00:00Z", durationSec: 300, totalCases: 400, sampledCases: 1, bucketSec: 100 },
        elements: { prima: { name: "Prima firma" }, seconda: { name: "Seconda firma" } },
        cases: [{ id: "demo", cycleSec: 300, events: [
          { el: "prima", enable: 0, start: 0, end: 100, res: "Acquisti" },
          { el: "seconda", enable: 100, start: 200, end: 300, res: "Acquisti" },
        ] }],
        series: { t: [0, 100, 200], byElement: {}, byResource: {}, global: { wip: [1, 1, 1], queued: [0, 1, 0], done: [0, 0, 1], throughputPerHour: [0, 0, 12], costAccrued: [0, 20, 45], avgCycleSec: [0, 0, 300] } },
        flows: {},
      },
    } });
    if (path.endsWith("/consulting-plan")) {
      if (request.method() === "PUT") saved = request.postDataJSON();
      return route.fulfill({ json: { plan: saved ?? comparisonPlan, replies: [] } });
    }
    return route.fulfill({ json: [] });
  });
  if (info.project.name === "chromium") await page.setViewportSize({ width: 1440, height: 960 });
  const capture = async (name: string) => page.screenshot({ path: info.outputPath(name + ".png"), animations: "disabled", scale: "css" });

  await page.goto(scope);
  const landscape = page.getByRole("region", { name: "Mappa dei processi aziendali" });
  const areas = landscape.getByRole("region", { name: "Aree aziendali" });
  await expect(areas.getByRole("button", { name: "Amministrazione", exact: true })).toBeVisible({ timeout: 40_000 });
  await expect(areas.locator(".board-link")).toHaveCount(3);
  const labelBounds = await Promise.all((await areas.locator(".board-link-label").all()).map(label => label.boundingBox()));
  for (const [index, first] of labelBounds.entries()) {
    expect(first).not.toBeNull();
    for (const second of labelBounds.slice(index + 1)) {
      expect(second).not.toBeNull();
      const overlapX = Math.min(first!.x + first!.width, second!.x + second!.width) - Math.max(first!.x, second!.x);
      const overlapY = Math.min(first!.y + first!.height, second!.y + second!.height) - Math.max(first!.y, second!.y);
      expect(Math.min(overlapX, overlapY)).toBeLessThanOrEqual(0);
    }
  }
  expect((await areas.locator(".board-frame").boundingBox())!.height).toBeGreaterThan(270);
  await areas.scrollIntoViewIfNeeded();
  await capture("00-aree-aziendali");

  // A tutto schermo si sposta e si rinomina, anche col dito.
  await areas.getByRole("button", { name: "Apri a tutto schermo" }).click();
  const full = page.getByRole("dialog", { name: "Aree aziendali" });
  await full.getByRole("button", { name: "Vedi tutto" }).click();
  const group = full.locator(".board-group", { has: page.getByRole("button", { name: "Tecnologia", exact: true }) });
  const before = (await group.boundingBox())!;
  await page.mouse.move(before.x + 30, before.y + 12);
  await page.mouse.down();
  await page.mouse.move(before.x + 60, before.y + 42, { steps: 4 });
  await page.mouse.up();
  await expect.poll(() => layout.area).toBeTruthy();
  const after = (await group.boundingBox())!;
  expect(Math.round(after.x - before.x)).toBe(30);
  expect(Math.round(after.y - before.y)).toBe(30);
  await full.getByRole("button", { name: "Rinomina Tecnologia" }).click();
  await page.keyboard.type("Sistemi");
  await page.keyboard.press("Enter");
  await expect(full.getByRole("button", { name: "Sistemi", exact: true })).toBeVisible();
  await capture("00-aree-tutto-schermo");
  await full.getByRole("button", { name: "Torna alla pagina" }).click();

  await landscape.getByRole("tab", { name: "Macroprocessi", exact: true }).click();
  const macros = landscape.getByRole("region", { name: "Macroprocessi" });
  await expect(macros.getByRole("link", { name: "Apri Verificare il fornitore" })).toHaveCount(2);
  await macros.scrollIntoViewIfNeeded();
  await capture("00-macroprocessi");
  await expect(macros.getByRole("button", { name: "Processi autonomi", exact: true })).toHaveCount(1);
  await macros.getByRole("button", { name: "Modifica Gestire gli accessi" }).press("Enter");
  const placement = page.getByRole("dialog");
  await placement.getByLabel("Macroprocessi", { exact: true }).fill("Abilitare il lavoro");
  await placement.getByRole("button", { name: "Aggiungi macroprocesso" }).click();
  await placement.getByRole("button", { name: "Salva modifiche", exact: true }).click();
  await expect(macros.getByRole("button", { name: "Abilitare il lavoro", exact: true })).toHaveCount(1);
  await expect(macros.getByRole("button", { name: "Processi autonomi", exact: true })).toHaveCount(0);
  await expect(placement).toBeHidden();

  await landscape.getByRole("tab", { name: "Interdipendenze" }).click();
  const overview = page.getByRole("region", { name: "Mappa delle interdipendenze" });
  await expect(overview.locator(".board-link")).toHaveCount(4, { timeout: 40_000 });
  await expect(overview.getByText("Lettura dei flussi in corso…")).toHaveCount(0);
  await overview.scrollIntoViewIfNeeded();
  await capture("00-interdipendenze");
  if (info.project.name === "chromium") {
    await overview.getByText("Tutta l’azienda", { exact: true }).click();
    await expect(overview.getByRole("button", { name: "Registrare la fattura", exact: true })).toHaveCount(1);
    await expect(overview.getByText("Lettura dei flussi in corso…")).toHaveCount(0);
    await overview.getByText("Progetto", { exact: true }).click();
    await overview.getByRole("button", { name: "Approvare la richiesta", exact: true }).hover();
    await expect(overview.locator(".board-link[data-related='true']")).toHaveCount(3);
    await expect(overview.locator(".board-link[data-related='false']")).toHaveCount(1);
  }
  await overview.getByRole("link", { name: "Mappa e catena" }).click();
  await expect(page.getByRole("heading", { name: "Architettura dei processi" })).toBeVisible();
  await expect(page.locator(".architecture-inspector").getByText("Richiesta approvata", { exact: true })).toBeVisible();
  await expect(page.getByText(/^Processo «Gestire gli accessi» aggiornato/)).toBeHidden({ timeout: 10_000 });
  await capture("01-mappa");
  await page.getByRole("button", { name: "Apri catena", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Intorno a Approvare la richiesta" })).toBeVisible();
  const chain = page.getByRole("region", { name: "Catena di lavoro" });
  await expect(chain.getByRole("button", { name: "Emettere l’ordine", exact: true })).toHaveCount(1);
  await expect(chain.getByRole("button", { name: "Registrare la richiesta", exact: true })).toHaveCount(1);
  await expect(chain.locator(".board-link")).toHaveCount(3);
  await capture("02-catena");
  await page.getByRole("link", { name: "Apri flusso", exact: true }).click();
  await expect(page.locator(".djs-element[data-element-id='seconda']").first()).toBeVisible();
  await capture("03-flusso");
  await page.getByRole("tab", { name: "Ipotesi To-Be" }).click();
  await expect(page.getByRole("heading", { name: "Alternative di processo" })).toBeVisible();
  await capture("04-alternative");
  await page.getByRole("button", { name: "Confronta As-Is e To-Be" }).click();
  const dialog = page.getByRole("dialog", { name: "Una sola firma per gli acquisti standard" });
  await expect(dialog.locator(".djs-element[data-element-id='soglia']").first()).toBeVisible();
  await expect(dialog.getByRole("region", { name: "Modifiche al diagramma" }).getByText("Serve seconda firma?", { exact: true })).toBeVisible();
  await expect(dialog.getByText("Nuovo percorso", { exact: true }).first()).toBeVisible();
  await capture("05-confronto-to-be");
  await dialog.getByRole("button", { name: "Aggiunto Serve seconda firma?" }).click();
  await expect(dialog.locator(".djs-element[data-element-id='soglia'].review-proposal-focus")).toBeVisible();
  if (info.project.name === "chromium") await capture("05-confronto-focus");
  await page.keyboard.press("Escape");
  await page.getByRole("link", { name: "Simula le alternative" }).click();
  await expect(page.getByRole("button", { name: "Prepara il pilota", exact: true })).toBeVisible();
  await capture("06-scenari");
  await page.getByRole("button", { name: "Prepara il pilota", exact: true }).click();
  const pilot = page.getByRole("dialog", { name: "Prepara il pilota" });
  await pilot.getByRole("button", { name: "Aggiungi al piano" }).click();
  await expect(pilot.getByText("Seconda firma più rapida", { exact: true })).toBeVisible();
  await capture("07-pilota");
  await pilot.getByRole("button", { name: "Salva piano" }).click();
  await expect.poll(() => saved).toMatchObject({ baseline: 41, alternative: 42, actions: [expect.objectContaining({ title: "Pilota · Seconda firma più rapida" })] });
  expect(errors).toEqual([]);
});
