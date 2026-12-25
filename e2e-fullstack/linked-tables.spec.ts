import { expect, test, type Locator, type Page } from '@playwright/test';

import { chooseLogSection } from '../e2e/eventLogSection';
import { newProcess } from '../scripts/core_screen.mjs';

/** Due tabelle di un gestionale diventano un log solo, che un secondo processo del progetto guarda da un altro oggetto. */

const ORDERS = 'numero;cliente;creato;importo\nO1;ACME;05/01/2026;1.000,50\nO2;BETA;16/01/2026;200\n';
const INVOICES = 'fattura;ordine;emessa;pagata\nF1;O1;07/01/2026;10/01/2026\nF2;O1;18/01/2026;\nF3;O2;19/01/2026;20/01/2026\n';

const dock = (page: Page) => page.locator('.sim-studio-dock');
const results = (page: Page) => dock(page).getByRole('region', { name: 'Qualità e KPI', exact: true });
const card = (page: Page, file: string) => dock(page).locator('.sim-linked-table', { has: page.locator('summary strong', { hasText: file }) });
// UX=1 salva le schermate da leggere, nelle due misure.
const shot = async (page: Page, name: string, at: Locator) => {
  if (!process.env.UX) return;
  for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await at.scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `docs/vpt/ux/OC-M2/${name}-${size}.png` });
  }
};
const csv = (name: string, text: string) => ({ name, mimeType: 'text/csv', buffer: Buffer.from(text) });

test('più tabelle diventano un log solo, usato da due processi del progetto', async ({ page, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Tabelle ${Date.now()}`, 'Ordini');
  await page.goto(`${url}/simulation?panel=eventLog`);

  await test.step('il consulente dice che cosa descrivono e come si collegano', async () => {
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), dock(page).getByRole('button', { name: 'Carica event log' }).first().click()]);
    await chooser.setFiles([csv('ordini.csv', ORDERS), csv('fatture.csv', INVOICES)]);
    const orders = card(page, 'ordini.csv');
    await orders.waitFor();
    await shot(page, 'tabelle-da-collegare', orders);
    // Il codice e il collegamento li dicono i dati; il nome lo cambia il consulente, e il collegamento lo segue.
    await expect(orders.getByLabel("Codice dell'oggetto")).toHaveValue('numero');
    await orders.getByLabel('Oggetto descritto da ogni riga').fill('Ordine');
    await orders.getByLabel('Aggiungi una data').selectOption('creato');
    await orders.getByLabel('Attività', { exact: true }).fill('Crea ordine');

    const invoices = card(page, 'fatture.csv');
    await invoices.locator('summary').first().click();
    await invoices.getByLabel('Oggetto descritto da ogni riga').fill('Fattura');
    await expect(invoices.getByLabel("Codice dell'oggetto")).toHaveValue('fattura');
    await expect(invoices.getByLabel('Nome', { exact: true })).toHaveValue('Ordine');
    await expect(invoices.getByText('Codice trovato in ordini.csv per 3 righe su 3.', { exact: false })).toBeVisible();
    await invoices.getByLabel('Aggiungi una data').selectOption('emessa');
    await invoices.getByLabel('Attività', { exact: true }).fill('Emetti fattura');
    await invoices.getByLabel('Aggiungi una data').selectOption('pagata');
    await invoices.getByLabel('Attività', { exact: true }).nth(1).fill('Paga fattura');
    await shot(page, 'tabelle-collegate', invoices.getByText('Date degli eventi', { exact: true }));
    await dock(page).getByRole('button', { name: 'Collega e continua' }).click();
  });

  await test.step('il log ricavato si analizza per ordine', async () => {
    await expect(dock(page).getByRole('row', { name: /^Fattura/ })).toHaveText(/Fattura\s*3\s*5/);
    await shot(page, 'log-ricavato', dock(page).getByRole('button', { name: 'Rivedi i collegamenti' }));
    await dock(page).getByRole('radio', { name: 'Ordine', exact: true }).check();
    await dock(page).getByRole('button', { name: 'Avvia analisi' }).click();
    await expect(results(page).getByRole('row', { name: /^Fattura/ })).toHaveText(/3\s*5\s*2/);
  });

  await test.step('i collegamenti restano e si rivedono dopo aver ricaricato la pagina', async () => {
    await page.goto(`${url}/simulation?panel=eventLog`);
    await dock(page).getByRole('button', { name: /^ordini e un'altra tabella/ }).click();
    await chooseLogSection(page, 'Oggetto da analizzare');
    await dock(page).getByRole('button', { name: 'Rivedi i collegamenti' }).click();
    await expect(card(page, 'ordini.csv').getByLabel('Attività', { exact: true })).toHaveValue('Crea ordine');
    await dock(page).getByRole('button', { name: "Torna all'elenco" }).click();
  });

  await test.step('un altro processo del progetto usa lo stesso file dal punto di vista delle fatture', async () => {
    const project = /projects\/([^/]+)/.exec(url)![1];
    const created = await page.request.post(`http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}/v1/workspace/projects/${project}/processes`, { data: { name: 'Fatture' } });
    const other = (await created.json()).id as string;
    await page.goto(`${url.replace(/processes\/[^/]+/, `processes/${other}`)}/simulation?panel=eventLog`);
    await shot(page, 'log-del-progetto', dock(page).getByRole('button', { name: /^Usa «ord/ }));
    await dock(page).getByRole('button', { name: /^Usa «ordini e un'altra tabella/ }).click();
    await dock(page).getByRole('radio', { name: 'Fattura', exact: true }).check();
    await dock(page).getByRole('button', { name: 'Avvia analisi' }).click();
    await expect(results(page).getByRole('row', { name: /^Fattura/ })).toHaveText(/3\s*5\s*2/);
  });
});
