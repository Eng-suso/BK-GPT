import { expect, test, type Page } from '@playwright/test';

import { chooseLogSection } from '../e2e/eventLogSection';
import { newProcess } from '../scripts/core_screen.mjs';

/**
 * Un log con ordini, articoli e pacchi: un ciclo di vita per ognuno, le attività condivise da cui si passa
 * dall'uno all'altro, e il processo che ne nasce. Dal browser a Postgres, con due consulenti.
 */

const GIRO: [string, string][] = [
  ['Registra ordine', 'O1 A1 A2'], ['Registra ordine', 'O2 A3'], ['Preleva articolo', 'A1'], ['Preleva articolo', 'A2'], ['Preleva articolo', 'A3'],
  // Un pacco con articoli di due ordini; il primo articolo arriva in due consegne.
  ['Spedisci pacco', 'P1 A1 A3'], ['Spedisci pacco', 'P2 A2'], ['Consegna pacco', 'P1 A1 A3'], ['Consegna pacco', 'P2 A2 A1'], ['Incassa ordine', 'O1'], ['Incassa ordine', 'O2'],
];
const TIPI: Record<string, string> = { O: 'Ordine', A: 'Articolo', P: 'Pacco' };

function log(times: number): Buffer {
  const objects = new Map<string, string>();
  const events = Array.from({ length: times }, (_, n) => GIRO.map(([type, codes], at) => {
    const ids = codes.split(' ').map((code) => { const id = `${code}-${n}`; objects.set(id, TIPI[code[0]]); return id; });
    return { id: `e${n}-${at}`, type, time: new Date(Date.UTC(2026, 0, 1 + n * 3, 8 + at)).toISOString(), attributes: [], relationships: ids.map((objectId) => ({ objectId, qualifier: '' })) };
  })).flat();
  return Buffer.from(JSON.stringify({
    eventTypes: [...new Set(GIRO.map(([name]) => name))].map((name) => ({ name, attributes: [] })),
    objectTypes: Object.values(TIPI).map((name) => ({ name, attributes: [] })),
    objects: [...objects].map(([id, type]) => ({ id, type, attributes: [], relationships: [] })), events,
  }));
}

const dock = (page: Page) => page.locator('.sim-studio-dock');
const step = (page: Page) => dock(page).getByRole('region', { name: 'Cicli di vita degli oggetti', exact: true });
const title = (page: Page, name: string) => step(page).getByRole('heading', { name: `Ciclo di vita: ${name}` });

async function shot(page: Page, name: string) {
  if (!process.env.UX) return;
  for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await step(page).evaluate((node) => node.scrollIntoView({ block: 'start' }));
    await page.waitForTimeout(700);
    await page.screenshot({ path: `docs/vpt/ux/OC-M5/${name}-${size}.png` });
    if (name === 'ciclo-di-vita') {
      await step(page).getByRole('table').evaluate((node) => node.scrollIntoView({ block: 'center' }));
      await page.screenshot({ path: `docs/vpt/ux/OC-M5/${name}-attivita-${size}.png` });
    }
  }
}

