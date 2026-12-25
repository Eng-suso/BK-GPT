/** Un ordine con piu' fatture, dalle schermate: caricamento, documento collegato, mappa e casi fuori disegno. */
import { mkdirSync } from "node:fs";
import { parseArgs } from "node:util";
import { chromium } from "playwright";
import { applyMapping, newProcess, uploadLog } from "./core_screen.mjs";

const { values: args } = parseArgs({ options: {
  app: { type: "string", default: "http://127.0.0.1:3030" }, tenant: { type: "string", default: "local" },
  file: { type: "string" }, out: { type: "string", default: "docs/vpt/ux/linked-document" },
} });
mkdirSync(args.out, { recursive: true });
const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "it-IT", timezoneId: "Europe/Rome" });
await context.addInitScript((tenant) => sessionStorage.setItem("delir:session-tenant-id", tenant), args.tenant);
const page = await context.newPage();
page.setDefaultTimeout(40_000);
page.on("response", (response) => { if (response.status() >= 400) console.log(response.status(), response.url()); });
const shot = async (name) => { await page.waitForTimeout(800); await page.screenshot({ path: `${args.out}/${name}.jpg`, type: "jpeg", quality: 80 }); };
try {
  const url = await newProcess(page, args.app, `Relazioni ${Date.now() % 100000}`, "Ordini e fatture");
  await page.goto(`${url}/simulation?panel=eventLog`);
  const dock = page.locator(".sim-studio-dock");
  console.log(await uploadLog(page, dock, args.file, 60_000));
  const field = dock.getByLabel(/^Documento collegato/);
  console.log("documento:", await field.inputValue());
  await field.evaluate((element) => element.scrollIntoView({ block: "center" }));
  await shot("01-colonne-desktop");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(800);
  await field.evaluate((element) => element.scrollIntoView({ block: "center" }));
  await shot("02-colonne-mobile");
  await page.setViewportSize({ width: 1440, height: 900 });
  await applyMapping(dock, dock.getByRole("region", { name: "Qualità e KPI" }), 90_000);
  await shot("03-qualita");
  const goTo = async (name) => { await dock.getByRole("button", { name, exact: true }).first().click(); };
  await goTo("Processo rilevato");
  const drawing = dock.getByRole("region", { name: "Processo rilevato" });
  await drawing.getByRole("button", { name: /^Crea/ }).first().click();
  await drawing.getByRole("link").first().waitFor({ timeout: 90_000 });
  await shot("04-processo-creato");
  const model = await drawing.getByRole("link").first().getAttribute("href");
  await page.goto(`${args.app}${model}`);
  await page.locator("svg [data-element-id^='Passo_']").first().waitFor();
  await shot("05-disegno");
  await page.goto(`${args.app}${model.split("?")[0]}/simulation?panel=eventLog`);
  await dock.getByRole("button", { name: /^ordini/ }).first().click();
  await goTo("Aderenza al modello");
  const region = dock.getByRole("region", { name: "Aderenza al modello" });
  await region.getByText(/segu(e|ono) il disegno/).waitFor({ timeout: 90_000 });
  console.log((await region.innerText()).slice(0, 900));
  await shot("06-aderenza");
  await page.setViewportSize({ width: 390, height: 844 });
  await region.evaluate((element) => element.scrollIntoView({ block: "start" }));
  await shot("07-aderenza-mobile");
} catch (error) { console.log(error.message.slice(0, 600)); await shot("errore"); } finally { await browser.close(); }
