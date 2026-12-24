/**
 * Importi e abbinamenti (CORE-M4, CORE-M5) usati dalle schermate di DeliR, come farebbe un consulente.
 *
 *   node scripts/benchmark_core_documents.mjs --file ordini.csv --first "pick item" --second "send package" \
 *     --amount goods_value --tolerance 0 --out <cartella>
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { basename } from "node:path";
import { parseArgs } from "node:util";

import { chromium } from "playwright";

import { applyMapping, flat, newProcess, uploadLog } from "./core_screen.mjs";

const { values: args } = parseArgs({ options: {
  file: { type: "string" }, process: { type: "string" }, first: { type: "string" }, second: { type: "string" }, amount: { type: "string" },
  tolerance: { type: "string", default: "0" }, reference: { type: "string" }, out: { type: "string" }, app: { type: "string", default: "http://127.0.0.1:3030" },
} });
mkdirSync(args.out, { recursive: true });
const LONG = 120_000;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const context = await browser.newContext({ viewport: { width: 1440, height: 1400 }, deviceScaleFactor: 2, locale: "it-IT" });
await context.addInitScript(() => sessionStorage.setItem("delir:session-tenant-id", "local"));
const page = await context.newPage();
page.setDefaultTimeout(30_000);
const dock = page.locator(".sim-studio-dock");
const file = basename(args.file, ".csv");
const read = { file };
try {
  const url = args.process ?? await newProcess(page, args.app, `${file} ${new Date().toISOString().slice(0, 19)}`, file);
  read.process = url;
  await page.goto(`${url}/simulation?panel=eventLog`);
  const results = dock.getByRole("region", { name: "Qualità e KPI" });
  if (args.process) await dock.getByRole("button", { name: new RegExp(`^${file}`) }).first().click();
  else {
    read.recognized = await uploadLog(page, dock, args.file, LONG);
    await applyMapping(dock, results, LONG);
  }
  await dock.getByRole("button", { name: /Consegne e fatture$/ }).click();
  const step = dock.getByRole("region", { name: "Consegne e fatture" });
  const settled = () => dock.locator('section[aria-label="Consegne e fatture"]:not([aria-busy])').waitFor({ timeout: LONG });
  await step.getByText("Cambia i documenti").waitFor({ timeout: LONG });
  await settled();
  read.recognised_documents = flat(await step.locator(".sim-documents-chain li").allInnerTexts());
  const choose = async (label, value) => { await step.getByRole("combobox", { name: label, exact: true }).selectOption(value); await settled(); };
  if (!(await step.locator("details[open]").count())) await step.getByText("Cambia i documenti").click();
  while (await step.getByRole("button", { name: /^Togli il documento/ }).count()) { await step.getByRole("button", { name: /^Togli il documento/ }).last().click(); await settled(); }
  // Il secondo prima: il primo scelto puo' essere ancora li'.
  for (const [position, name] of [[1, args.second], [0, args.first]]) await step.getByRole("combobox", { name: `Documento ${position + 1}`, exact: true }).selectOption(name);
  await settled();
  const outcome = async () => ({
    tiles: flat(await step.locator(".sim-eventlog-tiles > *").allInnerTexts()),
    found: flat(await step.locator(".sim-documents-found > li > button").allInnerTexts()),
    proofs: flat(await step.locator(".sim-gap-table tbody tr").allTextContents()),
  });
  if (args.reference) await choose("Numero del documento", args.reference);
  read.without_amounts = await outcome();
  read.amounts = flat(await step.getByRole("group", { name: "Importi e quantità" }).allInnerTexts());
  if (args.amount) {
    await choose("Importo o quantità", args.amount);
    if (args.tolerance !== "0") {
      await step.getByLabel("Tolleranza (%)").fill(args.tolerance);
      await step.getByLabel("Tolleranza (%)").press("Enter");
      await page.waitForTimeout(300);
      await settled();
    }
    read.with_amounts = await outcome();
    const once = step.getByRole("checkbox", { name: "Conteggio unico dei documenti ripetuti" });
    if (await once.count()) {
      read.copies = flat(await step.getByText(/già presenti nello stesso caso/).allInnerTexts());
      await once.click();
      await page.waitForTimeout(300);
      await settled();
      read.counted_once = await outcome();
    }
  }
  const how = step.getByText("Come sono stati abbinati");
  if (await how.count()) await how.first().click();
  await step.getByRole("group", { name: "Importi e quantità" }).evaluate((element) => element.scrollIntoView({ block: "start" }));
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${args.out}/${file}.jpg`, type: "jpeg", quality: 80 });
  // Si apre il primo caso da controllare, fino alle righe che lo provano.
  const first = step.locator(".sim-documents-found > li > button").first();
  if (await first.count()) {
    await first.click();
    await step.locator(".sim-documents-found li li button, .sim-rule-cases button").first().click();
    await page.waitForTimeout(1500);
    await first.evaluate((element) => element.scrollIntoView({ block: "start" }));
    await page.screenshot({ path: `${args.out}/${file}-caso.jpg`, type: "jpeg", quality: 80 });
  }
} catch (error) {
  await page.screenshot({ path: `${args.out}/errore-${file}.jpg`, type: "jpeg", quality: 70 });
  throw error;
} finally {
  writeFileSync(`${args.out}/${file}.json`, `${JSON.stringify(read, null, 2)}\n`);
  await browser.close();
}
console.log(JSON.stringify(read, null, 1));
