import { test, expect, type Page, type TestInfo } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const xml = `<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="D" targetNamespace="https://example.test">
<bpmn:process id="P" isExecutable="false"><bpmn:startEvent id="S" /><bpmn:task id="T_check" name="Verifica fattura" /><bpmn:task id="T_pay" name="Paga" /><bpmn:endEvent id="E" />
<bpmn:sequenceFlow id="F0" sourceRef="S" targetRef="T_check" /><bpmn:sequenceFlow id="F1" sourceRef="T_check" targetRef="T_pay" /><bpmn:sequenceFlow id="F2" sourceRef="T_pay" targetRef="E" /></bpmn:process>
<bpmndi:BPMNDiagram id="Di"><bpmndi:BPMNPlane id="Pl" bpmnElement="P">
<bpmndi:BPMNShape id="S_di" bpmnElement="S"><dc:Bounds x="60" y="120" width="36" height="36" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="C_di" bpmnElement="T_check"><dc:Bounds x="140" y="98" width="120" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="Pa_di" bpmnElement="T_pay"><dc:Bounds x="320" y="98" width="120" height="80" /></bpmndi:BPMNShape><bpmndi:BPMNShape id="E_di" bpmnElement="E"><dc:Bounds x="500" y="120" width="36" height="36" /></bpmndi:BPMNShape>
<bpmndi:BPMNEdge id="F0_di" bpmnElement="F0"><di:waypoint x="96" y="138" /><di:waypoint x="140" y="138" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F1_di" bpmnElement="F1"><di:waypoint x="260" y="138" /><di:waypoint x="320" y="138" /></bpmndi:BPMNEdge><bpmndi:BPMNEdge id="F2_di" bpmnElement="F2"><di:waypoint x="440" y="138" /><di:waypoint x="500" y="138" /></bpmndi:BPMNEdge>
</bpmndi:BPMNPlane></bpmndi:BPMNDiagram></bpmn:definitions>`;

const template = {
  tasks: [{ element_id: "T_check", name: "Verifica fattura", type: "task" }, { element_id: "T_pay", name: "Paga", type: "task" }],
  resources: [{ id: "bpmn-lane-buyer", name: "Ufficio acquisti", kind: "lane", bpmn_id: "L1", pool_name: null, parent_name: null, task_ids: ["T_check", "T_pay"] }],
  standard_calendar: { id: "std", name: "Standard", periods: [{ from_day: "MONDAY", to_day: "FRIDAY", begin: "09:00", end: "17:00" }] },
  gateways: [],
};
const said = (claim_id: number, value: number, quote: string, reasons: string[] = [], file = "intervista-acquisti.docx") =>
  ({ claim_id, value, statement: quote, quote, quote_verified: true, source_id: file, source_name: file, reasons });
const parameters = { sources: 2, method: "llm", proposals: [
  { kind: "arrival", target_id: null, parent_id: null, suggested: 0, alternatives: [said(1, 52, "Riceviamo circa 200 fatture al mese", ["working_calendar"])] },
  { kind: "duration", target_id: "T_check", parent_id: null, suggested: 0, alternatives: [said(2, 20, "il controllo mi prende 20 minuti")] },
  { kind: "duration", target_id: "T_pay", parent_id: null, suggested: null, alternatives: [
    said(3, 5, "il bonifico lo preparo in 5 minuti", ["conflict"]), said(4, 12, "per un pagamento servono 12 minuti", ["conflict"], "procedura-pagamenti.pdf")] },
  { kind: "headcount", target_id: "bpmn-lane-buyer", parent_id: null, suggested: 0, alternatives: [said(5, 3, "in ufficio siamo in tre persone")] },
] };

const LOG = { id: "elog_1", process_id: "review-process", name: "fatture-2026.csv", format: "csv", delimiter: ";", byte_size: 200, stored_size: 200, content_hash: "abc", row_count: 3600, columns: ["case_id"],
  status: "mapped", mapping: null, template: null, created_at: "2026-12-24T07:00:00Z", mapped_at: "2026-12-24T07:01:00Z" };
const real = (kind: string, target_id: string | null, value: number, observations = 1200, reasons: string[] = []) => ({ kind, target_id, parent_id: null, value, observations, reasons });
const measured = { event_log: LOG, parameters: [
  real("arrival", null, 50), real("duration", "T_check", 35), real("duration", "T_pay", 11), real("headcount", "bpmn-lane-buyer", 2, 60)] };

