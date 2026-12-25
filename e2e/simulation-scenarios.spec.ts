import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";

import { applyScenarioPatch, type ScenarioPatchOp } from "../frontend/src/features/process/simulation/scenarioPatch";

/** SIM-14: il workspace degli scenari AS-IS | A | B, dal pannello allo studio. */

const studio = "/projects/ws-project/processes/ws-process/simulation";
const xml = `<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_ws" targetNamespace="https://example.test/ws">
<bpmn:process id="Process_ws" isExecutable="false"><bpmn:startEvent id="Start" /><bpmn:task id="T_receive" name="Ricevi ordine" /><bpmn:task id="T_approve" name="Approva" /><bpmn:endEvent id="End" />
<bpmn:sequenceFlow id="F0" sourceRef="Start" targetRef="T_receive" /><bpmn:sequenceFlow id="F1" sourceRef="T_receive" targetRef="T_approve" /><bpmn:sequenceFlow id="F2" sourceRef="T_approve" targetRef="End" /></bpmn:process>
<bpmndi:BPMNDiagram id="Diagram_ws"><bpmndi:BPMNPlane id="Plane_ws" bpmnElement="Process_ws">
<bpmndi:BPMNShape id="Start_di" bpmnElement="Start"><dc:Bounds x="60" y="120" width="36" height="36" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="T_receive_di" bpmnElement="T_receive"><dc:Bounds x="140" y="98" width="120" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="T_approve_di" bpmnElement="T_approve"><dc:Bounds x="320" y="98" width="120" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="End_di" bpmnElement="End"><dc:Bounds x="500" y="120" width="36" height="36" /></bpmndi:BPMNShape>
<bpmndi:BPMNEdge id="F0_di" bpmnElement="F0"><di:waypoint x="96" y="138" /><di:waypoint x="140" y="138" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F1_di" bpmnElement="F1"><di:waypoint x="260" y="138" /><di:waypoint x="320" y="138" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F2_di" bpmnElement="F2"><di:waypoint x="440" y="138" /><di:waypoint x="500" y="138" /></bpmndi:BPMNEdge>
</bpmndi:BPMNPlane></bpmndi:BPMNDiagram></bpmn:definitions>`;

/** Il To-Be: un controllo e una scelta nuovi, prima dell'approvazione. */
const toBeXml = xml
  .replace('<bpmn:endEvent id="End" />', '<bpmn:task id="T_check" name="Controllo automatico" /><bpmn:exclusiveGateway id="G_limit" name="Sopra soglia?" /><bpmn:endEvent id="End" />')
  .replace('targetRef="T_approve" />', 'targetRef="T_check" /><bpmn:sequenceFlow id="F3" sourceRef="T_check" targetRef="G_limit" /><bpmn:sequenceFlow id="F4" name="Sì" sourceRef="G_limit" targetRef="T_approve" /><bpmn:sequenceFlow id="F5" name="No" sourceRef="G_limit" targetRef="End" />')
  .replace("</bpmndi:BPMNPlane>", '<bpmndi:BPMNShape id="T_check_di" bpmnElement="T_check"><dc:Bounds x="140" y="240" width="120" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="G_limit_di" bpmnElement="G_limit"><dc:Bounds x="355" y="255" width="50" height="50" /></bpmndi:BPMNShape><bpmndi:BPMNEdge id="F3_di" bpmnElement="F3"><di:waypoint x="260" y="280" /><di:waypoint x="355" y="280" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F4_di" bpmnElement="F4"><di:waypoint x="380" y="255" /><di:waypoint x="380" y="178" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F5_di" bpmnElement="F5"><di:waypoint x="405" y="280" /><di:waypoint x="518" y="280" /><di:waypoint x="518" y="156" /></bpmndi:BPMNEdge></bpmndi:BPMNPlane>');
const tasks = [
  { element_id: "T_receive", name: "Ricevi ordine", type: "task" },
  { element_id: "T_approve", name: "Approva", type: "task" },
];
const template = {
  tasks,
  resources: [],
  standard_calendar: { id: "delir-calendar-standard", name: "Standard", periods: [{ from_day: "MONDAY", to_day: "FRIDAY", begin: "09:00", end: "17:00" }] },
  gateways: [],
};
const toBeTemplate = {
  ...template,
  tasks: [...tasks, { element_id: "T_check", name: "Controllo automatico", type: "task" }],
  gateways: [{ element_id: "G_limit", name: "Sopra soglia?", type: "exclusiveGateway", branches: [
    { flow_id: "F4", flow_name: "Sì", target_name: "Approva" }, { flow_id: "F5", flow_name: "No", target_name: "" },
  ] }],
};
const proposal = {
  id: "una-firma", node_id: "T_approve", node_name: "Approva", kind: "candidate", title: "Approva solo sopra soglia", detail: "Sotto soglia basta il controllo automatico.",
  base_revision: "rev-1", proposal_xml: toBeXml, created_at: "2026-12-22T09:00:00Z", created_by: "Consulente demo",
};
const draft = {
  scenarioName: "Situazione attuale", totalCases: 50, arrivalIntervalMinutes: 30, defaultTaskMinutes: 15,
  resources: [{ id: "r1", name: "Ufficio acquisti", costPerHour: 40, amount: 2, parametersConfirmed: true }],
  tasks: Object.fromEntries(tasks.map((t) => [t.element_id, { meanMinutes: 20, distribution: "norm", resourceId: "r1", assignmentSource: "manual" }])),
  gateways: {},
};

