import { execFileSync } from 'node:child_process';

import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';

import { newProcess } from '../scripts/core_screen.mjs';

/** Il consulente parte dalle interviste, corregge il modello, e i dati arrivati dopo lo verificano senza farlo ricominciare. */

const API = `http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}/v1/workspace`;

/** 20 ordini: il terzo ha due fatture, il quarto nessuna; gli altri una. Le consegne sono una per ordine. */
const LOG = ['Ordine;Attività;Fine;Fattura;Consegna', ...Array.from({ length: 20 }, (_, n) => n + 1).flatMap((n) => {
  const order = `ORD-${String(n).padStart(3, '0')}`;
  const day = `2026-04-${String(n).padStart(2, '0')}`;
  const invoices = n === 3 ? [`FT-${n}A`, `FT-${n}B`] : n === 4 ? [] : [`FT-${n}`];
  return [`${order};Crea ordine;${day}T08:00:00;;`, `${order};Ricevi merce;${day}T10:00:00;;DDT-${n}`,
    ...invoices.map((invoice) => `${order};Registra fattura;${day}T12:00:00;${invoice};`)];
})].join('\n');

const shot = async (page: Page, name: string, at: Locator) => {
  if (!process.env.UX) return;
  for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await at.evaluate((node) => node.scrollIntoView({ block: 'start' }));
    await page.waitForTimeout(300);
    await page.screenshot({ path: `docs/vpt/ux/OC-M4/${name}-${size}.png` });
  }
};

const card = (page: Page, title: string) => page.locator('li', { has: page.getByRole('heading', { name: title, exact: true }) });
const quantity = (page: Page, object: string, other: string) => page.getByRole('combobox', { name: `Numero di ${other} per ogni ${object}` });
const choose = async (page: Page, box: Locator, option: string) => {
  await box.click();
  await page.getByRole('option', { name: option, exact: true }).click();
};

