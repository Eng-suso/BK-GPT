/** Un ordine con piu' fatture, dalle schermate: oggetti collegati, percorsi distinti, disegno e casi fuori disegno. */
import { mkdirSync } from "node:fs";
import { parseArgs } from "node:util";
import { chromium } from "playwright";
import { applyMapping, newProcess, uploadLog } from "./core_screen.mjs";

const { values: args } = parseArgs({ options: {
  app: { type: "string", default: "http://127.0.0.1:3030" }, tenant: { type: "string", default: "local" },
  file: { type: "string" }, out: { type: "string", default: "docs/vpt/ux/percorsi-distinti" },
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
  await dock.getByText("Altri dati utili, se presenti nel file").click();
  await dock.getByRole("group", { name: "Oggetti collegati" }).evaluate((element) => element.scrollIntoView({ block: "center" }));
  await shot("01-colonne-desktop");
  const results = dock.getByRole("region", { name: "Qualità e KPI" });
  await applyMapping(dock, results, 90_000);
  const separate = results.getByRole("button", { name: "Distingui i percorsi per «Fattura»" });
  await separate.evaluate((element) => element.scrollIntoView({ block: "center" }));
  await shot("02-percorsi-mescolati-desktop");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(800);
  await separate.evaluate((element) => element.scrollIntoView({ block: "center" }));
  await shot("03-percorsi-mescolati-mobile");
  await page.setViewportSize({ width: 1440, height: 900 });
  await separate.click();
  const joined = results.getByRole("button", { name: "Riunisci i percorsi" });
  await joined.waitFor({ timeout: 90_000 });
  await joined.evaluate((element) => element.scrollIntoView({ block: "center" }));
  await shot("04-percorsi-distinti");
  const goTo = async (name) => { await dock.getByRole("button", { name, exact: true }).first().click(); };
  await goTo("Processo rilevato");
  const drawing = dock.getByRole("region", { name: "Processo rilevato" });
  await drawing.getByRole("button", { name: /^Crea/ }).first().click();
  await drawing.getByRole("link").first().waitFor({ timeout: 90_000 });
  await shot("05-processo-creato");
  const model = await drawing.getByRole("link").first().getAttribute("href");
  await page.goto(`${args.app}${model}`);
  await page.locator("svg [data-element-id^='Passo_']").first().waitFor();
  await shot("06-disegno");
  await page.goto(`${args.app}${model.split("?")[0]}/simulation?panel=eventLog`);
  await dock.getByRole("button", { name: /^ordini/ }).first().click();
  await goTo("Aderenza al modello");
  const region = dock.getByRole("region", { name: "Aderenza al modello" });
  await region.getByText(/segu(e|ono) il disegno/).waitFor({ timeout: 90_000 });
  console.log((await region.innerText()).slice(0, 900));
  await shot("07-aderenza");
  await page.setViewportSize({ width: 390, height: 844 });
  await region.evaluate((element) => element.scrollIntoView({ block: "start" }));
  await shot("08-aderenza-mobile");
} catch (error) { console.log(error.message.slice(0, 600)); await shot("errore"); } finally { await browser.close(); }
