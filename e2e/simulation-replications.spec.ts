import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const studio = "/projects/rep-project/processes/rep-process/simulation";
const xml = `<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_rules" targetNamespace="https://example.test/rules">
<bpmn:process id="Process_rules" isExecutable="false"><bpmn:startEvent id="Start" /><bpmn:task id="T_receive" name="Ricevi ordine" /><bpmn:exclusiveGateway id="G_split" name="Importo alto?" /><bpmn:task id="T_approve" name="Approva" /><bpmn:task id="T_pay" name="Paga" /><bpmn:endEvent id="End" />
<bpmn:sequenceFlow id="F0" sourceRef="Start" targetRef="T_receive" /><bpmn:sequenceFlow id="F1" sourceRef="T_receive" targetRef="G_split" /><bpmn:sequenceFlow id="F_high" sourceRef="G_split" targetRef="T_approve" /><bpmn:sequenceFlow id="F_low" sourceRef="G_split" targetRef="T_pay" /><bpmn:sequenceFlow id="F2" sourceRef="T_approve" targetRef="T_pay" /><bpmn:sequenceFlow id="F3" sourceRef="T_pay" targetRef="End" /></bpmn:process>
<bpmndi:BPMNDiagram id="Diagram_rules"><bpmndi:BPMNPlane id="Plane_rules" bpmnElement="Process_rules">
<bpmndi:BPMNShape id="Start_di" bpmnElement="Start"><dc:Bounds x="60" y="120" width="36" height="36" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="T_receive_di" bpmnElement="T_receive"><dc:Bounds x="140" y="98" width="120" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="G_split_di" bpmnElement="G_split" isMarkerVisible="true"><dc:Bounds x="300" y="113" width="50" height="50" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="T_approve_di" bpmnElement="T_approve"><dc:Bounds x="400" y="20" width="120" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="T_pay_di" bpmnElement="T_pay"><dc:Bounds x="560" y="98" width="120" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="End_di" bpmnElement="End"><dc:Bounds x="720" y="120" width="36" height="36" /></bpmndi:BPMNShape>
<bpmndi:BPMNEdge id="F0_di" bpmnElement="F0"><di:waypoint x="96" y="138" /><di:waypoint x="140" y="138" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F1_di" bpmnElement="F1"><di:waypoint x="260" y="138" /><di:waypoint x="300" y="138" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F_high_di" bpmnElement="F_high"><di:waypoint x="325" y="113" /><di:waypoint x="325" y="60" /><di:waypoint x="400" y="60" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F_low_di" bpmnElement="F_low"><di:waypoint x="350" y="138" /><di:waypoint x="560" y="138" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F2_di" bpmnElement="F2"><di:waypoint x="520" y="60" /><di:waypoint x="620" y="60" /><di:waypoint x="620" y="98" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F3_di" bpmnElement="F3"><di:waypoint x="680" y="138" /><di:waypoint x="720" y="138" /></bpmndi:BPMNEdge>
</bpmndi:BPMNPlane></bpmndi:BPMNDiagram></bpmn:definitions>`;

const tasks = [
  { element_id: "T_receive", name: "Ricevi ordine", type: "task" },
  { element_id: "T_approve", name: "Approva", type: "task" },
  { element_id: "T_pay", name: "Paga", type: "task" },
];
const template = {
  tasks,
  resources: [],
  standard_calendar: { id: "delir-calendar-standard", name: "Standard", periods: [{ from_day: "MONDAY", to_day: "FRIDAY", begin: "09:00", end: "17:00" }] },
  gateways: [{ element_id: "G_split", name: "Importo alto?", type: "exclusiveGateway", branches: [
    { flow_id: "F_high", flow_name: "", target_name: "Approva" },
    { flow_id: "F_low", flow_name: "", target_name: "Paga" },
  ] }],
};
// Bozza pronta: ruolo confermato e assegnato, cosi' il test parte dalle regole.
const draft = {
  scenarioName: "Base", totalCases: 50, arrivalIntervalMinutes: 30, defaultTaskMinutes: 15,
  resources: [{ id: "r1", name: "Ufficio acquisti", costPerHour: 40, amount: 2, parametersConfirmed: true }],
  tasks: Object.fromEntries(tasks.map((t) => [t.element_id, { meanMinutes: 20, distribution: "norm", resourceId: "r1", assignmentSource: "manual" }])),
  gateways: { G_split: { F_high: 50, F_low: 50 } },
};

