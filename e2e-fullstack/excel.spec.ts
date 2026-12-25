import { expect, test, type Locator, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { chooseLogSection } from '../e2e/eventLogSection';
import { applyMapping, newProcess } from '../scripts/core_screen.mjs';

/** Un Excel si carica come le altre tabelle: un foglio, o più fogli collegati. Trenta ordini inventati, 115 movimenti. */

const BACKEND = `http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}/v1/workspace`;
const FILE = join(__dirname, 'fixtures', 'ordini.xlsx');

const dock = (page: Page) => page.locator('.sim-studio-dock');
const results = (page: Page) => dock(page).getByRole('region', { name: 'Qualità e KPI', exact: true });
// UX=1 salva le schermate da leggere, nelle due misure.
const shot = async (page: Page, name: string, at: Locator) => {
  if (!process.env.UX) return;
  for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await at.scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `docs/vpt/ux/excel-e-file-grandi/${name}-${size}.png` });
  }
};
const upload = async (page: Page, url: string, files: Parameters<Awaited<ReturnType<Page['waitForEvent']>>['setFiles']>[0]) => {
  await page.goto(`${url}/simulation?panel=eventLog`);
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), dock(page).getByRole('button', { name: 'Carica event log' }).first().click()]);
  await chooser.setFiles(files);
};

test('un Excel con più fogli si analizza, si collega e resta dopo la ricarica', async ({ page, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Excel ${Date.now()}`, 'Ordini');

  await test.step('il consulente sceglie il foglio con gli eventi', async () => {
    await upload(page, url, FILE);
    const sheet = dock(page).getByRole('button', { name: 'Analizza il foglio Movimenti' });
    await expect(sheet).toBeVisible();
    await expect(dock(page).getByText('Note', { exact: true })).toHaveCount(0);
    await shot(page, 'scelta-foglio', sheet);
    await sheet.click();
    await expect(dock(page).getByRole('button', { name: 'Avanti' })).toBeVisible();
    await shot(page, 'colonne-del-foglio', dock(page).getByRole('button', { name: 'Avanti' }));
    await applyMapping(dock(page), results(page), 30_000);
    await expect(results(page)).toContainText('115');
  });

  await test.step('il log resta, e il file originale si riottiene identico', async () => {
    await page.goto(`${url}/simulation?panel=eventLog`);
    await dock(page).getByRole('button', { name: /^ordini/ }).click();
    await expect(results(page)).toContainText('115');
    const id = /processes\/([^/]+)/.exec(url)![1];
    const [log] = await (await page.request.get(`${BACKEND}/processes/${id}/event-logs`)).json();
    expect(log).toMatchObject({ format: 'xlsx', sheet: 'Movimenti', byte_size: readFileSync(FILE).length });
  });

  await test.step('gli altri due fogli si collegano come tabelle', async () => {
    await upload(page, url, FILE);
    await dock(page).getByRole('button', { name: 'Collega i fogli' }).click();
    const card = (name: string) => dock(page).locator('.sim-linked-table', { has: page.locator('summary strong', { hasText: `· ${name}` }) });
    const [moves, orders, invoices] = [card('Movimenti'), card('Ordini'), card('Fatture')];
    await moves.getByLabel('Includi nel log').uncheck();
    await shot(page, 'fogli-da-collegare', moves);
    const open = async (table: Locator) => {
      if (!(await table.getByLabel('Oggetto descritto da ogni riga').isVisible())) await table.locator('summary').first().click();
    };
    await open(orders);
    await orders.getByLabel('Oggetto descritto da ogni riga').fill('Ordine');
    await orders.getByLabel("Codice dell'oggetto").selectOption('Numero');
    await orders.getByLabel('Aggiungi una data').selectOption('Creato');
    await orders.getByLabel('Attività', { exact: true }).fill('Crea ordine');
    await open(invoices);
    await invoices.getByLabel('Oggetto descritto da ogni riga').fill('Fattura');
    await invoices.getByLabel("Codice dell'oggetto").selectOption('Fattura');
    await invoices.getByLabel('Aggiungi un oggetto collegato').selectOption('Ordine');
    await invoices.getByLabel('Nome', { exact: true }).fill('Ordine');
    await invoices.getByLabel('Aggiungi una data').selectOption('Emessa');
    await invoices.getByLabel('Attività', { exact: true }).fill('Emetti fattura');
    await dock(page).getByRole('button', { name: 'Collega e continua' }).click();
    await dock(page).getByRole('radio', { name: 'Ordine', exact: true }).check();
    await dock(page).getByRole('button', { name: 'Avvia analisi' }).click();
    await expect(results(page).getByRole('row', { name: /^Fattura/ })).toHaveText(/30\s*30/);
    await shot(page, 'fogli-collegati', results(page).getByRole('row', { name: /^Fattura/ }));
  });
});

test('un CSV pesante si conserva in meno spazio, e la schermata lo dice', async ({ page, baseURL }) => {
  test.setTimeout(100_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Peso ${Date.now()}`, 'Ordini');
  const rows = ['ordine;attività;quando;addetto'];
  for (let n = 0; n < 3000; n += 1) for (const [at, step] of ['Crea ordine', 'Approva ordine', 'Spedisci merce'].entries()) rows.push(`O${n};${step};2026-01-${String(1 + (n % 28)).padStart(2, '0')}T${10 + at}:00:00;anna`);
  await upload(page, url, { name: 'movimenti.csv', mimeType: 'text/csv', buffer: Buffer.from(rows.join('\n')) });
  await dock(page).getByRole('button', { name: 'Avanti' }).waitFor();
  const weight = dock(page).getByText(/^File di .*, conservato in /);
  await expect(weight).toContainText("identico all'originale");
  await shot(page, 'peso-del-file', weight);
  await applyMapping(dock(page), results(page), 30_000);
  await chooseLogSection(page, 'Colonne');
  await expect(dock(page).getByText('9000 righe nel file')).toBeVisible();
});

test('da Fonti, lo stesso Excel si aggiunge come event log del processo', async ({ page, baseURL }) => {
  test.setTimeout(100_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Fonti ${Date.now()}`, 'Ordini');
  await page.goto(`${url.replace(/\/processes\/.*/, '')}?tab=sources`);
  await page.getByRole('tab', { name: /^Fonti/ }).click();
  await page.getByRole('button', { name: 'Aggiungi fonte' }).first().click();
  const dialog = page.getByRole('dialog');
  await dialog.locator('input[type="file"]').setInputFiles(FILE);
  const sheet = dialog.getByLabel('Foglio con gli eventi');
  await expect(sheet).toBeVisible();
  await shot(page, 'fonti-foglio', sheet);
});
