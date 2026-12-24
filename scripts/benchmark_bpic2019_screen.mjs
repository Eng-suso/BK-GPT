/**
 * Benchmark BPIC 2019, passo 1: il percorso del consulente nel prodotto vero.
 *
 * Apre DeliR in un browser e fa tutto dalle schermate: cliente, progetto,
 * processo, import del BPMN, caricamento e abbinamento dell'event log, aderenza.
 * Nessuna chiamata diretta alle API. Salva i valori COSI' COME SI LEGGONO, le
 * schermate, i secondi di ogni passo e quante volte ha dovuto correggere cio'
 * che DeliR aveva riconosciuto da solo. Il confronto lo fa `benchmark_bpic2019.py`.
 *
 *   node scripts/benchmark_bpic2019_screen.mjs --app http://127.0.0.1:3030 --demo demo.json
 *
 * `--demo` e' il file di `demo_acquisti.py --out`: serve a "Reale contro
 * simulato", che ha bisogno di uno scenario gia' simulato nello stesso spazio.
 * `--scale` e' la cartella di `benchmark_bpic2019.py scale`: gli stessi passi con file sempre piu' grandi.
 * `--runs 5` ripete il file piu' grande da zero 5 volte; con `--server-pid` (Linux) misura anche la memoria del server
 * e dei processi che ha aperto.
 */
