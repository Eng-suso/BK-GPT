import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';

import { newProcess } from '../scripts/core_screen.mjs';

/** I collegamenti fra le tabelle trovati nei dati: quelli dimostrati sono compilati, quelli dubbi li sceglie il consulente. */

const N = 60;
const day = (n: number) => `2026-01-${String(1 + (n % 28)).padStart(2, '0')}`;
const lines = (header: string, rows: string[]) => [header, ...rows].join('\n');
const each = (count: number, row: (n: number) => string) => Array.from({ length: count }, (_, n) => row(n + 1));
const code = (n: number) => `45${String(n).padStart(5, '0')}`;

const FILES = {
  // L'ordine 7 torna con un altro cliente.
  'ordini.csv': lines('numero;cliente;creato', [...each(N, (n) => `${code(n)};C${n % 9};${day(n)}`), `${code(7)};C99;${day(7)}`]),
  'righe.csv': lines('ordine;riga;articolo;inserita', each(N, (n) => n).flatMap((n) => [10, 20].map((at) => `${code(n)};${at};A${at + n};${day(n)}`))),
  // Un prelievo cita un ordine che non c'e'; il collo e' un progressivo, come le spedizioni.
  'prelievi.csv': lines('ordine;riga;collo;prelevata', [...each(N, (n) => `${code(n)};10;${n % 40 + 1};${day(n + 3)}`), `4599999;10;1;${day(3)}`]),
  'spedizioni.csv': lines('id;partita', each(45, (n) => `${n};${day(n + 5)}`)),
};

const dock = (page: Page) => page.locator('.sim-studio-dock');
const card = (page: Page, file: string) => dock(page).locator('.sim-linked-table', { has: page.locator('summary strong', { hasText: file }) });
const shot = async (page: Page, name: string, at: Locator) => {
  if (!process.env.UX) return;
  for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await at.scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `docs/vpt/ux/OC-M3/${name}-${size}.png` });
  }
};

async function choose(page: Page, url: string): Promise<void> {
  await page.goto(`${url}/simulation?panel=eventLog`);
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), dock(page).getByRole('button', { name: 'Carica event log' }).first().click()]);
  await chooser.setFiles(Object.entries(FILES).map(([name, text]) => ({ name, mimeType: 'text/csv', buffer: Buffer.from(text) })));
  await expect(card(page, 'ordini.csv').getByLabel("Codice dell'oggetto")).toHaveValue('numero');
}

const addDate = async (table: Locator, column: string, activity: string) => {
  await table.getByLabel('Aggiungi una data').selectOption(column);
  await table.getByLabel('Attività', { exact: true }).fill(activity);
};

test('i collegamenti dimostrati sono compilati, quelli dubbi si confermano', async ({ page, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Legami ${Date.now()}`, 'Ordini');
  await choose(page, url);
  const [orders, rows, picked] = [card(page, 'ordini.csv'), card(page, 'righe.csv'), card(page, 'prelievi.csv')];

  await test.step('il codice ripetuto con dati diversi si vede', async () => {
    await expect(orders.getByText(`1 riga con un codice già presente. 1 di queste ha dati diversi: ${code(7)}.`)).toBeVisible();
    await shot(page, 'codice-ripetuto', orders.getByText('1 riga con un codice già presente', { exact: false }));
    await addDate(orders, 'creato', 'Crea ordine');
  });

  await test.step('una riga si riconosce da ordine e numero di riga', async () => {
    await rows.locator('summary').first().click();
    await expect(rows.getByLabel("Codice dell'oggetto")).toHaveValue('ordine');
    await expect(rows.getByLabel('Numero di riga')).toHaveValue('riga');
  });

  await test.step('la prova dice quante righe tornano, e il dubbio resta da confermare', async () => {
    await expect(picked.locator('summary').first()).toContainText('1 collegamento da confermare');
    await picked.locator('summary').first().click();
    await expect(picked.getByText('Codice trovato in ordini.csv per 60 righe su 61. Codici assenti: 4599999.', { exact: false })).toBeVisible();
    await shot(page, 'collegamenti-provati', picked.getByText('Oggetti collegati', { exact: true }));
    await expect(picked.getByText('Numeri progressivi, comuni a più tabelle.')).toBeVisible();
    await shot(page, 'collegamento-da-confermare', picked.getByText('Collegamenti da confermare', { exact: true }));
    const { violations } = await new AxeBuilder({ page }).include('.sim-linked-table').withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
    expect(violations.map((one) => [one.id, one.nodes[0].html])).toEqual([]);
    await picked.getByRole('button', { name: 'Collega «collo» a spedizioni.csv' }).click();
    await expect(picked.getByText('Collegamenti da confermare', { exact: true })).toHaveCount(0);
    await addDate(picked, 'prelevata', 'Preleva');
  });

  await test.step('il log ricavato ha gli oggetti collegati, e le scelte restano', async () => {
    await dock(page).getByRole('button', { name: 'Collega e continua' }).click();
    // L'ordine che manca non diventa un oggetto inventato: il suo prelievo resta senza riga.
    await expect(dock(page).getByRole('row', { name: /^Righe/ })).toHaveText(/Righe\s*120\s*60/);
    const id = /processes\/([^/]+)/.exec(url)![1];
    const base = `http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}/v1/workspace`;
    const [log] = await (await page.request.get(`${base}/processes/${id}/event-logs`)).json();
    const saved = await (await page.request.get(`${base}/event-logs/${log.id}/tables`)).json();
    expect(saved.choices.tables[1]).toMatchObject({ id: 'ordine', line: 'riga' });
    expect(saved.choices.tables[2].links.map((one: { type: string; line: string | null }) => [one.type, one.line])).toEqual(
      expect.arrayContaining([['Ordini', null], ['Righe', 'riga'], ['Spedizioni', null]]));
    await page.reload();
    await dock(page).getByRole('button', { name: /^ordini e altre/ }).click();
    await dock(page).getByRole('button', { name: 'Rivedi i collegamenti' }).click();
    await expect(card(page, 'righe.csv').locator('summary').first()).toContainText('Righe');
    await card(page, 'prelievi.csv').locator('summary').first().click();
    await expect(card(page, 'prelievi.csv').getByText('per 60 righe su 61', { exact: false }).first()).toBeVisible();
  });
});