/** Il server finto tiene la bozza salvata: riaprire la pagina legge quello che è stato scritto. */
async function fixture(page: Page, withLog = false) {
  const state = { baseline: null as null | Record<string, unknown>, runs: [] as unknown[] };
  const workspace = () => ({ bpmn_model_id: "review-model", seed: 7, baseline: state.baseline, alternatives: [] });
  await page.addInitScript(() => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
  });
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    let data: unknown = [];
    if (path === "/v1/workspace/projects/review-project") data = {
      id: "review-project", client_id: "demo", client: "Azienda Demo", name: "Acquisti", phase: "AS-IS", status: "In corso", progress: 40, processes: 1,
      next_step: "Simulare", milestones: [], open_issues: [], deliverables: [],
      process_items: [{ id: "review-process", project_id: "review-project", bpmn_model_id: "review-model", name: "Fatture fornitori", stage: "AS-IS", status: "Da validare", owner: "Acquisti", readiness: 80 }],
    };
    else if (path.endsWith("/simulation-template")) data = template;
    else if (path.endsWith("/simulation-parameters")) data = parameters;
    else if (withLog && path.endsWith("/review-process/event-logs")) data = [LOG];
    else if (withLog && path.endsWith("/measured-parameters")) data = measured;
    else if (path.endsWith("/simulation-provenance")) data = { has_discovery: false, elements: [] };
    else if (path.endsWith("/simulation-claims")) data = { sources: 2, activities: [] };
    else if (path.endsWith("/simulation-scenarios/baseline")) {
      const body = request.postDataJSON();
      const revision = Number((state.baseline as { revision?: number } | null)?.revision ?? 0) + 1;
      state.baseline = { id: 1, kind: "baseline", label: "AS-IS", name: body.name, revision, draft: body.draft, patch: [], conflicts: [],
        created_at: "2026-12-24T08:00:00Z", updated_at: "2026-12-24T08:00:00Z" };
      data = workspace();
    }
    else if (path.endsWith("/simulation-scenarios")) data = workspace();
    else if (path.endsWith("/simulation-runs") && request.method() === "POST") { state.runs.push(request.postDataJSON()); data = { id: 9, bpmn_model_id: "review-model", process_id: "review-process", scenario_name: "x", engine: "prosimos", status: "pending", request: {}, scenario: {}, result: {}, outputs: [], error: null, summary: null, created_at: "2026-12-24T08:00:00Z", completed_at: null }; }
    else if (path.endsWith("/experiments")) data = { bottleneck_el: null, bottleneck_name: null, factors: {}, experiments: [] };
    else if (path.endsWith("/review-model")) data = { id: "review-model", process_id: "review-process", name: "Fatture fornitori", xml };
    await route.fulfill({ json: data });
  });
  return state;
}

async function shoot(page: Page, info: TestInfo, name: string) {
  if (process.env.DELIR_UX_SHOTS) await page.screenshot({ path: `${process.env.DELIR_UX_SHOTS}/${name}-${info.project.name}.png`, fullPage: true });
}

test("from the interviews to a simulation without filling a form", async ({ page }, info) => {
  const state = await fixture(page);
  await page.goto("/projects/review-project/processes/review-process/simulation/scenario");
  const review = page.locator("[data-parameter-review]");
  const row = (key: string) => review.locator(`[data-parameter="${key}"]`);

  // I valori ci sono già, con la frase da cui vengono.
  await expect(row("duration:T_check").getByRole("spinbutton")).toHaveValue("20");
  await expect(row("duration:T_check")).toContainText("il controllo mi prende 20 minuti");
  await expect(row("arrival").getByRole("spinbutton")).toHaveValue("52");
  await expect(row("arrival")).toContainText("Convertito in ore lavorative sul calendario standard.");
  await expect(row("headcount:bpmn-lane-buyer").getByRole("spinbutton")).toHaveValue("3");
  await expect(row("duration:T_pay")).toContainText("Fonti in disaccordo");
  await expect(row("hourly_cost:bpmn-lane-buyer")).toContainText("Mancante");
  await shoot(page, info, "revisione");
  const axe = await new AxeBuilder({ page }).include("[data-parameter-review]").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(axe.violations).toEqual([]);

  // Una scelta, un dato scritto, una conferma sola per il resto.
  await row("duration:T_pay").getByRole("button", { name: /^Usa 12 min/ }).click();
  await row("hourly_cost:bpmn-lane-buyer").getByRole("spinbutton").fill("32");
  await page.keyboard.press("Enter");
  await expect(review.getByText("Informazioni mancanti")).toHaveCount(0);
  await review.getByRole("button", { name: "Conferma tutti (3)" }).click();
  await expect(review.getByText("Confermati · 5")).toBeVisible();
  await shoot(page, info, "revisione-confermata");

  await page.getByRole("button", { name: "Avvia simulazione", exact: true }).click();
  await expect.poll(() => state.runs.length).toBe(1);
  const sent = state.runs[0] as { interarrival_mean_seconds?: number; tasks: { element_id: string; mean_seconds: number; claims?: { claim_id: number }[] }[]; resources: { amount: number; cost_per_hour: number }[] };
  expect(sent.tasks.map((t) => [t.element_id, t.mean_seconds, t.claims?.[0]?.claim_id])).toEqual([["T_check", 1200, 2], ["T_pay", 720, 4]]);
  expect(sent.resources[0]).toMatchObject({ amount: 3, cost_per_hour: 32 });
});

