import { test, expect, type Page, type TestInfo } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const COLUMNS = ["case_id", "activity", "start", "end", "user"];
const LOG = {
  id: "elog_1", process_id: "proc-1", name: "fatture-2026.csv", format: "csv", delimiter: ";", byte_size: 200, stored_size: 200, content_hash: "abc", row_count: 3600, columns: COLUMNS,
  status: "uploaded", mapping: null, template: null, created_at: "2026-12-24T08:00:00Z", mapped_at: null,
};
const csv = (date: string) => `${COLUMNS.join(";")}\n1;Verifica fattura;${date} 09:00;${date} 09:20;anna\n`;

async function fixture(page: Page, date: string) {
  const state = { uploads: 0, mapping: null as null | Record<string, unknown>, logs: [] as unknown[] };
  await page.addInitScript(() => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
  });
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    let data: unknown = [];
    if (path === "/v1/workspace/projects/proj-1") data = {
      id: "proj-1", client_id: "demo", client: "Azienda Demo", name: "Acquisti", phase: "AS-IS", status: "In corso", progress: 40, processes: 2,
      next_step: "", milestones: [], open_issues: [], deliverables: [],
      process_items: [["proc-1", "Fatture fornitori"], ["proc-2", "Ordini"]].map(([id, name]) => ({ id, project_id: "proj-1", bpmn_model_id: `${id}-model`, name, stage: "AS-IS", status: "Da validare", owner: "Acquisti", readiness: 80 })),
    };
    else if (path === "/v1/workspace/event-log-limits") data = { table: 209715200, xlsx: 15728640, xlsx_rows: 300000, xes: 419430400, ocel: 209715200, linked: 78643200, events: 1600000 };
    else if (path === "/v1/workspace/projects/proj-1/event-logs") data = state.logs;
    else if (path === "/v1/workspace/processes/proc-1/event-logs" && request.method() === "POST") {
      state.uploads += 1;
      state.logs = [LOG];
      data = { ...LOG, created: true, preview: { format: "csv", delimiter: ";", columns: COLUMNS, row_count: 3600, sample_rows: [["1", "Verifica fattura", `${date} 09:00`, `${date} 09:20`, "anna"]] } };
    }
    else if (path.endsWith("/preview")) data = { format: "csv", delimiter: ";", columns: COLUMNS, row_count: 3600, sample_rows: [["9", "Paga", `${date} 09:00`, `${date} 09:20`, "anna"]] };
    else if (path.endsWith("/mapping")) {
      state.mapping = request.postDataJSON();
      const mapped = { ...LOG, status: "mapped", mapped_at: "2026-12-24T08:01:00Z" };
      state.logs = [mapped];
      data = {
        event_log: mapped, summary: null,
        quality: { rows_read: 3600, rows_excluded: 0, events: 3600, cases: 1200, activities: 3, resources: 4, period_start: null, period_end: null, events_without_start: 0, issues: [] },
        activities: { bpmn_version_id: 1, confirmed: false, unmatched_activities: ["Archivia"], unobserved_elements: [], matches: [
          { activity: "Verifica fattura", events: 1200, element_id: "T_check", reason: "same_name" }, { activity: "Paga", events: 1200, element_id: "T_pay", reason: "same_name" }, { activity: "Archivia", events: 1200, element_id: null, reason: "none" }] },
        resources: { confirmed: false, matches: [], unmatched_resources: [], unobserved_model_resources: [], events_without_resource: 0 },
      };
    }
    await route.fulfill({ json: data });
  });
  return state;
}

async function shoot(page: Page, info: TestInfo, name: string) {
  if (process.env.DELIR_UX_SHOTS) await page.screenshot({ path: `${process.env.DELIR_UX_SHOTS}/${name}-${info.project.name}.png` });
}

async function openUpload(page: Page, date: string) {
  await page.goto("/projects/proj-1?tab=sources");
  await page.getByRole("tab", { name: /^Fonti/ }).click();
  await page.getByRole("button", { name: "Aggiungi fonte" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.locator('input[type="file"]').setInputFiles({ name: "fatture-2026.csv", mimeType: "text/csv", buffer: Buffer.from(csv(date)) });
  return dialog;
}

test("an event log uploaded from Sources is recognised, analysed and leads to the parameters", async ({ page }, info) => {
  const state = await fixture(page, "23/11/2026");
  const dialog = await openUpload(page, "23/11/2026");

  await expect(dialog.getByRole("radio", { name: /^Event log/ })).toBeChecked();
  // Due processi: DeliR non sceglie al posto del consulente.
  const submit = dialog.getByRole("button", { name: "Carica e analizza" });
  await expect(submit).toBeDisabled();
  await dialog.getByRole("combobox", { name: /^Processo/ }).selectOption({ label: "Fatture fornitori" });
  await shoot(page, info, "fonti-caricamento");
  expect((await new AxeBuilder({ page }).include('[role="dialog"]').withTags(["wcag2a", "wcag2aa"]).analyze()).violations).toEqual([]);
  await submit.click();

  await expect(dialog).toContainText("Event log analizzato");
  await expect(dialog).toContainText("2 di 3");
  await expect(dialog).toContainText("1200");
  expect(state.mapping).toMatchObject({ mapping: { case_id: ["case_id"], activity: ["activity"], start: "start", end: "end", timestamps: { pattern: "%d/%m/%Y %H:%M" } } });
  await shoot(page, info, "fonti-esito");
  await dialog.getByRole("button", { name: "Chiudi", exact: true }).last().click();
  await expect(page.getByRole("button", { name: "Apri event log: fatture-2026.csv" })).toContainText("Analizzato");
  await shoot(page, info, "fonti-elenco");
});

test("ambiguous dates are never guessed: the consultant completes the preparation", async ({ page }) => {
  const state = await fixture(page, "05/11/2026");
  const dialog = await openUpload(page, "05/11/2026");
  await dialog.getByRole("combobox", { name: /^Processo/ }).selectOption({ label: "Fatture fornitori" });
  await dialog.getByRole("button", { name: "Carica e analizza" }).click();

  await dialog.getByRole("button", { name: "Completa preparazione dati" }).click();
  await expect(page).toHaveURL(/processes\/proc-1\/simulation\/workspace.*panel=eventLog.*log=elog_1/);
  expect(state.mapping).toBeNull();
});

test("a table can still be uploaded as a document", async ({ page }) => {
  await fixture(page, "23/11/2026");
  const dialog = await openUpload(page, "23/11/2026");
  await expect(dialog.getByRole("radio", { name: /^Event log/ })).toBeChecked();
  await dialog.getByRole("radio", { name: /^Documento/ }).check();
  await expect(dialog.getByText("Come useremo questa fonte?")).toBeVisible();
  await expect(dialog.getByRole("combobox", { name: /^Ambito/ })).toBeVisible();
});