test('dagli oggetti del log ai loro cicli di vita, e da lì a un processo', async ({ page, context, baseURL }) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Cicli ${Date.now()}`, 'Vendite');
  await page.goto(`${url}/simulation?panel=eventLog`);
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), dock(page).getByRole('button', { name: 'Carica event log' }).first().click()]);
  await chooser.setFiles({ name: 'vendite.json', mimeType: 'application/json', buffer: log(20) });
  await dock(page).getByRole('radio', { name: 'Ordine', exact: true }).check();
  await dock(page).getByRole('button', { name: 'Avvia analisi' }).click();
  await expect(dock(page).getByRole('region', { name: 'Qualità e KPI', exact: true })).toBeVisible();

  await test.step('ogni oggetto ha il suo ciclo di vita, e le attività condivise dicono con chi', async () => {
    await chooseLogSection(page, 'Cicli di vita degli oggetti');
    await expect(step(page).getByRole('row', { name: /^Articolo/ })).toHaveText(/Articolo\s*60\s*180\s*4/);
    await expect(step(page).getByRole('row', { name: /^Spedisci pacco/ })).toHaveText(/40.*Articolo fino a 2.*Pacco 1/);
    await expect(step(page).getByText('2 altre attività riguardano un solo tipo di oggetto.')).toBeVisible();
    await shot(page, 'vista-insieme');
  });

  await test.step('da un ciclo di vita a un altro, passando da un’attività condivisa', async () => {
    await step(page).getByRole('button', { name: 'Apri il ciclo di vita di Articolo', exact: true }).click();
    await expect(title(page, 'Articolo')).toBeFocused();
    await expect(step(page).getByText('20 oggetti «Articolo» con più oggetti «Pacco» nella stessa attività')).toBeVisible();
    await expect(step(page).locator('.djs-shape.review-document')).toHaveCount(3);
    await step(page).getByRole('button', { name: /^Apri il ciclo di vita di Pacco su Spedisci pacco/ }).click();
    await expect(title(page, 'Pacco')).toBeFocused();
    await expect(step(page).locator('.djs-shape.review-selected')).toHaveCount(1);
    await expect(step(page).getByRole('button', { name: 'Spedisci pacco', exact: true })).toHaveAttribute('aria-pressed', 'true');
    await step(page).getByRole('button', { name: 'Tutti i cicli di vita' }).click();
    await step(page).getByRole('button', { name: 'Apri il ciclo di vita di Articolo', exact: true }).click();
    await expect(step(page).locator('.djs-shape.review-document')).toHaveCount(3);
    await shot(page, 'ciclo-di-vita');
  });

  const other = await context.newPage();
  other.setDefaultTimeout(20_000);
  await test.step('due consulenti lo creano insieme: il processo è uno', async () => {
    await other.goto(`${url}/simulation?panel=eventLog`);
    await dock(other).getByRole('button', { name: /^vendite/ }).click();
    await chooseLogSection(other, 'Cicli di vita degli oggetti');
    await step(other).getByRole('button', { name: 'Apri il ciclo di vita di Articolo', exact: true }).click();
    await Promise.all([page, other].map((one) => step(one).getByRole('button', { name: 'Crea il processo' }).click()));
    const links = [page, other].map((one) => step(one).getByRole('link', { name: /^Apri il disegno di Vendite.* – Articolo/ }));
    for (const link of links) await expect(link).toHaveCount(1);
    expect(await links[0].getAttribute('href')).toBe(await links[1].getAttribute('href'));
  });

  await test.step('il processo nuovo si legge dal punto di vista dell’articolo, anche dopo aver ricaricato', async () => {
    const link = step(page).getByRole('link', { name: /^Apri il disegno di/ });
    const made = (await link.getAttribute('href'))!.split('?')[0];
    await page.goto(`${made}/simulation?panel=eventLog`);
    await dock(page).getByRole('button', { name: /^vendite - Articolo/ }).click();
    await expect(dock(page).getByText('Dati ricavati dal file di un altro processo: ciclo di vita di «Articolo».')).toBeVisible();
    await expect(dock(page).getByRole('region', { name: 'Qualità e KPI', exact: true }).getByRole('row', { name: /^Articolo/ })).toHaveText(/60\s*180/);
    await page.goto(`${url}/simulation?panel=eventLog`);
    await dock(page).getByRole('button', { name: /^vendite/ }).click();
    await chooseLogSection(page, 'Cicli di vita degli oggetti');
    await step(page).getByRole('button', { name: 'Apri il ciclo di vita di Articolo', exact: true }).click();
    await expect(step(page).getByRole('link', { name: /^Apri il disegno di/ })).toBeVisible();
  });
});
