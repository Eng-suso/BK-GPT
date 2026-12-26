import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';

import { chooseLogSection } from '../e2e/eventLogSection';
import { newProcess } from '../scripts/core_screen.mjs';

/** Quando il processo cambia, due periodi a confronto e chi esegue il lavoro: dal browser a Postgres, con due consulenti. */

const API = `http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}/v1/workspace`;

/** 240 pratiche, una ogni otto ore. Dalla 121 (14 febbraio 2026) il controllo passa a un bot e si aggiunge una verifica fiscale. */
const FIRST = Date.UTC(2026, 0, 5, 8);
const LOG = ['Pratica,Attività,Fine,Operatore', ...Array.from({ length: 240 }, (_, n) => {
  const later = n >= 120;
  const at = (hours: number) => new Date(FIRST + (n * 8 + hours) * 3_600_000).toISOString();
  const spread = ((n * 7) % 11) / 4;
  const row = (activity: string, hours: number, person: string) => `PR-${String(n + 1).padStart(3, '0')},${activity},${at(hours)},${person}`;
  return [
    row('Registra richiesta', 0, n % 2 ? 'Anna' : 'Bruno'),
    row('Controlla documenti', 2 + spread, later ? 'rpa-controlli' : 'Carla'),
    ...(later ? [row('Verifica fiscale', 4 + spread, 'Carla')] : []),
    row('Approva', 6 + spread, 'Anna'),
  ].join('\n');
})].join('\n');

const dock = (page: Page) => page.locator('.sim-studio-dock');
const step = (page: Page, name: string) => dock(page).getByRole('region', { name, exact: true });
const CHANGES = 'Cambiamenti nel tempo';
const WHO = 'Persone, bot e AI';

const shot = async (page: Page, name: string, at: Locator) => {
  if (!process.env.UX) return;
  for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await at.evaluate((node) => node.scrollIntoView({ block: 'start' }));
    await page.waitForTimeout(500);
    await page.screenshot({ path: `docs/vpt/ux/OC-M7/${name}-${size}.png` });
  }
};
const accessible = async (page: Page) => {
  const { violations } = await new AxeBuilder({ page }).include('.sim-studio-dock').withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  expect(violations.map((one) => [one.id, one.nodes[0].html])).toEqual([]);
};

test('un cambiamento del processo, fino agli eventi che lo mostrano, con due consulenti', async ({ page, context, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Cambiamenti ${Date.now()}`, 'Pratiche');
  const processId = /processes\/([^/?]+)/.exec(url)![1];
  const log = await (await page.request.post(`${API}/processes/${processId}/event-logs`, {
    multipart: { file: { name: 'pratiche.csv', mimeType: 'text/csv', buffer: Buffer.from(LOG) } },
  })).json();
  const mapped = await page.request.post(`${API}/event-logs/${log.id}/mapping`, { data: { mapping: {
    case_id: ['Pratica'], activity: ['Attività'], end: 'Fine', resource: 'Operatore', timestamps: { timezone: 'UTC' },
  } } });
  expect(mapped.ok(), await mapped.text()).toBe(true);
  const open = async (at: Page, section: string) => {
    await at.goto(`${url}/simulation?panel=eventLog`);
    await dock(at).getByRole('button', { name: /^pratiche/ }).click();
    await chooseLogSection(at, section);
  };
  const differences = step(page, CHANGES).getByRole('group', { name: 'Differenze del 14 feb 2026' });

  await test.step('la data, che cosa è cambiato e una pratica che lo mostra', async () => {
    await open(page, CHANGES);
    await expect(differences.getByRole('row', { name: /^Attività «Verifica fiscale»/ })).toContainText('+100 punti');
    await shot(page, 'cambiamenti', step(page, CHANGES));
    await differences.getByRole('button', { name: 'Esempi: Attività «Verifica fiscale»' }).click();
    await expect(step(page, CHANGES).getByRole('region', { name: 'Sequenza eventi di Pratica PR-121' })).toContainText('Verifica fiscale');
    await shot(page, 'cambiamento-esempi', differences);
  });

  await test.step('i due periodi del cambiamento, e due scelti a mano senza differenze', async () => {
    await step(page, CHANGES).getByRole('button', { name: 'Confronto tra i due periodi' }).click();
    const supported = step(page, CHANGES).getByRole('group', { name: 'Differenze sostenute dai dati' });
    await expect(supported).toContainText('Verifica fiscale');
    await shot(page, 'periodi', step(page, CHANGES).getByRole('heading', { name: 'Confronto tra periodi' }));
    await step(page, CHANGES).getByRole('group', { name: 'Primo periodo' }).getByLabel('Al', { exact: true }).fill('2026-01-20');
    await step(page, CHANGES).getByRole('group', { name: 'Secondo periodo' }).getByLabel('Dal').fill('2026-01-21');
    await step(page, CHANGES).getByRole('group', { name: 'Secondo periodo' }).getByLabel('Al', { exact: true }).fill('2026-02-10');
    await step(page, CHANGES).getByRole('button', { name: 'Confronta', exact: true }).click();
    await expect(step(page, CHANGES).getByText('Nessuna differenza sostenuta dai dati.')).toBeVisible();
    await accessible(page);
  });

  const other = await context.newPage();
  other.setDefaultTimeout(20_000);
  const kind = (at: Page, name: string) => step(at, WHO).getByRole('combobox', { name: `Tipo di esecutore: ${name}` });
  const save = (at: Page) => step(at, WHO).getByRole('button', { name: 'Salva i tipi di esecutore' });
  await test.step('i tipi di esecutore salvati da un collega non si sovrascrivono', async () => {
    await open(page, WHO);
    await open(other, WHO);
    await expect(step(page, WHO).getByRole('group', { name: 'Lavoro per tipo di esecutore' })).toContainText('Non determinato');
    await expect(kind(page, 'rpa-controlli')).toHaveValue('');
    await shot(page, 'esecutori-proposte', step(page, WHO));
    await step(other, WHO).getByRole('button', { name: 'Applica le proposte' }).click();
    for (const name of ['Anna', 'Bruno', 'Carla']) await kind(other, name).selectOption('Persona');
    await save(other).click();
    await expect(step(other, WHO).getByRole('group', { name: 'Lavoro per tipo di esecutore' }).getByRole('row', { name: /^Bot/ })).toContainText('Controlla documenti');
    await kind(page, 'Anna').selectOption('AI');
    await save(page).click();
    await expect(step(page, WHO).getByText('Impostazioni non salvate')).toBeVisible();
    await step(page, WHO).getByRole('button', { name: 'Ricarica le regole' }).click();
    await expect(kind(page, 'Anna')).toHaveValue('person');
  });

  await test.step('tutto resta dopo aver ricaricato, e il lavoro passato al bot è un cambiamento', async () => {
    await open(page, WHO);
    await expect(kind(page, 'rpa-controlli')).toHaveValue('bot');
    await expect(step(page, WHO).getByRole('group', { name: 'Passaggi di consegna' }).getByRole('row', { name: /^Persona → Bot/ })).toContainText('120');
    await shot(page, 'esecutori', step(page, WHO).getByRole('heading', { name: 'Lavoro per tipo di esecutore' }));
    await shot(page, 'esecutori-andamento', step(page, WHO).getByRole('heading', { name: 'Passaggi di consegna' }));
    await accessible(page);
    await chooseLogSection(page, CHANGES);
    await expect(differences.getByRole('row', { name: /^Lavoro eseguito da: Bot/ })).toContainText('+100 punti');
  });
});
