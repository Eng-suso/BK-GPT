import { readFileSync } from 'node:fs';

import { expect, test, type Page } from '@playwright/test';

import { chooseLogSection } from '../e2e/eventLogSection';
import { newProcess } from '../scripts/core_screen.mjs';

/**
 * Un log a oggetti OCEL 2.0 dal browser a Postgres, e di nuovo fuori. Il file è l'esempio della specifica:
 * 13 eventi, 2 ordini, 3 fatture, 3 pagamenti, 1 richiesta.
 */

const FILE = 'tests/fixtures/ocel/running-example.json';
const dock = (page: Page) => page.locator('.sim-studio-dock');
const results = (page: Page) => dock(page).getByRole('region', { name: 'Qualità e KPI', exact: true });
const object = (page: Page, name: string) => dock(page).getByRole('radio', { name, exact: true });

async function openLog(page: Page, url: string) {
  await page.goto(`${url}/simulation?panel=eventLog`);
  await dock(page).getByRole('button', { name: /^esempio/ }).click();
}

test('un log a oggetti si analizza da due punti di vista, con due consulenti, e si riesporta', async ({ page, context, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Oggetti ${Date.now()}`, 'Acquisti');
  await page.goto(`${url}/simulation?panel=eventLog`);

  await test.step('il file elenca i suoi oggetti, e manca solo la scelta', async () => {
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), dock(page).getByRole('button', { name: 'Carica event log' }).first().click()]);
    await chooser.setFiles({ name: 'esempio.json', mimeType: 'application/json', buffer: readFileSync(FILE) });
    await expect(dock(page).getByRole('row', { name: /^Invoice/ })).toHaveText(/Invoice\s*3\s*9/);
    await expect(dock(page).getByRole('button', { name: 'Avvia analisi' })).toBeDisabled();
  });

  const other = await context.newPage();
  other.setDefaultTimeout(20_000);
  await openLog(other, url);

  await test.step('il primo consulente analizza le fatture', async () => {
    await object(page, 'Invoice').check();
    await dock(page).getByRole('button', { name: 'Avvia analisi' }).click();
    await expect(results(page).getByRole('row', { name: /^Invoice/ })).toHaveText(/Invoice.*3\s*9\s*4/);
  });

  await test.step('il secondo non sovrascrive la scelta che non ha visto', async () => {
    await object(other, 'Purchase Order').check();
    await dock(other).getByRole('button', { name: 'Avvia analisi' }).click();
    await expect(dock(other).getByText(/^Un collega, o un'altra finestra/)).toBeVisible();
    await dock(other).getByRole('button', { name: 'Ricarica il log' }).click();
    await expect(object(other, 'Invoice')).toBeChecked();
    await object(other, 'Purchase Order').check();
    await dock(other).getByRole('button', { name: 'Avvia analisi' }).click();
    await expect(results(other).getByRole('row', { name: /^Purchase Order/ })).toHaveText(/Purchase Order.*2\s*5\s*8/);
  });

  await test.step('la scelta resta dopo aver ricaricato la pagina', async () => {
    await openLog(page, url);
    await expect(results(page).getByRole('row', { name: /^Purchase Order/ })).toHaveText(/2\s*5\s*8/);
    await chooseLogSection(page, 'Oggetto da analizzare');
    await expect(object(page, 'Purchase Order')).toBeChecked();
    await chooseLogSection(page, 'Qualità e KPI');
  });

  await test.step('le altre analisi leggono lo stesso punto di vista', async () => {
    await chooseLogSection(page, 'Processo rilevato');
    await expect(dock(page).getByRole('row', { name: /^Tutti i casi/ })).toHaveText(/Tutti i casi\s*2\s*3/);
    await chooseLogSection(page, 'Qualità e KPI');
  });

  await test.step('esce nello standard con lo stesso contenuto', async () => {
    await dock(page).getByText('Esportazione OCEL 2.0').click();
    const [download] = await Promise.all([page.waitForEvent('download'), dock(page).getByRole('button', { name: 'Esporta in JSON' }).click()]);
    expect(download.suggestedFilename()).toBe('esempio.json');
    const written = JSON.parse(readFileSync(await download.path(), 'utf8'));
    const original = JSON.parse(readFileSync(FILE, 'utf8'));
    expect(written.events.map((one: { id: string }) => one.id)).toEqual(original.events.map((one: { id: string }) => one.id));
    expect(written.objects).toHaveLength(original.objects.length);
    expect(written.events[2].relationships).toEqual(original.events[2].relationships);
  });
});
