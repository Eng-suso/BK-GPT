import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const studio = "/projects/sens-project/processes/sens-process/simulation";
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
  scenarioName: "Venti giorni", totalCases: 50, arrivalIntervalMinutes: 30, defaultTaskMinutes: 15,
  resources: [{ id: "r1", name: "Ufficio acquisti", costPerHour: 40, amount: 2, parametersConfirmed: true }],
  tasks: Object.fromEntries(tasks.map((t) => [t.element_id, { meanMinutes: 20, distribution: "norm", resourceId: "r1", assignmentSource: "manual" }])),
  gateways: { G_split: { F_high: 50, F_low: 50 } },
};

const run = {
  id: 42, bpmn_model_id: "sens-model", process_id: "sens-process", scenario_name: "Venti giorni",
  engine: "prosimos", status: "completed", request: {}, scenario: {}, result: {}, outputs: [], error: null,
  created_at: "2026-10-08T09:00:00Z", completed_at: "2026-10-08T09:01:00Z",
  summary: { casesCompleted: 50, cycle: { avg: 3600, p50: 3400, p90: 5200, p95: 5600 }, waiting: { avg: 900, p95: 1500, share: 0.25 },
    processing: { avg: 2700 }, cost: { total: 3000, perCase: 60 }, throughputPerHour: 2,
    byActivity: [{ el: "T_approve", name: "Approva", wait: { avg: 600 } }, { el: "T_pay", name: "Paga", wait: { avg: 300 } }],
    byResource: [], bottleneck: { el: "T_approve", name: "Approva" },
    horizon: { days: 20, arrivedCases: 330, completedCases: 318, openCases: 12, covered: true } },
};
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

const posted: { base: Record<string, unknown>; factors: { kind: string; element_id?: string; label: string }[] }[] = [];

async function fixture(page: Page, runs: unknown[] = [], stored: object = draft) {
  await page.addInitScript((stored) => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
    if (!sessionStorage.getItem("seeded")) {
      localStorage.setItem("delir-sim-scenario:sens-model", stored);
      sessionStorage.setItem("seeded", "1");
    }
  }, JSON.stringify(stored));
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    let data: unknown = [];
    if (path === "/v1/workspace/projects/sens-project") data = {
      id: "sens-project", client_id: "demo", client: "Azienda Demo", name: "Acquisti", phase: "AS-IS", status: "In corso", progress: 40, processes: 1,
      next_step: "Simulare la soglia", milestones: [], open_issues: [], deliverables: [],
      process_items: [{ id: "sens-process", project_id: "sens-project", bpmn_model_id: "sens-model", name: "Ciclo passivo", stage: "AS-IS", status: "Da validare", owner: "Acquisti", readiness: 80 }],
    };
    else if (path.endsWith("/simulation-template")) data = template;
    else if (path.endsWith("/simulation-provenance")) data = { has_discovery: false, elements: [] };
    else if (path.endsWith("/simulation-runs") && request.method() === "POST") data = { ...run, status: "pending", request: request.postDataJSON() };
    else if (path.endsWith("/simulation-sensitivity")) {
      posted.push(request.postDataJSON());
      data = [{ ...run, status: "pending", request: { sensitivity_study: "s1" } }];
    }
    else if (path.endsWith("/simulation-runs")) data = runs;
    else if (path.endsWith("/replay")) data = { run_id: 42, schema_version: 1, replay };
    else if (path.endsWith("/simulation-runs/42/model")) data = { run_id: 42, model };
    else if (path.endsWith("/experiments")) data = { bottleneck_el: null, bottleneck_name: null, factors: {}, experiments: [] };
    else if (path.endsWith("/sens-model")) data = { id: "sens-model", process_id: "sens-process", name: "Ciclo passivo", xml };
    await route.fulfill({ json: data });
  });
}

const mark = (kind: string, element_id: string | null, label: string, direction: "low" | "high") => ({ kind, element_id, label, direction, delta: 0.2 });
const variant = (id: number, sensitivity: object | null, cycle: number) => ({ ...run, id, scenario_name: `Venti giorni · ${id}`,
  request: { sensitivity_study: "s1", sensitivity, seed: 7 },
  summary: { ...run.summary, cycle: { ...run.summary.cycle, avg: cycle } } });
const study = [
  variant(42, null, 3600),
  variant(43, mark("duration", "T_approve", "Approva", "low"), 3000),
  variant(44, mark("duration", "T_approve", "Approva", "high"), 4500),
  variant(45, mark("arrival", null, "Tempo fra due arrivi", "low"), 6000),
  variant(46, mark("arrival", null, "Tempo fra due arrivi", "high"), 3100),
  variant(47, mark("gateway", "G_split", "Importo alto?", "low"), 3590),
  variant(48, mark("gateway", "G_split", "Importo alto?", "high"), 3610),
];

test("the readiness dialog starts a sensitivity study on the uncertain assumptions", async ({ page }) => {
  posted.length = 0;
  await fixture(page);
  await page.goto(`${studio}/scenario`);
  await page.getByRole("button", { name: "Strumenti", exact: true }).click();
  await page.getByRole("menuitem", { name: "Ipotesi e prontezza" }).click();

  const dialog = page.getByRole("dialog", { name: "Ipotesi e prontezza" });
  await expect(dialog.getByText(/ipotesi incerte, variate di ±20% una alla volta/)).toBeVisible();
  const axe = await new AxeBuilder({ page }).include('[role="dialog"]').withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);

  await dialog.getByRole("button", { name: "Analizza la sensitività" }).click();
  await expect(dialog).toBeHidden();
  await expect.poll(() => posted.length).toBe(1);
  const kinds = posted[0].factors.map((f) => f.kind);
  expect(kinds).toContain("duration");
  expect(kinds).toContain("gateway");
  expect(posted[0].base.scenario_name).toBe("Venti giorni");
});

test("the results show the tornado and what to ask first", async ({ page }) => {
  await fixture(page, study);
  await page.goto(`${studio}/overview`);

  const section = page.locator("[data-sim-sensitivity]");
  await expect(section.getByRole("heading", { name: "Sensitività delle ipotesi" })).toBeVisible();
  await expect(section.getByText("7 di 7 simulazioni completate.")).toBeVisible();
  const rows = section.locator("[data-sim-tornado-row]");
  await expect(rows).toHaveCount(3);
  await expect(rows.first().getByRole("rowheader")).toContainText("Tempo fra due arrivi");
  await expect(rows.last()).toContainText("dentro il rumore");
  await expect(section.getByText("Quanti casi arrivano davvero, e in quali giorni e ore?")).toBeVisible();
  await expect(section.getByText(/Quanto dura davvero «Approva»/)).toBeVisible();

  await section.getByRole("button", { name: "Costo medio per caso" }).click();
  await expect(section.getByRole("button", { name: "Costo medio per caso" })).toHaveAttribute("aria-pressed", "true");

  const axe = await new AxeBuilder({ page }).include("[data-sim-sensitivity]").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);
});
