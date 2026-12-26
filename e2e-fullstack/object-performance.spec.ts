import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';

import { chooseLogSection } from '../e2e/eventLogSection';
import { newProcess } from '../scripts/core_screen.mjs';

/** I tempi di ogni oggetto, gli SLA e l'orario di lavoro: dal browser a Postgres, con due consulenti. */

const API = `http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}/v1/workspace`;

/**
 * 20 ordini di due articoli. Il primo articolo e' pronto alle 12, il secondo alle 16; si spedisce alle 18.
 * L'ordine 7 spedisce con due giorni di ritardo, il 20 non e' ancora incassato.
 */
const object = (id: string, type: string) => ({ id, type, attributes: [], relationships: [] });
const orders = Array.from({ length: 20 }, (_, n) => n + 1).map((n) => {
  const code = String(n).padStart(3, '0');
  return { n, order: `ORD-${code}`, first: `ART-${code}A`, second: `ART-${code}B` };
});
const events = orders.flatMap(({ n, order, first, second }) => {
  const at = (day: number, hour: number) => new Date(Date.UTC(2026, 3, day, hour)).toISOString();
  const late = n === 7 ? 2 : 0;
  const event = (type: string, person: string, day: number, from: number, to: number, objects: string[]) => ({
    id: `${type} ${objects[0]}`, type, time: at(day, to),
    attributes: [{ name: 'Inizio', value: at(day, from) }, { name: 'Operatore', value: person }], relationships: objects.map((objectId) => ({ objectId, qualifier: '' })),
  });
  return [
    event('Conferma ordine', 'Anna', n, 8, 9, [order, first, second]),
    event('Prepara articolo', 'Bruno', n, 10, 12, [first]),
    event('Prepara articolo', 'Carla', n, 14, 16, [second]),
    event('Spedisci', 'Bruno', n + late, 18, 19, [order, first, second]),
    ...(n === 20 ? [] : [event('Incassa', 'Anna', n + 5, 9, 10, [order])]),
  ];
});
const typed = (name: string, names: string[] = []) => ({ name, attributes: names.map((one) => ({ name: one, type: one === 'Inizio' ? 'time' : 'string' })) });
const LOG = JSON.stringify({
  objectTypes: ['Ordine', 'Articolo'].map((name) => typed(name)),
  eventTypes: ['Conferma ordine', 'Prepara articolo', 'Spedisci', 'Incassa'].map((name) => typed(name, ['Inizio', 'Operatore'])),
  objects: orders.flatMap(({ order, first, second }) => [object(order, 'Ordine'), object(first, 'Articolo'), object(second, 'Articolo')]),
  events,
});

const dock = (page: Page) => page.locator('.sim-studio-dock');
const step = (page: Page) => dock(page).getByRole('region', { name: 'Tempi e prestazioni', exact: true });
const row = (page: Page, table: string, name: string) => step(page).getByRole('group', { name: table }).getByRole('row', { name: new RegExp(`^${name}`) });
const title = (page: Page, name: string) => step(page).getByRole('heading', { name, exact: true });

const shot = async (page: Page, name: string, at: Locator) => {
  if (!process.env.UX) return;
  for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await at.evaluate((node) => node.scrollIntoView({ block: 'start' }));
    await page.waitForTimeout(500);
    await page.screenshot({ path: `docs/vpt/ux/OC-M7/${name}-${size}.png` });
  }
};

