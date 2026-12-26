/**
 * Lo studio del vincitore BPI 2019 rifatto da un consulente dentro DeliR, solo dalle schermate.
 *
 *   node scripts/benchmark_core_screen.mjs --file BPI_Challenge_2019.csv --out docs/vpt/bench-core
 *
 * Carica il log intero, tiene tutte le righe, segmenta per due colonne, crea un processo per
 * gruppo, legge la conformita' di ognuno, compone le 16 regole con il modulo e ne legge i casi.
 * Nessuna chiamata diretta alle API: i valori sono quelli scritti a schermo. Le regole e i numeri
 * pubblicati vengono da `bench-storico/bpic2019*.json`. Esce con 1 se una regola non torna.
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { chromium } from "playwright";

import { applyMapping, flat, newProcess, uploadLog } from "./core_screen.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const { values: args } = parseArgs({ options: {
  app: { type: "string", default: "http://127.0.0.1:3030" },
  tenant: { type: "string", default: "local" },
  file: { type: "string" },
  // Un processo gia' creato da questo script: si salta il caricamento.
  process: { type: "string" },
  only: { type: "string", default: "models,rules" },
  out: { type: "string", default: `${root}docs/vpt/bench-core` },
} });
const only = args.only.split(",");
const reference = (name) => JSON.parse(readFileSync(`${root}docs/vpt/bench-storico/${name}.json`, "utf8"));
const LONG = 600_000;
mkdirSync(args.out, { recursive: true });

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "it-IT", timezoneId: "Europe/Rome" });
await context.addInitScript((tenant) => sessionStorage.setItem("delir:session-tenant-id", tenant), args.tenant);
const page = await context.newPage();
page.setDefaultTimeout(60_000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
page.on("response", (response) => { if (response.status() >= 400) errors.push(`${response.status()} ${new URL(response.url()).pathname}`); });

const seconds = {};
const screen = {};
async function step(name, run) {
  const start = performance.now();
  try {
    return await run();
  } catch (error) {
    await page.screenshot({ path: `${args.out}/errore.jpg`, type: "jpeg", quality: 80 });
    throw error;
  } finally {
    seconds[name] = Number(((performance.now() - start) / 1000).toFixed(1));
    console.log(name, seconds[name], "s");
  }
}
async function shot(name, target) {
  if (target) await target.evaluate((element) => element.scrollIntoView({ block: "center" }));
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${args.out}/${name}.jpg`, type: "jpeg", quality: 80 });
}
const count = (text) => Number(text.replace(/\D/g, ""));

const dock = page.locator(".sim-studio-dock");
const results = dock.getByRole("region", { name: "Qualità e KPI" });
const goTo = (name) => dock.getByRole("button", { name: new RegExp(`${name}$`) }).click();

let processUrl = args.process;
if (!processUrl) {
  const name = `BPI 2019 ${new Date().toISOString().slice(0, 19)}`;
  await step("cliente, progetto e processo", async () => {
    processUrl = await newProcess(page, args.app, name, "Purchase to pay");
  });
  console.log("processo", processUrl);
  await page.goto(`${processUrl}/simulation?panel=eventLog`);
  screen.recognized = await step("caricamento", () => uploadLog(page, dock, args.file, LONG));
  await shot("1-colonne");
  await step("mapping e indicatori", () => applyMapping(dock, results, LONG));
  await shot("2-qualita");
  screen.quality_without_copies = await results.innerText();
  await step("mantieni tutte le righe", async () => {
    await results.getByRole("button", { name: "Mantieni tutte le righe" }).click();
    await results.getByRole("button", { name: "Escludi le copie" }).waitFor({ timeout: LONG });
  });
  await shot("3-tutte-le-righe", results.getByRole("button", { name: "Escludi le copie" }));
  screen.quality = await results.innerText();
} else {
  await page.goto(`${processUrl}/simulation?panel=eventLog`);
  await dock.getByRole("button", { name: /^BPI_Challenge/ }).first().click();
  await results.waitFor({ timeout: LONG });
}

if (only.includes("models")) {
  const drawing = dock.getByRole("region", { name: "Processo rilevato" });
  const table = drawing.getByRole("region", { name: "Gruppi e modelli" });
  await step("segmentazione", async () => {
    await goTo("Processo rilevato");
    await table.waitFor({ timeout: LONG });
    await drawing.getByRole("combobox", { name: "Segmentazione" }).selectOption("Item Category");
    await drawing.getByRole("combobox", { name: "Dimensione aggiuntiva" }).selectOption("Document Type");
    await table.getByRole("columnheader", { name: "Item Category · Document Type" }).waitFor({ timeout: LONG });
  });
  await shot("4-segmentazione", table);
  await step("crea i processi", async () => {
    const all = drawing.getByRole("button", { name: /^Crea tutti/ });
    if (await all.isVisible()) {
      await all.click();
      await drawing.getByText("Creato: apri il disegno").or(drawing.getByText("non è stato creato")).first().waitFor({ timeout: 2 * LONG });
    }
  });
  await shot("5-processi-creati", table);
  screen.models = [];
  for (const row of await table.locator("tbody tr").all()) {
    const link = row.getByRole("link");
    screen.models.push({
      group: flat([await row.getByRole("rowheader").innerText()])[0], cells: flat(await row.getByRole("cell").allInnerTexts()),
      url: await link.count() ? await link.getAttribute("href") : null,
    });
  }
  for (const [index, model] of screen.models.entries()) {
    if (!model.url) continue;
    await step(`conformità ${model.group}`, async () => {
      await page.goto(`${args.app}${model.url}`);
      await page.locator("svg [data-element-id^='Passo_'], svg [data-element-id^='phase_']").first().waitFor({ timeout: LONG });
      await shot(`6-modello-${index + 1}`);
      await page.goto(`${args.app}${model.url.split("?")[0]}/simulation?panel=eventLog`);
      await dock.getByRole("button", { name: /^BPI_Challenge/ }).first().click();
      await results.waitFor({ timeout: LONG });
      await goTo("Aderenza al modello");
      const region = dock.getByRole("region", { name: "Aderenza al modello" });
      await region.getByText(/segu(e|ono) il (disegno|comportamento abituale)/).waitFor({ timeout: LONG });
      await region.getByText("Dettagli per specialisti").click();
      const lines = flat((await region.innerText()).split("\n")).filter(Boolean);
      model.conformance = {
        sentence: lines.find((line) => /segu(e|ono) il (disegno|comportamento abituale)/.test(line)),
        fitness: lines[lines.indexOf("Fitness") + 1], precision: lines[lines.indexOf("Precision") + 1],
      };
      await shot(`7-conformita-${index + 1}`);
    });
  }
  await page.goto(`${processUrl}/simulation?panel=eventLog`);
  await dock.getByRole("button", { name: /^BPI_Challenge/ }).first().click();
  await results.waitFor({ timeout: LONG });
}

if (only.includes("rules")) {
  const study = reference("bpic2019");
  const published = Object.fromEntries(reference("bpic2019.result").rules.map((rule) => [rule.id, rule]));
  const rules = dock.getByRole("region", { name: "Regole", exact: true });
  const cards = rules.locator(".sim-rules > li");
  const checked = () => dock.locator('section[aria-label="Regole"]:not([aria-busy])').waitFor({ timeout: LONG });
  await goTo("Regole");
  await rules.waitFor();
  await checked();
  screen.rules = [];
  // Le regole restano sul processo: una prova interrotta riprende da dove era.
  for (const rule of study.rules.slice(await cards.count())) {
    await step(`regola ${rule.id}`, async () => {
      const before = await cards.count();
      await rules.getByRole("button", { name: "Configura regola" }).click();
      const form = rules.getByRole("region", { name: "Configura regola" }).locator("form");
      const field = (name, index = 0) => form.locator("label").filter({ has: page.getByText(name, { exact: true }) }).locator("select").nth(index);
      await field("Attività precedente").selectOption(rule.step);
      await field("Attività successiva").selectOption(rule.other);
      await field("Corrispondenza").selectOption(rule.each ? "Una a una" : "Una per caso");
      const conditions = Object.entries(study.groups[rule.group]).flatMap(([column, test]) => Object.entries(test).map(([operator, value]) => [column, operator, value]));
      for (const [index, [column, operator, value]] of conditions.entries()) {
        if (index) await form.getByRole("button", { name: "Aggiungi condizione" }).click();
        await field(index ? "Condizione aggiuntiva" : "Condizione", Math.max(index - 1, 0)).selectOption(column);
        await field("Operatore", index).selectOption(operator);
        await field("Valore", index).selectOption(value);
      }
      if (rule.id === 4) await shot("8-regola-composta", form);
      await form.getByRole("button", { name: "Salva e verifica" }).click();
      await cards.nth(before).waitFor({ timeout: LONG });
      await checked();
    });
  }
  await step("lettura delle regole", async () => {
    for (const [index, rule] of study.rules.entries()) {
      const read = async (label) => count(await cards.nth(index).getByRole("button", { name: label }).locator("b").innerText());
      const found = { violated: await read(/cas[oi] in violazione$/), unknown: await read(/cas[oi] non determinabil[ei]$/) };
      const cases = published[rule.id].all_rows.cases;
      screen.rules.push({ id: rule.id, ...found, published_cases: cases, matches: found.violated <= cases && cases <= found.violated + found.unknown });
      console.log(JSON.stringify(screen.rules.at(-1)));
    }
  });
  await shot("9-regole", cards.first());
  const first = cards.first();
  await first.getByRole("button", { name: /cas[oi] in violazione$/ }).click();
  await first.getByRole("list", { name: "Casi in violazione" }).getByRole("button").first().click();
  await first.locator(".sim-rule-timeline").waitFor();
  await shot("10-caso", first.locator(".sim-rule-timeline"));
}

// I tempi del report, sul periodo che il report dichiara, segmento per segmento.
if (only.includes("times")) {
  const { period } = reference("bpic2019");
  const outside = results.getByRole("listitem").filter({ hasText: "fuori dal periodo scelto" });
  if (!(await outside.count())) await step("periodo del report", async () => {
    await results.getByLabel("Dal giorno", { exact: true }).fill(period.since);
    await results.getByLabel("Al giorno", { exact: true }).fill(period.until);
    await results.getByRole("button", { name: "Analizza solo questo periodo" }).click();
    await outside.waitFor({ timeout: LONG });
  });
  const times = dock.getByRole("group", { name: "Tempi per popolazione e segmento" });
  const settled = () => dock.locator('[aria-label="Tempi per popolazione e segmento"]:not([aria-busy])').waitFor({ timeout: LONG });
  const pick = async (label, value) => { await times.getByRole("combobox", { name: label, exact: true }).selectOption(value); await settled(); };
  await step("apertura dei tempi", async () => {
    await goTo("Confronti");
    await times.getByLabel("Attività iniziale").waitFor({ timeout: LONG });
    await settled();
  });
  // Un caso puo' chiudersi in un modo solo, qui: con il pagamento. La riga eliminata lo annulla.
  await step("popolazioni", async () => {
    await dock.getByRole("region", { name: "Confronti" }).getByLabel("Un caso è concluso quando c'è il passo").selectOption("Clear Invoice");
    await settled();
    await pick("Attività di annullamento", "Delete Purchase Order Item");
  });
  screen.populations = flat(await times.locator(".sim-eventlog-tiles > *").allInnerTexts());
  await shot("11-popolazioni", times.getByRole("heading"));
  await step("segmentazione dei tempi", async () => {
    await pick("Segmentazione", "Item Category");
    await pick("Dimensione aggiuntiva", "Document Type");
  });
  const PAIRS = [
    ["Create Purchase Order Item", "Record Goods Receipt"], ["Vendor creates invoice", "Record Invoice Receipt"],
    ["Record Invoice Receipt", "Clear Invoice"], ["Record Goods Receipt", "Clear Invoice"],
  ];
  screen.times = {};
  for (const [first, then] of PAIRS) {
    const name = `${first} → ${then}`;
    await step(name, async () => {
      await times.getByRole("combobox", { name: "Attività iniziale", exact: true }).selectOption(first);
      await times.getByRole("combobox", { name: "Attività finale", exact: true }).selectOption(then);
      await times.getByRole("button", { name: "Aggiungi intervallo" }).click();
      await times.getByRole("region", { name }).waitFor({ timeout: LONG });
      await settled();
    });
    const rows = await times.getByRole("region", { name }).locator("tbody tr").all();
    screen.times[name] = Object.fromEntries(await Promise.all(rows.map(async (row) => [
      flat([await row.getByRole("rowheader").innerText()])[0], flat(await row.getByRole("cell").allInnerTexts()),
    ])));
  }
  await shot("12-tempi", times.getByRole("region", { name: PAIRS[0].join(" → ") }));
}

// I due tipi di regola che il report non usa: attività incompatibili e sequenza immediata.
if (only.includes("kinds")) {
  const rules = dock.getByRole("region", { name: "Regole", exact: true });
  const checked = () => dock.locator('section[aria-label="Regole"]:not([aria-busy])').waitFor({ timeout: LONG });
  await goTo("Regole");
  await rules.waitFor();
  await checked();
  screen.kinds = [];
  for (const [kind, labels, steps] of [
    ["not_together", ["Prima attività", "Seconda attività"], ["Delete Purchase Order Item", "Clear Invoice"]],
    ["right_after", ["Attività iniziale", "Attività immediatamente successiva"], ["Remove Payment Block", "Clear Invoice"]],
  ]) {
    const cards = rules.locator(".sim-rules > li");
    const before = await cards.count();
    await step(kind, async () => {
      await rules.getByRole("button", { name: "Configura regola" }).click();
      const form = rules.getByRole("region", { name: "Configura regola" }).locator("form");
      const field = (name) => form.locator("label").filter({ has: page.getByText(name, { exact: true }) }).locator("select").first();
      await field("Tipo di regola").selectOption(kind);
      for (const [index, label] of labels.entries()) await field(label).selectOption(steps[index]);
      await shot(`15-${kind}-modulo`, form);
      await form.getByRole("button", { name: "Salva e verifica" }).click();
      await cards.nth(before).waitFor({ timeout: LONG });
      await checked();
    });
    screen.kinds.push(flat([await cards.nth(before).innerText()])[0]);
    await shot(`16-${kind}`, cards.nth(before));
  }
}

// Scostamenti per impatto e lotti, a parita' dei gruppi del report.
if (only.includes("diagnostics")) {
  const wanted = dock.getByRole("group", { name: "Scostamenti per impatto" });
  const settled = () => dock.locator('[role="group"][aria-label="Scostamenti per impatto"]:not([aria-busy])').waitFor({ timeout: LONG });
  const table = async (name) => flat(await dock.getByRole("region", { name }).locator("tbody tr").allInnerTexts());
  await step("diagnosi", async () => {
    await goTo("Confronti");
    await wanted.getByRole("combobox").first().waitFor({ timeout: LONG });
    await settled();
  });
  screen.deviations = await table("Scostamenti per impatto");
  await step("a parità dei gruppi", async () => {
    await wanted.getByRole("combobox", { name: "A parità di", exact: true }).selectOption("Item Category");
    await settled();
    await wanted.getByRole("combobox", { name: "Dimensione aggiuntiva", exact: true }).selectOption("Document Type");
    await settled();
  });
  screen.deviations_within = await table("Scostamenti per impatto");
  await shot("13-scostamenti", dock.getByRole("region", { name: "Scostamenti per impatto" }));
  const shared = dock.getByRole("combobox", { name: "Documento comune a più casi" });
  if (await shared.count()) {
    screen.shared = flat(await shared.locator("option").allInnerTexts());
    await step("documento comune", async () => { await shared.selectOption({ index: 1 }); await settled(); });
  }
  screen.batches = await table("Lotti e ricorrenze");
  await shot("14-lotti", dock.getByRole("region", { name: "Lotti e ricorrenze" }));
}

await browser.close();
writeFileSync(`${args.out}/screen-${only.join("-")}.json`, `${JSON.stringify({ captured_at: new Date().toISOString(), process: processUrl, screen, seconds, errors: [...new Set(errors)] }, null, 2)}\n`);
console.log(JSON.stringify(screen.models ?? [], null, 1), errors);
if (screen.rules?.some((rule) => !rule.matches)) process.exitCode = 1;
