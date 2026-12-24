/**
 * CORE-M7 dalle schermate: lo stesso processo simulato con un'attività che parte appena può, ogni giorno
 * feriale o un giorno solo. Il processo è uno di quelli che DeliR ha disegnato dal log.
 *
 *   node scripts/benchmark_core_batches.mjs --process <indirizzo del processo> --activity "Paga fattura" --out <cartella>
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { parseArgs } from "node:util";

import { chromium } from "playwright";

import { flat } from "./core_screen.mjs";

const { values: args } = parseArgs({ options: { process: { type: "string" }, activity: { type: "string" }, out: { type: "string" }, tenant: { type: "string", default: "local" } } });
mkdirSync(args.out, { recursive: true });
const WEEK = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì"];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "it-IT" });
await context.addInitScript((tenant) => sessionStorage.setItem("delir:session-tenant-id", tenant), args.tenant);
const page = await context.newPage();
page.setDefaultTimeout(20_000);
const shot = (name) => page.screenshot({ path: `${args.out}/${name}.jpg`, type: "jpeg", quality: 75 });

async function section(name) {
  // Le modifiche si salvano da sole: si lascia la pagina quando lo stato lo dice.
  if (page.url().includes("/scenario")) await page.getByText("Salvato nel workspace").waitFor();
  await page.goto(`${args.process}/simulation/scenario`);
  await page.getByRole("combobox", { name: "Sezioni dello scenario" }).click();
  await page.getByRole("option", { name, exact: true }).click();
}

await section("Risorse");
// Un ruolo solo per tutto il processo: quello che si confronta è il lotto, non la capacità.
const confirm = page.getByRole("button", { name: "Conferma capacità e costo" });
await page.getByRole("heading", { name: "Risorse" }).first().waitFor();
await page.waitForTimeout(1500);
if (await page.getByText("Nessuna risorsa configurata").count()) await page.getByRole("button", { name: "Aggiungi ruolo" }).click();
if (await confirm.count()) {
  await page.getByLabel("Unità disponibili").fill("5");
  await confirm.click();
  await page.getByRole("button", { name: /Assegna alle attività senza risorsa/ }).click();
}
const results = {};
for (const [name, days] of [["Senza lotti", []], ["Ogni giorno feriale, ore 17", WEEK], ["Solo giovedì, ore 17", ["Giovedì"]]]) {
  await section("Attività");
  const row = page.locator("li.sim-task-row").filter({ has: page.getByText(args.activity, { exact: true }) });
  const details = row.locator(".sim-task-advanced");
  if (!(await details.evaluate((element) => element.open))) await details.locator("summary").first().click();
  const batch = row.locator("[data-task-batch]");
  const toggle = batch.getByRole("checkbox", { name: /Esecuzione a lotti/ });
  if ((await toggle.isChecked()) !== days.length > 0) await toggle.click();
  if (days.length > 0) {
    for (const day of WEEK) {
      const box = batch.getByRole("checkbox", { name: day });
      if ((await box.isChecked()) !== days.includes(day)) await box.click();
    }
    await batch.getByLabel(/Ora di partenza/).fill("17:00");
    await batch.scrollIntoViewIfNeeded();
    await shot(days.length === 1 ? "lotti-settimanali" : "lotti-giornalieri");
  }
  const answer = page.waitForResponse((response) => response.url().endsWith("/simulation-runs") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Avvia simulazione", exact: true }).click();
  const run = (await (await answer).json()).id;
  // Il run si sceglie dall'elenco solo quando è finito.
  await page.getByRole("combobox", { name: "Scegli una run" }).filter({ hasText: `#${run}` }).waitFor({ timeout: 90_000 });
  await page.getByText("Salvato nel workspace").waitFor();
  await page.goto(`${args.process}/simulation`);
  await page.getByText("Intera esecuzione", { exact: true }).click();
  await page.waitForTimeout(4000);
  results[name] = { run, screen: flat((await page.locator("body").innerText()).split("\n")).filter(Boolean) };
  await shot(`esito-${Object.keys(results).length}`);
}
await browser.close();
writeFileSync(`${args.out}/screen-batches.json`, `${JSON.stringify(results, null, 1)}\n`);
