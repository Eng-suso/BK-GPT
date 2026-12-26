import { expect, test, type Page } from '@playwright/test';
import { readFile } from 'node:fs/promises';

import { newProcess } from '../scripts/core_screen.mjs';

/**
 * Le fonti del primo onboarding, dallo schermo a Postgres e ritorno.
 *
 * Il modello non viene chiamato: la tabella ordinata e la divergenza le ha scritte
 * `scripts/seed_e2e.py`. Tutto il resto - leggere, correggere, decidere, scaricare -
 * e' il prodotto. Il workspace resta fra una passata e l'altra: le attese non
 * danno per scontato che sia la prima.
 */

const PROJECT = '/projects/ordini-e-produzione?tab=sources';

async function openSource(page: Page, name: string) {
  await page.goto(PROJECT);
  await page.getByRole('button', { name: `Apri fonte: ${name}` }).click();
  return page.getByRole('dialog', { name });
}

test('una tabella ordinata si corregge, resta e si scarica', async ({ page }) => {
  const card = await openSource(page, 'diario-officina.xlsx');
  await card.getByRole('button', { name: 'Apri tabella' }).click();
  const table = page.getByRole('dialog', { name: 'Tabella ordinata' });
  await table.getByRole('row').filter({ hasText: '07/09/2026' }).click();
  const row = page.getByRole('dialog', { name: 'Riga 1' });
  await expect(row.getByText(/perse 2 ore/).first()).toBeVisible();

  const problem = `manca il disegno ${Date.now().toString(36)}`;
  await row.getByLabel('Problema').fill(problem);
  await row.getByLabel('Ore perse').fill('tante');
  await row.getByRole('button', { name: 'Salva modifiche' }).click();
  await expect(row.getByText('Ore perse: indicare un numero.')).toBeVisible();
  await row.getByLabel('Ore perse').fill('2,5');
  await row.getByRole('button', { name: 'Salva modifiche' }).click();
  await expect(row).toBeHidden();

  // Dopo la ricarica risponde Postgres, non la memoria della pagina.
  await page.reload();
  await openSource(page, 'diario-officina.xlsx');
  await card.getByRole('button', { name: 'Apri tabella' }).click();
  const saved = table.getByRole('row').filter({ hasText: problem });
  await expect(saved).toContainText('2,5');
  await expect(saved).not.toContainText('Numero non presente');

  const [file] = await Promise.all([page.waitForEvent('download'), table.getByRole('button', { name: 'Scarica Excel' }).click()]);
  expect(file.suggestedFilename()).toBe('diario-officina-riordinato.xlsx');
  // Un vero xlsx e' un archivio zip.
  expect((await readFile(await file.path())).subarray(0, 2).toString()).toBe('PK');
});

test('la versione valida si sceglie, resta dopo la ricarica e si annulla', async ({ page }) => {
  const card = await openSource(page, 'procedura-ordini.md');
  await card.getByRole('button', { name: /Indica la versione valida|Modifica: / }).first().click();
  const dialog = page.getByRole('dialog', { name: 'Versione valida' });
  await dialog.getByRole('radio', { name: /intervista-vendite/ }).check();
  const note = `Confermato in riunione ${Date.now().toString(36)}`;
  await dialog.getByLabel('Nota').fill(note);
  await dialog.getByRole('button', { name: 'Salva modifiche' }).click();
  await expect(dialog).toBeHidden();

  await openSource(page, 'procedura-ordini.md');
  await expect(card.getByText(note)).toBeVisible();
  // L'altro file vede la stessa scelta, dal suo lato.
  const other = await openSource(page, 'intervista-vendite.md');
  await expect(other.getByText(note)).toBeVisible();

  await openSource(page, 'procedura-ordini.md');
  await card.getByRole('button', { name: /Modifica: / }).first().click();
  await dialog.getByRole('button', { name: 'Annulla la scelta' }).click();
  await expect(card.getByRole('button', { name: /Indica la versione valida/ })).toBeVisible();
});

test('«Nuovo processo» resta allo stesso posto prima e dopo il primo processo', async ({ page, baseURL }) => {
  await page.goto('/projects/ordini-e-produzione');
  const button = page.getByRole('button', { name: 'Nuovo processo' });
  const where = async () => {
    await expect(button).toHaveCount(1);
    const box = await button.boundingBox();
    return [Math.round(box!.x), Math.round(box!.y)];
  };
  const first = await where();
  await page.getByRole('tab', { name: 'Processi', exact: true }).click();
  expect(await where()).toEqual(first);

  await newProcess(page, baseURL!, `Officina ${Date.now().toString(36)}`, 'Taglio');
  await page.goto(new URL(page.url()).pathname.replace(/\/processes\/.*/, ''));
  const after = await where();
  await page.getByRole('tab', { name: 'Processi', exact: true }).click();
  expect(await where()).toEqual(after);
});
