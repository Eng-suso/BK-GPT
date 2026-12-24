import { expect, test, type Page } from '@playwright/test';

import { BACKEND_PORT, COLLEAGUE, CONSULTANT } from './supabase';

/**
 * Due persone vere, due account: quello che fa una non arriva all'altra, nemmeno
 * con l'indirizzo in mano o sullo stesso computer. Tutte le rotte, una per una,
 * le prova `tests/server/test_two_accounts_every_route.py`; qui c'e' il percorso
 * con il login vero e il browser.
 */

const API = `http://127.0.0.1:${BACKEND_PORT}`;

async function signIn(page: Page, person: { email: string; password: string }) {
  await page.goto('/clients');
  await page.getByLabel('Email').fill(person.email);
  await page.getByLabel('Password').fill(person.password);
  await page.getByRole('button', { name: 'Entra' }).click();
  await expect(page.getByRole('heading', { name: 'Clienti', level: 1 })).toBeVisible();
}

async function signOut(page: Page) {
  await page.getByRole('button', { name: /Spazio di lavoro/ }).click();
  await page.getByRole('menuitem', { name: 'Esci', exact: true }).click();
  await expect(page.getByLabel('Email')).toBeVisible();
}

async function createClient(page: Page, name: string): Promise<{ id: string }> {
  await page.getByRole('button', { name: 'Nuovo cliente' }).first().click();
  const form = page.getByRole('dialog');
  await form.getByLabel('Ragione sociale').fill(name);
  const saved = page.waitForResponse(
    (response) => response.url().endsWith('/v1/workspace/clients') && response.request().method() === 'POST',
  );
  await form.getByRole('button', { name: 'Crea cliente' }).click();
  const client = (await (await saved).json()) as { id: string };
  await expect(page.getByText(name).first()).toBeVisible();
  return client;
}

async function bearer(page: Page): Promise<Record<string, string>> {
  const raw = await page.evaluate(() => sessionStorage.getItem('delir:supabase-session'));
  return { Authorization: `Bearer ${(JSON.parse(raw ?? '{}') as { access_token: string }).access_token}` };
}

test.describe('Due account', () => {
  test('una collega non vede, non apre e non cambia il cliente di un altro', async ({ page, browser, request }) => {
    const name = `Zaffiro ${Date.now()}`;
    await signIn(page, CONSULTANT);
    const client = await createClient(page, name);

    const colleague = await (await browser.newContext()).newPage();
    await signIn(colleague, COLLEAGUE);
    await expect(colleague.getByText(name)).toHaveCount(0);

    // Con l'indirizzo copiato dal browser dell'altro.
    await colleague.goto(`/clients/${client.id}`);
    await expect(colleague.getByText('Cliente non trovato')).toBeVisible();
    await expect(colleague.getByText(name)).toHaveCount(0);

    // Con la chiamata scritta a mano e il proprio accesso.
    const headers = await bearer(colleague);
    const renamed = await request.patch(`${API}/v1/workspace/clients/${client.id}`, { headers, data: { name: 'Preso' } });
    expect(renamed.ok()).toBe(false);
    await request.delete(`${API}/v1/workspace/clients/${client.id}`, { headers });
    const found = await request.get(`${API}/v1/workspace/search`, { headers, params: { q: name } });
    expect(await found.text()).not.toContain(client.id);

    // Lo stesso cliente anche da lei: l'id non dice che un altro lo segue gia'.
    await colleague.goto('/clients');
    const same = await createClient(colleague, name);
    const readable = name.toLowerCase().replaceAll(' ', '-');
    for (const id of [client.id, same.id]) expect(id).toMatch(new RegExp(`^${readable}-[0-9a-f]{10}$`));

    await page.reload();
    await expect(page.getByText(name).first()).toBeVisible();
    await colleague.context().close();
  });

  test('sullo stesso computer chi entra dopo non trova niente di chi e uscito', async ({ page }) => {
    const name = `Granito ${Date.now()}`;
    await signIn(page, CONSULTANT);
    const client = await createClient(page, name);
    await signOut(page);

    const answers: string[] = [];
    page.on('response', async (response) => {
      if (response.url().includes('/v1/workspace')) answers.push(await response.text().catch(() => ''));
    });
    await signIn(page, COLLEAGUE);
    await expect(page.getByText(name)).toHaveCount(0);
    await page.goto(`/clients/${client.id}`);
    await expect(page.getByText('Cliente non trovato')).toBeVisible();

    const kept = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]));
    expect(kept).not.toContain(name);
    expect(answers.length).toBeGreaterThan(0);
    expect(answers.join('\n')).not.toContain(name);
  });
});