test("a manual change survives a reload and the proposed value can be restored", async ({ page }) => {
  const state = await fixture(page);
  await page.goto("/projects/review-project/processes/review-process/simulation/scenario");
  const row = page.locator('[data-parameter="duration:T_check"]');
  await expect(row.getByRole("spinbutton")).toHaveValue("20");
  // Cifra per cifra, come una persona: il campo resta sotto il cursore fino a Invio.
  await row.getByRole("spinbutton").click();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type("45", { delay: 50 });
  await expect(row.getByRole("spinbutton")).toBeFocused();
  await expect(row.getByRole("spinbutton")).toHaveValue("45");
  await page.keyboard.press("Enter");
  await expect.poll(() => (state.baseline as { draft: { tasks: Record<string, { meanMinutes: number }> } } | null)?.draft.tasks.T_check?.meanMinutes).toBe(45);

  await page.reload();
  await page.locator("[data-parameter-review] summary").click();
  await expect(row.getByRole("spinbutton")).toHaveValue("45");
  await expect(row).toContainText("Inserito manualmente");
  await row.getByRole("button", { name: /^Ripristina valore proposto/ }).click();
  await expect(row.getByRole("spinbutton")).toHaveValue("20");
  await expect(row).toContainText("Intervista");
});

test("declared and measured values stand side by side and one click chooses", async ({ page }, info) => {
  await fixture(page, true);
  await page.goto("/projects/review-project/processes/review-process/simulation/scenario");
  const review = page.locator("[data-parameter-review]");
  const row = (key: string) => review.locator(`[data-parameter="${key}"]`);

  await expect(review).toContainText("Valori misurati su: fatture-2026.csv");
  // Dichiarato in uso, misurato accanto: lo scostamento non passa con «Conferma tutti».
  await expect(row("duration:T_check").getByRole("spinbutton")).toHaveValue("20");
  await expect(row("duration:T_check")).toContainText("Misurato: 35 min (+75%)");
  await expect(row("duration:T_check")).toContainText("Scostamento superiore al 25%");
  await expect(review.getByRole("button", { name: "Conferma tutti (2)" })).toBeVisible();
  // Le interviste non concordano: decide il log, e le frasi restano visibili.
  await expect(row("duration:T_pay").getByRole("spinbutton")).toHaveValue("11");
  await expect(row("duration:T_pay")).toContainText("Event log");
  await expect(row("duration:T_pay")).toContainText("per un pagamento servono 12 minuti");
  await row("duration:T_check").scrollIntoViewIfNeeded();
  await shoot(page, info, "dichiarato-misurato");
  expect((await new AxeBuilder({ page }).include("[data-parameter-review]").withTags(["wcag2a", "wcag2aa"]).analyze()).violations).toEqual([]);

  await row("duration:T_check").getByRole("button", { name: /^Usa valore misurato/ }).click();
  await review.locator("summary").click();
  await expect(row("duration:T_check").getByRole("spinbutton")).toHaveValue("35");
  // Si torna al dichiarato con un clic.
  await row("duration:T_check").getByRole("button", { name: /^Usa 20 min/ }).click();
  await expect(row("duration:T_check").getByRole("spinbutton")).toHaveValue("20");
});
