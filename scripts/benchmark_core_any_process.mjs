/**
 * Lo stesso percorso su un processo qualsiasi, ripetuto: stessi risultati, nessun doppione, nessuna scelta scritta qui.
 *
 *   node scripts/benchmark_core_any_process.mjs --file reclami.csv --file "ordini.json#orders" --out docs/vpt/bench-core
 *
 * Di un log a oggetti (OCEL 2.0) si indica dopo «#» il tipo di oggetto da analizzare: lo sceglie il consulente.
 *
 * Per ogni file due persone lavorano insieme, ognuna nel suo progetto nuovo. Ognuna rifa' le azioni che si
 * ripetono per sbaglio: il file caricato due volte, la stessa regola salvata due volte, il processo creato
 * da due schede nello stesso momento. Attivita' e colonne si prendono dalle scelte che DeliR propone.
 * Esce con 1 se i due lavori non danno le stesse schermate o se resta un doppione.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { basename } from "node:path";
import { isDeepStrictEqual, parseArgs } from "node:util";
import { chromium } from "playwright";

import { applyMapping, flat, newProcess, uploadLog } from "./core_screen.mjs";

const { values: args } = parseArgs({ options: {
  // Uno spazio nuovo: i progetti delle prove precedenti non riempiono l'elenco.
  tenant: { type: "string", default: `prova-${Date.now()}` },
  file: { type: "string", multiple: true }, out: { type: "string" }, app: { type: "string", default: "http://127.0.0.1:3030" },
} });
mkdirSync(args.out, { recursive: true });
const LONG = 60_000;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "it-IT", timezoneId: "Europe/Rome" });
await context.addInitScript((tenant) => sessionStorage.setItem("delir:session-tenant-id", tenant), args.tenant);

async function work(file, object, who) {
  const name = basename(file).replace(/\.\w+$/, "");
  const page = await context.newPage();
  page.setDefaultTimeout(LONG);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => { if (response.status() >= 500) errors.push(`${response.status()} ${new URL(response.url()).pathname}`); });
  const dockOf = (tab) => tab.locator(".sim-studio-dock");
  const dock = dockOf(page);
  const goTo = (step, tab = page) => dockOf(tab).getByRole("button", { name: new RegExp(`${step}$`) }).click();
  const quiet = (label, tab = page) => dockOf(tab).locator(`[aria-label="${label}"]:not([aria-busy])`).first().waitFor();
  const results = dock.getByRole("region", { name: "Qualità e KPI" });
  const read = {}, twice = {};
  try {
    const url = await newProcess(page, args.app, `${name} ${who} ${Date.now()}`, name);
    const panel = `${url}/simulation?panel=eventLog`;
    await page.goto(panel);
    read.recognized = await uploadLog(page, dock, file, LONG, object);
    await applyMapping(dock, results, LONG, object);
    read.quality = flat([await results.innerText()])[0];

    // Lo stesso file un'altra volta: ritrova il log, con la sua analisi.
    await page.goto(panel);
    const logs = dock.getByRole("button", { name: new RegExp(`^${name}`) });
    await logs.first().waitFor();
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), dock.getByRole("button", { name: "Carica event log" }).first().click()]);
    await chooser.setFiles(file);
    await dock.getByRole("button", { name: object ? /Oggetto da analizzare$/ : /Colonne$/ }).waitFor();
    await page.goto(panel);
    await logs.first().waitFor();
    twice.logs = await logs.count();
    await logs.first().click();
    await results.waitFor();
    twice.quality_unchanged = flat([await results.innerText()])[0] === read.quality;

    // Il processo creato da due schede nello stesso momento.
    const other = await context.newPage();
    other.setDefaultTimeout(LONG);
    await other.goto(panel);
    await dockOf(other).getByRole("button", { name: new RegExp(`^${name}`) }).first().click();
    const create = [];
    for (const tab of [page, other]) {
      await goTo("Processo rilevato", tab);
      create.push(dockOf(tab).getByRole("button", { name: /^Crea il processo per/ }));
      await create.at(-1).waitFor();
    }
    await Promise.all(create.map((button) => button.click()));
    const links = (tab) => dockOf(tab).getByRole("region", { name: "Gruppi e modelli" }).getByRole("link");
    await Promise.all([links(page).first().waitFor(), links(other).first().waitFor()]);
    await other.close();
    await page.goto(panel);
    await logs.first().click();
    await results.waitFor();
    await goTo("Processo rilevato");
    await links(page).first().waitFor();
    twice.processes = await links(page).count();
    const drawn = await links(page).first().getAttribute("href");
    read.model = flat(await dock.getByRole("region", { name: "Gruppi e modelli" }).locator("tbody tr").allInnerTexts());

    // La stessa regola salvata due volte: le due attivita' sono le prime che il modulo propone.
    await goTo("Regole");
    const rules = dock.getByRole("region", { name: "Regole", exact: true });
    const cards = rules.locator(".sim-rules > li");
    for (const time of [1, 2]) {
      await quiet("Regole");
      await rules.getByRole("button", { name: "Configura regola" }).click();
      const form = rules.getByRole("region", { name: "Configura regola" }).locator("form");
      const field = (label) => form.locator("label").filter({ has: page.getByText(label, { exact: true }) }).locator("select").first();
      const steps = await field("Attività precedente").locator("option").evaluateAll((options) => options.map((option) => option.value).filter(Boolean));
      await field("Attività precedente").selectOption(steps[0]);
      await field("Attività successiva").selectOption(steps[1]);
      await form.getByRole("button", { name: "Salva e verifica" }).click();
      if (time === 1) await cards.first().waitFor(); else await rules.getByText("Regola già presente").waitFor();
      await quiet("Regole");
    }
    twice.rules = await cards.count();
    read.rule = flat([await cards.first().innerText()])[0];
    if (who === "A") { await cards.first().evaluate((element) => element.scrollIntoView({ block: "center" })); await page.screenshot({ path: `${args.out}/${name}-regola.jpg`, type: "jpeg", quality: 80 }); }

    await goTo("Consegne e fatture");
    await quiet("Consegne e fatture");
    const documents = dock.getByRole("region", { name: "Consegne e fatture" });
    await documents.getByText("Cambia i documenti").or(documents.getByRole("combobox").first()).first().waitFor();
    read.documents = flat([await documents.innerText()])[0];

    await goTo("Confronti");
    const table = dock.getByRole("group", { name: "Scostamenti per impatto" });
    // Un file senza colonne che dividono i casi non ha scelte da fare: basta la risposta.
    await dock.getByRole("region", { name: "Lotti e ricorrenze" }).waitFor();
    await quiet("Scostamenti per impatto");
    const rows = async (region) => flat(await dock.getByRole("region", { name: region }).locator("tbody tr").allInnerTexts());
    read.deviations = await rows("Scostamenti per impatto");
    read.batches = await rows("Lotti e ricorrenze");
    if (who === "A") { await table.evaluate((element) => element.scrollIntoView({ block: "start" })); await page.waitForTimeout(400); await page.screenshot({ path: `${args.out}/${name}-scostamenti.jpg`, type: "jpeg", quality: 80 }); }

    // Il processo nato dai dati, con la sua aderenza.
    await page.goto(`${args.app}${drawn.split("?")[0]}/simulation?panel=eventLog`);
    await logs.first().click();
    await results.waitFor();
    await goTo("Aderenza al modello");
    const adherence = dock.getByRole("region", { name: "Aderenza al modello" });
    read.adherence = flat([await adherence.getByText(/segu(e|ono) il disegno/).first().innerText()])[0];
    if (who === "A") await page.screenshot({ path: `${args.out}/${name}-aderenza.jpg`, type: "jpeg", quality: 80 });
  } catch (error) {
    await page.screenshot({ path: `${args.out}/errore-${name}-${who}.jpg`, type: "jpeg", quality: 70 });
    errors.push(String(error).split("\n").slice(0, 4).join(" "));
  }
  await page.close();
  return { read, twice, errors };
}

const report = await Promise.all(args.file.map(async (chosen) => {
  const [file, object] = chosen.split("#");
  const start = performance.now();
  const [first, second] = await Promise.all([work(file, object, "A"), work(file, object, "B")]);
  const different = Object.keys({ ...first.read, ...second.read }).filter((key) => !isDeepStrictEqual(first.read[key], second.read[key]));
  const single = [first, second].every(({ twice }) => twice.logs === 1 && twice.processes === 1 && twice.rules === 1 && twice.quality_unchanged);
  const errors = [...first.errors, ...second.errors];
  return { file: basename(file), object, passed: single && !different.length && !errors.length, seconds: Math.round((performance.now() - start) / 1000), different, twice: [first.twice, second.twice], errors, screen: first.read };
}));
await browser.close();
writeFileSync(`${args.out}/any-process.json`, `${JSON.stringify(report, null, 2)}\n`);
console.log(JSON.stringify(report, null, 1));
if (report.some(({ passed }) => !passed)) process.exitCode = 1;