const run = {
  id: 42, bpmn_model_id: "rep-model", process_id: "rep-process", scenario_name: "Base",
  engine: "prosimos", status: "completed", request: {}, scenario: {}, result: {}, outputs: [], error: null,
  created_at: "2026-10-08T09:00:00Z", completed_at: "2026-10-08T09:01:00Z",
  summary: { casesCompleted: 50, cycle: { avg: 3600, p50: 3400, p90: 5200, p95: 5600 }, waiting: { avg: 900, p95: 1500, share: 0.25 },
    processing: { avg: 2700 }, cost: { total: 3000, perCase: 60 }, throughputPerHour: 2,
    byActivity: [{ el: "T_approve", name: "Approva", wait: { avg: 600 } }, { el: "T_pay", name: "Paga", wait: { avg: 300 } }],
    byResource: [], bottleneck: { el: "T_approve", name: "Approva" } },
};
const member = (index: number, cycle: number) => ({ ...run, id: 40 + index, scenario_name: `Base · ${index}/3`,
  request: { replication_group: "g1", replication_index: index, seed: 100 + index },
  summary: { ...run.summary, cycle: { ...run.summary.cycle, avg: cycle } } });
const group = [member(1, 3600), member(2, 4200), member(3, 3900)];
const replay = {
  schemaVersion: 1, meta: { start: "2026-10-08T09:00:00Z", durationSec: 300, totalCases: 1, sampledCases: 1, bucketSec: 100 },
  elements: { T_receive: { name: "Ricevi ordine" }, T_approve: { name: "Approva" }, T_pay: { name: "Paga" } },
  cases: [{ id: "0", cycleSec: 300, events: [{ el: "T_receive", enable: 0, start: 0, end: 100, res: "Ufficio" }, { el: "T_pay", enable: 100, start: 150, end: 300, res: "Ufficio" }] }],
  series: { t: [0, 100, 200], byElement: {}, byResource: {}, global: { wip: [1, 1, 0], queued: [0, 0, 0], done: [0, 0, 1], throughputPerHour: [0, 0, 12], costAccrued: [0, 5, 10], avgCycleSec: [0, 0, 300] } },
  flows: {},
};
const rule = (op: string) => ({ any_of: [[{ attribute: "importo", operator: op, value: 5000 }]] });
const model = {
  schema_version: 1,
  arrival: { interarrival: { kind: "exponential", mean: 1800, minimum: 0, maximum: 18000 }, calendar_id: "delir-calendar-standard" },
  calendars: [{ id: "delir-calendar-standard", name: "Standard", periods: [{ from_day: "MONDAY", to_day: "FRIDAY", begin: "09:00:00", end: "17:00:00" }] }],
  pools: [{ id: "p", name: "Ufficio", resources: [{ id: "r1", name: "Ufficio acquisti", cost_per_hour: 40, amount: 2, calendar_id: "delir-calendar-standard" }] }],
  activities: tasks.map((t) => ({ element_id: t.element_id, name: t.name, assignments: [{ resource_id: "r1", duration: { kind: "normal", mean: 1200, std: 120, minimum: 840, maximum: 1560 }, provenance: { origin: "manual" } }] })),
  gateways: [{ element_id: "G_split", branches: [
    { flow_id: "F_high", probability: 0.5, condition: rule(">"), provenance: { origin: "manual" } },
    { flow_id: "F_low", probability: 0.5, condition: rule("<="), provenance: { origin: "manual" } },
  ] }],
  case_attributes: [{ name: "importo", distribution: { kind: "uniform", minimum: 100, maximum: 12000 }, provenance: { origin: "manual" } }],
};