type Scenario = { id: number; kind: "baseline" | "alternative"; label: string; name: string; revision: number; draft?: object; patch: ScenarioPatchOp[]; outcome?: object | null; drawing?: object | null };

/** Un workspace finto con le stesse regole del backend: revisioni, lettere, patch risolte. */
class Workspace {
  seed = 4242;
  baseline: Scenario | null = null;
  alternatives: Scenario[] = [];
  private nextId = 1;
  requests: { method: string; path: string; body: unknown }[] = [];
  failNext: number | null = null;
  drawing = "fp-today";

  json() {
    const base = this.baseline?.draft ?? {};
    const view = (s: Scenario) => {
      const { draft: resolved, conflicts } = s.kind === "baseline" ? { draft: base, conflicts: [] } : applyScenarioPatch(base, s.patch);
      return { id: s.id, kind: s.kind, label: s.label, name: s.name, revision: s.revision, draft: resolved, patch: s.patch, conflicts, created_at: "", updated_at: "", outcome: s.outcome ?? null, drawing: s.drawing ?? null };
    };
    return { bpmn_model_id: "ws-model", bpmn_fingerprint: this.drawing, seed: this.baseline ? this.seed : null, baseline: this.baseline && view(this.baseline), alternatives: this.alternatives.map(view) };
  }

  seedWith(baseline: object, ...alternatives: { name: string; patch: ScenarioPatchOp[]; revision?: number }[]) {
    this.baseline = { id: this.nextId++, kind: "baseline", label: "AS-IS", name: "Situazione attuale", revision: 1, draft: baseline, patch: [] };
    alternatives.forEach((alt, index) => this.alternatives.push({ id: this.nextId++, kind: "alternative", label: "ABCDE"[index], name: alt.name, revision: alt.revision ?? 1, patch: alt.patch }));
    return this;
  }

  handle(method: string, path: string, body: Record<string, unknown> | null): { status: number; json: unknown } {
    this.requests.push({ method, path, body });
    if (this.failNext !== null && method !== "GET") {
      const status = this.failNext;
      this.failNext = null;
      return { status, json: { error: { message: "conflitto" } } };
    }
    if (path.endsWith("/outcome")) {
      // SIM-28: il server misura il prima e il dopo; qui un esito fisso, con la previsione ricevuta.
      const scenario = this.alternatives.find((s) => s.id === Number(path.split("/").at(-2)))!;
      const predicted = (body?.predicted ?? {}) as Record<string, { as_is: number; alternative: number; half?: number }>;
      scenario.outcome = method === "DELETE" ? null : {
        implemented_on: body!.implemented_on, recorded_at: "2026-02-01T00:00:00Z", as_is_run_id: body!.as_is_run_id, alternative_run_id: body!.alternative_run_id,
        before: { event_log_id: body!.before_event_log_id, name: "erp.csv", cases: 40 }, after: { event_log_id: body!.after_event_log_id, name: "erp.csv", cases: 38 },
        kpis: Object.entries(predicted).map(([kpi, p]) => {
          const change = (p.alternative - p.as_is) / p.as_is;
          const half = p.half === undefined ? null : p.half / p.as_is;
          return { kpi, predicted_change: change, predicted_low: half === null ? null : change - half, predicted_high: half === null ? null : change + half,
            // L'osservato a meta' dell'intervallo previsto: dentro.
            before: 3600, after: 3600 * (1 + change - (half ?? 0.02) / 2), observed_change: change - (half ?? 0.02) / 2, error: -(half ?? 0.02) / 2, within: half === null ? null : true };
        }),
      };
      return { status: 200, json: this.json() };
    }
    const id = Number(path.split("/").pop());
    if (method === "PUT") {
      if (!this.baseline) this.baseline = { id: this.nextId++, kind: "baseline", label: "AS-IS", name: String(body!.name), revision: 1, draft: body!.draft as object, patch: [] };
      else {
        if (body!.revision !== this.baseline.revision) return { status: 409, json: {} };
        Object.assign(this.baseline, { name: body!.name, draft: body!.draft, revision: this.baseline.revision + 1 });
        if (typeof body!.seed === "number") this.seed = body!.seed;
      }
    } else if (method === "POST") {
      const label = "ABCDE".split("").find((l) => !this.alternatives.some((s) => s.label === l))!;
      this.alternatives.push({ id: this.nextId++, kind: "alternative", label, name: String(body!.name), revision: 1, patch: (body!.patch as ScenarioPatchOp[]) ?? [],
        drawing: body!.proposal_id ? { proposal_id: body!.proposal_id, bpmn_xml: toBeXml, fingerprint: "fp-to-be", base_fingerprint: "fp-today" } : null });
    } else if (method === "PATCH") {
      const scenario = this.alternatives.find((s) => s.id === id)!;
      if (body!.revision !== scenario.revision) return { status: 409, json: {} };
      if (body!.name) scenario.name = String(body!.name);
      if (body!.patch) scenario.patch = body!.patch as ScenarioPatchOp[];
      scenario.revision += 1;
    } else if (method === "DELETE") {
      this.alternatives = this.alternatives.filter((s) => s.id !== id);
    }
    return { status: 200, json: this.json() };
  }
}

