import { readFileSync } from "node:fs";
import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * Un processo grande, raccontato da dieci voci, dal punto di vista del consulente:
 * prima una vista d'insieme che sta in uno sguardo, poi una fase alla volta.
 *
 * Il disegno e' quello che produce il compilatore vero (`e2e/fixtures/phases`).
 * Le schermate finiscono in `test-results/` per la verifica desktop e telefono.
 */

const API = "http://127.0.0.1:8000";
const DRAWING = readFileSync("e2e/fixtures/phases/purchase.bpmn", "utf8");

async function openProcess(page: Page) {
  await page.route(`${API}/**`, async (route: Route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/v1/workspace/projects/p1") return route.fulfill({ json: {
      id: "p1", client_id: "c1", client: "Esaote", name: "Mappatura ciclo passivo", objective: "Mappare l'AS-IS",
      lead: "Marco Bianchi", start_date: null, end_date: null, phase: "Discovery", status: "In corso", progress: 40,
      processes: 1, next_step: "Rivedere il disegno", milestones: [], open_issues: [], deliverables: [],
      archived_at: null, archive_reason: null,
      process_items: [{ id: "pr1", project_id: "p1", bpmn_model_id: "m1", name: "Ciclo passivo", stage: "AS-IS",
        status: "In corso", owner: "Francesca Neri", readiness: 6, archived_at: null, archive_reason: null }],
    } });
    if (path === "/v1/workspace/bpmn-models/m1") return route.fulfill({ json: { id: "m1", process_id: "pr1", name: "Ciclo passivo", xml: DRAWING } });
    return route.fulfill({ json: [] });
  });
  await page.goto("/projects/p1/processes/pr1?view=canvas");
  await expect(sheetBar(page)).toBeVisible();
}

const sheetBar = (page: Page) => page.getByRole("navigation", { name: "Parti del processo" });
const shapes = (page: Page) => page.locator(".process-bpmn-canvas .djs-shape");

for (const [device, viewport] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844 }]] as const) {
  test(`${device}: dalla vista d'insieme a una fase, alla successiva e ritorno`, async ({ page }, testInfo) => {
    await page.setViewportSize(viewport);
    await openProcess(page);
    const overview = await shapes(page).count();
    await page.screenshot({ path: testInfo.outputPath(`${device}-1-insieme.png`) });

    await sheetBar(page).getByRole("button", { name: /Apri una fase/ }).click();
    const phases = page.getByRole("menuitemcheckbox");
    expect(await phases.count()).toBeGreaterThan(2);
    await page.screenshot({ path: testInfo.outputPath(`${device}-2-scelta.png`) });
    const name = await phases.first().innerText();
    await phases.first().click();

    await expect(sheetBar(page).getByRole("button", { name })).toHaveAttribute("aria-current", "page");
    await expect(sheetBar(page).getByRole("button", { name: "Nessuna fase precedente" })).toBeDisabled();
    await page.screenshot({ path: testInfo.outputPath(`${device}-3-fase.png`) });

    await sheetBar(page).getByRole("button", { name: /Fase successiva/ }).click();
    await expect(sheetBar(page).getByRole("button", { name: /Fase precedente/ })).toBeEnabled();
    await page.screenshot({ path: testInfo.outputPath(`${device}-4-successiva.png`) });

    await sheetBar(page).getByRole("button", { name: "Vista d'insieme" }).click();
    await expect(shapes(page)).toHaveCount(overview);
  });
}

test("spostare un'attivita' quante volte si vuole non perde niente, e annullare la rimette dov'era", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", message => { if (/non-finite|NaN/.test(message.text())) errors.push(message.text()); });
  await openProcess(page);
  await sheetBar(page).getByRole("button", { name: /Apri una fase/ }).click();
  await page.getByRole("menuitemcheckbox").first().click();
  await expect(sheetBar(page).getByRole("button", { name: /Fase successiva/ })).toBeVisible();

  const ids = () => page.locator(".process-bpmn-canvas .djs-element").evaluateAll(all => all.map(e => e.getAttribute("data-element-id")).sort());
  const task = page.locator(".process-bpmn-canvas .djs-shape[data-element-id='step_1']");
  await expect(task).toBeVisible();
  const [before, place] = [await ids(), await task.getAttribute("transform")];
  for (let round = 0; round < 3; round += 1) {
    const box = (await task.boundingBox())!;
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 20, y + 10, { steps: 3 });
    await page.mouse.move(x + 60, y + 30, { steps: 3 });
    await page.mouse.up();
    await expect(task).not.toHaveAttribute("transform", place!);
    expect(await ids()).toEqual(before);
    await expect(page.locator(".djs-drag-group")).toHaveCount(0);
    await page.keyboard.press("Control+z");
    await expect(task).toHaveAttribute("transform", place!);
  }
  expect(errors).toEqual([]);
});