async function fixture(page: Page, runs: unknown[] = []) {
  await page.addInitScript((stored) => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
    if (!sessionStorage.getItem("seeded")) {
      localStorage.setItem("delir-sim-scenario:rep-model", stored);
      sessionStorage.setItem("seeded", "1");
    }
  }, JSON.stringify(draft));
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    let data: unknown = [];
    if (path === "/v1/workspace/projects/rep-project") data = {
      id: "rep-project", client_id: "demo", client: "Azienda Demo", name: "Acquisti", phase: "AS-IS", status: "In corso", progress: 40, processes: 1,
      next_step: "Simulare la soglia", milestones: [], open_issues: [], deliverables: [],
      process_items: [{ id: "rep-process", project_id: "rep-project", bpmn_model_id: "rep-model", name: "Ciclo passivo", stage: "AS-IS", status: "Da validare", owner: "Acquisti", readiness: 80 }],
    };
    else if (path.endsWith("/simulation-template")) data = template;
    else if (path.endsWith("/simulation-provenance")) data = { has_discovery: false, elements: [] };
    else if (path.endsWith("/simulation-runs") && request.method() === "POST") data = { ...run, status: "pending", request: request.postDataJSON() };
    else if (path.endsWith("/simulation-runs")) data = runs;
    else if (path.endsWith("/replay")) data = { run_id: 42, schema_version: 1, replay };
    else if (path.endsWith("/simulation-runs/42/model")) data = { run_id: 42, model };
    else if (path.endsWith("/experiments")) data = { bottleneck_el: null, bottleneck_name: null, factors: {}, experiments: [] };
    else if (path.endsWith("/rep-model")) data = { id: "rep-model", process_id: "rep-process", name: "Ciclo passivo", xml };
    await route.fulfill({ json: data });
  });
}

test("the consultant repeats the scenario and the request asks for replications", async ({ page }) => {
  await fixture(page);
  await page.goto(`${studio}/scenario`);
  await page.getByLabel("Ripetizioni").fill("5");
  await expect(page.getByText(/non dipenderanno da un'estrazione fortunata/)).toBeVisible();
  const request = page.waitForRequest((req) => req.method() === "POST" && req.url().endsWith("/simulation-runs"));
  await page.getByRole("button", { name: "Avvia simulazione", exact: true }).click();
  expect((await request).postDataJSON().replications).toBe(5);
});

test("the results show each KPI of the group with its interval", async ({ page }) => {
  await fixture(page, group);
  await page.goto(`${studio}/workspace/41?panel=overview`);
  const section = page.locator("[data-sim-replications]");
  await expect(section).toContainText("Ripetizioni completate: 3 di 3.");
  await expect(section).toContainText("Tempo di attraversamento medio");
  await expect(section).toContainText("±");
  const axe = await new AxeBuilder({ page }).include("[data-sim-replications]").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);
});

test("the comparison says whether B is better across replications, with the interval", async ({ page }, testInfo) => {
  // B ripetuto con gli stessi seed di A e circa dieci minuti in meno per caso.
  const better = [1, 2, 3].map((index) => ({ ...member(index, [3000, 3620, 3290][index - 1]), id: 50 + index,
    scenario_name: `Più personale · ${index}/3`, request: { replication_group: "g2", replication_index: index, seed: 100 + index } }));
  await fixture(page, [...group, ...better]);
  await page.goto(`${studio}/workspace/41?view=compare&panel=compare&a=41&b=51`);
  const section = page.locator("[data-sim-replication-delta]");
  await expect(section).toContainText("Differenza sulle ripetizioni");
  await expect(section).toContainText("stessi seed");
  const cycle = section.getByRole("row", { name: /Tempo di attraversamento medio/ });
  await expect(cycle).toContainText("B migliore");
  await expect(cycle).toContainText("±");
  await expect(section.getByRole("columnheader", { name: "Probabilità che B sia migliore" })).toBeVisible();
  await expect(cycle.locator("[data-sim-replication-prob]")).toContainText("%");
  await expect(section.getByRole("row", { name: /Costo medio per caso/ })).toContainText("Differenza non certa");
  await section.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `.tmp/replication-delta-${testInfo.project.name}.png` });
  const axe = await new AxeBuilder({ page }).include("[data-sim-replication-delta]").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);
});

test("the comparison of single runs explains how to make it reliable", async ({ page }) => {
  await fixture(page, [run, { ...run, id: 43, scenario_name: "Alternativa" }]);
  await page.goto(`${studio}/workspace/42?view=compare&panel=compare&a=42&b=43`);
  await expect(page.locator("[data-sim-replication-delta-hint]")).toContainText("ripeti entrambi gli scenari almeno due volte");
});

test("replications of two different models are not compared", async ({ page }) => {
  const other = [1, 2].map((index) => ({ ...member(index, 3000), id: 60 + index, bpmn_model_id: "other-model",
    request: { replication_group: "g3", replication_index: index, seed: 100 + index } }));
  await fixture(page, [...group, ...other]);
  await page.goto(`${studio}/workspace/41?view=compare&panel=compare&a=41&b=61`);
  await expect(page.getByRole("status").filter({ hasText: /modell/i }).first()).toBeVisible();
  await expect(page.locator("[data-sim-replication-delta], [data-sim-replication-delta-hint]")).toHaveCount(0);
});