const summary = (cycle: number) => ({
  casesCompleted: 50, cycle: { avg: cycle, p50: cycle, p90: cycle * 1.4, p95: cycle * 1.5 }, waiting: { avg: cycle / 4, p95: cycle / 2, share: 0.25 },
  processing: { avg: cycle * 0.75 }, cost: { total: 3000, perCase: 60 }, throughputPerHour: 2,
  byActivity: [{ el: "T_approve", name: "Approva", wait: { avg: 600 } }], byResource: [], bottleneck: { el: "T_approve", name: "Approva" },
});
const run = (id: number, scenarioId: number, cycle: number, extra: Record<string, unknown> = {}) => ({
  id, bpmn_model_id: "ws-model", process_id: "ws-process", scenario_name: `Run ${id}`, engine: "prosimos", status: "completed",
  request: { workspace_scenario: { id: scenarioId, revision: 1, baseline_revision: 1 }, ...extra }, scenario: {}, result: {}, outputs: [], error: null,
  created_at: "2026-10-10T09:00:00Z", completed_at: "2026-10-10T09:01:00Z", summary: summary(cycle),
});
const group = (firstId: number, scenarioId: number, name: string, cycles: number[]) => cycles.map((cycle, i) =>
  run(firstId + i, scenarioId, cycle, { replication_group: name, replication_index: i + 1, seed: 4242 + i }));

const replay = {
  schemaVersion: 1, meta: { start: "2026-10-10T09:00:00Z", durationSec: 300, totalCases: 1, sampledCases: 1, bucketSec: 100 },
  elements: { T_receive: { name: "Ricevi ordine" }, T_approve: { name: "Approva" } },
  cases: [{ id: "0", cycleSec: 300, events: [{ el: "T_receive", enable: 0, start: 0, end: 100, res: "Ufficio" }, { el: "T_approve", enable: 100, start: 150, end: 300, res: "Ufficio" }] }],
  series: { t: [0, 100, 200], byElement: {}, byResource: {}, global: { wip: [1, 1, 0], queued: [0, 0, 0], done: [0, 0, 1], throughputPerHour: [0, 0, 12], costAccrued: [0, 5, 10], avgCycleSec: [0, 0, 300] } },
  flows: {},
};

async function fixture(page: Page, workspace: Workspace, runs: unknown[] = [], proposals: unknown[] = []) {
  await page.addInitScript((stored) => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
    if (!sessionStorage.getItem("seeded")) {
      localStorage.setItem("delir-sim-scenario:ws-model", stored);
      sessionStorage.setItem("seeded", "1");
    }
  }, JSON.stringify(draft));
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/rules")) {
      const rule = (id: string, step: string, status: string, proposed: number) => ({ id, text: "", rule: { kind: "must_happen", step, other: null, within_days: null, times: null, when: null },
        status, today_violated: 0, today_cases: 50, proposed_violated: proposed, proposed_cases: 50 });
      await route.fulfill({ json: { rules: [rule("r1", "Ricevi ordine", "kept", 0), rule("r2", "Approva", "broken", 40)] } });
      return;
    }
    if (path.includes("/simulation-scenarios")) {
      const result = workspace.handle(request.method(), path, request.method() === "GET" || request.method() === "DELETE" ? null : request.postDataJSON());
      await route.fulfill({ status: result.status, json: result.json });
      return;
    }
    let data: unknown = [];
    if (path === "/v1/workspace/projects/ws-project") data = {
      id: "ws-project", client_id: "demo", client: "Azienda Demo", name: "Acquisti", phase: "AS-IS", status: "In corso", progress: 40, processes: 1,
      next_step: "Confrontare gli scenari", milestones: [], open_issues: [], deliverables: [],
      process_items: [{ id: "ws-process", project_id: "ws-project", bpmn_model_id: "ws-model", name: "Ciclo passivo", stage: "AS-IS", status: "Da validare", owner: "Acquisti", readiness: 80 }],
    };
    else if (path.endsWith("/simulation-template")) data = String(request.postDataJSON()?.current_bpmn_xml ?? "").includes("T_check") ? toBeTemplate : template;
    else if (path.endsWith("/impact-review")) data = { process_id: "ws-process", base_revision: "rev-1", xml, plan: null, actions: proposals };
    else if (path.endsWith("/downstream-processes")) data = { processes: [
      { process_id: "pay", name: "Pagamenti", from_name: "Ciclo passivo", steps: 1, linked: 200, after: 180, wait: { cases: 180, typical: 172800, average: 180000, p90: 300000 } },
    ] };
    else if (path.endsWith("/simulation-provenance")) data = { has_discovery: false, elements: [] };
    else if (path.endsWith("/simulation-runs") && request.method() === "POST") data = { ...run(99, 0, 3600), status: "pending", summary: null, request: request.postDataJSON() };
    else if (path.endsWith("/simulation-runs")) data = runs;
    else if (path.endsWith("/replay")) data = { run_id: 41, schema_version: 1, replay };
    else if (path.endsWith("/experiments")) data = { bottleneck_el: null, bottleneck_name: null, factors: {}, experiments: [] };
    else if (path.endsWith("/simulation-narrative")) {
      // SIM-24b: il backend rimette i valori dei KPI al posto dei segnaposto; qui il testo e' gia' verificato.
      narrativeRequests.push(request.postDataJSON());
      data = { text: "Con un approvatore in più un caso si chiude prima; il lavoro si accumula ancora davanti ad Approva.", cited: ["K1"] };
    }
    else if (path.endsWith("/ws-model")) data = { id: "ws-model", process_id: "ws-process", name: "Ciclo passivo", xml };
    else if (path.endsWith("/processes/ws-process/event-logs")) data = [{
      id: "elog-1", process_id: "ws-process", name: "erp.csv", format: "csv", delimiter: ";", byte_size: 100, stored_size: 100, content_hash: "abc", row_count: 80,
      columns: ["Caso"], status: "mapped", mapping: null, template: null, created_at: "2026-02-01T00:00:00Z", mapped_at: "2026-02-01T00:00:00Z",
    }];
    await route.fulfill({ json: data });
  });
}

