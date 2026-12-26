import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';

import { chooseLogSection } from '../e2e/eventLogSection';
import { newProcess } from '../scripts/core_screen.mjs';

/** Oggetti anomali e possibili cause di un esito: dal browser a Postgres, con due consulenti. */

const API = `http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}/v1/workspace`;

/**
 * 300 ordini, uno ogni sei ore. Quelli dall'estero (uno su tre) aspettano tre giorni in piu' la spedizione e passano quasi
 * sempre dal magazzino nord; chi ritarda a volte reclama, dopo. L'ordine 150 salta il controllo, il 200 viene annullato e riaperto, il 250 tutt'e due.
 */
const FIRST = Date.UTC(2026, 0, 5, 8);
const LOG = ['Ordine,Attività,Fine,Operatore,Origine,Magazzino', ...Array.from({ length: 300 }, (_, n) => {
  const abroad = n % 3 === 0;
  const north = abroad ? n % 5 !== 0 : n % 7 === 0;
  const spread = ((n * 7) % 11) / 4;
  const row = (activity: string, hours: number, person: string) =>
    `ORD-${String(n + 1).padStart(3, '0')},${activity},${new Date(FIRST + (n * 6 + hours) * 3_600_000).toISOString()},${person},${abroad ? 'Estero' : 'Italia'},${north ? 'Nord' : 'Sud'}`;
  const ship = 10 + spread * 4 + (abroad && n % 9 !== 3 ? 72 : 0);
  return [
    row('Registra ordine', 0, n % 2 ? 'Anna' : 'Bruno'),
    ...(n === 149 || n === 249 ? [] : [row('Controlla ordine', 2 + spread, 'Carla')]),
    ...(n === 199 || n === 249 ? [row('Annulla e riapri', 6, 'Carla')] : []),
    row('Spedisci', ship, 'Bruno'),
    row('Consegna', ship + 8 + spread, 'Anna'),
    ...(ship > 60 && n % 2 ? [row('Reclamo', ship + 20, 'Carla')] : []),
  ].join('\n');
})].join('\n');

const dock = (page: Page) => page.locator('.sim-studio-dock');
const NAME = 'Anomalie e possibili cause';
const step = (page: Page) => dock(page).getByRole('region', { name: NAME, exact: true });

const shot = async (page: Page, name: string, at: Locator) => {
  if (!process.env.UX) return;
  for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await at.evaluate((node) => node.scrollIntoView({ block: 'start' }));
    await page.waitForTimeout(500);
    await page.screenshot({ path: `docs/vpt/ux/OC-M8/${name}-${size}.png` });
  }
};
const accessible = async (page: Page) => {
  const { violations } = await new AxeBuilder({ page }).include('.sim-studio-dock').withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  expect(violations.map((one) => [one.id, one.nodes[0].html])).toEqual([]);
};

test('dagli oggetti anomali agli eventi, e da un ritardo alle sue possibili cause, con due consulenti', async ({ page, context, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Anomalie ${Date.now()}`, 'Ordini');
  const processId = /processes\/([^/?]+)/.exec(url)![1];
  const log = await (await page.request.post(`${API}/processes/${processId}/event-logs`, {
    multipart: { file: { name: 'ordini.csv', mimeType: 'text/csv', buffer: Buffer.from(LOG) } },
  })).json();
  const mapped = await page.request.post(`${API}/event-logs/${log.id}/mapping`, { data: { mapping: {
    case_id: ['Ordine'], activity: ['Attività'], end: 'Fine', resource: 'Operatore', timestamps: { timezone: 'UTC' },
  } } });
  expect(mapped.ok(), await mapped.text()).toBe(true);
  // "Concluso" vuol dire consegnato: il reclamo che segue non sposta la fine.
  const rules = { revision: 0, closed_by: ['Consegna'], rules: [{ id: 'entro-tre-giorni', text: '', rule: { kind: 'completed_within', within_days: 3 } }] };
  expect((await page.request.put(`${API}/processes/${processId}/compliance-rules`, { data: rules })).ok()).toBe(true);
  const open = async (at: Page) => {
    await at.goto(`${url}/simulation?panel=eventLog`);
    await dock(at).getByRole('button', { name: /^ordini/ }).click();
    await chooseLogSection(at, NAME);
  };
  const list = (at: Page) => step(at).getByRole('list', { name: 'Oggetti anomali' });
  const possible = (at: Page) => step(at).getByRole('group', { name: 'Possibili cause' });
  const associated = (at: Page) => step(at).getByRole('group', { name: 'Altre caratteristiche associate' });

  await test.step('gli oggetti anomali, con la rarità e l’evento che la mostra', async () => {
    await open(page);
    await expect(list(page).getByRole('button', { name: /ORD-150/ })).toContainText('Manca «Controlla ordine»');
    await expect(list(page).getByRole('button', { name: /ORD-200/ })).toContainText('Attività rara «Annulla e riapri»: 2 su 300 oggetti');
    await shot(page, 'anomalie', step(page));
    await list(page).getByRole('button', { name: /ORD-200/ }).click();
    await expect(step(page).getByRole('region', { name: 'Sequenza eventi di Ordine ORD-200' }).locator('[data-proof]').first()).toContainText('Annulla e riapri');
    await shot(page, 'anomalia-aperta', list(page));
  });

  await test.step('le possibili cause di una durata oltre tre giorni', async () => {
    await step(page).getByLabel('Limite in giorni').fill('3');
    await step(page).getByRole('button', { name: 'Analizza' }).click();
    await expect(possible(page).getByRole('row', { name: /^Origine: Estero/ })).toBeVisible();
    await expect(associated(page).getByRole('row', { name: /^Magazzino: Nord/ })).toContainText('Spiegata da: Origine: Estero');
    await expect(associated(page).getByRole('row', { name: /^Attività «Reclamo»/ })).toContainText('Successiva all\'esito');
    await expect(step(page).getByText('Associazione non significa causa', { exact: false })).toBeVisible();
    await shot(page, 'cause', step(page).getByRole('heading', { name: 'Possibili cause di un esito' }));
    await possible(page).getByRole('button', { name: 'Esempi: Origine: Estero' }).click();
    await expect(possible(page).getByRole('region', { name: /^Sequenza eventi di Ordine ORD-/ })).toContainText('Spedisci');
    await shot(page, 'cause-esempi', possible(page));
    await accessible(page);
  });

  await test.step('un collega cambia la conclusione: chi ricarica vede la stessa analisi, su dati nuovi', async () => {
    const other = await context.newPage();
    other.setDefaultTimeout(20_000);
    await open(other);
    await step(other).getByLabel('Esito').selectOption('Regola violata');
    await step(other).getByRole('combobox', { name: 'Regola', exact: true }).selectOption({ index: 1 });
    await step(other).getByRole('button', { name: 'Analizza' }).click();
    await expect(possible(other).getByRole('row', { name: /^Origine: Estero/ })).toBeVisible();
    const changed = (closed_by: string[]) => page.request.put(`${API}/processes/${processId}/compliance-rules`, { data: { ...rules, revision: 1, closed_by } });
    const [one, two] = await Promise.all([changed(['Spedisci']), changed(['Consegna'])]);
    expect([one.status(), two.status()].sort()).toEqual([200, 409]);
    await Promise.all([open(page), open(other)]);
    for (const at of [page, other]) await expect(list(at).getByRole('button', { name: /ORD-150/ })).toContainText('Manca «Controlla ordine»');
    expect(await list(page).innerText()).toBe(await list(other).innerText());
  });
});
