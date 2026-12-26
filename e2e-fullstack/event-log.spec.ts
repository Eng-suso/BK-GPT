import { expect, test, type Page } from '@playwright/test';

import { chooseLogSection } from '../e2e/eventLogSection';
import { applyMapping, newProcess, uploadLog } from '../scripts/core_screen.mjs';

/**
 * Dal file al processo simulabile, dal browser a Postgres: le capacità da CORE-M1 a CORE-M7.
 *
 * Il processo non è un acquisto e i numeri attesi li conosce chi scrive il file: 40 pratiche, 6 senza
 * verifica, 4 con un saldo più alto della nota, 5 note scritte due volte. Nessuna rete intercettata.
 */

const CASES = 40;
const UNCHECKED = 6;
const OVERPAID = 4;
const COPIES = 5;

function logFile(): Buffer {
  const rows = ['pratica,passo,quando,chi,sede,nota,valore'];
  for (let n = 0; n < CASES; n += 1) {
    let at = Date.UTC(2026, 0, 5 + n, 8);
    const step = (name: string, document = '', value = '') => {
      at += 3_600_000;
      rows.push(`P${n},${name},${new Date(at).toISOString().slice(0, 19)},anna,${n % 2 ? 'nord' : 'sud'},${document},${value}`);
    };
    step('Apri pratica');
    if (n >= UNCHECKED) step('Verifica pratica');
    for (const part of [1, 2]) step('Emetti nota', `N${n}-${part}`, String(100 * part + n));
    if (n >= CASES - COPIES) step('Emetti nota', `N${n}-1`, String(100 + n));
    for (const part of [1, 2]) step('Salda nota', `N${n}-${part}`, String(100 * part + n + (part === 1 && n >= 10 && n < 10 + OVERPAID ? 7 : 0)));
    step('Chiudi pratica');
  }
  return Buffer.from(rows.join('\n'));
}

const dock = (page: Page) => page.locator('.sim-studio-dock');
const step = (page: Page, name: string) => dock(page).getByRole('region', { name, exact: true });

async function open(page: Page, name: string) {
  await dock(page).getByRole('button', { name, exact: true }).click();
  await expect(step(page, name)).not.toHaveAttribute('aria-busy', 'true');
}