const narrativeRequests: unknown[] = [];
const tabs = (page: Page) => page.locator("[data-sim-scenario-tabs]");

test("the AS-IS comes from the draft and a new scenario keeps only its changes", async ({ page }, testInfo) => {
  const workspace = new Workspace();
  await fixture(page, workspace);
  await page.goto(`${studio}/scenario`);
  await page.getByRole("combobox", { name: "Sezioni dello scenario" }).click();
  await page.getByRole("option", { name: "Risorse", exact: true }).click();

  // L'AS-IS nasce dalla bozza che il browser aveva gia'.
  await expect(tabs(page).getByRole("button", { name: "AS-IS", exact: true })).toHaveAttribute("aria-pressed", "true");
  const created = workspace.requests.find((r) => r.method === "PUT");
  expect((created?.body as { draft: { totalCases: number } }).draft.totalCases).toBe(50);
  await expect(tabs(page)).toContainText("Stai modificando l'AS-IS");

  await tabs(page).getByRole("button", { name: "Nuovo scenario", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Nuovo scenario" });
  await dialog.getByLabel("Nome dello scenario").fill("+1 approvatore");
  await dialog.getByRole("button", { name: "Crea scenario", exact: true }).click();
  await expect(tabs(page).getByRole("button", { name: "A · +1 approvatore", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page).toHaveURL(/scenario=2/);
  await expect(tabs(page)).toContainText("Ancora uguale all'AS-IS");

  // +1 approvatore: una sola differenza, sulla risorsa per id.
  await page.getByLabel("Unità disponibili").first().fill("3");
  // Da tastiera: l'intestazione fissa della sezione copre il bottone nel pannello stretto.
  await page.getByRole("button", { name: "Conferma capacità e costo" }).first().focus();
  await page.keyboard.press("Enter");
  await expect(tabs(page)).toContainText("Ufficio acquisti · Unità: 2 → 3");
  await expect.poll(() => (workspace.alternatives[0]?.patch ?? [])).toEqual([{ op: "set", path: ["resources", { id: "r1" }, "amount"], value: 3 }]);

  await tabs(page).scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("scenario-tabs.png"), animations: "disabled" });
  const axe = await new AxeBuilder({ page }).include("[data-sim-scenario-tabs]").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);

  // Il run porta lo scenario, le revisioni e il seed comune.
  const request = page.waitForRequest((req) => req.method() === "POST" && req.url().endsWith("/simulation-runs"));
  await page.getByRole("button", { name: "Avvia simulazione", exact: true }).click();
  const body = (await request).postDataJSON();
  expect(body.workspace_scenario).toEqual({ id: 2, revision: workspace.alternatives[0].revision, baseline_revision: 1 });
  expect(body.seed).toBe(4242);
  expect(body.scenario_name).toBe("A · +1 approvatore");
  expect(body.resources[0].amount).toBe(3);

  // Ripristina: lo scenario torna uguale all'AS-IS.
  await tabs(page).locator("[data-sim-scenario-changes] > summary").click();
  await tabs(page).getByRole("button", { name: /Riporta Ufficio acquisti · Unità/ }).click();
  await expect(tabs(page)).toContainText("Ancora uguale all'AS-IS");
  expect(workspace.alternatives[0].patch).toEqual([]);

  // L'AS-IS resta com'era.
  await tabs(page).getByRole("button", { name: "AS-IS", exact: true }).click();
  await expect(page.getByLabel("Unità disponibili").first()).toHaveValue("2");
});

test("duplicating and deleting a scenario, and a change made elsewhere", async ({ page }) => {
  const workspace = new Workspace().seedWith(draft, { name: "+1 approvatore", patch: [{ op: "set", path: ["resources", { id: "r1" }, "amount"], value: 3 }] });
  await fixture(page, workspace);
  await page.goto(`${studio}/scenario?scenario=2`);
  await expect(tabs(page)).toContainText("1 modifica rispetto all'AS-IS");

  await tabs(page).getByRole("button", { name: "Azioni su A · +1 approvatore", exact: true }).click();
  await page.getByRole("menuitem", { name: "Duplica" }).click();
  const dialog = page.getByRole("dialog", { name: "Nuovo scenario" });
  await expect(dialog.getByLabel("Nome dello scenario")).toHaveValue("+1 approvatore (copia)");
  await dialog.getByRole("button", { name: "Crea scenario", exact: true }).click();
  await expect(tabs(page).getByRole("button", { name: "B · +1 approvatore (copia)", exact: true })).toHaveAttribute("aria-pressed", "true");
  expect(workspace.alternatives[1].patch).toEqual(workspace.alternatives[0].patch);

  await tabs(page).getByRole("button", { name: "Azioni su B · +1 approvatore (copia)", exact: true }).click();
  await page.getByRole("menuitem", { name: "Elimina scenario" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Elimina", exact: true }).click();
  await expect(tabs(page).getByRole("button", { name: /^B ·/ })).toHaveCount(0);
  await expect(tabs(page).getByRole("button", { name: "AS-IS", exact: true })).toHaveAttribute("aria-pressed", "true");

  // Un'altra scheda ha salvato prima: il pannello ricarica e lo dice.
  workspace.failNext = 409;
  await page.getByLabel("Casi", { exact: true }).fill("80");
  await expect(page.getByRole("alert").filter({ hasText: "cambiato altrove" })).toBeVisible();
});

test("the Workspace tool compares every scenario with the AS-IS, with the interval", async ({ page }, testInfo) => {
  const workspace = new Workspace().seedWith(draft,
    { name: "+1 approvatore", patch: [{ op: "set", path: ["resources", { id: "r1" }, "amount"], value: 3 }] },
    { name: "Turni", patch: [{ op: "set", path: ["totalCases"], value: 60 }], revision: 2 });
  const runs = [
    ...group(41, 1, "g-asis", [3600, 3720, 3660]),
    ...group(51, 2, "g-a", [3000, 3130, 3070]),
    run(61, 3, 3500),
  ];
  await fixture(page, workspace, runs);
  await page.goto(`${studio}/workspace/41?panel=scenarios`);
  const panel = page.locator("[data-sim-scenario-workspace]");
  await expect(panel).toContainText("Seed comune: 4242");

  const asIs = panel.locator('[data-sim-workspace-row="AS-IS"]');
  const a = panel.locator('[data-sim-workspace-row="A"]');
  const b = panel.locator('[data-sim-workspace-row="B"]');
  await expect(asIs).toContainText("Aggiornato");
  await expect(asIs).toContainText("3 ripetizioni");
  await expect(a).toContainText("Aggiornato");
  await expect(a).toContainText("±");
  await expect(a).toContainText("Migliore");
  await expect(panel.locator('[data-sim-workspace-method="paired"]')).toBeVisible();
  // Due alternative contro l'AS-IS: probabilita' e intervallo corretto per due confronti.
  await expect(a.locator("[data-sim-workspace-prob]").first()).toContainText("probabilità che sia migliore");
  await expect(a).not.toContainText("100%");
  await expect(panel.locator('[data-sim-workspace-method="bonferroni"]')).toContainText("Con 2 scenari a confronto");
  // Turni e' cambiato dopo il suo run: da rifare.
  await expect(b).toContainText("Da rifare");

  await panel.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("scenario-workspace.png"), animations: "disabled" });
  await page.setViewportSize({ width: 390, height: 844 });
  await panel.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("scenario-workspace-mobile.png"), animations: "disabled" });
  await page.setViewportSize({ width: 1440, height: 900 });
  const axe = await new AxeBuilder({ page }).include("[data-sim-scenario-workspace]").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);

  // Esegui solo cio' che serve: Turni, con il seed comune.
  const request = page.waitForRequest((req) => req.method() === "POST" && req.url().endsWith("/simulation-runs"));
  await panel.getByRole("button", { name: "Esegui gli scenari da aggiornare", exact: true }).click();
  const body = (await request).postDataJSON();
  expect(body.workspace_scenario).toEqual({ id: 3, revision: 2, baseline_revision: 1 });
  expect(body.total_cases).toBe(60);
  expect(body.seed).toBe(4242);

  await panel.getByRole("button", { name: "Mostra A · +1 approvatore contro l'AS-IS sul processo", exact: true }).click();
  await expect(page).toHaveURL(/a=41/);
  await expect(page).toHaveURL(/b=51/);
  await expect(page).toHaveURL(/panel=compare/);
});

