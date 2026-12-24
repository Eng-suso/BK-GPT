import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * Il processo di dieci interviste, dal punto di vista del consulente: la proposta con le
 * sue ragioni, la scelta, e poi un processo per scheda.
 *
 * Le risposte sono quelle del backend vero (`e2e/fixtures/split`).
 */

const API = "http://127.0.0.1:8000";
const SAVED = JSON.parse(readFileSync("e2e/fixtures/split/purchase.json", "utf8"));
const WHOLE = readFileSync("e2e/fixtures/phases/purchase.bpmn", "utf8");
const FIRST = readFileSync("e2e/fixtures/split/first.bpmn", "utf8");
const names: string[] = SAVED.decided.decision.processes.map((one: { name: string }) => one.name);

type Options = { decided?: boolean; drawFails?: number; conflict?: boolean };

async function backend(page: Page, options: Options = {}) {
  let decided = options.decided ?? false;
  let failures = options.drawFails ?? 0;
  const drawn = new Set(["pr0"]);
  const sent: Array<{ choice: string; detail: string; processes: Array<{ name: string; phase_ids: string[] }> }> = [];
  const draws: string[] = [];
  await page.route(`${API}/**`, async (route: Route) => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    const items = decided ? SAVED.items : [{ ...SAVED.items[0], split: null }];
    if (path === "/v1/workspace/projects/p1") return route.fulfill({ json: {
      id: "p1", client_id: "c1", client: "Esaote", name: "Mappatura ciclo passivo", objective: "Mappare l'AS-IS",
      lead: "Marco Bianchi", start_date: null, end_date: null, phase: "Discovery", status: "In corso", progress: 40,
      processes: items.length, next_step: "", milestones: [], open_issues: [], deliverables: [],
      archived_at: null, archive_reason: null, process_items: items,
    } });
    if (path === "/v1/workspace/processes/pr0/split") {
      if (method === "PUT") {
        if (options.conflict) return route.fulfill({ status: 409, json: { detail: "Il piano è cambiato." } });
        sent.push(route.request().postDataJSON());
        decided = true;
      }
      return route.fulfill({ json: decided ? SAVED.decided : SAVED.undecided });
    }
    const split = path.match(/processes\/(pr\d)\/split$/);
    if (split) return route.fulfill({ json: { ...SAVED.undecided, process_id: split[1], phases: SAVED.undecided.phases.slice(0, 1), proposal: [], recommended: "single" } });
    const draft = path.match(/processes\/(pr\d)\/bpmn-draft$/);
    if (draft) {
      draws.push(draft[1]);
      if (failures-- > 0) return route.fulfill({ status: 504, json: {} });
      drawn.add(draft[1]);
      return route.fulfill({ json: { status: "drafted" } });
    }
    const model = path.match(/bpmn-models\/(pr\d)-bpmn$/);
    if (model) return route.fulfill({ json: { id: `${model[1]}-bpmn`, process_id: model[1], name: "", xml: drawn.has(model[1]) ? (model[1] === "pr0" ? WHOLE : FIRST) : null } });
    return route.fulfill({ json: [] });
  });
  return { sent, draws };
}

const tabs = (page: Page) => page.getByRole("navigation", { name: "Processi di «Ciclo passivo»" });
const cards = (page: Page) => page.getByRole("listitem", { name: /^Processo \d+$/ });
const accessible = async (page: Page, scope: string) =>
  expect((await new AxeBuilder({ page }).include(scope).analyze()).violations).toEqual([]);

