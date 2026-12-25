import { expect, test, type Page } from '@playwright/test';

import { applyMapping, newProcess, uploadLog } from '../scripts/core_screen.mjs';

/** Gli stati di un'attività, dal file al database: le ore sospese non sono lavoro, e lo stato della ditta lo spiega il consulente. */

// Due ore di lavoro intorno a tre di sospensione; poi un'attività chiusa con una parola che lo standard non ha.
const FILE = [
  'case,activity,timestamp,lifecycle,user',
  'C1,Verifica,2026-01-05T08:00:00,start,anna', 'C1,Verifica,2026-01-05T09:00:00,suspend,anna',
  'C1,Verifica,2026-01-05T12:00:00,resume,anna', 'C1,Verifica,2026-01-05T13:00:00,complete,anna',
  'C1,Firma,2026-01-05T14:00:00,start,bruno', 'C1,Firma,2026-01-05T15:00:00,firmato,bruno',
].join('\n');

const dock = (page: Page) => page.locator('.sim-studio-dock');
const results = (page: Page) => dock(page).getByRole('region', { name: 'Qualità e KPI', exact: true });
const tile = (page: Page, name: string) => results(page).locator('.ui-surface-inset', { hasText: name });

test('le sospensioni non contano come lavoro e uno stato sconosciuto si spiega', async ({ page, baseURL }) => {
  test.setTimeout(120_000);
  page.setDefaultTimeout(20_000);
  const url = await newProcess(page, baseURL!, `Stati ${Date.now()}`, 'Contratti');
  const panel = `${url}/simulation?panel=eventLog`;
  await page.goto(panel);
  await uploadLog(page, dock(page), { name: 'contratti.csv', mimeType: 'text/csv', buffer: Buffer.from(FILE) }, 30_000);
  await applyMapping(dock(page), results(page), 30_000);

  await expect(results(page).getByText('1 stato senza significato: righe escluse dai risultati')).toBeVisible();
  await expect(tile(page, 'Lavorazione media')).toContainText('Lavorazione media2h');
  if (process.env.UX) {
    for (const [size, width, height] of [['mobile', 390, 844], ['desktop', 1440, 900]] as const) {
      await page.setViewportSize({ width, height });
      await results(page).getByLabel('Significato di firmato').scrollIntoViewIfNeeded();
      await page.waitForTimeout(300);
      await page.screenshot({ path: `docs/vpt/ux/OC-M2/stati-attivita-${size}.png` });
    }
  }
  await results(page).getByLabel('Significato di firmato').selectOption({ label: 'Completata' });
  await results(page).getByRole('button', { name: "Aggiorna l'analisi" }).click();
  await expect(tile(page, 'Lavorazione media')).toContainText('Lavorazione media3h');

  await page.goto(panel);
  await dock(page).getByRole('button', { name: /^contratti/ }).click();
  await expect(tile(page, 'Lavorazione media')).toContainText('Lavorazione media3h');
  await results(page).getByText('Stati delle attività').click();
  await expect(results(page).getByLabel('Significato di firmato')).toHaveValue('complete');
});