test("an alternative's decision record downloads as one printable page (SIM-27)", async ({ page }, testInfo) => {
  const workspace = new Workspace().seedWith(draft,
    { name: "+1 approvatore", patch: [{ op: "set", path: ["resources", { id: "r1" }, "amount"], value: 3 }] });
  await fixture(page, workspace, [...group(41, 1, "g-asis", [3600, 3720, 3660]), ...group(51, 2, "g-a", [3000, 3130, 3070])]);
  await page.goto(`${studio}/workspace/41?panel=scenarios`);
  const panel = page.locator("[data-sim-scenario-workspace]");
  await expect(panel.locator('[data-sim-workspace-row="AS-IS"]')).toContainText("Aggiornato");
  await expect(panel.locator('[data-sim-workspace-row="AS-IS"] [data-sim-decision-record]')).toHaveCount(0);
  // SIM-24: la lettura calcolata, vincolo e scambio tempo/costo.
  const reading = panel.locator('[data-sim-workspace-reading-row="A"]');
  await expect(reading).toContainText("Il vincolo resta «Approva».");
  await expect(reading).toContainText("per caso, a costo invariato.");

  const download = page.waitForEvent("download");
  await panel.getByRole("button", { name: "Scarica il decision record di A · +1 approvatore", exact: true }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/^decision-record-A-\d{4}-\d{2}-\d{2}\.html$/);
  const path = testInfo.outputPath("decision-record.html");
  await file.saveAs(path);
  const html = (await import("node:fs")).readFileSync(path, "utf-8");
  expect(html).toContain("<title>Decision record · A · +1 approvatore</title>");
  expect(html).toContain("Cosa cambia rispetto all&#39;AS-IS");
  expect(html).toMatch(/Unità: 2 → 3/);
  expect(html).toContain("Confronto a coppie");
  expect(html).toContain("<b>Lettura.</b> Il vincolo resta «Approva».");
  expect(html).toContain("Nessuno studio di sensitività su questo scenario");

  // La pagina scaricata si legge da sola e regge axe.
  await page.goto(`file://${path}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Decision record · A · +1 approvatore");
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);
});

test("the reading of an alternative is written for the client with the numbers of the runs (SIM-24b)", async ({ page }, testInfo) => {
  narrativeRequests.length = 0;
  const workspace = new Workspace().seedWith(draft,
    { name: "+1 approvatore", patch: [{ op: "set", path: ["resources", { id: "r1" }, "amount"], value: 3 }] });
  await fixture(page, workspace, [...group(41, 1, "g-asis", [3600, 3720, 3660]), ...group(51, 2, "g-a", [3000, 3130, 3070])]);
  await page.goto(`${studio}/workspace/41?panel=scenarios`);
  const panel = page.locator("[data-sim-scenario-workspace]");
  const reading = panel.locator('[data-sim-workspace-reading-row="A"]');
  await expect(reading).toContainText("Il vincolo resta «Approva».");
  expect(narrativeRequests).toEqual([]);

  await reading.getByRole("button", { name: "Scrivi il testo per il cliente · A · +1 approvatore" }).click();
  const text = reading.getByRole("figure", { name: "Testo per il cliente di A · +1 approvatore" });
  await expect(text).toContainText("un caso si chiude prima");
  await expect(text).toContainText("ogni numero viene dai run");
  const sent = narrativeRequests[0] as { language: string; scenario_name: string; kpis: { label: string; value: string; verdict: string }[]; names: string[] };
  expect(sent.language).toBe("it");
  expect(sent.scenario_name).toBe("A · +1 approvatore");
  expect(sent.kpis[0]?.label).toBe("Tempo di attraversamento medio");
  expect(sent.kpis[0]?.verdict).toBe("better");
  expect(sent.names).toContain("Approva");
  await reading.scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("client-narrative.png"), animations: "disabled" });
  const axe = await new AxeBuilder({ page }).include('[data-sim-workspace-reading-row="A"]').withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);

  // Il testo finisce nel decision record dell'alternativa, con la sua fonte.
  const download = page.waitForEvent("download");
  await panel.getByRole("button", { name: "Scarica il decision record di A · +1 approvatore", exact: true }).click();
  const path = testInfo.outputPath("decision-record-narrative.html");
  await (await download).saveAs(path);
  const html = (await import("node:fs")).readFileSync(path, "utf-8");
  expect(html).toContain("<b>Testo per il cliente.</b> Con un approvatore in più un caso si chiude prima");
});

test("the Workspace tool gives no verdict between runs on different AS-IS versions", async ({ page }) => {
  const workspace = new Workspace().seedWith(draft, { name: "+1 approvatore", patch: [{ op: "set", path: ["resources", { id: "r1" }, "amount"], value: 3 }] });
  workspace.baseline!.revision = 2;
  const on = (scenarioId: number, baselineRevision: number) => ({ workspace_scenario: { id: scenarioId, revision: 1, baseline_revision: baselineRevision } });
  const runs = [
    ...[3600, 3720, 3660].map((cycle, i) => run(41 + i, 1, cycle, { ...on(1, 2), replication_group: "g-asis", replication_index: i + 1, seed: 4242 + i })),
    ...[3000, 3130, 3070].map((cycle, i) => run(51 + i, 2, cycle, { ...on(2, 1), replication_group: "g-a", replication_index: i + 1, seed: 4242 + i })),
  ];
  await fixture(page, workspace, runs);
  await page.goto(`${studio}/workspace/41?panel=scenarios`);
  const a = page.locator('[data-sim-scenario-workspace] [data-sim-workspace-row="A"]');
  await expect(a).toContainText("Da rifare");
  await expect(a.locator("[data-sim-workspace-mismatch]")).toBeVisible();
  await expect(a.getByRole("status")).toContainText("partono da modelli diversi");
  await expect(a).not.toContainText("Migliore");
  await expect(a).not.toContainText("Δ");
});

test("the Workspace tool asks to rerun a scenario simulated on another process diagram", async ({ page }) => {
  const workspace = new Workspace().seedWith(draft, { name: "+1 approvatore", patch: [{ op: "set", path: ["resources", { id: "r1" }, "amount"], value: 3 }] });
  const fingerprinted = workspace.json.bind(workspace);
  workspace.json = () => ({ ...fingerprinted(), bpmn_fingerprint: "saved" });
  const runs = [
    ...[3600, 3720, 3660].map((cycle, i) => run(41 + i, 1, cycle, { replication_group: "g-asis", replication_index: i + 1, seed: 4242 + i, bpmn_fingerprint: "saved" })),
    ...[3000, 3130, 3070].map((cycle, i) => run(51 + i, 2, cycle, { replication_group: "g-a", replication_index: i + 1, seed: 4242 + i, bpmn_fingerprint: "before" })),
  ];
  await fixture(page, workspace, runs);
  await page.goto(`${studio}/workspace/41?panel=scenarios`);
  const panel = page.locator("[data-sim-scenario-workspace]");
  const a = panel.locator('[data-sim-workspace-row="A"]');
  await expect(panel.locator('[data-sim-workspace-row="AS-IS"]')).toContainText("Aggiornato");
  await expect(a).toContainText("Da rifare");
  await expect(a.locator("[data-sim-workspace-bpmn-changed]")).toContainText("Il disegno del processo è cambiato");
  await expect(a.getByRole("status")).toContainText("partono da modelli diversi");
  await expect(a).not.toContainText("Migliore");
});

test("the process and the task inspector show what a scenario changes", async ({ page }, testInfo) => {
  const workspace = new Workspace().seedWith(draft, { name: "Approvazione veloce", patch: [{ op: "set", path: ["tasks", "T_approve", "meanMinutes"], value: 10 }] });
  await fixture(page, workspace, group(41, 1, "g-asis", [3600, 3720]));
  await page.goto(`${studio}/workspace/41?panel=scenario&scenario=2`);
  await expect(page.locator('.djs-element[data-element-id="T_approve"].sim-scenario-changed').first()).toBeAttached();
  await expect(page.locator(".sim-process-legend")).toContainText("Modificato nello scenario A");
  await page.screenshot({ path: testInfo.outputPath("scenario-overlay.png"), animations: "disabled" });

  await page.goto(`${studio}/workspace/41?panel=activity`);
  await page.locator('.djs-element[data-element-id="T_approve"]').first().click();
  const inspector = page.getByRole("region", { name: "Negli scenari", exact: true });
  await expect(inspector).toContainText("A · Approvazione veloce: Approva · Durata media, min: 20 → 10");
  const axe = await new AxeBuilder({ page }).include("[data-sim-scenario-activity]").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);
  await inspector.getByRole("button", { name: "Modifica A · Approvazione veloce nel pannello Scenario", exact: true }).click();
  await expect(page).toHaveURL(/panel=scenario/);
  await expect(page).toHaveURL(/scenario=2/);
});

test("an implemented alternative records forecast against observed from the real log (SIM-28)", async ({ page }) => {
  const workspace = new Workspace().seedWith(draft,
    { name: "+1 approvatore", patch: [{ op: "set", path: ["resources", { id: "r1" }, "amount"], value: 3 }] });
  await fixture(page, workspace, [...group(41, 1, "g-asis", [3600, 3720, 3660]), ...group(51, 2, "g-a", [3000, 3130, 3070])]);
  await page.goto(`${studio}/workspace/41?panel=scenarios`);
  const outcomes = page.locator("[data-sim-outcomes]");
  await outcomes.scrollIntoViewIfNeeded();
  const a = outcomes.locator('[data-sim-outcome="A"]');
  await a.getByRole("button", { name: "Registra l'implementazione di A · +1 approvatore" }).click();
  const form = a.getByRole("form", { name: "Implementazione di A · +1 approvatore" });
  await expect(form.getByRole("button", { name: "Misura" })).toBeDisabled();
  await form.getByLabel("Implementata il · A · +1 approvatore").fill("2026-01-10");
  await expect(form.getByLabel("Log del prima · A · +1 approvatore")).toContainText("erp.csv");

  const request = page.waitForRequest((req) => req.method() === "PUT" && req.url().endsWith("/outcome"));
  await form.getByRole("button", { name: "Misura" }).click();
  const body = (await request).postDataJSON();
  expect(body).toMatchObject({ implemented_on: "2026-01-10", before_event_log_id: "elog-1", after_event_log_id: "elog-1", as_is_run_id: 43, alternative_run_id: 53 });
  expect(body.predicted.cycle.as_is).toBeCloseTo(3660, 0);
  expect(body.predicted.cycle.alternative).toBeCloseTo(3066.7, 0);
  expect(body.predicted.cycle.half).toBeGreaterThan(0);

  await expect(a).toContainText("A · +1 approvatore · implementata il 10/01/2026");
  await expect(a).toContainText("Prima: erp.csv, 40 casi · Dopo: erp.csv, 38 casi");
  const cycle = a.locator('[data-sim-outcome-kpi="cycle"]');
  await expect(cycle).toContainText("-16,2%");
  await expect(cycle).toContainText(/-\d+(,\d)? punti/);
  await expect(cycle.locator("[data-sim-outcome-verdict]")).toHaveText("Dentro l'intervallo previsto");

  const axe = await new AxeBuilder({ page }).include("[data-sim-outcomes]").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);

  await a.getByRole("button", { name: "Togli l'esito di A · +1 approvatore" }).click();
  await expect(a.getByRole("button", { name: "Registra l'implementazione di A · +1 approvatore" })).toBeVisible();
});

test("a drawn To-Be proposal becomes a simulated scenario, with rules and downstream processes (M7)", async ({ page }, testInfo) => {
  const workspace = new Workspace().seedWith(draft);
  const runs: ReturnType<typeof run>[] = [];
  await fixture(page, workspace, runs, [proposal]);
  // I run chiesti finiscono subito: l'AS-IS in un'ora, il To-Be in quaranta minuti.
  const posted: Record<string, unknown>[] = [];
  await page.route("**/simulation-runs", async (route) => {
    if (route.request().method() !== "POST") return route.fulfill({ json: runs });
    const body = route.request().postDataJSON();
    posted.push(body);
    const scenario = body.workspace_scenario.id;
    const done = run(100 + posted.length, scenario, scenario === 1 ? 3600 : 2400, { bpmn_fingerprint: scenario === 1 ? "fp-today" : "fp-to-be", seed: body.seed });
    runs.unshift(done);
    return route.fulfill({ json: done });
  });
  await page.goto(`${studio}/workspace?panel=scenarios`);
  const panel = page.locator("[data-sim-scenario-workspace]");
  await panel.getByRole("button", { name: "Misura l’effetto di «Approva solo sopra soglia»", exact: true }).click();

  // Si chiede solo cio' che oggi non esiste, con le parole del disegno.
  const dialog = page.getByRole("dialog", { name: "Misura l’effetto di «Approva solo sopra soglia»" });
  const minutes = dialog.getByLabel("Quanto dura, in minuti");
  await expect(minutes).toBeFocused();
  await expect(dialog.getByRole("group")).toHaveCount(2);
  await expect(dialog).not.toContainText("F5");
  const create = dialog.getByRole("button", { name: "Crea e simula" });
  await expect(create).toBeDisabled();
  const audit = await new AxeBuilder({ page }).include('[role="dialog"]').withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(audit.violations).toEqual([]);
  await minutes.fill("1.500");
  await expect(dialog.getByRole("alert")).toContainText("scrivi 1500, oppure 1,5");
  await expect(minutes).toHaveAttribute("aria-invalid", "true");
  await minutes.fill("2,5");
  await dialog.getByRole("combobox", { name: "Chi lo fa" }).click();
  await page.getByRole("option", { name: "Ufficio acquisti" }).click();
  await dialog.getByLabel("«Sì», verso «Approva», %").fill("20");
  await expect(dialog.getByLabel("«No», %")).toHaveValue("80");
  await create.click();
  await expect(dialog).toBeHidden();

  // Nasce lo scenario col suo disegno e partono i due run da confrontare.
  await expect.poll(() => posted.length).toBe(2);
  expect(posted.map((body) => (body.workspace_scenario as { id: number }).id).sort()).toEqual([1, 2]);
  expect(posted.find((body) => (body.workspace_scenario as { id: number }).id === 2)!.current_bpmn_xml).toContain("T_check");
  expect(posted.find((body) => (body.workspace_scenario as { id: number }).id === 1)!.current_bpmn_xml ?? "").not.toContain("T_check");
  expect(workspace.requests.find((request) => request.method === "POST")!.body).toMatchObject({ proposal_id: "una-firma" });

  const card = panel.locator('[data-sim-scenario-card="A"]');
  await expect(card).toContainText("Controllo automatico: Durata media, min: 2,5; Ruolo: Ufficio acquisti (aggiunto)");
  await expect(card).toContainText("Violata dalla proposta");
  await expect(card).toContainText("La violano 40 casi simulati su 50. Oggi: 0 su 50.");
  await expect(card).toContainText("Un’altra regola resta rispettata");
  await expect(card).toContainText("Pagamenti");
  await expect(card).toContainText("I casi arrivano in media 20 min prima.");
  await expect(card).toContainText("Riguarda 180 casi collegati su 200");
  // Misurata una volta, la proposta non e' piu' nell'elenco di quelle da misurare.
  await expect(panel.getByRole("button", { name: /^Misura l’effetto/ })).toHaveCount(0);
  const axe = await new AxeBuilder({ page }).include("[data-sim-scenario-workspace]").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);
  // Una finestra alta: la scheda si vede intera, con i processi a valle.
  const viewport = page.viewportSize()!;
  await page.setViewportSize({ ...viewport, height: 2400 });
  await card.scrollIntoViewIfNeeded();
  await card.screenshot({ path: testInfo.outputPath("to-be-measured.png"), animations: "disabled" });
  await page.setViewportSize(viewport);

  // Il documento per il cliente dice le modifiche al disegno e la regola violata, anche fra i rischi.
  const download = page.waitForEvent("download");
  await panel.getByRole("button", { name: /^Scarica il decision record/ }).click();
  const html = readFileSync((await (await download).path())!, "utf8");
  expect(html).toContain("Controllo automatico");
  expect(html.split("La violano 40 casi simulati su 50")).toHaveLength(3);
  expect(html).toContain("Una sola simulazione per parte");

  // Cambiato il processo di oggi, rilanciare non basterebbe: si dice che cosa fare.
  workspace.drawing = "fp-later";
  await page.goto(`${studio}/workspace?panel=scenarios`);
  await expect(panel.locator("[data-sim-workspace-mismatch]")).toContainText("rilanciare non basta");
  await expect(card).toContainText("rilanciare non basta");
});