test('un file qualsiasi diventa modello, regole, abbinamenti, diagnosi e scenario', async ({ page, context, baseURL }) => {
  test.setTimeout(180_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Pratiche ${Date.now()}`, 'Gestione pratiche');
  const file = { name: 'pratiche.csv', mimeType: 'text/csv', buffer: logFile() };
  await page.goto(`${url}/simulation?panel=eventLog`);

  await test.step('M0: colonne riconosciute, e lo stesso file due volte è uno solo', async () => {
    const found = await uploadLog(page, dock(page), file, 30_000);
    expect(found).toMatchObject({ case: ['pratica'], activity: ['passo'], timestamp: 'quando' });
    await applyMapping(dock(page), step(page, 'Qualità e KPI'), 30_000);
    await page.goto(`${url}/simulation?panel=eventLog`);
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), dock(page).getByRole('button', { name: 'Carica event log' }).first().click()]);
    await chooser.setFiles(file);
    await expect(dock(page).getByRole('button', { name: /Colonne$/ })).toBeVisible();
    await page.goto(`${url}/simulation?panel=eventLog`);
    const logs = dock(page).getByRole('button', { name: /^pratiche/ });
    await expect(logs).toHaveCount(1);
    await logs.click();
  });

  await test.step('due consulenti cambiano le colonne insieme: il secondo lo sa, e la scelta del primo resta', async () => {
    const other = await context.newPage();
    await other.goto(`${url}/simulation?panel=eventLog`);
    await dock(other).getByRole('button', { name: /^pratiche/ }).click();
    const people = (tab: Page) => dock(tab).getByRole('combobox', { name: /^Risorsa/ });
    const columns = async (tab: Page) => {
      await chooseLogSection(tab, 'Colonne');
      if (!(await people(tab).isVisible())) await dock(tab).getByText('Altri dati utili, se presenti nel file').click();
    };
    const choose = async (tab: Page, column: string) => {
      await columns(tab);
      await people(tab).selectOption(column);
    };
    // Tutti e due partono dallo stesso salvataggio.
    await choose(page, 'sede');
    await choose(other, 'nota');
    await applyMapping(dock(page), step(page, 'Qualità e KPI'), 30_000);
    await dock(other).getByRole('button', { name: 'Avanti' }).click();
    await dock(other).getByRole('button', { name: 'Applica il mapping' }).click();
    await expect(dock(other).getByText(/^Un collega, o un'altra finestra/)).toBeVisible();
    await dock(other).getByRole('button', { name: 'Ricarica il log' }).click();
    await columns(other);
    await expect(people(other)).toHaveValue('sede');
    // Dal salvataggio del collega si riparte, e la scelta resta anche ricaricando la pagina.
    await choose(other, 'chi');
    await applyMapping(dock(other), step(other, 'Qualità e KPI'), 30_000);
    await other.close();
    await page.goto(`${url}/simulation?panel=eventLog`);
    await dock(page).getByRole('button', { name: /^pratiche/ }).click();
    await columns(page);
    await expect(people(page)).toHaveValue('chi');
  });

  await test.step('OC-M1: una colonna diventa un oggetto collegato, contato e conservato', async () => {
    await dock(page).getByRole('combobox', { name: 'Aggiungi un oggetto collegato' }).selectOption('nota');
    const results = step(page, 'Qualità e KPI');
    await applyMapping(dock(page), results, 30_000);
    const objects = results.getByRole('region', { name: 'Oggetti collegati' });
    const events = CASES * 7 - UNCHECKED + COPIES;
    const documents = CASES * 4 + COPIES;
    const check = async () => {
      await expect(objects.getByRole('row', { name: new RegExp(`^pratica.* ${CASES} ${events} 0$`) })).toBeVisible();
      await expect(objects.getByRole('row', { name: `nota ${CASES * 2} ${documents} ${events - documents}` })).toBeVisible();
      await expect(objects.getByText(`${CASES} casi con più oggetti «nota» nella stessa attività`)).toBeVisible();
    };
    await check();
    await page.goto(`${url}/simulation?panel=eventLog`);
    await dock(page).getByRole('button', { name: /^pratiche/ }).click();
    await check();
  });

  let drawn = '';
  await test.step('M1: il processo creato da due schede insieme è uno solo', async () => {
    const other = await context.newPage();
    await other.goto(`${url}/simulation?panel=eventLog`);
    await dock(other).getByRole('button', { name: /^pratiche/ }).click();
    for (const tab of [page, other]) await open(tab, 'Processo rilevato');
    const create = (tab: Page) => dock(tab).getByRole('button', { name: /^Crea il processo per/ });
    await expect(create(other)).toBeVisible();
    await Promise.all([create(page).click(), create(other).click()]);
    const link = (tab: Page) => step(tab, 'Gruppi e modelli').getByRole('link');
    await expect(link(other)).toHaveCount(1);
    await expect(link(page)).toHaveCount(1);
    drawn = (await link(page).getAttribute('href'))!.split('?')[0]!;
    expect((await link(other).getAttribute('href'))!.split('?')[0]).toBe(drawn);
    await other.close();
  });

  await test.step('M2: la regola trova i casi, e salvata due volte resta una', async () => {
    await open(page, 'Regole');
    const rules = step(page, 'Regole');
    const save = async () => {
      await rules.getByRole('button', { name: 'Configura regola' }).click();
      const form = rules.getByRole('region', { name: 'Configura regola' }).locator('form');
      await form.getByRole('combobox', { name: 'Attività precedente', exact: true }).selectOption('Verifica pratica');
      await form.getByRole('combobox', { name: 'Attività successiva', exact: true }).selectOption('Chiudi pratica');
      await form.getByRole('button', { name: 'Salva e verifica' }).click();
    };
    await save();
    await expect(rules.getByRole('button', { name: /casi in violazione$/ }).locator('b')).toHaveText(String(UNCHECKED));
    await save();
    await expect(rules.getByText('Regola già presente')).toBeVisible();
    await expect(rules.locator('.sim-rules > li')).toHaveCount(1);
  });

  await test.step('M3 e M6: tempi, scostamenti e lotti', async () => {
    await open(page, 'Confronti');
    const times = dock(page).getByRole('group', { name: 'Tempi per popolazione e segmento' });
    await times.getByRole('combobox', { name: 'Attività iniziale', exact: true }).selectOption('Apri pratica');
    await times.getByRole('combobox', { name: 'Attività finale', exact: true }).selectOption('Emetti nota');
    await times.getByRole('button', { name: 'Aggiungi intervallo' }).click();
    // Due ore con la verifica, una senza: la mediana è due.
    await expect(times.getByRole('region', { name: 'Apri pratica → Emetti nota' }).locator('tbody')).toContainText('2h');
    await expect(dock(page).getByRole('region', { name: 'Lotti e ricorrenze' }).locator('tbody tr')).toHaveCount(5);
  });

  await test.step('M4 e M5: numeri abbinati, totali, documenti ripetuti', async () => {
    await open(page, 'Consegne e fatture');
    const documents = step(page, 'Consegne e fatture');
    if (!(await documents.locator('details[open]').count())) await documents.getByText('Cambia i documenti').click();
    for (const [position, name] of [[2, 'Salda nota'], [1, 'Emetti nota']] as const) await documents.getByRole('combobox', { name: `Documento ${position}`, exact: true }).selectOption(name);
    await documents.getByRole('combobox', { name: 'Numero del documento', exact: true }).selectOption('nota');
    await documents.getByRole('combobox', { name: 'Importo o quantità', exact: true }).selectOption('valore');
    await expect(documents.getByText(`${CASES - OVERPAID - COPIES} di ${CASES} casi`)).toBeVisible();
    await documents.getByRole('checkbox', { name: 'Conteggio unico dei documenti ripetuti' }).click();
    await expect(documents.getByText(`${CASES - OVERPAID} di ${CASES} casi`)).toBeVisible();
    await expect(documents.getByRole('button', { name: /Totale «Salda nota» superiore a «Emetti nota»/ })).toContainText(`${OVERPAID} casi`);
  });

  await test.step('M7: il lotto impostato resta nello scenario anche ricaricando subito', async () => {
    const tasks = async () => {
      await page.goto(`${drawn}/simulation/scenario`);
      await page.getByRole('combobox', { name: 'Sezioni dello scenario' }).click();
      await page.getByRole('option', { name: 'Attività', exact: true }).click();
      // Ogni pratica salda due note: il disegno ha due riquadri con quel nome, uno per volta. Qui si imposta il primo.
      const row = page.locator('li.sim-task-row').filter({ has: page.getByText('Salda nota', { exact: true }) }).first();
      const details = row.locator('.sim-task-advanced');
      if (!(await details.evaluate((element) => (element as HTMLDetailsElement).open))) await details.locator('summary').first().click();
      return row.locator('[data-task-batch]');
    };
    const batch = await tasks();
    await batch.getByRole('checkbox', { name: /Esecuzione a lotti/ }).click();
    await batch.getByLabel(/Ora di partenza/).fill('17:00');
    // Finché non è salvato lo schermo non dice «Salvato».
    await expect(page.getByText('Salvato nel workspace')).toBeVisible();
    const again = await tasks();
    await expect(again.getByRole('checkbox', { name: /Esecuzione a lotti/ })).toBeChecked();
    await expect(again.getByLabel(/Ora di partenza/)).toHaveValue('17:00');
  });
});
