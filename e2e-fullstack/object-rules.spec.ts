import { execFileSync } from 'node:child_process';

import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';

import { chooseLogSection } from '../e2e/eventLogSection';
import { newProcess } from '../scripts/core_screen.mjs';

/** Le regole che riguardano piu' oggetti: dalla frase di un'intervista agli eventi che provano la violazione, con due consulenti. */

const API = `http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}/v1/workspace`;

/** 20 ordini: il terzo ha due fatture, il quarto nessuna; la fattura del quinto e' registrata prima della merce. */
const LOG = ['Ordine;Attività;Fine;Fattura;Consegna', ...Array.from({ length: 20 }, (_, n) => n + 1).flatMap((n) => {
  const order = `ORD-${String(n).padStart(3, '0')}`;
  const day = `2026-04-${String(n).padStart(2, '0')}`;
  const invoices = n === 3 ? [`FT-${n}A`, `FT-${n}B`] : n === 4 ? [] : [`FT-${n}`];
  return [`${order};Crea ordine;${day}T08:00:00;;`, `${order};Ricevi merce;${day}T${n === 5 ? 14 : 10}:00:00;;DDT-${n}`,
    ...invoices.flatMap((invoice) => [`${order};Registra fattura;${day}T12:00:00;${invoice};`, `${order};Paga fattura;${day}T18:00:00;${invoice};`]),
    `${order};Archivia ordine;${day}T20:00:00;;`];
})].join('\n');

const dock = (page: Page) => page.locator('.sim-studio-dock');
const rules = (page: Page) => dock(page).getByRole('region', { name: 'Regole', exact: true });
const card = (page: Page, sentence: string) => rules(page).locator('.sim-rules > li', { has: page.getByText(sentence, { exact: true }) });

const shot = async (page: Page, name: string, at: Locator) => {
  if (!process.env.UX) return;
  for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await at.evaluate((node) => node.scrollIntoView({ block: 'start' }));
    await page.waitForTimeout(500);
    await page.screenshot({ path: `docs/vpt/ux/OC-M6/${name}-${size}.png` });
  }
};

const COUNTED = 'Esattamente 1 oggetto «Fattura» collegato per caso.';
const RECEIVED = 'Fattura: «Registra fattura» richiede «Ricevi merce» come attività precedente su tutti gli oggetti «Ordine» collegati.';