for (const [device, viewport] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844 }]] as const) {
  test(`${device}: dalla proposta ai processi, ognuno nella sua scheda`, async ({ page }, testInfo) => {
    const shot = (name: string) => page.screenshot({ path: testInfo.outputPath(`${device}-${name}.png`) });
    await page.setViewportSize(viewport);
    const { sent, draws } = await backend(page);
    await page.goto("/projects/p1/processes/pr0?view=canvas");
    await expect(page.getByText("Suddivisione consigliata: 6 processi")).toBeVisible();
    await expect(page.locator(".process-bpmn-canvas .djs-shape").first()).toBeVisible();
    await shot("1-avviso");

    await page.getByRole("link", { name: "Esamina proposta" }).click();
    await expect(cards(page)).toHaveCount(6);
    await expect(page.getByRole("radio", { name: /Processi separati/ })).toBeChecked();
    await accessible(page, ".split-page");
    await shot("2-proposta");

    // Il consulente cambia i confini e i nomi prima di confermare.
    await page.getByRole("button", { name: `Unisci «${names[0]}» al processo successivo` }).click();
    await expect(cards(page)).toHaveCount(5);
    await page.getByRole("button", { name: /^Dividi prima di/ }).first().click();
    await expect(cards(page)).toHaveCount(6);
    await page.getByRole("textbox", { name: "Nome del processo" }).first().fill("Richiesta di acquisto");
    await page.getByRole("radio", { name: /Tutti i passaggi/ }).check();
    await page.getByRole("button", { name: "Crea 6 processi" }).click();

    await expect(page.getByRole("heading", { name: "Mappa dei processi" })).toBeVisible();
    expect(sent[0]).toMatchObject({ choice: "separate", detail: "steps" });
    expect(sent[0].processes[0].name).toBe("Richiesta di acquisto");
    expect(sent[0].processes.flatMap(one => one.phase_ids)).toEqual(SAVED.undecided.phases.map((one: { id: string }) => one.id));
    await expect(page.locator(".split-overview .djs-shape").first()).toBeVisible();
    await accessible(page, ".split-page");
    await accessible(page, ".split-tabs");
    await shot("3-insieme");

    // Un tocco sulla casella del disegno apre quel processo.
    await page.locator(`.split-overview [data-element-id="${SAVED.decided.decision.processes[0].node_id}"]`).click();
    await expect(page).toHaveURL(/processes\/pr1\?view=canvas/);
    await expect(tabs(page).getByRole("link", { name: names[0] })).toHaveAttribute("aria-current", "page");
    await expect(page.locator(".process-bpmn-canvas .djs-shape").first()).toBeVisible();
    expect(draws).toEqual(["pr1"]);
    await shot("4-processo");

    await tabs(page).getByRole("link", { name: names[1] }).click();
    await expect(page).toHaveURL(/processes\/pr2\?view=canvas/);
    await tabs(page).getByRole("link", { name: "Processo completo" }).click();
    await expect(page).toHaveURL(/processes\/pr0\?view=canvas/);
    await tabs(page).getByRole("link", { name: "Mappa dei processi" }).click();
    await page.getByRole("button", { name: "Modifica suddivisione" }).click();
    await page.getByRole("radio", { name: /Processo unico/ }).check();
    await expect(page.getByText(`Processi da archiviare: ${names.join(", ")}`)).toBeVisible();
    await shot("5-modifica");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
}

test("un disegno che non riesce si riprova da lì", async ({ page }) => {
  const { draws } = await backend(page, { decided: true, drawFails: 1 });
  await page.goto("/projects/p1/processes/pr3?view=canvas");
  await expect(page.getByText("Disegno non riuscito")).toBeVisible();
  await page.getByRole("button", { name: "Riprova" }).click();
  await expect(page.locator(".process-bpmn-canvas .djs-shape").first()).toBeVisible();
  expect(draws).toEqual(["pr3", "pr3"]);
});

test("un piano cambiato nel frattempo non si divide alla cieca", async ({ page }) => {
  await backend(page, { conflict: true });
  await page.goto("/projects/p1/processes/pr0?view=split");
  await page.getByRole("button", { name: "Crea 6 processi" }).click();
  await expect(page.getByText("Il processo è cambiato")).toBeVisible();
  await expect(page.getByRole("button", { name: "Crea 6 processi" })).toBeDisabled();
  await page.getByRole("button", { name: "Ricarica proposta" }).click();
  await expect(page.getByRole("button", { name: "Crea 6 processi" })).toBeEnabled();
});