test('tempi, SLA e orario di ogni oggetto, con due consulenti', async ({ page, context, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Tempi ${Date.now()}`, 'Vendite');
  const processId = /processes\/([^/?]+)/.exec(url)![1];
  const log = await (await page.request.post(`${API}/processes/${processId}/event-logs`, {
    multipart: { file: { name: 'ordini.json', mimeType: 'application/json', buffer: Buffer.from(LOG) } },
  })).json();
  const mapped = await page.request.post(`${API}/event-logs/${log.id}/mapping`, { data: { mapping: {
    case_id: ['Ordine'], activity: ['ocel:activity'], start: 'Inizio', end: 'ocel:timestamp', resource: 'Operatore', timestamps: { timezone: 'UTC' },
  } } });
  expect(mapped.ok(), await mapped.text()).toBe(true);
  const open = async (at: Page) => {
    await at.goto(`${url}/simulation?panel=eventLog`);
    await dock(at).getByRole('button', { name: /^ordini/ }).click();
    await chooseLogSection(at, 'Tempi e prestazioni');
    await expect(title(at, 'Tempi per oggetto')).toBeVisible();
  };

  await test.step('ordini e articoli hanno ognuno i propri tempi', async () => {
    await open(page);
    await expect(row(page, 'Tempi per oggetto', 'Ordine')).toContainText(/19su 20.*Misurato/);
    await expect(row(page, 'Tempi per oggetto', 'Articolo')).toContainText(/40su 40.*Misurato/);
    await expect(row(page, 'Attese tra oggetti', 'Spedisci')).toContainText(/Articolo100% degli eventi/);
    await shot(page, 'tempi', title(page, 'Oggetti analizzati'));
    await shot(page, 'volumi', title(page, 'Volumi'));
    await shot(page, 'attese', title(page, 'Attese tra oggetti'));
  });

  await test.step('uno SLA diverso per ogni oggetto, fino agli eventi di chi lo supera', async () => {
    const form = step(page).locator('form', { has: page.getByRole('button', { name: 'Aggiungi SLA' }) });
    await form.getByLabel('Oggetto').selectOption('Articolo');
    await form.getByLabel('Durata massima (giorni)').fill('1');
    await form.getByRole('button', { name: 'Aggiungi SLA' }).click();
    const card = step(page).locator('.sim-rules > li', { hasText: 'Articolo: Durata massima di 1 giorno.' });
    await card.getByRole('button', { name: '2 oggetti in violazione' }).click();
    await card.getByRole('button', { name: /^ART-007A/ }).click();
    await expect(card.getByRole('region', { name: 'Sequenza eventi di Articolo ART-007A' }).getByText('Evento determinante').first()).toBeVisible();
    await shot(page, 'sla', title(page, 'Livelli di servizio (SLA)'));
  });

  await test.step('dalla conferma dell’ordine alla preparazione dei suoi articoli', async () => {
    await step(page).getByLabel('Oggetto di partenza').selectOption('Ordine');
    await step(page).getByLabel('Attività iniziale').selectOption('Conferma ordine');
    await step(page).getByLabel('Oggetto collegato').selectOption('Articolo');
    await step(page).getByLabel('Attività finale').selectOption('Prepara articolo');
    await expect(step(page).getByText('Coppie misurate')).toBeVisible();
    await step(page).getByRole('button', { name: /^ORD-001 → ART-001B/ }).click();
    await expect(step(page).getByRole('region', { name: 'Sequenza eventi di Articolo ART-001B' })).toBeVisible();
    await shot(page, 'oggetti-collegati', title(page, 'Tempi tra oggetti collegati'));
  });

  const other = await context.newPage();
  other.setDefaultTimeout(20_000);
  await test.step('l’orario salvato da un collega non si sovrascrive', async () => {
    await expect(row(page, 'Utilizzo delle risorse', 'Anna')).toContainText('Non misurabile');
    await open(other);
    await step(other).getByRole('checkbox', { name: 'sab' }).check();
    await step(other).getByRole('button', { name: 'Salva orario' }).click();
    await expect(row(other, 'Utilizzo delle risorse', 'Anna')).toContainText('%');
    await step(page).getByRole('button', { name: 'Salva orario' }).click();
    await expect(step(page).getByText('Impostazioni non salvate')).toBeVisible();
    await step(page).getByRole('button', { name: 'Ricarica le regole' }).click();
    await expect(step(page).getByRole('checkbox', { name: 'sab' })).toBeChecked();
    await shot(page, 'risorse', title(page, 'Utilizzo delle risorse'));
  });

  await test.step('tutto resta dopo aver ricaricato, e la schermata è accessibile', async () => {
    await open(page);
    await expect(step(page).getByRole('checkbox', { name: 'sab' })).toBeChecked();
    await expect(step(page).getByRole('button', { name: '2 oggetti in violazione' })).toBeVisible();
    await step(page).getByText('Attività conclusive degli oggetti').click();
    await expect(step(page).getByLabel('Attività conclusiva di «Articolo»')).toHaveValue('Spedisci');
    await shot(page, 'conclusioni', step(page).getByText('Attività conclusive degli oggetti'));
    const { violations } = await new AxeBuilder({ page }).include('.sim-studio-dock').withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
    expect(violations.map((one) => [one.id, one.nodes[0].html])).toEqual([]);
  });
});