import { appendFileSync, copyFileSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { chromium } from "playwright";

const root = fileURLToPath(new URL("..", import.meta.url));
const { values: args } = parseArgs({ options: {
  app: { type: "string", default: "http://127.0.0.1:3030" },
  tenant: { type: "string", default: "local" },
  demo: { type: "string" },
  scale: { type: "string" },
  runs: { type: "string", default: "0" },
  "server-pid": { type: "string" },
  out: { type: "string", default: `${root}docs/vpt/bench-bpic2019` },
} });
const data = `${root}datasets/bpic2019-demo/`;
mkdirSync(args.out, { recursive: true });

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "it-IT", timezoneId: "Europe/Rome" });
await context.addInitScript((tenant) => sessionStorage.setItem("delir:session-tenant-id", tenant), args.tenant);
const page = await context.newPage();
page.setDefaultTimeout(25_000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
page.on("response", (response) => { if (response.status() >= 400) errors.push(`${response.status()} ${new URL(response.url()).pathname}`); });

const seconds = {};
async function step(name, run) {
  const start = performance.now();
  const result = await run();
  seconds[name] = Number(((performance.now() - start) / 1000).toFixed(1));
  return result;
}
async function shot(name, target) {
  if (target) await target.evaluate((element) => element.scrollIntoView({ block: "center" }));
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${args.out}/${name}.jpg`, type: "jpeg", quality: 80 });
}
async function choose(open, file) {
  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), open.click()]);
  await chooser.setFiles(file);
}
/** Il testo che segue un'etichetta sullo schermo. */
function after(text, label) {
  const lines = text.split("\n").map((line) => line.trim()).filter(Boolean);
  const index = lines.indexOf(label);
  if (index < 0) throw new Error(`Sullo schermo manca «${label}»`);
  return lines[index + 1];
}

const dialog = page.getByRole("dialog");
const dock = page.locator(".sim-studio-dock");
const results = dock.getByRole("region", { name: "Qualità e KPI" });
async function readQuality() {
  const text = await results.innerText();
  return {
    events: after(text, "Eventi validi"), excluded: after(text, "Righe escluse"), cases: after(text, "Casi"),
    activities: after(text, "Attività distinte"), cycle: after(text, "Tempo di attraversamento medio"), p90: /P90 ([^\n]+)/.exec(text)[1].trim(),
    waiting: after(text, "Tempo di attesa medio"), processing: after(text, "Tempo di lavorazione medio"), cost: after(text, "Costo totale"),
  };
}

const name = `Benchmark BPIC 2019 ${new Date().toISOString().slice(0, 19)}`;
const screen = {};

await step("cliente, progetto e processo", async () => {
  await page.goto(`${args.app}/clients`);
  await page.getByRole("button", { name: "Nuovo cliente" }).first().click();
  await dialog.getByLabel(/Ragione sociale/).fill(name);
  await dialog.getByRole("button", { name: "Crea cliente" }).click();
  await dialog.waitFor({ state: "hidden" });
  await page.goto(`${args.app}/projects`);
  await page.getByRole("button", { name: "Nuovo progetto" }).first().click();
  await dialog.getByLabel(/Nome progetto/).fill(`${name}, progetto`);
  await dialog.getByRole("combobox", { name: /Cliente/ }).click();
  await page.getByRole("option", { name: new RegExp(name) }).click();
  await dialog.getByRole("button", { name: "Crea progetto" }).click();
  await dialog.waitFor({ state: "hidden" });
  // L'elenco e' a pagine: il progetto si cerca, come farebbe chi ne ha molti.
  await page.getByPlaceholder("Cerca progetti").fill(name);
  await page.getByText(`${name}, progetto`, { exact: true }).first().click();
  await page.getByRole("button", { name: "Nuovo processo" }).first().click();
  await dialog.getByLabel(/Nome processo/).fill("Acquisto imballaggi");
  await dialog.getByRole("button", { name: "Crea processo" }).click();
  await dialog.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: /^Acquisto imballaggi/ }).click();
  await page.waitForURL(/\/processes\//);
});
const processUrl = page.url().split("?")[0];

await step("import del BPMN", async () => {
  await page.locator('button[aria-label="As-Is"]').click();
  await choose(page.getByRole("button", { name: "Importa BPMN" }).first(), `${data}processo-raccontato.bpmn`);
  await page.getByText("Non salvato").first().waitFor();
  await page.getByRole("button", { name: "Salva", exact: true }).click();
  await page.getByText("Salvato", { exact: true }).first().waitFor();
});
await shot("1-disegno");

await page.goto(`${processUrl}/simulation?panel=eventLog`);
await step("caricamento del file", async () => {
  await choose(dock.getByRole("button", { name: "Carica event log" }).first(), `${data}acquisti-imballaggi.csv`);
  await dock.getByRole("button", { name: "Avanti" }).waitFor();
});
// Cio' che DeliR ha riconosciuto da solo: se non e' giusto il percorso si ferma, non lo si corregge di nascosto.
const listed = async (group) => (await dock.getByRole("group", { name: group, exact: true }).getByRole("listitem").allInnerTexts()).map((item) => item.trim());
screen.recognized = {
  case: await listed("Identificativo del caso"), activity: await listed("Attività"),
  timestamp: await dock.getByLabel(/^Timestamp/).inputValue(), resource: await dock.getByLabel(/^Risorsa/).inputValue(),
};
const wanted = { case: ["ID ordine"], activity: ["Attività"], timestamp: "Data ora", resource: "Utente" };
if (JSON.stringify(screen.recognized) !== JSON.stringify(wanted)) throw new Error(`Colonne riconosciute male: ${JSON.stringify(screen.recognized)}`);
await shot("2-colonne");

await step("abbinamento e KPI", async () => {
  await dock.getByRole("button", { name: "Avanti" }).click();
  await dock.getByRole("button", { name: "Applica il mapping" }).click();
  await results.waitFor();
});
await shot("3-qualita");
screen.quality = await readQuality();

const conformance = dock.getByRole("region", { name: "Aderenza al processo" });
await step("aderenza al processo", async () => {
  await dock.getByRole("button", { name: /Aderenza al processo$/ }).click();
  await conformance.getByText(/segu(e|ono) il disegno/).waitFor();
});
await shot("4-aderenza");
const text = await conformance.innerText();
screen.conformance = { sentence: /[^\n]*segu(?:e|ono) il disegno[^\n]*/.exec(text)[0].trim(), impacts: {} };
const impacts = conformance.getByRole("table", { name: /Quanto pesano/ }).or(conformance.locator("table").filter({ hasText: "Con il passo" })).first();
for (const row of await impacts.locator("tbody tr").all())
  screen.conformance.impacts[(await row.getByRole("rowheader").innerText()).trim()] = (await row.getByRole("cell").allInnerTexts()).map((cell) => cell.replace(/\s+/g, " ").trim());
await shot("5-passi-fuori", impacts);
const unusedTitle = conformance.getByRole("heading", { name: "Quanto del disegno si usa davvero" });
screen.conformance.unused = (await unusedTitle.locator("xpath=following-sibling::p[1]").innerText()).trim();
await conformance.getByText("Dettagli per specialisti").click();
const details = await conformance.innerText();
screen.conformance.fitness = after(details, "Fitness");
screen.conformance.precision = after(details, "Precision");
await shot("14-fitness-precision", unusedTitle);

/** Le regole come le scriverebbe il consulente: una frase, poi si rilegge, si conferma e si contano i casi. */
const RULES = {
  ordine: "Non si paga una fattura se la merce non è ancora arrivata",
  condizione: "Sopra i 1000 euro la fattura si registra solo dopo la consegna",
  termine: "Dopo che la fattura è registrata il pagamento deve arrivare entro 60 giorni",
  volte: "La consegna si registra al massimo una volta",
  persone: "Chi registra la consegna non può essere chi registra la fattura",
  obbligo: "In ogni ordine la fattura deve essere registrata",
  divieto: "Il prezzo non si modifica mai",
};
const OUTCOMES = { violated: /la viola(no)?$/, respected: /la rispetta(no)?$/, unknown: /non si può sapere$/, not_applicable: /non riguardat[oi]$/ };
const rules = dock.getByRole("region", { name: "Regole", exact: true });
const checked = () => dock.locator('section[aria-label="Regole"]:not([aria-busy])').waitFor();
const cards = rules.locator(".sim-rules > li");
screen.rules = {};
await step("regole a parole", async () => {
  await dock.getByRole("button", { name: /Regole$/ }).click();
  let known = 0;
  for (const [rule, sentence] of Object.entries(RULES)) {
    await rules.getByLabel("Scrivi una regola").fill(sentence);
    await rules.getByRole("button", { name: "Leggi la regola" }).click();
    const proposal = rules.getByRole("region", { name: "Ho capito così. È giusto?" });
    await proposal.waitFor();
    if (rule === "condizione") await shot("15-regola-capita", proposal);
    const understood = (await proposal.getByRole("listitem").allInnerTexts()).map((text) => text.split("\n")[0].trim());
    if (understood.length !== 1) throw new Error(`«${sentence}» letta come ${understood.length} regole: ${understood.join(" / ")}`);
    await proposal.getByRole("button", { name: "Salva e controlla" }).click();
    known += 1;
    await cards.nth(known - 1).waitFor();
    await checked();
    screen.rules[rule] = { sentence, understood: understood[0] };
  }
  for (const [index, rule] of Object.keys(RULES).entries()) {
    const counts = {};
    for (const [outcome, label] of Object.entries(OUTCOMES))
      counts[outcome] = (await cards.nth(index).getByRole("button", { name: label }).locator("b").innerText()).trim();
    screen.rules[rule].counts = counts;
  }
});
await shot("16-regole", cards.first());
await step("caso di una violazione", async () => {
  const card = cards.nth(Object.keys(RULES).indexOf("termine"));
  await card.getByRole("button", { name: OUTCOMES.violated }).click();
  const first = card.getByRole("list", { name: "Casi che violano la regola" }).getByRole("button").first();
  await first.click();
  const timeline = card.locator(".sim-rule-timeline");
  await timeline.waitFor();
  screen.opened = { case: (await first.locator("strong").innerText()).trim(), steps: (await timeline.locator("li > strong").allInnerTexts()).map((text) => text.trim()) };
});
await shot("17-caso-aperto", rules.locator(".sim-rule-timeline"));

const comparisons = dock.getByRole("region", { name: "Confronti" });
const settled = () => dock.locator('section[aria-label="Confronti"]:not([aria-busy])').waitFor();
const cellsOf = async (row) => (await row.getByRole("cell").allInnerTexts()).map((cell) => cell.replace(/\s+/g, " ").trim());
const headOf = async (row) => (await row.getByRole("rowheader").innerText()).trim().split("\n")[0];
await step("confronti", async () => {
  await dock.getByRole("button", { name: /Confronti$/ }).click();
  await comparisons.getByRole("combobox", { name: "Da", exact: true }).waitFor();
  const read = { between: {}, repeats: {}, weight: {}, groups: {} };
  for (const [from, to] of [["Registra consegna", "Registra fattura"], ["Registra fattura", "Paga fattura"]]) {
    await comparisons.getByRole("combobox", { name: "Da", exact: true }).selectOption(from);
    await comparisons.getByRole("combobox", { name: "A", exact: true }).selectOption(to);
    await settled();
    const text = await comparisons.innerText();
    read.between[`${from} → ${to}`] = ["Mediana", "Media", "90° percentile", "Casi misurati"].map((label) => after(text, label));
  }
  await comparisons.getByRole("combobox", { name: "Passo", exact: true }).selectOption("Sblocca pagamento");
  await comparisons.getByRole("combobox", { name: "A parità di" }).selectOption("Fornitore");
  await comparisons.getByRole("combobox", { name: "Insieme a" }).first().selectOption("Categoria");
  await comparisons.getByRole("rowheader", { name: /^A parità di Fornitore · Categoria/ }).waitFor();
  read.weight["A parità di Fornitore · Categoria"] = await cellsOf(comparisons.locator("table").nth(1).locator("tbody tr").nth(1));
  await shot("18-a-parita-di-due", comparisons.getByRole("combobox", { name: "A parità di" }));
  await comparisons.getByRole("button", { name: "Togli «Categoria»" }).first().click();
  await comparisons.getByRole("rowheader", { name: /^A parità di Fornitore(?! ·)/ }).waitFor();
  await settled();
  const tables = comparisons.locator("table");
  for (const row of await tables.nth(0).locator("tbody tr").all()) read.repeats[await headOf(row)] = await cellsOf(row);
  for (const row of await tables.nth(1).locator("tbody tr").all()) read.weight[await headOf(row)] = await cellsOf(row);
  for (const row of await tables.nth(2).locator("tbody tr").all()) read.groups[await headOf(row)] = await cellsOf(row);
  screen.comparisons = read;
});
await shot("7-fra-due-passi", comparisons.getByRole("combobox", { name: "Da", exact: true }));
await shot("8-a-parita-di", comparisons.getByRole("combobox", { name: "A parità di" }));
await shot("9-fornitori", comparisons.getByRole("region", { name: "Gruppi di casi a confronto" }));

await step("casi tagliati ai bordi", async () => {
  await dock.getByRole("button", { name: /Qualità e KPI$/ }).click();
  const issue = results.getByRole("listitem").filter({ hasText: "probabilmente ancora aperti" });
  screen.cut = { open: (await issue.locator("strong").innerText()).trim() };
  await shot("10-casi-tagliati", issue);
  await issue.getByRole("button", { name: "Togli i casi tagliati" }).click();
  await results.getByRole("button", { name: "Tieni i casi tagliati" }).waitFor();
  const { cases, cycle } = await readQuality();
  Object.assign(screen.cut, { cases, cycle });
});

if (args.demo) {
  const demo = JSON.parse(readFileSync(args.demo, "utf8"));
  await page.goto(`${args.app}/projects/${demo.project_id}/processes/${demo.real.id}/simulation?panel=eventLog`);
  await dock.getByRole("button", { name: /^acquisti-da-giugno/ }).first().click();
  await step("reale contro simulato", async () => {
    await dock.getByRole("button", { name: /Reale contro simulato$/ }).click();
    await dock.getByRole("row", { name: /Tempo di attraversamento medio/ }).first().waitFor();
  });
  screen.holdout = {};
  for (const label of ["Tempo di attraversamento medio", "Tempo di attraversamento, 90° percentile"])
    screen.holdout[label] = (await dock.getByRole("row", { name: new RegExp(label) }).first().getByRole("cell").allInnerTexts()).map((cell) => cell.replace(/\s+/g, " ").trim());
  await shot("6-reale-simulato", dock.getByRole("row", { name: /Tempo di attraversamento medio/ }).first());
}

if (args.scale) {
  screen.scale = {};
  const sizes = readdirSync(args.scale).filter((file) => file.endsWith(".csv")).map((file) => Number.parseInt(file, 10)).sort((a, b) => a - b);
  for (const size of sizes) {
    const file = `${args.scale}/${size}.csv`;
    const outcome = { megabytes: Number((statSync(file).size / 1024 / 1024).toFixed(1)) };
    screen.scale[size] = outcome;
    await page.goto(`${processUrl}/simulation?panel=eventLog`);
    const next = dock.getByRole("button", { name: "Avanti" });
    const refused = page.getByText(/supera il limite di \d+ MB/).first();
    let start = performance.now();
    await choose(dock.getByRole("button", { name: "Carica event log" }).first(), file);
    await next.or(refused).first().waitFor({ timeout: 240_000 });
    outcome.upload_seconds = Number(((performance.now() - start) / 1000).toFixed(1));
    if (await refused.isVisible()) { outcome.refused = (await refused.innerText()).trim(); continue; }
    start = performance.now();
    await next.click();
    await dock.getByRole("button", { name: "Applica il mapping" }).click();
    await results.or(refused).first().waitFor({ timeout: 240_000 });
    outcome.analysis_seconds = Number(((performance.now() - start) / 1000).toFixed(1));
    if (await results.isVisible()) {
      outcome.quality = await readQuality();
      // Il file intero ha date sbagliate: si leggono i casi segnalati e il periodo proposto.
      const far = results.getByRole("listitem").filter({ hasText: "data lontana" });
      outcome.period = {
        far: await far.count() ? (await far.locator("strong").innerText()).trim() : "0",
        from: await results.getByLabel("Dal giorno", { exact: true }).inputValue(), to: await results.getByLabel("Al giorno", { exact: true }).inputValue(),
      };
      if (size === sizes[0]) {
        await shot("11-date-fuori-periodo", results.getByLabel("Dal giorno", { exact: true }));
        await results.getByRole("button", { name: "Analizza solo questo periodo" }).click();
        // Il pulsante per tornare indietro compare subito: i numeri nuovi arrivano con la riga dei casi tolti.
        await results.getByRole("listitem").filter({ hasText: "fuori dal periodo scelto" }).waitFor();
        outcome.period.kept = (await readQuality()).cases;
      }
    } else outcome.refused = (await refused.innerText()).trim();
  }
  if (Number(args.runs)) screen.runs = await repeated(`${args.scale}/${sizes.at(-1)}.csv`, Number(args.runs));
}

/** Lo stesso file, ogni volta da zero: righe vuote in piu' e log eliminato alla fine, cosi' il server non lo ha gia' letto. */
async function repeated(file, times) {
  const folder = mkdtempSync(join(tmpdir(), "prova-"));
  const runs = [];
  for (let run = 1; run <= times; run += 1) {
    const copy = join(folder, `prova-${run}.csv`);
    copyFileSync(file, copy);
    appendFileSync(copy, "\n".repeat(run)); // lo stesso contenuto riaprirebbe l'analisi gia' fatta
    await page.goto(`${processUrl}/simulation?panel=eventLog`);
    const memory = watchMemory();
    let start = performance.now();
    await choose(dock.getByRole("button", { name: "Carica event log" }).first(), copy);
    await dock.getByRole("button", { name: "Avanti" }).click({ timeout: 240_000 });
    const upload = Number(((performance.now() - start) / 1000).toFixed(1));
    start = performance.now();
    await dock.getByRole("button", { name: "Applica il mapping" }).click();
    await dock.getByRole("progressbar").first().waitFor();
    if (run === 1) await shot("12-avanzamento");
    await results.waitFor({ timeout: 240_000 });
    runs.push({ upload_seconds: upload, analysis_seconds: Number(((performance.now() - start) / 1000).toFixed(1)), peak_megabytes: memory.peak(), quality: await readQuality() });
    if (run === 1) await shot("13-file-intero");
    await dock.getByRole("button", { name: "Torna all'elenco" }).click();
    await dock.getByRole("button", { name: `Elimina prova-${run}.csv` }).click();
    await dialog.getByRole("button", { name: "Elimina il log" }).click();
    await dialog.waitFor({ state: "hidden" });
    rmSync(copy);
  }
  rmSync(folder, { recursive: true });
  return runs;
}

/** Il picco di memoria del server e dei processi che ha aperto, in MB. */
function watchMemory() {
  let peak = 0;
  const tree = (pid) => {
    try {
      const resident = Number(/VmRSS:\s+(\d+)/.exec(readFileSync(`/proc/${pid}/status`, "utf8"))?.[1] ?? 0);
      const children = readdirSync(`/proc/${pid}/task`).flatMap((task) => readFileSync(`/proc/${pid}/task/${task}/children`, "utf8").split(" ").filter(Boolean));
      return children.reduce((total, child) => total + tree(child), resident);
    } catch { return 0; } // il processo e' finito fra un passo e l'altro
  };
  const timer = args["server-pid"] ? setInterval(() => { peak = Math.max(peak, tree(args["server-pid"])); }, 200) : null;
  return { peak: () => { clearInterval(timer); return timer ? Math.round(peak / 1024) : null; } };
}

await browser.close();
writeFileSync(`${args.out}/screen.json`, `${JSON.stringify({ captured_at: new Date().toISOString(), screen, seconds, errors: [...new Set(errors)] }, null, 2)}\n`);
// L'unico errore ammesso e' il rifiuto di un file oltre il limite.
const refusals = Object.values(screen.scale ?? {}).filter((outcome) => outcome.refused).length;
const unexpected = errors.filter((error) => !(refusals && /^413 .*\/event-logs$/.test(error)));
if (unexpected.length) { console.error("Errori durante il percorso:", unexpected); process.exitCode = 1; }
console.log(JSON.stringify({ screen, seconds, errors }, null, 2));