test('dalle interviste al confronto con i dati', async ({ page, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Oggetti ${Date.now()}`, 'Acquisti');
  const [, projectId, processId] = /projects\/([^/]+)\/processes\/([^/?]+)/.exec(url)!;
  const open = async () => {
    await page.goto(`${baseURL}/projects/${projectId}?tab=objects`);
    await expect(page.getByRole('button', { name: 'Aggiungi relazione' })).toBeVisible();
  };

  await test.step('senza fonti e senza dati il modello è vuoto', async () => {
    await open();
    await expect(page.getByText('Nessun oggetto definito')).toBeVisible();
    await shot(page, 'vuoto', page.getByRole('button', { name: 'Aggiungi relazione' }));
  });

  execFileSync('uv', ['run', 'python', '-m', 'scripts.seed_object_model', projectId], { stdio: 'pipe' });

  await test.step('le interviste danno oggetti, relazioni e regole, con la frase che li dice', async () => {
    await open();
    await expect(page.getByText('6 oggetti · 5 relazioni')).toBeVisible();
    await expect(quantity(page, 'ordine', 'fattura')).toHaveText('Esattamente 1');
    await card(page, 'Ordine – Fattura').getByText('1 dichiarazione').click();
    await expect(card(page, 'Ordine – Fattura').getByText('Una fattura per ordine, una sola.')).toBeVisible();
    await expect(page.getByText(/\d+ nei dati/)).toHaveCount(0);
    await shot(page, 'relazioni', page.getByRole('heading', { name: 'Relazioni' }));
    await shot(page, 'oggetti', page.getByRole('heading', { name: 'Oggetti', exact: true }));
  });

  await test.step('senza il modello linguistico lo dice, e niente si perde', async () => {
    await page.getByRole('button', { name: 'Analizza 1 affermazione' }).click();
    await expect(page.getByRole('alert')).toContainText('serve la chiave del modello');
    await expect(page.getByText('1 affermazione delle fonti da analizzare')).toBeVisible();
  });

  await test.step('il consulente corregge, aggiunge, unifica e toglie', async () => {
    await choose(page, quantity(page, 'consegna', 'ordine'), '1 o più');
    await expect(card(page, 'Ordine – Consegna').getByText('Definito dal consulente')).toBeVisible();
    await page.getByRole('button', { name: 'Aggiungi relazione' }).click();
    await page.getByLabel('Per ogni').last().fill('fattura');
    await page.getByLabel('Oggetto collegato').fill('nota contabile');
    await page.getByRole('dialog').getByLabel('Quantità').click();
    await page.getByRole('option', { name: '0 o 1' }).click();
    await shot(page, 'aggiungi-relazione', page.getByRole('dialog'));
    await page.getByRole('dialog').getByRole('button', { name: 'Aggiungi' }).click();
    await expect(quantity(page, 'fattura', 'nota contabile')).toHaveText('0 o 1');
    await page.getByRole('button', { name: 'Modifica Nota contabile' }).click();
    await page.getByLabel('Nome').fill('Nota di credito');
    await page.getByRole('button', { name: 'Salva' }).click();
    await expect(card(page, 'Nota di credito').getByText('Anche: nota contabile')).toBeVisible();
    await page.getByRole('button', { name: 'Rimuovi Fornitore' }).click();
    await expect(page.getByRole('heading', { name: 'Fornitore', exact: true })).toHaveCount(0);
    await page.getByText('1 elemento rimosso').click();
    await page.getByRole('button', { name: /^Ripristina: / }).click();
    await expect(page.getByRole('heading', { name: 'Fornitore', exact: true })).toBeVisible();
    // Una relazione si toglie intera, e gli oggetti restano; riaggiunta a mano, torna.
    await page.getByRole('button', { name: 'Rimuovi Ordine – Fornitore' }).click();
    await expect(page.getByRole('heading', { name: 'Ordine – Fornitore' })).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Fornitore', exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Aggiungi relazione' }).click();
    await page.getByLabel('Per ogni').last().fill('ordine');
    await page.getByLabel('Oggetto collegato').fill('fornitore');
    await page.getByRole('dialog').getByRole('button', { name: 'Aggiungi' }).click();
    await expect(quantity(page, 'ordine', 'fornitore')).toHaveText('Esattamente 1');
  });

  await test.step('arrivano i dati: le scelte restano e i contrasti si contano', async () => {
    const saved = await (await page.request.get(`${API}/projects/${projectId}/object-model`)).json();
    const log = await (await page.request.post(`${API}/processes/${processId}/event-logs`, {
      multipart: { file: { name: 'ordini.csv', mimeType: 'text/csv', buffer: Buffer.from(LOG) } },
    })).json();
    const mapped = await page.request.post(`${API}/event-logs/${log.id}/mapping`, { data: { mapping: {
      case_id: ['Ordine'], activity: ['Attività'], end: 'Fine',
      objects: [{ name: 'Fattura', column: 'Fattura' }, { name: 'DDT', column: 'Consegna' }],
    } } });
    expect(mapped.ok()).toBe(true);
    await open();
    expect(await (await page.request.get(`${API}/projects/${projectId}/object-model`)).json()).toEqual(saved);
    const conflict = card(page, 'Ordine – Fattura');
    await expect(conflict.getByText('In contrasto con i dati')).toBeVisible();
    await expect(conflict).toContainText('Ordine: 20 nei dati · fattura: da 0 a 2 · 1 senza fattura · 1 con più di 1 fattura · Esempi: ORD-004, ORD-003');
    // Il contrasto è la prima relazione della lista.
    await expect(page.getByRole('region', { name: 'Relazioni' }).getByRole('heading', { level: 4 }).first()).toHaveText('Ordine – Fattura');
    // «Consegna» nei dati ha un altro nome: lo dice il consulente.
    await expect(page.getByText('DDT (20) · ordini.csv')).toBeVisible();
    await choose(page, card(page, 'Consegna').getByLabel('Tipo di oggetto nei dati'), 'DDT');
    await expect(card(page, 'Ordine – Consegna').getByText('Nei dati mai più di 1').first()).toBeVisible();
    await expect(page.getByText('DDT (20) · ordini.csv')).toHaveCount(0);
    await shot(page, 'contrasto-con-i-dati', page.getByRole('heading', { name: 'Relazioni' }));
    await shot(page, 'oggetti-con-i-dati', page.getByRole('heading', { name: 'Oggetti', exact: true }));
    const { violations } = await new AxeBuilder({ page }).include('[role=tabpanel]').withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
    expect(violations.map((one) => [one.id, one.nodes[0].html])).toEqual([]);
  });

  await test.step('tutto resta dopo aver ricaricato', async () => {
    const before = await page.getByRole('tabpanel').innerText();
    await page.reload();
    await expect(card(page, 'Ordine – Fattura').getByText('In contrasto con i dati')).toBeVisible();
    await expect.poll(() => page.getByRole('tabpanel').innerText()).toBe(before);
  });
});