test('dalle fonti alla violazione e alle sue prove, con due consulenti', async ({ page, context, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Regole ${Date.now()}`, 'Acquisti');
  const [, projectId, processId] = /projects\/([^/]+)\/processes\/([^/?]+)/.exec(url)!;
  execFileSync('uv', ['run', 'python', '-m', 'scripts.seed_object_model', projectId], { stdio: 'pipe' });
  const log = await (await page.request.post(`${API}/processes/${processId}/event-logs`, {
    multipart: { file: { name: 'ordini.csv', mimeType: 'text/csv', buffer: Buffer.from(LOG) } },
  })).json();
  expect((await page.request.post(`${API}/event-logs/${log.id}/mapping`, { data: { mapping: {
    case_id: ['Ordine'], activity: ['Attività'], end: 'Fine', objects: [{ name: 'Fattura', column: 'Fattura' }, { name: 'Consegna', column: 'Consegna' }],
  } } })).ok()).toBe(true);
  const open = async (at: Page) => {
    await at.goto(`${url}/simulation?panel=eventLog`);
    await dock(at).getByRole('button', { name: /^ordini/ }).click();
    await chooseLogSection(at, 'Regole');
    await expect(rules(at).getByRole('button', { name: 'Interpreta testo', exact: true })).toBeVisible();
  };

  await test.step('una regola detta in un’intervista si verifica sui dati e conserva la fonte', async () => {
    await open(page);
    const declared = rules(page).getByRole('region', { name: 'Regole dichiarate nelle fonti' });
    await expect(declared).toBeVisible();
    await shot(page, 'regole-dichiarate', declared);
    await declared.getByRole('button', { name: `Aggiungi e verifica: ${COUNTED}` }).click();
    await expect(card(page, COUNTED).getByRole('button', { name: '2 casi in violazione' })).toBeVisible();
    await expect(card(page, COUNTED).getByText('Una fattura per ordine, una sola.')).toBeVisible();
    await expect(declared.getByRole('button', { name: `Aggiungi e verifica: ${COUNTED}` })).toHaveCount(0);
  });

  await test.step('una regola fra una fattura e il suo ordine', async () => {
    await rules(page).getByRole('button', { name: 'Configura regola' }).click();
    const form = rules(page).getByRole('region', { name: 'Configura regola' });
    await form.getByLabel('Oggetto della regola').selectOption('Fattura');
    await form.getByLabel('Oggetto collegato').selectOption('Ordine');
    await form.getByLabel('Attività precedente (Ordine)').selectOption('Ricevi merce');
    await form.getByLabel('Attività successiva (Fattura)').selectOption('Registra fattura');
    await expect(form.getByText(RECEIVED)).toBeVisible();
    await shot(page, 'configura-regola', form);
    await form.getByRole('button', { name: 'Salva e verifica' }).click();
    await expect(card(page, RECEIVED).getByRole('button', { name: '1 oggetto in violazione' })).toBeVisible();
  });

  await test.step('dalla violazione alla fattura, all’ordine e alla riga del file', async () => {
    const mine = card(page, RECEIVED);
    await mine.getByRole('button', { name: '1 oggetto in violazione' }).click();
    await mine.getByRole('button', { name: /^FT-5/ }).click();
    await expect(mine.getByRole('region', { name: 'Sequenza eventi di Fattura FT-5' }).getByText('Evento determinante')).toBeVisible();
    await mine.getByRole('button', { name: 'ORD-005', exact: true }).click();
    const order = mine.getByRole('region', { name: 'Sequenza eventi di Ordine ORD-005' });
    await expect(order.locator('li', { hasText: 'Ricevi merce' })).toContainText('Evento determinante');
    await expect(order.locator('li', { hasText: 'Ricevi merce' })).toContainText(/riga \d+ del log/);
    await shot(page, 'violazione', mine);
    const { violations } = await new AxeBuilder({ page }).include('.sim-studio-dock').withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
    expect(violations.map((one) => [one.id, one.nodes[0].html])).toEqual([]);
  });

  await test.step('che cosa conclude una fattura lo decide il consulente', async () => {
    const endings = rules(page).getByLabel('Attività conclusiva di «Fattura»');
    await expect(endings).toHaveValue('Paga fattura');
    await shot(page, 'oggetti-conclusi', endings);
    await endings.selectOption('Registra fattura');
    await expect(endings).toHaveValue('Registra fattura');
    await expect(endings).toBeEnabled();
  });

  const other = await context.newPage();
  other.setDefaultTimeout(20_000);
  await test.step('un collega cambia le regole nello stesso momento: nessuno sovrascrive l’altro', async () => {
    await open(other);
    await expect(card(other, RECEIVED)).toBeVisible();
    await card(other, COUNTED).getByRole('button', { name: 'Modifica' }).click();
    await rules(other).getByRole('spinbutton', { name: 'Massimo' }).fill('2');
    await rules(other).getByRole('button', { name: 'Salva e verifica' }).last().click();
    await expect(card(other, 'Da 1 a 2 oggetti «Fattura» collegati per caso.').getByRole('button', { name: '1 caso in violazione' })).toBeVisible();
    // La prima pagina ha ancora la versione di prima.
    await card(page, RECEIVED).getByRole('button', { name: 'Elimina' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Elimina' }).click();
    await page.keyboard.press('Escape');
    await rules(page).getByRole('button', { name: 'Ricarica le regole' }).click();
    await expect(card(page, 'Da 1 a 2 oggetti «Fattura» collegati per caso.')).toBeVisible();
    await expect(card(page, RECEIVED)).toBeVisible();
  });

  await test.step('tutto resta dopo aver ricaricato', async () => {
    await open(page);
    await expect(card(page, RECEIVED).getByRole('button', { name: '1 oggetto in violazione' })).toBeVisible();
    await expect(card(page, 'Da 1 a 2 oggetti «Fattura» collegati per caso.').getByText('Una fattura per ordine, una sola.')).toBeVisible();
    await expect(rules(page).getByLabel('Attività conclusiva di «Fattura»')).toHaveValue('Registra fattura');
  });
});
